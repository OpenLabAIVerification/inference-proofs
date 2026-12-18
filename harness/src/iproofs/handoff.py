"""A campaign's completed session handed to a job on another machine through the bucket
(STANDARD.md §10.5): W''s job (`hf-job.sh w-prime`) sets up its own site on W' and proves P1's
trials on a session of the campaign it names, whose public records it reads back.

The campaign keeps of each session what keep-proofs keeps (`kept_files`: never io/state, nor the
prover side of the commitment store). Once a completed session's kept files are in the bucket and
checked there, it writes `sessions/slot-<K>.json` in its upload folder (`session_record`): the
session's run path in that folder, its commitment, and the sha256 of every kept file. At its start
it writes `handoff/<label>.json` at the bucket's top (`pointer`): the folder it uploads to, the
commit it runs and when it started; a job takes a pointer of its own commit whose campaign started
no earlier than it was told (`pointed_folder`). A job that takes the session copies the run path,
then `check_copy` checks every listed file against its sha256 and removes every file the record
does not list (a file another job added to the stored run later), so the copy is the session as
it was handed off.
"""

import json
import os
import stat
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from iproofs.errors import ErrorKind, IProofsError
from iproofs.provenance import file_digest

SESSIONS = "sessions"  # <upload folder>/sessions/slot-<K>.json
POINTER = "handoff"  # <bucket>/handoff/<label>.json
KEPT_IO = frozenset({"proofs", "prompts.jsonl", "commit.out.json", "prove.out.json"})
KEPT_STORE = frozenset({"verifier"})  # the commitment store's verifier side
RECORD_KEYS = ("run_path", "run_id", "slot", "commitment_id", "files")


def _kept(rel: str) -> bool:
    """Whether a path of a run directory is one keep-proofs keeps (hf-job.sh keep_proofs_only):
    of io/ the proofs, the prompts and the commit and prove outputs; of the commitment store its
    verifier side; everything else of the run directory."""
    head, _, rest = rel.partition("/")
    if head == "io":
        return rest.split("/", 1)[0] in KEPT_IO
    if head == "commitment":
        return rest.split("/", 1)[0] in KEPT_STORE
    return True


def kept_files(run_dir: Path) -> list[str]:
    """The regular files of `run_dir` a session keeps, by path relative to it, sorted. Links are
    never followed: io/state of an in-place session leads to the prover's state, and a link
    inside a kept part is refused."""
    found = []
    for top, dirs, files in os.walk(run_dir, followlinks=False):
        base = Path(top)
        for name in [*dirs, *files]:
            path = base / name
            rel = path.relative_to(run_dir).as_posix()
            mode = path.lstat().st_mode
            if not _kept(rel) or stat.S_ISDIR(mode):
                continue
            if not stat.S_ISREG(mode):
                raise IProofsError(ErrorKind.INTEGRITY, f"{rel} in {run_dir} is kept and is "
                                   "not a regular file")  # fmt: skip
            found.append(rel)
    return sorted(found)


def _json(path: Path) -> dict[str, Any]:
    doc = json.loads(path.read_text())
    if not isinstance(doc, dict):
        raise IProofsError(ErrorKind.INTEGRITY, f"{path} is not a JSON object")
    return doc


def session_record(run_dir: Path, run_path: str) -> dict[str, Any]:
    """`sessions/slot-<K>.json` of a completed session: its run path in the upload folder, run
    id, slot, the commitment its manifest records (AGENTS.md rule 6) and each kept file's
    sha256. Refused for a run that did not complete or is not a level session."""
    run, manifest = _json(run_dir / "run.json"), _json(run_dir / "manifest.json")
    if run.get("status") != "completed":
        raise IProofsError(ErrorKind.CONFIG, f"{run_dir.name} did not complete: no session to "
                           "hand off")  # fmt: skip
    slot = (manifest.get("session") or {}).get("slot")
    if not isinstance(slot, int):
        raise IProofsError(ErrorKind.CONFIG, f"{run_dir.name} is not a level session")
    if Path(run_path).name != run_dir.name or run_path.startswith("/") or ".." in run_path:
        raise IProofsError(ErrorKind.CONFIG, f"run path {run_path} does not name {run_dir.name}")
    files = {rel: file_digest(run_dir / rel) for rel in kept_files(run_dir)}
    return {"run_path": run_path, "run_id": run_dir.name, "slot": slot,
            "commitment_id": str(manifest["commitment"]["commitment_id"]),
            "files": files}  # fmt: skip


def stage(run_dir: Path, files: Mapping[str, str], dest: Path) -> None:
    """The kept files of `run_dir` as hard links under the new folder `dest`, so a sync of
    `dest` sends exactly them and nothing a link of the run leads to."""
    if os.path.lexists(dest):
        raise IProofsError(ErrorKind.CONFIG, f"{dest} exists; a session is staged into a new "
                           "folder")  # fmt: skip
    for rel in files:
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        os.link(run_dir / rel, target)


def load_record(path: Path) -> dict[str, Any]:
    """A session record as `session_record` writes it; refused when a key is missing."""
    doc = _json(path)
    missing = [k for k in RECORD_KEYS if k not in doc]
    files = doc.get("files")
    if missing or not isinstance(files, dict) or not files:
        raise IProofsError(ErrorKind.INTEGRITY, f"{path} is not a session record (missing: "
                           f"{', '.join(missing) or 'files'})")  # fmt: skip
    return doc


def check_copy(copy: Path, record: Mapping[str, Any]) -> list[str]:
    """A copy of a handed-off session against its record: every listed file is there with its
    sha256, or INTEGRITY; every other file or link is removed, and returned, by path."""
    if copy.name != record["run_id"]:
        raise IProofsError(ErrorKind.CONFIG, f"{copy} is not a copy of {record['run_id']}")
    files: Mapping[str, str] = record["files"]
    for rel, digest in sorted(files.items()):
        path = copy / rel
        if path.is_symlink() or not path.is_file():
            raise IProofsError(ErrorKind.INTEGRITY, f"{rel} of {record['run_id']} is not in "
                               "the copy")  # fmt: skip
        if file_digest(path) != digest:
            raise IProofsError(ErrorKind.INTEGRITY, f"{rel} of {record['run_id']} does not "
                               "have the sha256 its session record lists")  # fmt: skip
    removed = []
    for top, dirs, names in os.walk(copy, topdown=False, followlinks=False):
        base = Path(top)
        for name in names:
            rel = (base / name).relative_to(copy).as_posix()
            if rel not in files:
                (base / name).unlink()
                removed.append(rel)
        for name in dirs:
            path = base / name
            if path.is_symlink():
                path.unlink()
                removed.append(path.relative_to(copy).as_posix())
            elif not any(path.iterdir()):
                path.rmdir()
    return sorted(removed)


def pointer(label: str, folder: str, commit: str, started: int) -> dict[str, object]:
    """`handoff/<label>.json`: where the campaign of that label uploads, at which commit."""
    return {"label": label, "folder": folder, "commit": commit, "started": started}


def pointed_folder(path: Path, commit: str, not_before: int) -> str:
    """The upload folder a pointer names, refused when its campaign runs another commit or
    started before `not_before` (UTC seconds): a job takes only a session of the configuration
    and the launch it was started with, never one an earlier campaign of the same label left."""
    doc = _json(path)
    if doc.get("commit") != commit:
        raise IProofsError(ErrorKind.CONFIG, f"{path.name}: the campaign runs commit "
                           f"{doc.get('commit')}, not {commit}")  # fmt: skip
    started = doc.get("started")
    if not isinstance(started, int) or isinstance(started, bool) or started < not_before:
        raise IProofsError(ErrorKind.CONFIG, f"{path.name}: the campaign started at {started}, "
                           f"before {not_before}: an earlier launch's")  # fmt: skip
    folder = str(doc.get("folder", ""))
    if not folder.startswith("runs/") or "/" in folder.removeprefix("runs/") or ".." in folder:
        raise IProofsError(ErrorKind.INTEGRITY, f"{path.name} names no upload folder: {folder!r}")
    return folder


def _listing(text: str) -> dict[str, int]:
    """`hf buckets ls BUCKET[/PREFIX] --recursive` lines (huggingface_hub 2.4.0: size, date,
    then the path from the bucket's top) as path -> size; folders and `(empty)` have no size."""
    found = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].isdigit():
            found[parts[-1]] = int(parts[0])
    return found


def unlisted(record: Mapping[str, Any], staged: Path, listing: str, prefix: str) -> list[str]:
    """The record's files that a bucket listing under `prefix` lacks, or holds with another size
    than the staged copy's: what a sync has not sent yet."""
    remote, top = _listing(listing), prefix.strip("/")
    return [rel for rel in sorted(record["files"])
            if remote.get(f"{top}/{rel}") != (staged / rel).stat().st_size]  # fmt: skip


def lowest_slot(listing: str) -> str | None:
    """The session record of the lowest slot a listing of `<folder>/sessions` holds, by name
    (`slot-<K>.json`); None when it holds none."""
    slots = []
    for path in _listing(listing):
        name = path.rsplit("/", 1)[-1]
        number = name.removeprefix("slot-").removesuffix(".json")
        if name.startswith("slot-") and name.endswith(".json") and number.isdigit():
            slots.append((int(number), name))
    return min(slots)[1] if slots else None
