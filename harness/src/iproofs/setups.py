"""A setup: the commitment and whatever else a system's commit prepares (SASH's kernel store and
CUDA build), made once by a setup run and reused by every session that names it.

A setup run (`iproofs run --make-setup`) calls info, setup and commit with no prompt, then keeps
the state commit left in /io/state as one archive beside its setup record (`setup/1`). A session
(`iproofs run --setup DIR`) checks the archive's digest and that the record was made for this
session's system and prover identity (its upstream commit, base image, model and shape,
STANDARD.md §11.1), restores the state under /io/state, and calls commit with `setup_state`: the
adapter checks the restored state and makes nothing again. An image rebuilt over the same base,
or a new adapter or harness commit, reuses the setup (§11.2). The commitment the verifier checks
is the record's (AGENTS.md hard rule 6).

Where upstream forbids moving or restoring the prover's state (FlashProve 2's SITE/private, whose
key marks record their inode), the setup stays in place (`--in-place ROOT`, STANDARD.md §10.5):
its /io/state is a link to `ROOT/setup/state` on the machine's own disk, its record has
`in_place: true` and no archive, and every session of the same job links its /io/state to the
same folder, after checking `ROOT/setup/made.json` names that record. The perturbed commitment of
the same job (§6.2) keeps its state at `ROOT/perturbed/state`, which P1's prove trials link. The
state never leaves the machine; the job deletes ROOT at its end.
"""

import json
import os
import posixpath
import tarfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from iproofs.errors import ErrorKind, IProofsError
from iproofs.identity import FIXED, fixed_of, of_run
from iproofs.provenance import file_digest
from iproofs.schema import SchemaRegistry

SETUP_SCHEMA = "setup/1"
SETUP_RECORD = "setup.json"
ARCHIVE = "state.tar"
ARCHIVE_ROOT = "state"  # the archive's one top-level entry: /io/state as commit left it
SETUPS = "_setups"  # <results>/<release>/<system>/_setups/<setup id>/
GPU_SECONDS_REF = "iproofs.setups.gpu_seconds@1"
IN_PLACE_SETUP = "setup"  # ROOT/setup/state: an in-place setup's state
IN_PLACE_PERTURBED = "perturbed"  # ROOT/perturbed/state: the in-place perturbed commitment's
MADE = "made.json"  # ROOT/<part>/made.json: what the harness made there, once it is recorded


def in_place_state(root: Path, part: str) -> Path:
    """The state folder of an in-place part (`IN_PLACE_SETUP` or `IN_PLACE_PERTURBED`)."""
    return root / part / ARCHIVE_ROOT


def new_in_place(root: Path, part: str) -> Path:
    """An empty state folder for an in-place part, which no earlier part of the job made."""
    state = in_place_state(root, part)
    if os.path.lexists(state.parent):
        raise IProofsError(ErrorKind.CONFIG, f"{state.parent} exists: an in-place {part} is "
                           "made once per job")  # fmt: skip
    state.mkdir(parents=True)
    return state


def link_state(io: Path, state: Path) -> None:
    """io/state as a link to an in-place state folder, before the call that uses it: io/state
    may be absent or an empty folder, nothing else (a session's own files are never hidden)."""
    target = io / ARCHIVE_ROOT
    if target.is_symlink() or (target.exists() and any(target.iterdir())):
        raise IProofsError(ErrorKind.CONFIG, "io/state holds files before the in-place state "
                           "is linked")  # fmt: skip
    if target.is_dir():
        target.rmdir()
    target.symlink_to(state.resolve(), target_is_directory=True)


def is_in_place(io: Path) -> bool:
    """io/state is a link to an in-place state (`link_state`)."""
    return (io / ARCHIVE_ROOT).is_symlink()


def write_made(root: Path, part: str, doc: Mapping[str, object]) -> None:
    """ROOT/<part>/made.json: the record an in-place part's state belongs to."""
    path = root / part / MADE
    if os.path.lexists(path):
        raise IProofsError(ErrorKind.CONFIG, f"{path} exists; an in-place {part} is made once")
    path.write_text(json.dumps(dict(doc), sort_keys=True) + "\n")


def check_made(root: Path, part: str, want: Mapping[str, object]) -> Path:
    """The state folder of an in-place part made for `want` (its made.json says so); refused
    otherwise: another job's or another record's state is never used."""
    path = root / part / MADE
    state = in_place_state(root, part)
    if not path.is_file() or not state.is_dir() or state.is_symlink():
        raise IProofsError(ErrorKind.CONFIG, f"no in-place {part} under {root}: it is made in "
                           "the same job, on this machine (§10.5)")  # fmt: skip
    found = json.loads(path.read_text())
    wrong = sorted(k for k in want if found.get(k) != want[k])
    if wrong:
        raise IProofsError(ErrorKind.CONFIG, f"the in-place {part} under {root} was made for "
                           f"another {', '.join(wrong)}")  # fmt: skip
    return state


def archive_state(state: Path, archive: Path) -> None:
    """`state` as one tar under ARCHIVE_ROOT, symbolic links kept as links (a build directory
    links to the image's cargo registry) and file modes kept (the binaries stay executable)."""
    with tarfile.open(archive, "w") as tar:
        tar.add(state, arcname=ARCHIVE_ROOT, recursive=True)


def _under(path: str, root: str) -> bool:
    return path == root or path.startswith(root + os.sep)


def _member_filter(io: Path) -> Callable[[tarfile.TarInfo, str], tarfile.TarInfo]:
    """tarfile's `tar` filter, then: the entry's normalised name is ARCHIVE_ROOT or under it, it
    is written under io/ARCHIVE_ROOT once every link extracted before it is followed, a hard
    link names an entry under ARCHIVE_ROOT, and a relative symbolic link resolves under
    io/ARCHIVE_ROOT. An absolute symbolic link is kept: it names a path the image provides (a
    build directory's cargo registry), and nothing is written through it (the check above)."""
    root = os.path.realpath(io / ARCHIVE_ROOT)

    def check(member: tarfile.TarInfo, path: str) -> tarfile.TarInfo:
        kept = tarfile.tar_filter(member, path)
        name = posixpath.normpath(kept.name)
        dest = os.path.realpath(os.path.join(path, name))
        wrong = not (name == ARCHIVE_ROOT or name.startswith(ARCHIVE_ROOT + "/")) or not _under(
            dest, root
        )
        if kept.islnk():
            link = posixpath.normpath(kept.linkname)
            wrong = wrong or not (link == ARCHIVE_ROOT or link.startswith(ARCHIVE_ROOT + "/"))
        elif kept.issym() and not posixpath.isabs(kept.linkname):
            target = os.path.realpath(os.path.join(os.path.dirname(dest), kept.linkname))
            wrong = wrong or not _under(target, root)
        if wrong:
            raise IProofsError(ErrorKind.INTEGRITY, f"the setup archive's entry {member.name!r} "
                               f"leaves io/{ARCHIVE_ROOT}")  # fmt: skip
        return kept

    return check


def restore_state(archive: Path, digest: str, io: Path) -> None:
    """The archived state at `io`/state, once the archive's sha256 is the record's. Every entry
    is under ARCHIVE_ROOT once its name is normalised, and nothing is written outside
    io/ARCHIVE_ROOT (`_member_filter`); a symbolic link may point at an absolute path, which the
    image provides."""
    got = file_digest(archive)
    if got != digest:
        raise IProofsError(ErrorKind.INTEGRITY, f"{archive.name} has digest {got}; the setup "
                           f"record names {digest}")  # fmt: skip
    target = io / ARCHIVE_ROOT
    if target.is_symlink() or (target.exists() and any(target.iterdir())):
        raise IProofsError(ErrorKind.CONFIG, "io/state holds files before the setup's state is "
                           "restored")  # fmt: skip
    with tarfile.open(archive) as tar:
        names = [posixpath.normpath(n) for n in tar.getnames()]
        stray = [n for n in names if n != ARCHIVE_ROOT
                 and not n.startswith(ARCHIVE_ROOT + "/")]  # fmt: skip
        if stray:
            raise IProofsError(ErrorKind.INTEGRITY, f"{archive.name} holds entries outside "
                               f"{ARCHIVE_ROOT}/: {stray[:3]}")  # fmt: skip
        if target.is_dir():
            target.rmdir()
        tar.extractall(io, filter=_member_filter(io))


def gpu_seconds(gpu_count: int | None, total_seconds: float) -> float | None:
    """A setup's GPU time: the GPUs its profile binds times its wall seconds, from the first
    state to the archive (every GPU is held for the whole run). None for a CPU-only profile."""
    return None if gpu_count is None else gpu_count * total_seconds


def record_problems(doc: Mapping[str, Any]) -> list[str]:
    """What the schema cannot check: `gpu_seconds` is `gpu_seconds()` of the record's own
    inputs (AGENTS.md hard rule 3)."""
    count, total = doc["gpu_count"]["value"], doc["total_seconds"]["value"]
    want = None if total is None else gpu_seconds(count, total)
    got = doc["gpu_seconds"]["value"]
    if got != want:  # the same product of the same stored floats, bit for bit
        return [f"gpu_seconds {got!r} is not gpu_count {count!r} x total_seconds {total!r}"]
    return []


@dataclass(frozen=True, slots=True)
class Setup:
    """A completed setup directory: its record (schema-checked) and the record's digest."""

    path: Path
    record: Mapping[str, Any]
    digest: str

    @property
    def setup_id(self) -> str:
        return str(self.record["setup_id"])

    @property
    def commitment_id(self) -> str:
        return str(self.record["commitment"]["commitment_id"])

    @property
    def archive_digest(self) -> str | None:
        """The archive's digest; None for an in-place setup, which has none."""
        return None if self.in_place else str(self.record["archive"]["digest"])

    @property
    def in_place(self) -> bool:
        """The state stayed on the machine that made it (`in_place: true`, §10.5)."""
        return self.record.get("in_place") is True

    def made(self) -> dict[str, object]:
        """What ROOT/setup/made.json names: this record, by id and digest."""
        return {"setup_id": self.setup_id, "record_digest": self.digest}

    @property
    def build_key(self) -> str | None:
        kernels = self.record.get("kernels")
        return str(kernels["build_key"]) if kernels else None

    @property
    def identity_digest(self) -> str:
        """The setup's identity digest, recorded with each session that loads it (§11.2)."""
        return of_run(self.record)

    def mismatches(self, system: str, session: Mapping[str, object]) -> list[str]:
        """Each fixed identity field (and the system) on which this session differs from the
        setup (§11.1)."""
        made = {"system": self.record["system"]["name"], **fixed_of(self.record)}
        wanted = {"system": system, **session}
        return [f"{k}: the setup has {made[k]!r}, this session {wanted[k]!r}"
                for k in ("system", *FIXED) if made[k] != wanted[k]]  # fmt: skip

    def file_problems(self, records: Mapping[str, object]) -> list[str]:
        """The session's commitment files (name and digest, as the harness copied them after
        commit) against the setup record's."""
        out = []
        for kind in ("verifier_files", "prover_files"):
            want = [(f["name"], f["digest"]) for f in self.record["commitment"][kind]]
            entries = records[kind]
            assert isinstance(entries, list)
            got = [(f["name"], f["digest"]) for f in entries]
            if got != want:
                out.append(f"{kind} {got} are not the setup's {want}")
        return out

    def restore(self, io: Path, in_place: Path | None = None) -> None:
        """The setup's state under io/state: its archive extracted, or for an in-place setup a
        link to the state under `in_place` (ROOT) that this record's run made."""
        if self.in_place:
            if in_place is None:
                message = f"setup {self.setup_id} stayed in place: give --in-place ROOT"
                raise IProofsError(ErrorKind.CONFIG, f"{message} in the job that made it")
            link_state(io, check_made(in_place, IN_PLACE_SETUP, self.made()))
            return
        if in_place is not None:
            raise IProofsError(ErrorKind.CONFIG, f"setup {self.setup_id} is an archive: it is "
                               "restored, not linked in place")  # fmt: skip
        digest = self.archive_digest
        assert digest is not None
        restore_state(self.path / ARCHIVE, digest, io)


def load_setup(path: Path, registry: SchemaRegistry) -> Setup:
    """A setup directory a session can reuse: a schema-valid completed record and its archive."""
    record = path / SETUP_RECORD
    if not record.is_file():
        raise IProofsError(ErrorKind.CONFIG, f"{path} holds no {SETUP_RECORD}")
    doc = json.loads(record.read_text())
    errors = registry.errors(SETUP_SCHEMA, doc)
    if errors:
        raise IProofsError(ErrorKind.CONFIG, f"{record} fails {SETUP_SCHEMA}: {errors[0]}")
    if doc["status"] != "completed":
        step = doc["failure"]["step"]
        raise IProofsError(ErrorKind.CONFIG, f"setup {doc['setup_id']} failed at {step}: a "
                           "session reuses a completed setup only")  # fmt: skip
    problems = record_problems(doc)
    if problems:
        raise IProofsError(ErrorKind.INTEGRITY, f"{record}: {problems[0]}")
    if doc.get("in_place") is not True and not (path / ARCHIVE).is_file():
        raise IProofsError(ErrorKind.CONFIG, f"{path} holds no {ARCHIVE}")
    return Setup(path, doc, file_digest(record))
