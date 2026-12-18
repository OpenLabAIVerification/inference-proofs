"""`iproofs fidelity run` (STANDARD.md §7.1).

`run` drives the `ref-fidelity` image itself through the container runners of
`iproofs.adapter` (docker, or hosted: this process runs inside the image the provider started):
one `info` call, then one `prove` call per model source (the reference with the controls built
from it, the smaller model). It needs no runner job kind: nothing it does is timed or counted.
It stores the replies, KL logs and its record under `results/<release>/fidelity/<rung>/`. The
FIDELITY check is computed from those records and the rows' counted sessions whenever it is
read (`iproofs.fidelity`); nothing scores them into a stored file. The top-token agreement of
§7.4 has its own command (`iproofs.commands.top_token`).
"""

import argparse
import os
import shutil
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from iproofs.commands import Command
from iproofs.errors import ErrorKind, IProofsError

if TYPE_CHECKING:
    from iproofs.adapter import ContainerRunner
    from iproofs.level import Level, Rung
    from iproofs.schema import SchemaRegistry

SYSTEM = "ref-fidelity"
# §7.1: the image of each engine; llama.cpp-cpu is the pinned llama.cpp built for CPUs
SYSTEMS = {"llama.cpp": "ref-fidelity", "llama.cpp-cpu": "ref-fidelity-cpu",
           "vllm": "ref-fidelity-vllm"}  # fmt: skip
TOOLS = {"llama.cpp": "llama.cpp", "llama.cpp-cpu": "llama.cpp", "vllm": "vllm"}  # what runs
ENGINE_REPOS = {"vllm": "vllm-project/vllm"}
PART = "controls"  # §7.1: the quantized controls, run apart from a vLLM reference


def register(sub: "argparse._SubParsersAction[argparse.ArgumentParser]", command: Command) -> None:
    """Add this module's subcommands to the top-level parser."""
    from iproofs.cli import gpu_list  # noqa: PLC0415 (iproofs.cli is loaded: it calls this)

    parent = sub.add_parser("fidelity", help="the fidelity reference of a rung (STANDARD.md §7)")
    fsub = parent.add_subparsers(dest="fidelity_command", required=True, metavar="ACTION")
    p = command(
        "run",
        "the reference's and the controls' greedy replies and KL, in the ref-fidelity image",
        fsub,
        "fidelity run",
    )
    p.add_argument("--level", default="L1", help="level id (default: L1)")
    p.add_argument("--rung", required=True)
    p.add_argument("--release", required=True)
    p.add_argument(
        "--prompts-dir",
        type=Path,
        required=True,
        help="the directory `iproofs level prompts RUNG --out DIR` wrote (prompts.jsonl, "
        "kl-texts.jsonl)",
    )
    p.add_argument(
        "--reference-dir",
        type=Path,
        help="the rung's 16-bit release, for a rung whose reference is not its serving record",
    )
    p.add_argument("--other-model-dir", type=Path, help="the other_model control's 16-bit files")
    p.add_argument(
        "--gpus",
        type=gpu_list,
        default=[],
        metavar="LIST",
        help="the GPUs the engine calls get (default: none, a CPU run)",
    )
    p.add_argument(
        "--cpuset",
        metavar="LIST",
        help="the CPUs the calls get (default: those this process may run on)",
    )
    p.add_argument("--slots", type=int, default=1, help="llama-server slots (default: 1)")
    p.add_argument(
        "--engine",
        choices=sorted(SYSTEMS),
        default="llama.cpp",
        help="llama.cpp-cpu: the pinned llama.cpp built for CPUs (ref-fidelity-cpu); vllm: the "
        "reference, its rerun and the smaller model in vLLM, for a rung whose 16-bit reference "
        "llama.cpp's pin cannot run (§7.1; default: llama.cpp)",
    )
    p.add_argument(
        "--part",
        choices=[PART],
        help="controls: only the quantize controls, in llama.cpp, built from --reference-gguf-dir "
        "(§7.1); the record is fidelity-run-controls.json",
    )
    p.add_argument(
        "--reference-gguf-dir",
        type=Path,
        help="with --part controls: the 16-bit GGUF of the reference, fetched at "
        "--gguf-source REPO@REVISION",
    )
    p.add_argument("--gguf-source", metavar="REPO@REVISION", help="with --reference-gguf-dir")
    p.add_argument(
        "--work",
        type=Path,
        help="the job's io directory, on a disk that holds the 16-bit GGUF and one control "
        "(default: fidelity-work/<release>/<rung>)",
    )
    p.add_argument("--results", type=Path, help="default: the repository's results/")
    p.add_argument(
        "--timeout-h",
        type=float,
        required=True,
        help="each call's limit, the rung job's call_limit_s (STANDARD.md §10.2)",
    )
    p.add_argument("--hosted", action="store_true", help="this container is the pinned image")
    p.add_argument("--image", metavar="IMAGE_ID", help="a locally built image by ID")
    p.add_argument("--in-process", action="store_true", help=argparse.SUPPRESS)  # tests only
    p.set_defaults(handler=fidelity_run)


# ---------------------------------------------------------------- shared


def _root() -> Path:
    from iproofs.validate import repo_root  # noqa: PLC0415

    return repo_root(Path.cwd())


# ---------------------------------------------------------------- run


def _cpuset() -> str:
    """The CPUs this process may run on (all of the machine's where the host cannot say)."""
    cpus = sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else []
    return ",".join(map(str, cpus)) if cpus else f"0-{(os.cpu_count() or 1) - 1}"


def _containers(
    root: Path, args: argparse.Namespace, registry: "SchemaRegistry", system: str = SYSTEM
) -> tuple["ContainerRunner", str]:
    """The runner and the image reference recorded: the pinned image of system.yaml, a local
    build by ID (`local/...`, never eligible for a release, §11.1), or, hosted, the image
    the provider started."""
    from iproofs.adapter import (  # noqa: PLC0415
        DockerRunner,
        HostedRunner,
        InProcessRunner,
        check_image,
        image_environment,
    )
    from iproofs.cli import entrypoint_argv, local_image  # noqa: PLC0415
    from iproofs.serialize import load_yaml  # noqa: PLC0415

    system_dir = root / "systems" / system
    pin = load_yaml(system_dir / "system.yaml").get("image")
    pinned = check_image(f"{pin['repository']}@{pin['digest']}") if isinstance(pin, dict) else None
    if args.in_process:
        if args.hosted or args.image:
            raise IProofsError(ErrorKind.CONFIG, "--in-process runs no image")
        runner = InProcessRunner(system_dir / "entrypoint", registry)
        return runner, "local/in-process@sha256:" + "0" * 64
    image = local_image(system, args.image, hosted=args.hosted) if args.image else pinned
    if image is None:
        raise IProofsError(ErrorKind.CONFIG, f"systems/{system}/system.yaml pins no image yet; "
                           "build it and pass --image")  # fmt: skip
    if args.hosted:
        argv = entrypoint_argv((system_dir / "Dockerfile").read_text())
        environ = image_environment(Path("/proc/1/environ").read_text())
        return HostedRunner(argv, registry, environ), image
    return DockerRunner(registry), image


def _reference_dir(
    root: Path, registry: "SchemaRegistry", rung: "Rung", given: Path | None
) -> tuple[Path, dict[str, object]]:
    """§7.1's reference files and how they were checked: the serving record's files, fetched
    and checked against the record (§12), or, for a rung whose reference is a repository the
    level names by revision, the directory given, each file's sha256 recorded (the level file
    lists no files for it yet)."""
    from iproofs.level import ServingReference  # noqa: PLC0415
    from iproofs.model import ServingModel, load  # noqa: PLC0415
    from iproofs.runner import retry_fetch  # noqa: PLC0415
    from iproofs.serving import SERVING_DIR, ensure_serving_model  # noqa: PLC0415
    from iproofs.workloads import default_cache, hub_download  # noqa: PLC0415

    ref = rung.reference
    if isinstance(ref, ServingReference) and ref.serving_files:
        if given is not None:
            raise IProofsError(ErrorKind.CONFIG, f"rung {rung.id}: the reference is the serving "
                               f"record {rung.serving}; drop --reference-dir")  # fmt: skip
        doc = load(root / SERVING_DIR / f"{rung.serving}.yaml", registry)
        assert isinstance(doc, ServingModel)
        path = ensure_serving_model(doc, default_cache(), download=hub_download,
                                    retry=lambda op: retry_fetch(op, f"serving model {doc.id}"),
                                    token=os.environ.get("HF_TOKEN"))  # fmt: skip
        return path, {"serving": rung.serving, "checked": "against the serving record"}
    if given is None or not given.is_dir():
        raise IProofsError(ErrorKind.CONFIG, f"rung {rung.id}: give --reference-dir, the 16-bit "
                           "release the level names")  # fmt: skip
    return given, {"source": _source(ref), "files": _digests(given)}


def _source(ref: object) -> dict[str, object]:
    source = getattr(ref, "source", None)
    return {k: getattr(source, k, None) for k in ("hub", "repo", "revision")}


def _digests(directory: Path) -> dict[str, str]:
    """Each file's sha256, recorded at fetch (AGENTS.md rule 11)."""
    from iproofs.provenance import hex_digests  # noqa: PLC0415

    files = {p.relative_to(directory).as_posix(): p for p in sorted(directory.rglob("*"))
             if p.is_file()}  # fmt: skip
    found = hex_digests(files)
    return {k: f"sha256:{v}" for k, v in sorted(found.items())}


def _control_job(control: object) -> dict[str, object]:
    keys = ("id", "kind", "recipe", "type", "every")
    return {k: getattr(control, k) for k in keys if getattr(control, k, None) is not None}


def fidelity_run(args: argparse.Namespace) -> int:
    """`iproofs fidelity run`: §7.1 and the control KL of §4.8. Prints the record's path; exit 4
    when the reference call failed (nothing can be scored), 0 otherwise (a failed control is
    recorded)."""
    from iproofs.fidelity import RUN_RECORD, fidelity_dir, read_replies  # noqa: PLC0415
    from iproofs.level import load_level, record_level, rung_prompts  # noqa: PLC0415
    from iproofs.provenance import git_state  # noqa: PLC0415
    from iproofs.schema import SchemaRegistry  # noqa: PLC0415
    from iproofs.serialize import write_jsonl  # noqa: PLC0415

    root = _root()
    registry = SchemaRegistry.from_tree(root / "schema")
    level = load_level(root, args.level, registry=registry)
    rung = level.rung(args.rung)
    prompts = read_replies(args.prompts_dir / "prompts.jsonl")
    texts = read_replies(args.prompts_dir / "kl-texts.jsonl")
    _check_inputs(level, rung, prompts, texts)
    work = args.work or Path("fidelity-work") / args.release / rung.id
    io = work / "io"
    io.mkdir(parents=True, exist_ok=True)
    prompts_digest = write_jsonl(io / "prompts.jsonl", rung_prompts(prompts, level, rung))
    texts_digest = write_jsonl(io / "kl-texts.jsonl", texts)
    if args.part is not None and TOOLS[args.engine] != "llama.cpp":
        raise IProofsError(ErrorKind.CONFIG, "--part controls runs in llama.cpp; drop --engine")
    system = SYSTEMS[args.engine]
    containers, image = _containers(root, args, registry, system)
    info, said = _call(containers, image, io, {"subcommand": "info"}, None, args, "info")
    if info["exit_code"] != 0 or not said:
        raise IProofsError(ErrorKind.ADAPTER, f"{system} info failed: {info['stderr_tail']}")
    commit = str(said.get("upstream_commit"))
    pinned = _engine_pin(root, level, system)
    if pinned is not None and commit != pinned:
        raise IProofsError(ErrorKind.INTEGRITY, f"the image runs {args.engine} {commit}, the "
                           f"pin is {pinned}")  # fmt: skip
    common = {"subcommand": "prove", "rung": rung.id, "model_dir": "/models",
              "dtype": rung.reference.dtype, "prompts_file": "/io/prompts.jsonl",
              "kl_texts_file": "/io/kl-texts.jsonl",
              "output_tokens": level.request.output_tokens,
              "kl": {"tokens": level.kl.tokens, "texts": level.kl.texts},
              "slots": args.slots}  # fmt: skip
    calls, not_run, reference_record, other_buffers = _plan(args, root, registry, rung, work)
    records = [info]
    for name, models, controls, extra in calls:
        job = {**common, **extra, "call": name, "controls": controls}
        record, _ = _call(containers, image, io, job, models, args, name)
        records.append(record)
        if name == "reference" and record["exit_code"] != 0:
            break  # no reference: the other calls would score against nothing
    out = fidelity_dir(args.results or root / "results", args.release, rung.id)
    suffix = f"-{args.part}" if args.part else ""
    _collect(io, out, suffix)
    commit_sha, dirty = git_state(root)
    run_record = {
        "schema": "fidelity-run/1",
        **({"part": args.part} if args.part else {}),
        "level": record_level(root, level, rung.id),
        "rung": rung.id,
        "release": args.release,
        "engine": {
            "tool": TOOLS[args.engine],
            "repo": ENGINE_REPOS.get(args.engine, level.fidelity.engine.repo),
            "commit": commit,
            "image": image,
        },
        "adapter": {k: said.get(k) for k in ("adapter_commit", "adapter_dirty")},
        "harness": {"git_commit": commit_sha, "git_dirty": dirty},
        "prompts_digest": prompts_digest,
        "kl_texts_digest": texts_digest,
        "gpus": list(args.gpus),
        "slots": args.slots,
        "reference": reference_record,
        "other_model": {
            "source": [_source(c) for c in rung.controls if c.recipe == "other_model"],
            "files": _digests(args.other_model_dir) if args.other_model_dir else {},
            **({"mask_buffers": other_buffers} if other_buffers else {}),
        },
        "not_run": not_run,
        "calls": records,
    }
    name = RUN_RECORD.replace(".json", f"{suffix}.json")
    print(_write_checked(registry, "fidelity-run/1", out / name, run_record))
    reference_ok = len(records) > 1 and records[1]["exit_code"] == 0
    return 0 if reference_ok else 4


Call = tuple[str, Path, list[dict[str, object]], dict[str, object]]


def _plan(
    args: argparse.Namespace, root: Path, registry: "SchemaRegistry", rung: "Rung", work: Path
) -> tuple[list[Call], dict[str, str], dict[str, object], dict[str, object] | None]:
    """The calls of this run (name, model directory, controls, extra job keys), the controls it
    leaves out with why, the record of its reference files, and the record of the other
    model's copy without mask buffers (§7.1; None when it has none)."""
    other_buffers: dict[str, object] | None = None
    own = [c for c in rung.controls if c.recipe != "other_model"]
    other = [c for c in rung.controls if c.recipe == "other_model"]
    not_run: dict[str, str] = {}
    calls: list[Call] = []
    if args.part == PART:
        reference_record, gguf_dir, gguf = _given_gguf(args)
        chosen = [c for c in own if c.recipe == "quantize"]
        for c in rung.controls:
            if c not in chosen:
                not_run[c.id] = "not in this part: the vLLM run of the rung (STANDARD.md §7.1)"
        extra: dict[str, object] = {"reference_gguf": f"/models/{gguf}"}
        calls.append(("controls", gguf_dir, [_control_job(c) for c in chosen], extra))
    else:
        reference_dir, reference_record = _reference_dir(root, registry, rung, args.reference_dir)
        reference_dir, dropped = _convertible(args, reference_dir, work / "models" / "reference")
        if dropped is not None:
            reference_record = {**reference_record, "mask_buffers": dropped}
        kept = own if TOOLS[args.engine] == "llama.cpp" else [c for c in own
                                                              if c.recipe == "rerun"]  # fmt: skip
        for c in own:
            if c not in kept:
                not_run[c.id] = FI9_CAUSES[c.recipe]
        calls.append(("reference", reference_dir, [_control_job(c) for c in kept], {}))
        if other and args.other_model_dir is not None:
            other_dir, other_buffers = _convertible(args, args.other_model_dir,
                                                    work / "models" / "other-model")  # fmt: skip
            calls.append(("other_model", other_dir,
                          [_control_job(c) for c in other], {}))  # fmt: skip
        for c in other if args.other_model_dir is None else []:
            not_run[c.id] = "not run: no --other-model-dir was given"
    return calls, not_run, reference_record, other_buffers


def _convertible(
    args: argparse.Namespace, directory: Path, copy: Path
) -> tuple[Path, dict[str, object] | None]:
    """§7.1: the directory llama.cpp's converter is given and the record of the change: a copy
    without the causal-mask buffers the pinned converter stops on, or the directory itself
    when it has none (and for vLLM, which loads the release as it is)."""
    from iproofs.mask_buffers import drop_mask_buffers  # noqa: PLC0415

    dropped = drop_mask_buffers(directory, copy) if TOOLS[args.engine] == "llama.cpp" else None
    return (directory if dropped is None else copy), dropped


# §7.1: why a vLLM run of a rung leaves a level control to the llama.cpp part, or does not run it
FI9_CAUSES = {
    "quantize": "run in llama.cpp by the controls part (fidelity-run-controls.json), built from "
    "the 16-bit GGUF (STANDARD.md §7.1)",
    "drop_blocks": "not run: the copy would be the 16-bit file in llama.cpp, which the level's "
    "llama.cpp pin cannot run on this rung (STANDARD.md §7.1)",
}


def _engine_pin(root: Path, level: "Level", system: str) -> str | None:
    """The engine commit the image must report: the level's llama.cpp pin for a llama.cpp
    build, or the commit the reference system's system.yaml pins (vLLM, §7.1)."""
    from iproofs.serialize import load_yaml  # noqa: PLC0415

    engine = load_yaml(root / "systems" / system / "system.yaml").get("engine")
    if not isinstance(engine, dict):
        return None
    if engine.get("name") == "llama.cpp":
        return level.fidelity.engine.commit
    commit = engine.get("commit")
    return str(commit) if commit else None


def _given_gguf(args: argparse.Namespace) -> tuple[dict[str, object], Path, str]:
    """§7.1's 16-bit GGUF for the controls part: its source and each file's sha256, the
    directory, and the first file of the set relative to it."""
    given = args.reference_gguf_dir
    if given is None or not given.is_dir() or not args.gguf_source:
        raise IProofsError(ErrorKind.CONFIG, "--part controls needs --reference-gguf-dir and "
                           "--gguf-source REPO@REVISION")  # fmt: skip
    found = sorted(given.rglob("*.gguf"))
    if not found:
        raise IProofsError(ErrorKind.CONFIG, f"no .gguf file under {given}")
    repo, _, revision = str(args.gguf_source).partition("@")
    source = {"hub": "huggingface", "repo": repo, "revision": revision or None}
    return (
        {"source": source, "files": _digests(given)},
        given,
        found[0].relative_to(given).as_posix(),
    )


def _write_checked(
    registry: "SchemaRegistry", schema: str, path: Path, doc: Mapping[str, object]
) -> Path:
    """Write a record the harness made, after its schema accepts it."""
    from iproofs.serialize import write_json  # noqa: PLC0415

    errors = registry.errors(schema, dict(doc))
    if errors:
        raise IProofsError(ErrorKind.INTERNAL, f"{path.name} fails {schema}: {errors[0]}")
    write_json(path, doc)
    return path


def _check_inputs(
    level: "Level", rung: "Rung", prompts: Sequence[list[int]], texts: Sequence[list[int]]
) -> None:
    want = level.sessions.slots * rung.requests_per_session
    if len(prompts) != want:
        raise IProofsError(ErrorKind.CONFIG, f"prompts.jsonl has {len(prompts)} prompts; rung "
                           f"{rung.id} has {want} (slots x requests_per_session)")  # fmt: skip
    if len(texts) != level.kl.texts:
        raise IProofsError(ErrorKind.CONFIG, f"kl-texts.jsonl has {len(texts)} texts, the "
                           f"level {level.kl.texts}")  # fmt: skip
    if {len(p) for p in prompts} != {level.request.prompt_tokens}:
        raise IProofsError(ErrorKind.CONFIG, f"prompts are not all {level.request.prompt_tokens} "
                           "tokens")  # fmt: skip
    if {len(t) for t in texts} != {level.kl.tokens}:
        raise IProofsError(ErrorKind.CONFIG, f"KL texts are not all {level.kl.tokens} tokens")


def _call(
    containers: "ContainerRunner",
    image: str,
    io: Path,
    job: Mapping[str, object],
    models: Path | None,
    args: argparse.Namespace,
    name: str,
) -> tuple[dict[str, object], dict[str, object]]:
    """One call of the image: its record (exit code and last lines kept, AGENTS.md rule 5)
    and what `info` said (upstream and adapter commits), empty for another step."""
    from iproofs.log.redact import Redactor  # noqa: PLC0415
    from iproofs.serialize import write_json  # noqa: PLC0415

    step = str(job["subcommand"])
    (io / "out.json").unlink(missing_ok=True)
    write_json(io / "job.json", job)
    if not args.quiet:
        print(f"fidelity: {name} call", file=sys.stderr)
    started = time.monotonic()
    result = containers.run(
        image,
        step,
        io,
        models_dir=models,
        gpu=",".join(map(str, args.gpus)) if step == "prove" and args.gpus else None,
        cpuset=args.cpuset or _cpuset(),
        mems="0",
        memory=None,
        timeout_s=args.timeout_h * 3600,
    )
    redact = Redactor.from_host()
    out = result.out
    record: dict[str, object] = {
        "call": name,
        "step": step,
        "exit_code": result.exit_code,
        "seconds": time.monotonic() - started,
        "stderr_tail": [redact(line) for line in result.stderr_tail[-20:]],
        "phases": [{"name": p.name, "seconds": p.seconds} for p in (out.phases if out else ())],
    }
    said: dict[str, object] = {}
    if out is not None and step == "info":
        said = {"upstream_commit": out.upstream_commit, "adapter_commit": out.adapter_commit,
                "adapter_dirty": out.adapter_dirty}  # fmt: skip
    return record, said


def _collect(io: Path, out: Path, suffix: str = "") -> None:
    """The image's outputs into the results tree: replies, KL logs and command logs (host paths
    redacted, AGENTS.md rule 7), the status, and the reference's replies as reference.jsonl. A
    part's status and command log take its suffix (`status-controls.json`)."""
    from iproofs.adapter import read_untrusted  # noqa: PLC0415
    from iproofs.log.redact import Redactor  # noqa: PLC0415

    redact = Redactor.from_host()
    out.mkdir(parents=True, exist_ok=True)
    src = io / "fidelity"
    for sub in ("replies", "kl", "logs"):
        target = out / sub
        target.mkdir(exist_ok=True)
        for f in sorted((src / sub).glob("*")) if (src / sub).is_dir() else []:
            if sub == "replies":
                shutil.copyfile(f, target / f.name)
            else:
                (target / f.name).write_text(redact(f.read_text(errors="replace")))
    if (src / "status.json").is_file():
        shutil.copyfile(src / "status.json", out / f"status{suffix}.json")
    if os.path.lexists(io / "commands.jsonl"):  # a link or fifo is refused, the size capped
        data = read_untrusted(io / "commands.jsonl", io, "/io/commands.jsonl", "prove", 64 << 20)
        (out / f"commands{suffix}.jsonl").write_text(redact(data.decode(errors="replace")))
    reference = src / "replies" / "reference.jsonl"
    if reference.is_file():
        shutil.copyfile(reference, out / "reference.jsonl")
