"""STANDARD.md §5.1: what a run publishes so that anyone can verify its verdicts again.

A run's proofs and its commitment's verifier files are found by content among the files given
(proof directories, a kept run's `io/proofs`, its commitment store, or `.archive/` tars): a
proof is the group of files whose listing digest is a proof digest the manifest records, a
verifier file is a file whose name and sha256 the manifest's `commitment.verifier_files`
record. Nothing else is ever published, and a file with a prover file's digest stops the plan.
`published.json` (`published/1`) beside the run's manifest names where the bytes are: a
dataset, its revision, the folder in it, every proof published with its digest and every proof
whose bytes were not kept. It is written once, and `problems` checks it against the manifest.
"""

import json
import tarfile
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from iproofs.errors import ErrorKind, IProofsError
from iproofs.provenance import file_digest, hex_digests, listing_digest
from iproofs.schema import SchemaRegistry
from iproofs.serialize import write_json

PUBLISHED = "published.json"
SCHEMA = "published/1"
PROOFS = "proofs"  # <path>/proofs/<proof id>/<part name>
VERIFIER = "verifier"  # <path>/verifier/<file name>


@dataclass(frozen=True)
class Plan:
    """What a run publishes: each file's place in the dataset under the run's folder, mapped to
    the local file holding its bytes, and the sha256 the manifest records for it."""

    proofs: dict[str, str]  # proof id -> proof digest, in manifest order
    verifier_files: list[dict[str, str]]  # {name, digest}, in manifest order
    not_kept: list[str]  # proof ids whose bytes none of the sources hold
    files: dict[str, tuple[Path, str]] = field(default_factory=dict)  # rel path -> (file, digest)


def _manifest(run_dir: Path) -> dict[str, Any]:
    doc: dict[str, Any] = json.loads((run_dir / "manifest.json").read_text())
    return doc


def _groups(sources: Sequence[Path], scratch: Path, secret: set[str]) -> Iterator[dict[str, Path]]:
    """Each directory's own regular files, by name, for every directory under the sources; a
    `.tar` source or a `.tar` found under one is unpacked into `scratch` (data filter: no link,
    device or path outside the target) and is also a group of its own, since a verifier file
    may be a tar; a `.tar` inside a directory stays one of its files too, since a proof's part
    may be a tar; a prover tar (`secret`, by digest) is never unpacked nor yielded."""
    pending = list(sources)
    unpacked = 0
    while pending:
        src = pending.pop(0)
        if src.is_symlink():
            raise IProofsError(ErrorKind.INTEGRITY, f"{src}: a source is never a symlink")
        if src.is_file() and src.suffix == ".tar" and file_digest(src) not in secret:
            unpacked += 1
            target = scratch / f"tar-{unpacked}"
            target.mkdir(parents=True)
            with tarfile.open(src) as tar:
                tar.extractall(target, filter="data")
            pending.append(target)
            yield {src.name: src}
        elif src.is_dir():
            files = {}
            for p in sorted(src.iterdir()):
                if p.is_symlink():
                    raise IProofsError(ErrorKind.INTEGRITY, f"{p}: symlinks are not published")
                if p.is_dir():
                    pending.append(p)
                elif p.is_file() and p.suffix == ".tar":
                    pending.append(p)
                    if file_digest(p) not in secret:
                        files[p.name] = p
                elif p.is_file():
                    files[p.name] = p
            if files:
                yield files


def plan(run_dir: Path, sources: Sequence[Path], scratch: Path) -> Plan:
    """The run's proofs and verifier files among `sources`, matched by content to its
    manifest. `scratch` receives unpacked tars and must outlive the upload."""
    manifest = _manifest(run_dir)
    recorded = {str(p["proof_id"]): str(p["digest"]) for p in manifest.get("proofs") or ()}
    by_digest = {digest: pid for pid, digest in recorded.items()}
    commitment = manifest.get("commitment") or {}
    verifier = [{"name": str(f["name"]), "digest": str(f["digest"])}
                for f in commitment.get("verifier_files") or ()]  # fmt: skip
    wanted = {(f["name"], f["digest"]) for f in verifier}
    secret = {str(f["digest"]) for f in commitment.get("prover_files") or ()}
    found: dict[str, dict[str, tuple[Path, str]]] = {}
    found_verifier: dict[str, tuple[Path, str]] = {}
    for group in _groups(sources, scratch, secret):
        digests = {name: "sha256:" + h for name, h in hex_digests(group).items()}
        pid = by_digest.get(listing_digest({n: d[7:] for n, d in digests.items()}))
        if pid is not None and pid not in found:
            found[pid] = {name: (group[name], d) for name, d in digests.items()}
        for name, d in digests.items():
            if (name, d) in wanted and name not in found_verifier:
                found_verifier[name] = (group[name], d)
    files: dict[str, tuple[Path, str]] = {}
    for pid, parts in found.items():
        files |= {f"{PROOFS}/{pid}/{name}": part for name, part in parts.items()}
    published_verifier = [f for f in verifier if f["name"] in found_verifier] if found else []
    files |= {f"{VERIFIER}/{f['name']}": found_verifier[f["name"]] for f in published_verifier}
    leaked = sorted(rel for rel, (_, d) in files.items() if d in secret)
    if leaked:
        raise IProofsError(ErrorKind.INTEGRITY, f"{leaked[0]} has a prover file's digest; "
                           "nothing of the prover's is published")  # fmt: skip
    if found and len(published_verifier) != len(verifier):
        missing = sorted({f["name"] for f in verifier} - set(found_verifier))
        raise IProofsError(ErrorKind.CONFIG, f"no source holds the verifier file {missing[0]}; "
                           "a proof is published with every verifier file")  # fmt: skip
    return Plan(
        proofs={pid: d for pid, d in recorded.items() if pid in found},
        verifier_files=published_verifier,
        not_kept=[pid for pid in recorded if pid not in found],
        files=files,
    )


def record(
    run_dir: Path, published: Plan, repository: str, revision: str, path: str
) -> dict[str, object]:
    """The `published/1` record of `published`, made against the run's current manifest."""
    run = json.loads((run_dir / "run.json").read_text())
    return {
        "schema": SCHEMA,
        "run_id": run["run_id"],
        "run_manifest_digest": file_digest(run_dir / "manifest.json"),
        "repository": repository,
        "revision": revision,
        "path": path,
        "proofs": [{"proof_id": pid, "digest": d} for pid, d in published.proofs.items()],
        "verifier_files": published.verifier_files,
        "not_kept": published.not_kept,
    }


def write_record(run_dir: Path, doc: dict[str, object], registry: SchemaRegistry) -> Path:
    """`published.json` beside the run's manifest, once, after its schema and its manifest
    checks pass."""
    target = run_dir / PUBLISHED
    if target.exists():
        raise IProofsError(ErrorKind.CONFIG, f"{target} exists; a run is published once")
    errors = registry.errors(SCHEMA, doc) or problems(run_dir, doc)
    if errors:
        raise IProofsError(ErrorKind.INTERNAL, f"{PUBLISHED} fails its checks: {errors[0]}")
    write_json(target, doc)
    return target


def problems(run_dir: Path, doc: Mapping[str, Any]) -> list[str]:
    """What the schema cannot check: the record names this run and its manifest, every proof
    it publishes is the manifest's with its digest, published and not kept together are the
    manifest's proofs once each, and a run that publishes a proof publishes every verifier
    file the manifest records."""
    run = json.loads((run_dir / "run.json").read_text())
    manifest = _manifest(run_dir)
    out = []
    if doc.get("run_id") != run.get("run_id"):
        out.append(f"run_id {doc.get('run_id')} is not this run's {run.get('run_id')}")
    if doc.get("run_manifest_digest") != file_digest(run_dir / "manifest.json"):
        out.append("run_manifest_digest is not this run's manifest.json")
    recorded = {str(p["proof_id"]): str(p["digest"]) for p in manifest.get("proofs") or ()}
    published = [(str(p["proof_id"]), str(p["digest"])) for p in doc.get("proofs") or ()]
    out += [f"proof {pid}: {d} is not the manifest's {recorded.get(pid)}"
            for pid, d in published if recorded.get(pid) != d]  # fmt: skip
    listed = [pid for pid, _ in published] + [str(p) for p in doc.get("not_kept") or ()]
    if sorted(listed) != sorted(recorded):
        out.append(f"proofs and not_kept list {sorted(listed)}, the manifest {sorted(recorded)}")
    commitment = manifest.get("commitment") or {}
    verifier = [{"name": str(f["name"]), "digest": str(f["digest"])}
                for f in commitment.get("verifier_files") or ()]  # fmt: skip
    files = [dict(f) for f in doc.get("verifier_files") or ()]
    if published and files != verifier:
        out.append("verifier_files are not every verifier file the manifest records")
    elif any(f not in verifier for f in files):
        out.append("verifier_files name a file the manifest does not record")
    return out
