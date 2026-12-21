"""Command-line entry point: argparse, exit codes.

Handlers import their modules lazily, so `iproofs --help` loads no optional extra
(INV-ARCH-6) and starts fast.
"""

import argparse
import json
import re
import signal
import subprocess
import sys
import threading
import traceback
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING

from iproofs import __version__
from iproofs.errors import ErrorKind, IProofsError, Phase, exit_code

if TYPE_CHECKING:
    from iproofs.adapter import ContainerRunner
    from iproofs.model import ServingModel, Workload
    from iproofs.runner import Environment, RunnerIdentity
    from iproofs.schema import SchemaRegistry
    from iproofs.setups import Setup

Handler = Callable[[argparse.Namespace], int]

# Commands that check stored files report config, integrity and policy findings with exit 1.
CHECK_COMMANDS = {"validate", "derive", "release board", "level check"}


def harness_commit() -> str:
    """Return the git commit of the harness checkout, or "unknown" outside a checkout."""
    try:
        out = subprocess.run(
            ["git", "-C", str(Path(__file__).resolve().parent), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return out.stdout.strip()


class _Version(argparse.Action):
    """Like argparse's version action, but asks git for the commit only when used."""

    def __call__(self, parser: argparse.ArgumentParser, *_: object) -> None:
        print(f"iproofs {__version__} ({harness_commit()})")
        parser.exit()


def build_parser() -> argparse.ArgumentParser:  # noqa: PLR0915 (one statement per argument)
    parser = argparse.ArgumentParser(
        prog="iproofs", description="Harness for the Inference Proofs benchmark."
    )
    parser.add_argument("--version", action=_Version, nargs=0, help="show version and commit")
    parser.add_argument("--log-level", choices=["debug", "info", "warning"], default="info")
    parser.add_argument("--quiet", action="store_true", help="no progress output on stderr")
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def command(
        name: str,
        help_text: str,
        parent: argparse._SubParsersAction | None = None,  # type: ignore[type-arg]
        full: str | None = None,
    ) -> argparse.ArgumentParser:
        p = (parent or sub).add_parser(name, help=help_text)
        p.set_defaults(command_name=full or name)
        return p

    p = command("validate", "run every CI check (STANDARD.md §13) on the given paths")
    p.set_defaults(handler=validate)
    p.add_argument("paths", nargs="*", type=Path)
    p.add_argument("--all", action="store_true", help="every file, not only changed ones")
    p.add_argument("--changed-since", metavar="REF")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument(
        "--no-cache",
        action="store_true",
        help="check every file, reusing no stored result for unchanged bytes",
    )

    p = command("derive", "compute derived metrics of a run directory (§12)")
    p.set_defaults(handler=derive)
    p.add_argument("run_dir", type=Path)
    p.add_argument("--check", action="store_true", help="recompute and compare bit for bit")

    p = command("run", "run jobs of one system on one workload")
    p.add_argument("--system", required=True)
    p.add_argument("--workload", required=True)
    p.add_argument("--profile", required=True)
    p.add_argument("--repetitions", type=at_least_one, default=None,
                   help="default 3; none with --level")  # fmt: skip
    p.add_argument("--results", type=Path, default=Path("results"))
    p.add_argument("--control-suite", action="store_true")
    p.add_argument(
        "--level",
        metavar="ID",
        help="a session of this level (levels/ID.yaml, §3.1): one run, the slot's prompts",
    )
    p.add_argument(
        "--session", type=int, metavar="K", help="with --level: the session slot, 1 to 3"
    )
    p.add_argument(
        "--probe",
        action="store_true",
        help="with --level and --session: the probe of §10.4, the slot's first batch only; "
        "never a complete session",
    )
    p.add_argument(
        "--probe-prompt",
        type=int,
        metavar="I",
        help="with --probe: the slot's prompt of 0-based index I alone, at batch size 1 (§10.4: "
        "the prompt most likely to trip the prover's input checks)",
    )
    p.add_argument("--provider", metavar="NAME")
    p.add_argument("--prompts-from", type=Path, metavar="RUN_DIR")
    p.add_argument("--allow-nonconforming", action="store_true", help=argparse.SUPPRESS)  # no-op
    p.add_argument(
        "--keep-io",
        action="store_true",
        help="keep the job io directory, with proofs, in the run directory",
    )
    p.add_argument(
        "--in-process",
        action="store_true",
        help="run a test system's entrypoint as a local process instead of a container",
    )
    p.add_argument("--gpu", type=int, metavar="INDEX", help="the bound GPU (NVML index)")
    p.add_argument(
        "--gpus",
        type=gpu_list,
        metavar="LIST",
        help="the bound GPUs of a serving profile, comma-separated NVML indices (§4.6)",
    )
    p.add_argument(
        "--load",
        choices=["matched", "high", "ladder"],
        default="matched",
        help="the load point of a production-serving job (§4.5); `ladder`, with "
        "--level and no --session, serves the level's concurrency ladder (§4.5)",
    )
    p.add_argument(
        "--hosted",
        action="store_true",
        help="the provider started this container from the system's pinned image; run each "
        "step in it as a process (§4.6)",
    )
    p.add_argument("--runner", metavar="HANDLE", help="the runner's declared handle")
    p.add_argument("--runner-org", metavar="ORG", help="the runner's declared organisation")
    p.add_argument(
        "--affiliated",
        metavar="SYSTEM",
        action="append",
        default=None,
        help="a system the runner is affiliated with (repeat for each)",
    )
    p.add_argument(
        "--image",
        metavar="IMAGE_ID",
        help="a locally built image by ID (sha256:<hex>), recorded as local/<system> with "
        "digest_kind config and never eligible for a release (§11.1); with --hosted, also "
        "the reference <repository>@sha256:<hex> of the image the provider started when the "
        "adapter was installed into it from this checkout, recorded as local/<reference>",
    )
    p.add_argument(
        "--make-setup",
        action="store_true",
        help="a setup run: info, setup and commit with no prompt, the state commit left kept as "
        "an archive beside its setup record, under RESULTS/<release>/<system>/_setups/<id>/; "
        "with --level, for the rung on which the system runs the workload",
    )
    p.add_argument(
        "--setup",
        type=Path,
        metavar="DIR",
        help="a setup directory made by --make-setup: its archive is checked and restored, and "
        "commit checks it and makes nothing again; the commitment verified is the setup's",
    )
    _place_args(
        p,
        "with --make-setup, the setup's state stays in ROOT/setup/state; with "
        "--setup of such a setup, the session links that state (STANDARD.md §10.5)",
    )
    p.set_defaults(handler=run)

    p = command("reverify", "verify a kept run again on a verifier host with no GPU (§6.4)")
    p.set_defaults(handler=reverify)
    p.add_argument("run_dir", type=Path)
    p.add_argument(
        "--only",
        metavar="PROOF[,PROOF...]",
        help="these proofs only, into RUN_DIR/reverify-part-<ids>/ for --merge",
    )
    p.add_argument(
        "--merge",
        metavar="PART",
        nargs="+",
        type=Path,
        help="write RUN_DIR/reverify/ from parts that cover every proof once",
    )
    p.add_argument(
        "--again",
        action="store_true",
        help="a later re-verify of a run that has one, forced by a §11.3 row (another verifier "
        "build or environment): into the next RUN_DIR/reverify-<k>/, which then counts",
    )
    p.add_argument("--hosted", action="store_true", help="this container is the run's image")
    p.add_argument("--provider", metavar="NAME", help="the hosting provider, as declared")
    _place_args(p, None)

    p = command("controls", "run the negative-control suite against a run (§6.2)")
    p.set_defaults(handler=controls)
    p.add_argument("run_dir", type=Path, nargs="?")
    p.add_argument(
        "--prepare-perturbed",
        metavar="WORKLOAD",
        help="commit the C3 and P1 perturbed weights once per workload and release (with "
        "--system, --profile and --level)",
    )
    p.add_argument("--system", help="with --prepare-perturbed")
    p.add_argument("--profile", help="with --prepare-perturbed")
    p.add_argument(
        "--level",
        metavar="ID",
        help="with --prepare-perturbed (required): W' from the adapter's perturb with the "
        "level's model change, in the level's release (§6.2)",
    )
    p.add_argument("--results", type=Path, default=Path("results"))
    p.add_argument("--image", metavar="IMAGE_ID", help="a locally built image by ID")
    p.add_argument("--in-process", action="store_true", help="test systems only")
    p.add_argument(
        "--only",
        metavar="ID[,ID...]",
        action="append",
        help="run these controls only and write a part for --merge (§10.5)",
    )
    p.add_argument(
        "--seed",
        metavar="SEED",
        help="with --only: the seed you expect, 64-bit hex (0x...) or decimal; it must be the "
        "one of RUN_DIR/controls-seed.json",
    )
    p.add_argument(
        "--draw-seed",
        action="store_true",
        help="draw the split suite's seed once into RUN_DIR/controls-seed.json (§10.5)",
    )
    p.add_argument(
        "--merge",
        metavar="PART",
        nargs="+",
        type=Path,
        help="write RUN_DIR/controls.json from parts that cover the suite once",
    )
    p.add_argument(
        "--hosted",
        action="store_true",
        help="this container is the run's pinned image; run each call in it as a process",
    )
    p.add_argument(
        "--prove",
        action="store_true",
        help="with --only P1: prove P1's trials on the session's hardware into "
        "RUN_DIR/controls-p1/, with no verify; a session's other controls, and P1's verify, run "
        "with --hosted on verifier-cpu-hosted (§6.2, §6.4)",
    )
    p.add_argument("--gpu", type=int, metavar="INDEX", help="with --prove: the bound GPU")
    p.add_argument(
        "--gpus",
        type=gpu_list,
        metavar="LIST",
        help="with --prove or --prepare-perturbed: every bound GPU of a profile of several "
        "(§4.6), comma-separated NVML indices",
    )
    p.add_argument("--provider", metavar="NAME", help="the hosting provider, as declared")
    _place_args(
        p,
        "with --prepare-perturbed, W''s state stays in ROOT/perturbed/state; with "
        "--prove, P1's trials link it (STANDARD.md §6.2, §10.5)",
    )

    p = command("identity", "print the prover identity digest of a stored session or setup (§11.1)")
    p.add_argument("run_dir", type=Path, help="a run or setup directory")
    p.set_defaults(handler=identity_command)

    p = command("machine-record", "print the machine record as JSON (§4.6)")
    p.add_argument("--selftest", action="store_true", help="run the calibration self-test (§5.2)")
    p.add_argument("--provider", metavar="NAME", help="the hosting provider, as declared")
    p.add_argument("--gpu", type=int, metavar="INDEX", help="the bound GPU (NVML index)")
    p.add_argument("--gpus", type=gpu_list, metavar="LIST", help="every bound GPU (§4.6)")
    p.add_argument("--results", type=Path, default=Path("results"), help="for disk type and space")
    p.add_argument("--hosted", action="store_true", help="the record of a hosted container")
    p.add_argument(
        "--probe-image",
        metavar="IMAGE_ID",
        help="the locally built systems/fake image (sha256:<hex>) whose probe the self-test runs",
    )
    p.set_defaults(handler=machine_record_command)

    p = command("fetch-model", "fetch a workload's weights and check every hash (§11.1)")
    p.add_argument("workload", nargs="?")
    p.add_argument(
        "--serving",
        metavar="RECORD",
        help="fetch a production-serving record's files instead (workloads/serving/RECORD.yaml,"
        " §4.5)",
    )
    p.add_argument(
        "--no-weights",
        type=Path,
        metavar="DIR",
        help="with --serving: fetch every file of the record but the .safetensors weights into"
        " DIR, each checked as SM-2 checks it, for a tokenizer check before the weights",
    )
    p.add_argument(
        "--headers-only",
        action="store_true",
        help="fetch no weights: recompute a computed weight width from the GGUF headers alone,"
        " by range reads at the pinned revision (§4.2 #20), and print it as JSON",
    )
    p.set_defaults(handler=fetch_model)

    inputs = sub.add_parser("inputs", help="keyed inputs a job hands the adapter (§11.1)")
    inputs_sub = inputs.add_subparsers(dest="inputs_command", required=True, metavar="ACTION")
    p = command("pack", "store a folder of files under INTO/<hex>, the digest of its manifest; "
                "prints sha256:<hex>", inputs_sub, "inputs pack")  # fmt: skip
    p.add_argument("files", type=Path, help="the folder of regular files to store")
    p.add_argument("into", type=Path, help="the folder the stored input goes in")
    p.set_defaults(handler=inputs_pack)
    p = command(
        "load",
        "copy a stored input (<hex>/) into DEST, every file checked against "
        "its manifest, its mode set; prints sha256:<hex>",
        inputs_sub,
        "inputs load",
    )
    p.add_argument("stored", type=Path, help="a folder that `inputs pack` wrote")
    p.add_argument("dest", type=Path, help="a new folder")
    p.set_defaults(handler=inputs_load)

    handoff = sub.add_parser("handoff", help="a campaign's session handed to another job (§10.5)")
    handoff_sub = handoff.add_subparsers(dest="handoff_command", required=True, metavar="ACTION")
    p = command("record", "print the session record of a completed session (its kept files' "
                "sha256)", handoff_sub, "handoff record")  # fmt: skip
    p.add_argument("run_dir", type=Path)
    p.add_argument("run_path", help="the run directory's path in its upload folder")
    p.set_defaults(handler=handoff_record)
    p = command("stage", "hard-link the files a session record lists into a new folder",
                handoff_sub, "handoff stage")  # fmt: skip
    p.add_argument("run_dir", type=Path)
    p.add_argument("record", type=Path)
    p.add_argument("dest", type=Path)
    p.set_defaults(handler=handoff_stage)
    p = command("check", "check a copied session against its record; remove what it does not "
                "list", handoff_sub, "handoff check")  # fmt: skip
    p.add_argument("copy", type=Path)
    p.add_argument("record", type=Path)
    p.set_defaults(handler=handoff_check)
    p = command("listed", "exit 0 when a bucket listing holds every file of a session record, "
                "with the staged copy's size", handoff_sub, "handoff listed")  # fmt: skip
    p.add_argument("record", type=Path)
    p.add_argument("staged", type=Path)
    p.add_argument("listing", type=Path, help="hf buckets ls BUCKET/PREFIX --recursive")
    p.add_argument("--prefix", required=True, help="the run directory's path in the bucket")
    p.set_defaults(handler=handoff_listed)
    p = command("lowest", "print the lowest slot's record a listing of <folder>/sessions holds",
                handoff_sub, "handoff lowest")  # fmt: skip
    p.add_argument("listing", type=Path)
    p.set_defaults(handler=handoff_lowest)
    p = command("pointer", "print a campaign's pointer: its label, upload folder and commit",
                handoff_sub, "handoff pointer")  # fmt: skip
    for name in ("--label", "--folder", "--commit"):
        p.add_argument(name, required=True)
    p.add_argument("--started", type=int, required=True, help="UTC seconds")
    p.set_defaults(handler=handoff_pointer)
    p = command("folder", "print the upload folder a pointer names, if it runs COMMIT and its "
                "campaign started at NOT_BEFORE or later", handoff_sub,
                "handoff folder")  # fmt: skip
    p.add_argument("pointer", type=Path)
    p.add_argument("--commit", required=True)
    p.add_argument("--not-before", type=int, required=True, help="UTC seconds")
    p.set_defaults(handler=handoff_folder)

    prompts = sub.add_parser("prompts", help="prompt sets (§3)")
    prompts_sub = prompts.add_subparsers(dest="prompts_command", required=True, metavar="ACTION")
    p = command(
        "build", "materialise a prompt set and print its digest", prompts_sub, "prompts build"
    )
    p.add_argument("workload")
    p.add_argument("--seed", required=True, help="the 64-bit seed, decimal or 0x hex")
    p.add_argument("--out", type=Path, default=Path("prompts.jsonl"), help="where to write")
    p.set_defaults(handler=prompts_build)

    serving = sub.add_parser("serving", help="production-serving records (§4.5)")
    serving_sub = serving.add_subparsers(dest="serving_command", required=True, metavar="ACTION")
    p = command(
        "check-mirror",
        "check that the mirror's files are the publisher's, by git blob id (§4.5)",
        serving_sub,
        "serving check-mirror",
    )
    p.add_argument("record")
    p.set_defaults(handler=serving_check_mirror)
    p = command(
        "pin",
        "write a record's file list, digest and shape from the two tree listings (network)",
        serving_sub,
        "serving pin",
    )
    p.add_argument("record")
    p.add_argument("--include", action="append", required=True, metavar="GLOB",
                   help="mirror paths to pin (repeat)")  # fmt: skip
    p.set_defaults(handler=serving_pin)
    p = command(
        "split-replies",
        "move a stored ladder run's reply token ids to replies.jsonl beside run.json (SIZE-1)",
        serving_sub,
        "serving split-replies",
    )
    p.add_argument("run_dir", type=Path)
    p.set_defaults(handler=serving_split_replies)

    release = sub.add_parser("release", help="benchmark releases")
    release.add_subparsers(dest="release_command", required=True, metavar="ACTION")  # board

    p = sub.add_parser("fmt")  # hidden maintenance command (§13)
    p.add_argument("paths", nargs="+", type=Path)
    p.set_defaults(handler=fmt, command_name="fmt")
    sub._choices_actions = [a for a in sub._choices_actions if a.dest != "fmt"]

    site = sub.add_parser("site", help="the site's data (§12)")
    site_sub = site.add_subparsers(dest="site_command", required=True, metavar="ACTION")
    p = command("data", "write the data the site is built from", site_sub, "site data")
    p.add_argument("--out", type=Path, default=None,
                   help="output folder (default: the repository's web/app/data/)")  # fmt: skip
    p.add_argument("--board", type=Path, required=True,
                   help="the board file (board/2) the data is written from")  # fmt: skip
    p.add_argument("--note", choices=("none", "preview"), default="none",
                   help="what the site prints about its data: nothing (a release's), or the "
                   "preview's words (records that are not results)")  # fmt: skip
    p.set_defaults(handler=site_data)

    from iproofs.commands import registrars  # noqa: PLC0415 (Level 1 groups)

    for register in registrars():
        register(sub, command)

    return parser


def derive(args: argparse.Namespace) -> int:
    """`iproofs derive RUN_DIR [--check]`; without --check it prints, it never rewrites a run."""
    import json  # noqa: PLC0415

    from iproofs.validate import check_controls_summary, check_derived, repo_root  # noqa: PLC0415

    run_json = args.run_dir / "run.json"
    if not run_json.is_file():
        raise IProofsError(ErrorKind.CONFIG, f"{run_json} does not exist")
    root = repo_root(Path.cwd())  # runs may live outside the repository (CI temp dirs)
    findings = check_derived(run_json, root)
    if (args.run_dir / "controls.json").is_file():
        findings += check_controls_summary(args.run_dir / "controls.json", root)
    if args.check:
        for f in findings:
            print(f.line())
        print(f"derive: {len(findings)} failures", file=sys.stderr)
        return 1 if findings else 0
    doc = json.loads(run_json.read_text())
    derived = {k: v for k, v in doc.get("metrics", {}).items() if v.get("grade") == "derived"}
    print(json.dumps(derived, indent=2, sort_keys=True))
    return 1 if findings else 0


def validate(args: argparse.Namespace) -> int:
    """`iproofs validate`: the tree gates; one line per failure, exit 1 on any."""
    from iproofs.validate import repo_root  # noqa: PLC0415
    from iproofs.validate.memo import store_path  # noqa: PLC0415
    from iproofs.validate.tree import validate_tree  # noqa: PLC0415

    root = repo_root(Path.cwd())
    only = None if args.all or not args.paths else [_repo_path(root, p) for p in args.paths]
    memo = None if args.no_cache else store_path(root)
    findings = validate_tree(root, only=only, base_ref=args.changed_since, memo_path=memo)
    failures = [f for f in findings if not f.warning]
    for f in findings:
        if f.warning:  # stdout stays the §13 failure list; warnings never fail
            print(f.line(), file=sys.stderr)
    if args.format == "json":
        print(
            json.dumps(
                [
                    {
                        "gate": f.gate,
                        "path": f.path_and_line()[0],
                        "pointer": f.pointer or None,
                        "line": f.path_and_line()[1],
                        "rule": f.rule,
                        "message": f.message,
                        "hint": f.hint or None,
                    }
                    for f in failures
                ],
                indent=2,
            )
        )
    else:
        for f in failures:
            print(f.line())
    files = len({f.path.split(":")[0] for f in failures})  # G9 and G12 paths carry :line
    print(f"validate: {len(failures)} failures in {files} files", file=sys.stderr)
    return 1 if failures else 0


def _repo_path(root: Path, path: Path) -> str:
    full = path.resolve()
    if not full.is_relative_to(root):
        raise IProofsError(ErrorKind.CONFIG, f"{path} is outside the repository")
    return full.relative_to(root).as_posix() if full != root else ""


def fmt(args: argparse.Namespace) -> int:
    """Rewrite JSON files with the canonical writer (hidden)."""
    from iproofs.serialize import write_json  # noqa: PLC0415

    for path in args.paths:
        write_json(path, json.loads(path.read_text()))
    return 0


def _place_args(p: argparse.ArgumentParser, in_place: str | None) -> None:
    """`--inputs DIR`, and `--in-place ROOT` where the command keeps or loads state in place."""
    p.add_argument(
        "--inputs",
        type=Path,
        metavar="DIR",
        help="the job's loaded inputs (iproofs inputs load), linked at /io/inputs for every "
        "adapter call; with --hosted or --in-process (STANDARD.md §11.1)",
    )
    if in_place is not None:
        p.add_argument("--in-place", type=Path, metavar="ROOT", help=f"{in_place}; with "
                       "--hosted or --in-process, on this machine's own disk")  # fmt: skip


def _placed(args: argparse.Namespace, *, docker: bool) -> tuple[Path | None, Path | None]:
    """(`--in-place`, `--inputs`), each refused when the calls run in `docker`: the adapter
    reads them through links on this machine, which no container mount follows."""
    in_place, inputs = getattr(args, "in_place", None), args.inputs
    if docker and (in_place is not None or inputs is not None):
        raise IProofsError(ErrorKind.CONFIG, "--in-place and --inputs need --hosted or "
                           "--in-process: a container does not follow their links")  # fmt: skip
    if inputs is not None and not inputs.is_dir():
        raise IProofsError(ErrorKind.CONFIG, f"--inputs {inputs} is not a folder")
    return in_place, inputs


def run(args: argparse.Namespace) -> int:
    """`iproofs run`: N repetitions; exit 4 when any job was recorded as failed."""
    from iproofs.runner import (  # noqa: PLC0415
        JobSpec,
        Runner,
        level_run,
        recorded_claims,
        recorded_seed,
    )
    from iproofs.serialize import load_yaml  # noqa: PLC0415
    from iproofs.validate import repo_root  # noqa: PLC0415
    from iproofs.workloads import load_workload  # noqa: PLC0415

    root = repo_root(Path.cwd())
    if args.make_setup:
        return _make_setup(root, args)
    ladder = args.load == "ladder"
    if ladder and (args.level is None or args.session is not None):
        raise IProofsError(ErrorKind.CONFIG, "--load ladder serves a level's baseline: give "
                           "--level and no --session (§4.5)")  # fmt: skip
    if not ladder and (args.level is None) != (args.session is None):
        raise IProofsError(ErrorKind.CONFIG, "--level and --session go together")
    if args.probe and args.session is None:
        raise IProofsError(ErrorKind.CONFIG, "--probe proves a slot's first batch: give "
                           "--level and --session (§10.4)")  # fmt: skip
    if args.probe_prompt is not None and not args.probe:
        raise IProofsError(ErrorKind.CONFIG, "--probe-prompt is a probe's: give --probe")
    if args.level is not None and args.repetitions is not None:
        message = "--repetitions does not apply under --level: one run is one session"
        raise IProofsError(ErrorKind.CONFIG, f"{message}; run each slot with --session K")
    system_file = root / "systems" / args.system / "system.yaml"
    if not system_file.is_file():
        raise IProofsError(ErrorKind.CONFIG, f"unknown system {args.system!r}")
    containers, image, registry = _containers(
        system_file, args.in_process, args.image, hosted=args.hosted
    )
    wl = load_workload(args.workload, root=root, registry=registry)
    if args.gpus and args.gpu is not None:
        raise IProofsError(ErrorKind.CONFIG, "give --gpu or --gpus, not both")
    seed = recorded_seed(args.prompts_from, wl.id, wl.version) if args.prompts_from else None
    role = load_yaml(system_file).get("reference_role")
    recompute = role == "recompute"
    if recompute and not args.prompts_from:  # before any step
        raise IProofsError(ErrorKind.CONFIG, f"{args.system} needs --prompts-from a system run")
    claims = recorded_claims(args.prompts_from) if args.prompts_from and recompute else None
    level = (
        level_run(
            root,
            registry,
            args.level,
            args.system,
            wl.id,
            args.session,
            probe=args.probe,
            probe_prompt=args.probe_prompt,
        )
        if args.level is not None
        else None
    )
    setup = _session_setup(args, role, registry)
    in_place, inputs = _placed(args, docker=not (args.hosted or args.in_process))
    if in_place is not None and setup is None:
        raise IProofsError(ErrorKind.CONFIG, "--in-place goes with --make-setup, or with --setup "
                           "of a setup kept in place (§10.5)")  # fmt: skip
    runner = Runner(
        containers,
        root=root,
        registry=registry,
        image=image,
        operator=_operator(root, args),
        provider=args.provider or "undeclared",
        progress=None if args.quiet else sys.stderr,
        log_level=args.log_level,
        prompts_from=args.prompts_from.resolve().name if args.prompts_from else None,
        replay_seed=seed,
        claims=claims,
        keep_io=args.keep_io,
        env=_environment(
            args.gpu,
            args.hosted,
            _prover_cpus(root, args.profile, registry, _release(root, args.level))
            if args.gpu is not None or args.gpus
            else 24,
            args.gpus,
        ),
        hosted=args.hosted,
        load=args.load,
        source_prompt_digest=_prompt_digest(args.prompts_from) if args.prompts_from else None,
        level=level,
        setup=setup,
        in_place=in_place,
        inputs=inputs,
    )
    spec = JobSpec(
        args.system,
        args.workload,
        wl.version,
        args.profile,
        1,
        args.control_suite,
        str(args.results),
        _release(root, args.level),
    )
    for recovered in runner.recover(Path(args.results)):
        print(f"recovered as failed: {recovered}", file=sys.stderr)
    repetitions = 1 if level is not None else 3 if args.repetitions is None else args.repetitions
    dirs = runner.run_many(spec, repetitions)
    for d in dirs:
        print(d)
    statuses = [json.loads((d / "run.json").read_text())["status"] for d in dirs]
    return 4 if "failed" in statuses else 0


def _session_setup(
    args: argparse.Namespace, role: object, registry: "SchemaRegistry"
) -> "Setup | None":
    """`--setup DIR`, read and schema-checked before any step; a reference system (§4.5)
    commits nothing, so it has no setup."""
    from iproofs.setups import load_setup  # noqa: PLC0415

    if args.setup is None:
        return None
    if role is not None:
        raise IProofsError(ErrorKind.CONFIG, f"{args.system} makes no commitment (§4.5): it "
                           "has no setup to reuse")  # fmt: skip
    return load_setup(args.setup, registry)


# options a setup run refuses: it draws no prompt, proves nothing and is made once
_NOT_IN_A_SETUP = (("session", None), ("control_suite", False), ("prompts_from", None),
                   ("repetitions", None), ("keep_io", False), ("setup", None),
                   ("load", "matched"))  # fmt: skip


def _make_setup(root: Path, args: argparse.Namespace) -> int:
    """`iproofs run --make-setup`: one setup run (iproofs.setups); exit 4 when it failed."""
    from iproofs.runner import JobSpec, Runner, level_run  # noqa: PLC0415
    from iproofs.workloads import load_workload  # noqa: PLC0415

    given = [f"--{k.replace('_', '-')}" for k, unset in _NOT_IN_A_SETUP
             if getattr(args, k) != unset]  # fmt: skip
    if given:
        raise IProofsError(ErrorKind.CONFIG, f"--make-setup takes no {', '.join(given)}: a setup "
                           "draws no prompt and proves nothing")  # fmt: skip
    system_file = root / "systems" / args.system / "system.yaml"
    if not system_file.is_file():
        raise IProofsError(ErrorKind.CONFIG, f"unknown system {args.system!r}")
    containers, image, registry = _containers(
        system_file, args.in_process, args.image, hosted=args.hosted
    )
    wl = load_workload(args.workload, root=root, registry=registry)
    if args.gpus and args.gpu is not None:
        raise IProofsError(ErrorKind.CONFIG, "give --gpu or --gpus, not both")
    level = (
        level_run(root, registry, args.level, args.system, wl.id, None)
        if args.level is not None
        else None
    )
    in_place, inputs = _placed(args, docker=not (args.hosted or args.in_process))
    runner = Runner(
        containers,
        root=root,
        registry=registry,
        image=image,
        operator=_operator(root, args),
        provider=args.provider or "undeclared",
        progress=None if args.quiet else sys.stderr,
        log_level=args.log_level,
        env=_environment(
            args.gpu,
            args.hosted,
            _prover_cpus(root, args.profile, registry, _release(root, args.level))
            if args.gpu is not None or args.gpus
            else 24,
            args.gpus,
        ),
        hosted=args.hosted,
        level=level,
        in_place=in_place,
        inputs=inputs,
    )
    release = _release(root, args.level)
    spec = JobSpec(args.system, args.workload, wl.version, args.profile, 1, False,
                   str(args.results), release)  # fmt: skip
    made = runner.make_setup(spec)
    print(made)
    status = json.loads((made / "setup.json").read_text())["status"]
    return 4 if status == "failed" else 0


def _operator(root: Path, args: argparse.Namespace) -> "RunnerIdentity":
    """Who runs the job, self-declared: options, else IPROOFS_RUNNER,
    IPROOFS_RUNNER_ORG and IPROOFS_RUNNER_SYSTEMS. Only the handle, the organisation and
    system ids are recorded (AGENTS.md rule 7)."""
    from iproofs.runner import RunnerIdentity  # noqa: PLC0415

    env = RunnerIdentity.from_env()
    systems = tuple(args.affiliated) if args.affiliated is not None else env.affiliated_systems
    known = {p.parent.name for p in (root / "systems").glob("*/system.yaml")}
    unknown = sorted(set(systems) - known)
    if unknown:
        raise IProofsError(ErrorKind.CONFIG, f"affiliated systems {unknown} do not exist")
    return RunnerIdentity(
        args.runner or env.handle,
        args.runner_org or env.organisation,
        tuple(dict.fromkeys(systems)),
    )


def _environment(
    gpu: int | None, hosted: bool, n_prover: int, gpus: list[int] | None = None
) -> "Environment | None":
    """The GPU host for `--gpu`, binding `n_prover` prover CPUs and no verifier (§6.4), or a
    serving host for `--gpus` (§4.6); without either, the CPU-only host."""
    from iproofs.provenance import Host  # noqa: PLC0415
    from iproofs.runner import GpuEnvironment, ServingEnvironment  # noqa: PLC0415

    if gpus:
        return ServingEnvironment(gpus, Host(hosted=hosted), n_prover)
    if gpu is None:
        return None
    return GpuEnvironment(gpu, Host(hosted=hosted), n_prover)


def at_least_one(text: str) -> int:
    """`--repetitions N`: a whole number of 1 or more."""
    try:
        n = int(text)
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number") from e
    if n < 1:
        raise argparse.ArgumentTypeError(f"{text!r}: at least 1")
    return n


def gpu_list(text: str) -> list[int]:
    """`--gpus 0,1,2,3`: distinct NVML indices."""
    try:
        found = [int(x) for x in text.split(",") if x.strip()]
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"{text!r} is not a list of GPU indices") from e
    if not found or len(set(found)) != len(found) or min(found) < 0:
        raise argparse.ArgumentTypeError(f"{text!r}: distinct non-negative GPU indices")
    return found


def _prompt_digest(run_dir: Path) -> str | None:
    """The `--prompts-from` run's prompt set digest (§3.2), read from its manifest."""
    manifest = run_dir / "manifest.json"
    if not manifest.is_file():
        return None
    digest = json.loads(manifest.read_text()).get("workload", {}).get("prompt_set_digest")
    return str(digest) if digest else None


def _prover_cpus(
    root: Path, profile: str, registry: "SchemaRegistry", release: str | None = None
) -> int:
    """The prover CPUs a job on `profile` binds: its `cpu.logical_cpus_on_gpu_numa_node`
    (§4.6), from `release`'s reference file or the CI one; 24,
    the default, for a profile in neither (the runner refuses it with `config`)."""
    from iproofs.model import ProverProfile, load_reference  # noqa: PLC0415

    for name in (release or _release(root), "ci"):
        if (root / "reference" / f"{name}.yaml").is_file():
            found = load_reference(name, root, registry).profiles.get(profile)
            if isinstance(found, ProverProfile):
                return found.cpu.logical_cpus_on_gpu_numa_node
    return 24


def entrypoint_argv(dockerfile: str) -> list[str]:
    """The image's ENTRYPOINT, exec form, from the system's Dockerfile (the last one wins)."""
    found = re.findall(r"^ENTRYPOINT\s+(\[.*\])\s*$", dockerfile, re.M)
    if not found:
        raise IProofsError(ErrorKind.CONFIG, "the Dockerfile has no exec-form ENTRYPOINT")
    argv = json.loads(found[-1])
    assert isinstance(argv, list)
    return [str(a) for a in argv]


def local_image(system: str, image: str, *, hosted: bool) -> str:
    """`--image` as recorded (§11.1: an image never pushed is `local/...` with digest_kind
    `config`, never eligible for a release). An image ID gives `local/<system>@<id>`. In hosted
    mode a full reference names the image the provider started, into which the job installed
    the adapter from this checkout (§11.1 development install): it is recorded as
    `local/<reference>`, so the record names that image and never an adapter image that was
    not built; the adapter commit is the checkout's. Ported from ref-serve-gguf (258fcb3)."""
    from iproofs.adapter import LOCAL_IMAGE_PREFIX, check_image  # noqa: PLC0415

    if "@" in image:
        if not hosted:
            raise IProofsError(
                ErrorKind.CONFIG,
                f"--image {image!r}: a full image reference only with --hosted; docker runs a "
                "local build by its ID (sha256:<hex>)",
            )
        return check_image(f"{LOCAL_IMAGE_PREFIX}{image.removeprefix(LOCAL_IMAGE_PREFIX)}")
    return check_image(f"{LOCAL_IMAGE_PREFIX}{system}@{image}")


def _containers(
    system_file: Path, in_process: bool, image_id: str | None = None, *, hosted: bool = False
) -> tuple["ContainerRunner", str | None, "SchemaRegistry"]:
    """The container runner for a system; in process only for test systems."""
    from iproofs.adapter import (  # noqa: PLC0415
        DockerRunner,
        HostedRunner,
        InProcessRunner,
        image_environment,
    )
    from iproofs.model import System, load  # noqa: PLC0415
    from iproofs.schema import SchemaRegistry  # noqa: PLC0415

    registry = SchemaRegistry.from_tree(system_file.parents[2] / "schema")
    system = load(system_file, registry)
    assert isinstance(system, System)
    if hosted:  # the provider started the pinned image, or the local build named by --image
        if in_process:
            raise IProofsError(ErrorKind.CONFIG, "--hosted runs an image; drop --in-process")
        argv = entrypoint_argv((system_file.parent / "Dockerfile").read_text())
        environ = image_environment(Path("/proc/1/environ").read_text())
        local = local_image(system.name, image_id, hosted=True) if image_id else None
        return HostedRunner(argv, registry, environ), local, registry
    if not in_process:
        local = local_image(system.name, image_id, hosted=False) if image_id else None
        return DockerRunner(registry), local, registry
    if image_id:
        raise IProofsError(ErrorKind.CONFIG, "--image names a container image; drop --in-process")
    if system.kind != "test":
        raise IProofsError(ErrorKind.CONFIG, "--in-process is for test systems only")
    # a test system cannot contain its own commit; the harness passes the pinned one
    upstream = {"IPROOFS_FAKE_UPSTREAM": system.upstream.commit} if system.upstream else {}
    runner = InProcessRunner(system_file.parent / "entrypoint", registry, env=upstream)
    return runner, "local/in-process@sha256:" + "0" * 64, registry


def controls(args: argparse.Namespace) -> int:
    """`iproofs controls RUN_DIR`: add controls.json to a completed run kept with --keep-io, on
    verifier-cpu-hosted; with --draw-seed, the split suite's seed record; with --only, one part
    of the suite, with that seed; with --merge, controls.json from the parts (§10.5); with
    --only P1 --prove, P1's prove trials on the session's hardware (§6.2, §6.4)."""
    from iproofs.controls import parse_control_seed  # noqa: PLC0415
    from iproofs.runner import (  # noqa: PLC0415
        Runner,
        controls_for_run,
        draw_seed,
        merge_controls,
        p1_prove_for_run,
    )
    from iproofs.schema import SchemaRegistry  # noqa: PLC0415
    from iproofs.validate import repo_root  # noqa: PLC0415

    if args.prepare_perturbed:
        return _prepare_perturbed(args)
    if args.run_dir is None:
        raise IProofsError(ErrorKind.CONFIG, "give a RUN_DIR")
    root = repo_root(Path.cwd())
    alone = args.only or args.seed or args.hosted or _bound(args) or args.prove
    if args.merge or args.draw_seed:
        flag = "--merge" if args.merge else "--draw-seed"
        if alone or (args.merge and args.draw_seed):
            raise IProofsError(ErrorKind.CONFIG, f"{flag} takes RUN_DIR only, and --merge parts")
        registry_ = SchemaRegistry.from_tree(root / "schema")
        if args.draw_seed:
            path = draw_seed(registry_, args.run_dir)
            print(path, json.loads(path.read_text())["control_seed"])
        else:
            print(merge_controls(registry_, args.run_dir, args.merge))
        return 0
    _check_controls_flags(args)
    seed = parse_control_seed(args.seed) if args.seed is not None else None
    run = json.loads((args.run_dir / "run.json").read_text())
    manifest = json.loads((args.run_dir / "manifest.json").read_text())
    image_ref = manifest["system"]["image"]["ref"]
    system_file = root / "systems" / run["system"] / "system.yaml"
    in_process = image_ref.startswith("local/in-process@") and not args.hosted
    containers, _, registry = _containers(system_file, in_process, hosted=args.hosted)
    if args.hosted:
        _check_hosted_image(system_file, registry, manifest)
    env: Environment | None = None  # without --gpu(s) or --hosted: the CPU-only host
    if _bound(args):
        n_prover = _prover_cpus(root, run["profile"], registry, run["release"])
        env = _environment(args.gpu, args.hosted, n_prover, args.gpus)
    elif args.hosted and not args.prove:
        env = _verifier_host(root, run["release"], registry)
    in_place, inputs = _placed(args, docker=not (args.hosted or in_process))
    if in_place is not None and not args.prove:
        raise IProofsError(ErrorKind.CONFIG, "--in-place goes with --prepare-perturbed or with "
                           "--only P1 --prove (§10.5)")  # fmt: skip
    runner = Runner(
        containers,
        root=root,
        registry=registry,
        env=env,
        hosted=args.hosted,
        provider=args.provider or "undeclared",
        progress=None if args.quiet else sys.stderr,
        in_place=in_place,
        inputs=inputs,
    )
    if args.prove:
        print(p1_prove_for_run(runner, args.run_dir))
    else:
        print(controls_for_run(runner, args.run_dir, seed=seed, only=args.only))
    return 0


def _check_controls_flags(args: argparse.Namespace) -> None:
    """`iproofs controls` flags that go together: --seed with --only (a whole suite draws its
    own, §6.2), --prove with --only P1, --gpu with --prove (§6.4)."""
    if args.seed is not None and not args.only:
        raise IProofsError(ErrorKind.CONFIG, "--seed goes with --only; a whole suite draws one")
    if args.prove and args.only != ["P1"]:
        raise IProofsError(ErrorKind.CONFIG, "--prove proves P1's trials: give --only P1")
    if _bound(args) and not args.prove:
        raise IProofsError(ErrorKind.CONFIG, "--gpu or --gpus goes with --prove: every other "
                           "control runs on verifier-cpu-hosted (§6.4)")  # fmt: skip


def _bound(args: argparse.Namespace) -> bool:
    """`--gpu` or `--gpus` given; both is refused (§4.6: one binding per job)."""
    if args.gpu is not None and args.gpus:
        raise IProofsError(ErrorKind.CONFIG, "give --gpu or --gpus, not both")
    return args.gpu is not None or bool(args.gpus)


def reverify(args: argparse.Namespace) -> int:
    """`iproofs reverify RUN_DIR --hosted`: every proof of a kept run verified again on this
    verifier host (no GPU), under the §6.4 trace; adds RUN_DIR/reverify/ once (§6.4), and with
    --again a later one (§11.3)."""
    from iproofs.runner import Runner, merge_reverify, reverify_run  # noqa: PLC0415
    from iproofs.schema import SchemaRegistry  # noqa: PLC0415
    from iproofs.validate import repo_root  # noqa: PLC0415

    root = repo_root(Path.cwd())
    if args.merge:
        if args.only or args.hosted or args.again:
            raise IProofsError(ErrorKind.CONFIG, "--merge takes RUN_DIR and parts only")
        print(merge_reverify(SchemaRegistry.from_tree(root / "schema"), args.run_dir, args.merge))
        return 0
    if not args.hosted:
        raise IProofsError(ErrorKind.CONFIG, "reverify runs in the run's image: give --hosted")
    run = json.loads((args.run_dir / "run.json").read_text())
    manifest = json.loads((args.run_dir / "manifest.json").read_text())
    system_file = root / "systems" / run["system"] / "system.yaml"
    containers, _, registry = _containers(system_file, False, hosted=True)
    _check_hosted_image(system_file, registry, manifest)
    _, inputs = _placed(args, docker=False)
    runner = Runner(
        containers,
        root=root,
        registry=registry,
        env=_verifier_host(root, run["release"], registry),
        hosted=True,
        provider=args.provider or "undeclared",
        progress=None if args.quiet else sys.stderr,
        inputs=inputs,
    )
    only = [i for i in (args.only or "").split(",") if i] or None
    print(reverify_run(runner, args.run_dir, only, again=args.again))
    return 0


def _check_hosted_image(
    system_file: Path, registry: "SchemaRegistry", manifest: Mapping[str, object]
) -> None:
    """A hosted container is the one the provider started from the system's pinned image, built
    over `system.yaml` `base`; it can verify a run only if the run ran over that base (§11.1,
    §11.2). A run made before STANDARD.md ran over the image it names (§11.4)."""
    from iproofs.identity import base_of  # noqa: PLC0415
    from iproofs.model import System, load  # noqa: PLC0415

    system = load(system_file, registry)
    assert isinstance(system, System)
    pinned = f"{system.image.repository}@{system.image.digest}" if system.image else None
    base = system.base_ref or pinned
    ran = base_of(manifest)
    if ran != base:
        raise IProofsError(
            ErrorKind.CONFIG, f"--hosted runs over the base {base}, but the run ran over {ran}"
        )


def _verifier_host(root: Path, release: str, registry: "SchemaRegistry") -> "Environment":
    """`--hosted` without `--gpu`: verifier-cpu-hosted (§4.6, §6.4), a hosted CPU host that
    binds the profile's CPUs to every verify call and runs no prove."""
    from iproofs.model import VerifierProfile, load_reference  # noqa: PLC0415
    from iproofs.plan import VERIFIER_PROFILE  # noqa: PLC0415
    from iproofs.provenance import Host  # noqa: PLC0415
    from iproofs.runner import VerifierEnvironment  # noqa: PLC0415

    profile = load_reference(release, root, registry).profiles.get(VERIFIER_PROFILE)
    if not isinstance(profile, VerifierProfile):
        raise IProofsError(ErrorKind.CONFIG, f"reference/{release}.yaml has no {VERIFIER_PROFILE}")
    return VerifierEnvironment(Host(hosted=True), profile.cpu.logical_cpus)


def _prepare_perturbed(args: argparse.Namespace) -> int:
    """`iproofs controls --prepare-perturbed WORKLOAD --system S --profile P --level ID`: prints
    the path of the stored perturbed commitment record (§6.2: C3 and P1)."""
    from iproofs.runner import JobSpec, Runner, prepare_perturbed  # noqa: PLC0415
    from iproofs.validate import repo_root  # noqa: PLC0415
    from iproofs.workloads import default_cache, load_workload  # noqa: PLC0415

    if not (args.system and args.profile and args.level) or args.run_dir is not None:
        raise IProofsError(
            ErrorKind.CONFIG,
            "--prepare-perturbed takes --system, --profile and --level, not a RUN_DIR",
        )
    if args.only or args.seed or args.merge or args.draw_seed:
        raise IProofsError(
            ErrorKind.CONFIG, "--prepare-perturbed takes no --only, --seed, --merge or --draw-seed"
        )
    root = repo_root(Path.cwd())
    system_file = root / "systems" / args.system / "system.yaml"
    if not system_file.is_file():
        raise IProofsError(ErrorKind.CONFIG, f"unknown system {args.system!r}")
    containers, image, registry = _containers(
        system_file, args.in_process, args.image, hosted=args.hosted
    )
    wl = load_workload(args.prepare_perturbed, root=root, registry=registry)
    release = _release(root, args.level)
    env = None
    if _bound(args):
        env = _environment(args.gpu, args.hosted,
                           _prover_cpus(root, args.profile, registry, release),
                           args.gpus)  # fmt: skip
    in_place, inputs = _placed(args, docker=not (args.hosted or args.in_process))
    runner = Runner(containers, root=root, registry=registry, image=image, hosted=args.hosted,
                    progress=None if args.quiet else sys.stderr, env=env, in_place=in_place,
                    inputs=inputs)  # fmt: skip
    spec = JobSpec(args.system, wl.id, wl.version, args.profile, 1, False, str(args.results),
                   release)  # fmt: skip
    from iproofs.level import load_level  # noqa: PLC0415

    found = load_level(root, args.level, registry=registry).systems.get(args.system)
    if found is None:
        raise IProofsError(ErrorKind.CONFIG, f"{args.level} names no model change for "
                           f"{args.system} (§6.2)")  # fmt: skip
    print(prepare_perturbed(runner, spec, default_cache(), found.model_change))
    return 0


def inputs_pack(args: argparse.Namespace) -> int:
    """`iproofs inputs pack FILES INTO` (iproofs.inputs)."""
    from iproofs.inputs import pack  # noqa: PLC0415

    print(pack(args.files, args.into))
    return 0


def inputs_load(args: argparse.Namespace) -> int:
    """`iproofs inputs load STORED DEST` (iproofs.inputs)."""
    from iproofs.inputs import load  # noqa: PLC0415

    print(load(args.stored, args.dest))
    return 0


def handoff_record(args: argparse.Namespace) -> int:
    """`iproofs handoff record RUN_DIR RUN_PATH` (iproofs.handoff)."""
    from iproofs.handoff import session_record  # noqa: PLC0415

    print(json.dumps(session_record(args.run_dir, args.run_path), indent=1, sort_keys=True))
    return 0


def handoff_stage(args: argparse.Namespace) -> int:
    """`iproofs handoff stage RUN_DIR RECORD DEST` (iproofs.handoff)."""
    from iproofs.handoff import load_record, stage  # noqa: PLC0415

    record = load_record(args.record)
    if record["run_id"] != args.run_dir.name:
        raise IProofsError(ErrorKind.CONFIG, f"{args.record} is the record of {record['run_id']}")
    stage(args.run_dir, record["files"], args.dest)
    print(f"staged {len(record['files'])} files of {record['run_id']}")
    return 0


def handoff_check(args: argparse.Namespace) -> int:
    """`iproofs handoff check COPY RECORD` (iproofs.handoff)."""
    from iproofs.handoff import check_copy, load_record  # noqa: PLC0415

    record = load_record(args.record)
    removed = check_copy(args.copy, record)
    for rel in removed:
        print(f"removed {rel}: not in the session record")
    print(f"checked {len(record['files'])} files of {record['run_id']}")
    return 0


def handoff_listed(args: argparse.Namespace) -> int:
    """`iproofs handoff listed RECORD STAGED LISTING --prefix P` (iproofs.handoff): 1 and the
    files the listing lacks, else 0."""
    from iproofs.handoff import load_record, unlisted  # noqa: PLC0415

    missing = unlisted(load_record(args.record), args.staged, args.listing.read_text(),
                       args.prefix)  # fmt: skip
    for rel in missing[:20]:
        print(f"not in the bucket with its size: {rel}")
    print(f"{len(missing)} files of the session record missing or of another size")
    return 1 if missing else 0


def handoff_lowest(args: argparse.Namespace) -> int:
    """`iproofs handoff lowest LISTING` (iproofs.handoff): the record's name, or exit 1."""
    from iproofs.handoff import lowest_slot  # noqa: PLC0415

    found = lowest_slot(args.listing.read_text())
    if found is None:
        return 1
    print(found)
    return 0


def handoff_pointer(args: argparse.Namespace) -> int:
    """`iproofs handoff pointer --label --folder --commit --started` (iproofs.handoff)."""
    from iproofs.handoff import pointer  # noqa: PLC0415

    print(json.dumps(pointer(args.label, args.folder, args.commit, args.started), sort_keys=True))
    return 0


def handoff_folder(args: argparse.Namespace) -> int:
    """`iproofs handoff folder POINTER --commit C --not-before T` (iproofs.handoff)."""
    from iproofs.handoff import pointed_folder  # noqa: PLC0415

    print(pointed_folder(args.pointer, args.commit, args.not_before))
    return 0


def prompts_build(args: argparse.Namespace) -> int:
    """`iproofs prompts build WORKLOAD --seed SEED`: the prompt set a job with that seed uses,
    written as prompts.jsonl; prints {digest, count, seed} as JSON (§3)."""
    from iproofs.provenance import prompt_set_digest  # noqa: PLC0415
    from iproofs.schema import SchemaRegistry  # noqa: PLC0415
    from iproofs.serialize import dumps, write_jsonl  # noqa: PLC0415
    from iproofs.validate import repo_root  # noqa: PLC0415
    from iproofs.workloads import (  # noqa: PLC0415
        default_cache,
        load_workload,
        materialise_prompts,
        tokenizer_file,
        tokenizers_version,
    )

    try:
        seed = int(args.seed, 0)
    except ValueError as e:
        raise IProofsError(ErrorKind.CONFIG, f"--seed {args.seed!r} is not a number") from e
    if not 0 <= seed < 2**64:
        raise IProofsError(ErrorKind.CONFIG, "--seed must fit in 64 bits")
    root = repo_root(Path.cwd())
    wl = load_workload(args.workload, root=root, registry=SchemaRegistry.from_tree(root / "schema"))
    tokenizer = tokenizer_file(root, wl, default_cache())
    prompts = materialise_prompts(root, wl, tokenizer.parent, seed)
    write_jsonl(args.out, prompts)
    result = {
        "workload": {"id": wl.id, "version": wl.version},
        "seed": f"0x{seed:016x}",
        "count": len(prompts),
        "digest": prompt_set_digest(args.out),
        "tokenizers_version": tokenizers_version(),
    }
    sys.stdout.write(dumps(result).decode())
    return 0


def site_data(args: argparse.Namespace) -> int:
    """`iproofs site data --board PATH [--out DIR] [--note none|preview]`: the data the site is
    built from (§12), from the board file `--board` names (a release's or a preview's), into the
    repository's `web/app/data/` unless `--out` names another folder; prints the files written."""
    from iproofs.site import DATA, data  # noqa: PLC0415
    from iproofs.validate import repo_root  # noqa: PLC0415

    root = repo_root(Path.cwd())
    out = root / DATA if args.out is None else args.out
    if not out.is_absolute():
        out = Path.cwd() / out
    board = args.board if args.board.is_absolute() else Path.cwd() / args.board
    for path in data(root, out, board, args.note):
        print(path)
    return 0


def fetch_model(args: argparse.Namespace) -> int:
    """`iproofs fetch-model WORKLOAD`: download and verify the weights into the cache
    (§5.1); prints the read-only directory."""
    import os  # noqa: PLC0415

    from iproofs.runner import retry_fetch  # noqa: PLC0415
    from iproofs.schema import SchemaRegistry  # noqa: PLC0415
    from iproofs.validate import repo_root  # noqa: PLC0415
    from iproofs.workloads import (  # noqa: PLC0415
        default_cache,
        ensure_model,
        load_workload,
        tokenizer_file,
    )

    root = repo_root(Path.cwd())
    registry = SchemaRegistry.from_tree(root / "schema")
    if args.serving is not None:
        return _fetch_serving(root, registry, args.serving, args.no_weights)
    if args.no_weights is not None:
        raise IProofsError(ErrorKind.CONFIG, "--no-weights is for --serving RECORD")
    if args.workload is None:
        raise IProofsError(ErrorKind.CONFIG, "give a WORKLOAD or --serving RECORD")
    wl = load_workload(args.workload, root=root, registry=registry)
    if wl.model.source.hub == "repository":
        raise IProofsError(ErrorKind.CONFIG, f"{wl.id} uses toy data in this repository")
    if args.headers_only:
        return _weight_bits_from_headers(wl)
    path = ensure_model(
        wl,
        default_cache(),
        retry=lambda op: retry_fetch(op, f"model {wl.id}"),
        token=os.environ.get("HF_TOKEN"),
    )
    if wl.model.tokenizer_source is not None:  # a run builds its prompts offline, so fetch it now
        retry_fetch(lambda: tokenizer_file(root, wl, default_cache()), f"tokenizer {wl.id}")
    print(path)
    return 0


def _serving_record(root: Path, registry: "SchemaRegistry", record: str) -> "ServingModel":
    from iproofs.model import ServingModel, load  # noqa: PLC0415
    from iproofs.serving import SERVING_DIR  # noqa: PLC0415

    path = root / SERVING_DIR / f"{record}.yaml"
    if not path.is_file():
        raise IProofsError(ErrorKind.CONFIG, f"no serving record {path.relative_to(root)}")
    doc = load(path, registry)
    assert isinstance(doc, ServingModel)
    return doc


def _fetch_serving(
    root: Path, registry: "SchemaRegistry", record: str, no_weights: Path | None = None
) -> int:
    """`iproofs fetch-model --serving RECORD [--no-weights DIR]` (§4.5): HF_TOKEN
    reaches only the files the record fetches from the publisher (`source: publisher`)."""
    import os  # noqa: PLC0415

    from iproofs.runner import retry_fetch  # noqa: PLC0415
    from iproofs.serving import (  # noqa: PLC0415
        ensure_serving_model,
        fetch_no_weights,
        sm1_problems,
    )
    from iproofs.workloads import default_cache, hub_download  # noqa: PLC0415

    doc = _serving_record(root, registry, record)
    problems = sm1_problems(doc)
    if problems:
        raise IProofsError(ErrorKind.CONFIG, problems[0])
    if no_weights is not None:
        fetch_no_weights(doc, no_weights, download=hub_download,
                         retry=lambda op: retry_fetch(op, f"serving files {doc.id}"),
                         token=os.environ.get("HF_TOKEN"))  # fmt: skip
        print(no_weights)
        return 0
    path = ensure_serving_model(doc, default_cache(), download=hub_download,
                                retry=lambda op: retry_fetch(op, f"serving model {doc.id}"),
                                token=os.environ.get("HF_TOKEN"))  # fmt: skip
    print(path)
    return 0


def _hub_get(url: str) -> bytes:
    from iproofs.workloads import http_get  # noqa: PLC0415

    return http_get(url, timeout_s=120.0)


def serving_split_replies(args: argparse.Namespace) -> int:
    """`iproofs serving split-replies RUN_DIR`: a ladder run stored before the runner wrote
    replies.jsonl itself gets the same two files; every other field is kept."""
    from iproofs.replies import split_replies  # noqa: PLC0415
    from iproofs.serialize import write_json  # noqa: PLC0415

    path = args.run_dir / "run.json"
    doc = json.loads(path.read_text())
    if (args.run_dir / "manifest.json").is_file():
        load = json.loads((args.run_dir / "manifest.json").read_text()).get("workload") or {}
        if load.get("load_point") != "ladder":
            raise IProofsError(ErrorKind.CONFIG, f"{args.run_dir} is not a ladder run")
    new = split_replies(args.run_dir, doc)
    write_json(path, new)
    block = new.get("replies")
    block = block if isinstance(block, dict) else {}
    print(
        f"serving split-replies {doc.get('run_id')}: {block.get('outputs', 0)} outputs to "
        f"{block.get('file')} ({block.get('bytes', 0)} bytes, {block.get('sha256')})"
    )
    return 0


def serving_check_mirror(args: argparse.Namespace) -> int:
    """`iproofs serving check-mirror RECORD` (SM-3): one line per problem, exit 1 on any."""
    from iproofs.schema import SchemaRegistry  # noqa: PLC0415
    from iproofs.serving import check_mirror  # noqa: PLC0415
    from iproofs.validate import repo_root  # noqa: PLC0415

    root = repo_root(Path.cwd())
    doc = _serving_record(root, SchemaRegistry.from_tree(root / "schema"), args.record)
    problems = check_mirror(doc, _hub_get)
    for line in problems:
        print(line)
    rev = doc.model.revision[:12]
    print(f"serving check-mirror {doc.id}: {len(doc.model.files)} files, {len(problems)} "
          f"problems ({doc.model.source.repo}@{rev} against "
          f"{doc.publisher.release.repo}@{doc.publisher.release.revision[:12]})",
          file=sys.stderr)  # fmt: skip
    return 1 if problems else 0


def serving_pin(args: argparse.Namespace) -> int:
    """`iproofs serving pin RECORD --include GLOB...`: rewrite the record's `model.files`,
    `digest`, `vocab_size` and `shape` from the mirror's and the publisher's tree listings and
    the mirror's config.json (never typed, AGENTS.md rule 3); prints the record path."""
    from iproofs.serialize import load_yaml  # noqa: PLC0415
    from iproofs.serving import SERVING_DIR, pin_record  # noqa: PLC0415
    from iproofs.validate import repo_root  # noqa: PLC0415

    root = repo_root(Path.cwd())
    path = root / SERVING_DIR / f"{args.record}.yaml"
    if not path.is_file():
        raise IProofsError(ErrorKind.CONFIG, f"no serving record {path.relative_to(root)}")
    text = pin_record(path.read_text(), dict(load_yaml(path)), args.include, _hub_get)
    path.write_text(text)
    print(path)
    return 0


def _weight_bits_from_headers(wl: "Workload") -> int:
    """`fetch-model --headers-only`: the `computed` weight-bits recheck (§4.2 #20) from range
    reads of the GGUF headers, without the weights (whose digests a header read cannot check:
    the revision is pinned and each file's size must equal the listed bytes). Prints the result
    as JSON."""
    from iproofs.runner import retry_fetch  # noqa: PLC0415
    from iproofs.serialize import dumps  # noqa: PLC0415
    from iproofs.workloads import computed_bits, hub_sources  # noqa: PLC0415

    result = retry_fetch(lambda: computed_bits(wl, hub_sources(wl)), f"headers {wl.id}")
    wb = wl.precision.weight_bits
    assert wb is not None  # computed_bits refuses a record without a computed width
    active = result.active_weights
    out = {
        "workload": wl.id,
        "method": wb.method,
        "bits": result.bits,
        "recorded_bits": wb.bits,
        "active_weights": int(active) if active.denominator == 1 else float(active),
        "active_per_token": wl.model.parameters.active_per_token,
        "total_weights": result.total_weights,
        "expert_count": result.expert_count,
        "expert_used_count": result.expert_used_count,
    }
    sys.stdout.write(dumps(out).decode())
    return 0


def identity_command(args: argparse.Namespace) -> int:
    """`iproofs identity RUN_DIR`: {"session": digest} of the run's manifest.json, or of a setup
    directory's setup.json; the value `system.yaml` `identity.session` names (§11.1)."""
    from iproofs.identity import of_run  # noqa: PLC0415
    from iproofs.setups import SETUP_RECORD  # noqa: PLC0415

    found = [args.run_dir / n for n in ("manifest.json", SETUP_RECORD)]
    path = next((p for p in found if p.is_file()), None)
    if path is None:
        raise IProofsError(ErrorKind.CONFIG, f"{args.run_dir} holds no manifest.json or "
                           f"{SETUP_RECORD}")  # fmt: skip
    print(json.dumps({"session": of_run(json.loads(path.read_text()))}))
    return 0


def machine_record_command(args: argparse.Namespace) -> int:
    """`iproofs machine-record`: the machine record (§5.2) of this host as JSON on stdout."""
    from iproofs.log.redact import Redactor  # noqa: PLC0415
    from iproofs.provenance import Host, machine_record  # noqa: PLC0415
    from iproofs.serialize import dumps  # noqa: PLC0415

    if args.gpus and args.gpu is not None:
        raise IProofsError(ErrorKind.CONFIG, "give --gpu or --gpus, not both")
    record = machine_record(
        Host(hosted=args.hosted),
        results=args.results if args.results.exists() else Path.cwd(),
        gpu_index=args.gpus[0] if args.gpus else args.gpu,
        cpus={},
        mems=[],
        provider=args.provider or "undeclared",
        redact=Redactor.from_host(),
        gpu_indices=args.gpus or (),
    )
    if not args.selftest:
        sys.stdout.write(dumps(record).decode())
        return 0
    import tempfile  # noqa: PLC0415

    from iproofs import selftest  # noqa: PLC0415
    from iproofs.validate import repo_root  # noqa: PLC0415

    image = f"local/fake@{args.probe_image}" if args.probe_image else None
    entry = repo_root(Path.cwd()) / "systems/fake/entrypoint" if args.hosted else None
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as work:  # not /tmp, the adapter's
        checks = selftest.run_selftest(  # a serving host's first bound GPU (§4.6)
            gpu_index=args.gpus[0] if args.gpus else args.gpu,
            probe_image=image,
            work=Path(work),
            hosted_probe=entry,
        )
    selftest.report(checks)
    result = selftest.as_record(checks)
    sys.stdout.write(dumps({"machine": record, "self_test": result}).decode())
    print(f"saved {selftest.save(args.results, result)}", file=sys.stderr)
    if not result["passed"]:
        failed = [c.name for c in checks if not c.passed]
        raise IProofsError(ErrorKind.ENVIRONMENT, f"self-test failed: {', '.join(failed)}")
    return 0


def _release(root: Path, level: str | None = None) -> str:
    """The release a run belongs to. Under a level, the release the level file names (`v1.0` for
    L1), whose reference file holds its profiles (§4.6). Otherwise the newest
    `reference/vX.Y.yaml` older than every release a level file names, so a run without `--level`
    stays in the release made before levels (v0.1); a reference file for a later level release
    (v1.1) does not take it."""
    from iproofs.serialize import load_yaml  # noqa: PLC0415

    owned: dict[str, str] = {}
    for path in sorted((root / "levels").glob("L*.yaml")):
        named = load_yaml(path).get("release")
        if isinstance(named, str):
            owned[path.stem] = named
    if level is not None:
        if level not in owned:
            raise IProofsError(ErrorKind.CONFIG, f"level {level!r} names no release")
        return owned[level]

    def number(v: str) -> tuple[int, ...]:
        return tuple(int(x) for x in v[1:].split("."))

    first = min((number(v) for v in owned.values() if re.fullmatch(r"v\d+\.\d+", v)), default=None)
    versions = sorted(
        (
            p.stem
            for p in (root / "reference").glob("v*.yaml")
            if re.fullmatch(r"v\d+\.\d+", p.stem) and (first is None or number(p.stem) < first)
        ),
        key=number,
    )
    if not versions:
        raise IProofsError(ErrorKind.CONFIG, "no reference/<release>.yaml")
    return versions[-1]


def phase_of(command: str) -> Phase:
    return "validate" if command in CHECK_COMMANDS else "preflight"


def _stop(signum: int, _frame: object) -> None:
    """SIGTERM (a job budget's `timeout`) unwinds like an interrupt: the running call's process
    group is killed and its evidence kept on the way out, where the default action would leave
    the adapter running and keep nothing (AGENTS.md rule 5)."""
    raise SystemExit(128 + signum)


def main(argv: list[str] | None = None) -> int:
    """Run one command; translate errors to exit codes (argparse errors exit 2)."""
    args = build_parser().parse_args(argv)
    handler: Handler = args.handler
    main_thread = threading.current_thread() is threading.main_thread()
    previous = signal.signal(signal.SIGTERM, _stop) if main_thread else None
    try:
        return handler(args)
    except IProofsError as e:
        from iproofs.log.redact import Redactor  # noqa: PLC0415 (only on the error path)

        redact = Redactor.from_host()
        print(f"iproofs: {e.kind}: {redact(e.message)}", file=sys.stderr)
        for line in e.last_lines:  # AGENTS.md rule 5: a failed call shows its last lines
            print(f"iproofs:   {redact(line)}", file=sys.stderr)
        return exit_code(e.kind, phase_of(args.command_name))
    except Exception:  # every other exception is a harness bug
        from iproofs.log.redact import Redactor  # noqa: PLC0415

        print(Redactor.from_host()(traceback.format_exc()), file=sys.stderr)
        return exit_code(ErrorKind.INTERNAL, "preflight")
    finally:
        if previous is not None:
            signal.signal(signal.SIGTERM, previous)
