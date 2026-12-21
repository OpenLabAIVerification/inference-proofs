"""Keyed inputs: a folder of files a job hands the adapter beside the weights, built once by a
job of its own (FlashProve 2's Lean programs, `hf-job.sh lean-build`), stored by the digest of
its manifest and checked file by file wherever a job loads it (STANDARD.md §11.1: an input
upstream reads is fetched beforehand and keyed by digest).

A packed input is a folder named by the manifest's sha256 hex, holding `MANIFEST` and
`programs/`. `MANIFEST` has one line per regular file of `programs/`, sorted by path:
`<sha256 hex>  <mode, four octal digits>  <path relative to programs/>`. The mode keeps the exec
bits a bucket round trip drops; write bits for others are never kept. A job loads it into a
folder of its own (`load`), and the runner gives every adapter call that folder's parent at
`/io/inputs` (`link_inputs`), so the adapter reads `/io/inputs/<name>/programs/...`.
"""

import hashlib
import os
import shutil
import stat
from pathlib import Path

from iproofs.errors import ErrorKind, IProofsError
from iproofs.provenance import file_digest

MANIFEST = "MANIFEST"
FILES = "programs"
INPUTS = "inputs"  # /io/inputs, a link the runner makes to the job's loaded inputs
KEPT_MODE = 0o755  # the most a stored mode keeps: no setuid, no write for group or others


def _check_name(rel: str) -> None:
    if not rel or "\n" in rel or "\\" in rel or rel.startswith("/") or ".." in rel.split("/"):
        raise IProofsError(ErrorKind.CONFIG, f"an input file named {rel!r} cannot be stored")


def manifest(files: Path) -> bytes:
    """The manifest of `files`: every regular file, by path, with its sha256 and kept mode. A
    symbolic link or any other entry that is not a file or a folder is refused: a link names a
    path the loading host need not have."""
    if files.is_symlink() or not files.is_dir():
        raise IProofsError(ErrorKind.CONFIG, f"{files} is not a folder")
    lines = []
    for path in sorted(files.rglob("*")):
        rel = path.relative_to(files).as_posix()
        mode = path.lstat().st_mode
        if stat.S_ISDIR(mode):
            continue
        if not stat.S_ISREG(mode):
            raise IProofsError(ErrorKind.CONFIG, f"{rel} in {files} is not a regular file")
        _check_name(rel)
        digest = file_digest(path).removeprefix("sha256:")
        lines.append(f"{digest}  {stat.S_IMODE(mode) & KEPT_MODE:04o}  {rel}\n")
    if not lines:
        raise IProofsError(ErrorKind.CONFIG, f"{files} holds no file")
    return "".join(lines).encode()


def parse(text: bytes) -> list[tuple[str, int, str]]:
    """(sha256 hex, mode, path) of each manifest line, refused when a line is malformed, out of
    order or twice."""
    entries = []
    for line in text.decode().splitlines():
        digest, _, rest = line.partition("  ")
        mode, _, rel = rest.partition("  ")
        if len(digest) != 64 or set(digest) - set("0123456789abcdef") or len(mode) != 4:
            raise IProofsError(ErrorKind.INTEGRITY, f"{MANIFEST} line {line!r} is malformed")
        _check_name(rel)
        entries.append((digest, int(mode, 8) & KEPT_MODE, rel))
    paths = [rel for _, _, rel in entries]
    if not paths or paths != sorted(set(paths)):
        raise IProofsError(ErrorKind.INTEGRITY, f"{MANIFEST} is empty, out of order or names a "
                           "file twice")  # fmt: skip
    return entries


def pack(files: Path, into: Path) -> str:
    """`files` stored under `into/<hex>/` (`programs/` and `MANIFEST`); returns `sha256:<hex>`, the
    manifest's digest. A folder that exists already is never written over."""
    text = manifest(files)
    hexdigest = hashlib.sha256(text).hexdigest()
    dest = into / hexdigest
    if dest.exists():
        raise IProofsError(ErrorKind.CONFIG, f"{dest} exists; a stored input is written once")
    staging = into / f".{hexdigest}.part"
    shutil.rmtree(staging, ignore_errors=True)
    for _, mode, rel in parse(text):
        target = staging / FILES / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(files / rel, target)
        target.chmod(mode)
    (staging / MANIFEST).write_bytes(text)
    if manifest(staging / FILES) != text:  # the copy is what was read
        raise IProofsError(ErrorKind.INTEGRITY, f"the copy of {files} changed while it was packed")
    staging.rename(dest)
    return f"sha256:{hexdigest}"


def load(stored: Path, dest: Path) -> str:
    """A stored input (`<hex>/`, from a bucket that keeps no modes) copied to `dest`: the
    manifest's digest is the folder's name, every file it lists is copied, its sha256 checked
    and its mode set from the manifest; files the manifest does not list are not copied. `dest`
    and its folders are closed to others (upstream trusts no path others can change). Returns
    `sha256:<hex>`."""
    text = (stored / MANIFEST).read_bytes()
    hexdigest = hashlib.sha256(text).hexdigest()
    if hexdigest != stored.name:
        raise IProofsError(ErrorKind.INTEGRITY, f"{stored / MANIFEST} has digest {hexdigest}, "
                           f"not the folder's name {stored.name}")  # fmt: skip
    if os.path.lexists(dest):
        raise IProofsError(ErrorKind.CONFIG, f"{dest} exists; an input is loaded into a new folder")
    staging = dest.with_name(f".{dest.name}.part")
    shutil.rmtree(staging, ignore_errors=True)
    for digest, mode, rel in parse(text):
        source, target = stored / FILES / rel, staging / FILES / rel
        if source.is_symlink() or not source.is_file():
            raise IProofsError(ErrorKind.INTEGRITY, f"{rel} of {stored.name} is not stored")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        if file_digest(target) != f"sha256:{digest}":
            raise IProofsError(ErrorKind.INTEGRITY, f"{rel} of {stored.name} does not have the "
                               "manifest's sha256")  # fmt: skip
        target.chmod(mode)
    (staging / MANIFEST).write_bytes(text)
    for folder in [staging, *(p for p in staging.rglob("*") if p.is_dir())]:
        folder.chmod(KEPT_MODE)
    staging.rename(dest)
    return f"sha256:{hexdigest}"


def link_inputs(io: Path, inputs: Path) -> None:
    """`io/inputs` as a link to the job's loaded inputs, before an adapter call; a link there
    already to the same folder is kept. Anything else at io/inputs is the adapter's, which the
    harness never replaces."""
    link, target = io / INPUTS, inputs.resolve()
    if link.is_symlink() and Path(os.readlink(link)) == target:
        return
    if os.path.lexists(link):
        raise IProofsError(ErrorKind.ADAPTER, f"io/{INPUTS} exists and is not the harness's link "
                           "to the job's inputs")  # fmt: skip
    link.symlink_to(target, target_is_directory=True)
