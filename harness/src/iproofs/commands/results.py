"""`iproofs results import SRC_RUN_DIR [--release R]`: a run a hosted job wrote, into results/.

A hosted job starts from an empty results root, so every session it writes is
`<date>-<system>-<workload>-<profile>-1` (INV-RUN-6 sees no earlier run). Importing a second or
third session of the same day under that id would overwrite the first. This command copies the
run directory into `results/<release>/<system>/` under the next free n, as the runner allocates
it, and:

- leaves out the proof bytes and scratch the job kept beside the records (`io/`, `verify/`,
  `commitment/`, `controls-io/`, `.archive/`, the proofs of P1's trials under `controls-p1/`),
  as the earlier imports did, and every raw output
  file over 1 MiB (STANDARD.md §4.3, §12): it stays with the job's copy in the bucket, and the
  record that lists it keeps its digest;
- writes the new id wherever the old one appears in the copied text files (run.json,
  manifest.json, verify-trace/, verifier/, logs/), so the records name the directory they are in;
- then rewrites the digests the controls and reverify records hold of the files that changed
  (`run_manifest_digest` of manifest.json, `seed_record_digest` of controls-seed.json), so a
  record made against the job's manifest names the imported one;
- writes the new id in the publication record's `run_id` field only: its `path` is a folder of
  the public dataset, named when it was published, and stays as it is (STANDARD.md §5.1);
- moves run.json's metric and adapter-phase citations (`source.ref`, `source.inputs`) from the
  job's results root (`/tmp/iproofs/out/dev-results/`) to `results/`. Values are unchanged; gate
  G4 recomputes each derived one from them. Command lines and verify traces keep the job's paths.

digests.txt is copied as written: it names no run id, and its log digests are of the streams
before redaction, not of the files.

A prover's level session that holds proofs enters results/ with its publication record
(`published.json`, STANDARD.md §5.1), which lists any proof whose bytes were not kept: the
import takes it with the run, or `--add-to` once it is written, and `iproofs validate` (G2
PUBLISHED) refuses a session in results/ without one.
"""

import argparse
import json
import re
import shutil
from pathlib import Path

from iproofs.commands import Command
from iproofs.controls import CONTROLS_P1
from iproofs.errors import ErrorKind, IProofsError
from iproofs.runview import REVERIFY_DIR, reverify_dirs

LEFT_OUT = ("io", "verify", "commitment", "controls-io", ".archive")
RAW_DIRS = ("raw", "controls-raw")  # upstream's raw output (STANDARD.md §4.3)
RAW_IN_GIT_BYTES = 1 << 20  # §12: a larger raw file stays outside git, by its digest
JOB_ROOT = "/tmp/iproofs/out/dev-results/"
TEXT = (".json", ".jsonl", ".txt", ".log", ".stderr", ".stdout")
PUBLISHED = "published.json"  # iproofs.published.PUBLISHED, without importing the harness here


def register(sub: "argparse._SubParsersAction[argparse.ArgumentParser]", command: Command) -> None:
    parent = sub.add_parser("results", help="run directories in results/ (INV-RUN-6)")
    rsub = parent.add_subparsers(dest="results_command", required=True, metavar="ACTION")
    p = command(
        "import",
        "copy a hosted job's run into results/ under the next free run id",
        rsub,
        "results import",
    )
    p.add_argument("source", type=Path, help="the run directory the job wrote")
    p.add_argument("--release", default="v1.0")
    p.add_argument("--results", type=Path, help="default: the repository's results/")
    p.add_argument(
        "--add-to",
        type=Path,
        metavar="RUN_DIR",
        help="add the source's later records (controls, reverify/) to this imported run, the "
        "source's run id rewritten to its own, once each",
    )
    p.set_defaults(handler=results_import)


def next_run_id(parent: Path, run_id: str) -> str:
    """The id `run_id` takes under `parent`: its stem with the smallest unused n."""
    stem, sep, n = run_id.rpartition("-")
    if not sep or not n.isdigit():
        raise IProofsError(ErrorKind.CONFIG, f"run id {run_id!r} does not end in -<n>")
    k = 1
    while (parent / f"{stem}-{k}").exists() or (parent / f".staging-{stem}-{k}").exists():
        k += 1
    return f"{stem}-{k}"


def relocate(doc: dict[str, object]) -> int:
    """Move run.json's metric and adapter-phase citations from the job's results root to
    results/."""
    moved = 0
    metrics = doc.get("metrics")
    entries: list[object] = (
        list(metrics.values()) if isinstance(metrics, dict)
        else list(metrics) if isinstance(metrics, list) else []
    )  # fmt: skip
    phases = doc.get("adapter_phases")
    for step in phases.values() if isinstance(phases, dict) else ():
        entries += list(step.values()) if isinstance(step, dict) else []
    for m in entries:
        src = m.get("source") if isinstance(m, dict) else None
        if not isinstance(src, dict):
            continue
        ref = src.get("ref")
        if isinstance(ref, str) and ref.startswith(JOB_ROOT):
            src["ref"], moved = "results/" + ref[len(JOB_ROOT) :], moved + 1
        inputs = src.get("inputs")
        if isinstance(inputs, list):
            for i, x in enumerate(inputs):
                if isinstance(x, str) and x.startswith(JOB_ROOT):
                    inputs[i], moved = "results/" + x[len(JOB_ROOT) :], moved + 1
    return moved


def rewrite_id(paths: list[Path], old: str, new: str) -> None:
    """Write `new` for the run id `old` in every text file of `paths`, as bytes, so a log that
    is not UTF-8 is rewritten without loss."""
    same = re.compile(re.escape(old.encode()) + rb"(?!\d)")
    for path in paths:
        if path.is_file() and path.suffix in TEXT and old.encode() in (data := path.read_bytes()):
            path.write_bytes(same.sub(new.encode(), data))


SEED_RECORD = "controls-seed.json"
DIGESTS = (("run_manifest_digest", "manifest.json"), ("seed_record_digest", SEED_RECORD))


def resync_digests(source: Path, target: Path, paths: list[Path]) -> None:
    """In the JSON records of `paths`, a digest of the source's manifest.json or
    controls-seed.json becomes the digest of the target's file, which the id rewrite changed.
    The manifest goes first: the seed record holds its digest. A digest that did not match
    the source's file is left as it was."""
    from iproofs.provenance import file_digest  # noqa: PLC0415
    from iproofs.serialize import write_json  # noqa: PLC0415

    for key, name in DIGESTS:
        old, new = source / name, target / name
        if not (old.is_file() and new.is_file()):
            continue
        swap = {file_digest(old): file_digest(new)}
        for path in paths:
            if not (path.is_file() and path.suffix == ".json" and path != new):
                continue
            data = path.read_bytes()
            if key.encode() not in data:
                continue
            try:
                doc = json.loads(data)
            except ValueError:
                continue
            if isinstance(doc, dict) and doc.get(key) in swap:
                doc[key] = swap[doc[key]]
                write_json(path, doc)


def large_raw(source: Path, path: Path) -> bool:
    """A raw output file over 1 MiB, which an import leaves out of git (§4.3, §12)."""
    inside = path.relative_to(source).parts[:-1]
    return (
        any(p in RAW_DIRS for p in inside)
        and path.is_file()
        and (path.stat().st_size > RAW_IN_GIT_BYTES)
    )


def left_out(source: Path, path: Path) -> bool:
    """What an import leaves with the job's copy in the bucket: proof bytes and scratch
    (LEFT_OUT, the proofs of P1's trials under controls-p1/, §6.2) and large raw output."""
    rel = path.relative_to(source).parts
    return (
        (len(rel) == 1 and rel[0] in LEFT_OUT)
        or (len(rel) == 3 and rel[0] == CONTROLS_P1 and rel[2] == "proofs")
        or large_raw(source, path)
    )


def import_run(source: Path, results: Path, release: str) -> Path:
    """Copy `source` into results/<release>/<system>/ under the next free id; returns it."""
    run = json.loads((source / "run.json").read_text())
    old, system = str(run["run_id"]), str(run["system"])
    parent = results / release / system
    new = next_run_id(parent, old)
    target = parent / new
    shutil.copytree(source, target, ignore=lambda d, names: [
        n for n in names if left_out(source, Path(d) / n)])  # fmt: skip
    files = sorted(p for p in target.rglob("*") if p.is_file())
    retarget(files, old, new)
    resync_digests(source, target, files)
    from iproofs.serialize import write_json  # noqa: PLC0415

    run_path = target / "run.json"
    doc = json.loads(run_path.read_text())
    relocate(doc)
    write_json(run_path, doc)
    return target


ADDED_LATER = ("controls.json", "controls-seed.json", "controls-parts", "controls-raw",
               CONTROLS_P1, "reverify", PUBLISHED)  # fmt: skip


def add_records(source: Path, target: Path) -> list[Path]:
    """The records a merged run may gain once (the controls of §6.2, the re-verify of §6.4 and
    each later one of §11.3),
    copied from the job's copy of the run into the imported one, the job's run id rewritten to
    the imported id as `import_run` does. Refused when the target already has one of them."""
    old = str(json.loads((source / "run.json").read_text())["run_id"])
    new = str(json.loads((target / "run.json").read_text())["run_id"])
    added: list[Path] = []
    later = [d for d in reverify_dirs(source) if d != REVERIFY_DIR]  # §11.3: each later re-verify
    for name in (*ADDED_LATER, *later):
        src = source / name
        if not src.exists():
            continue
        dst = target / name
        if dst.exists():
            raise IProofsError(ErrorKind.CONFIG, f"{dst} exists; it is added once")
        if src.is_dir():
            shutil.copytree(src, dst, ignore=lambda d, names: [
                n for n in names if left_out(source, Path(d) / n)])  # fmt: skip
        else:
            shutil.copyfile(src, dst)
        added.append(dst)
    files = [p for dst in added for p in ([dst] if dst.is_file() else sorted(dst.rglob("*")))]
    retarget(files, old, new)
    resync_digests(source, target, files)
    return added


def retarget(files: list[Path], old: str, new: str) -> None:
    """The id rewrite of an import: every text file but the publication record, whose
    `run_id` field alone names the imported run (its dataset `path` keeps the job's id)."""
    rewrite_id([p for p in files if p.name != PUBLISHED], old, new)
    from iproofs.serialize import write_json  # noqa: PLC0415

    for path in files:
        if path.name == PUBLISHED and path.is_file():
            doc = json.loads(path.read_text())
            if doc.get("run_id") == old:
                doc["run_id"] = new
                write_json(path, doc)


def results_import(args: argparse.Namespace) -> int:
    from iproofs.validate import repo_root  # noqa: PLC0415

    if not (args.source / "run.json").is_file():
        raise IProofsError(ErrorKind.CONFIG, f"no run.json in {args.source}")
    if args.add_to is not None:
        for path in add_records(args.source, args.add_to):
            print(path)
        return 0
    results = args.results or repo_root(Path.cwd()) / "results"
    print(import_run(args.source, results, args.release))
    return 0
