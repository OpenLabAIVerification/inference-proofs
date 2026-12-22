"""A prover's versions (STANDARD.md §5.1, §9): the current one is `systems/<name>/`, each earlier
one kept on the board a directory of its own whose `system.yaml` names the current one
(`earlier_version_of`). A version's stored records carry the name the prover had when they were
made, the current version's directory, and are never renamed (§12): what tells one version's from
another's is the pin, the prover identity for a session (§11.1) and the upstream commit for any
other record.
"""

from pathlib import Path

from iproofs.serialize import load_yaml


def _doc(root: Path, system: str) -> dict[str, object]:
    path = root / "systems" / system / "system.yaml"
    doc = load_yaml(path) if path.is_file() else {}
    return doc if isinstance(doc, dict) else {}


def current(root: Path, system: str) -> str:
    """The system that holds the prover's current version: `system` itself unless its
    `system.yaml` names another. It is the name every version's records are filed under."""
    found = _doc(root, system).get("earlier_version_of")
    return found if isinstance(found, str) else system


def is_earlier(root: Path, system: str) -> bool:
    return current(root, system) != system


def versions(root: Path, system: str) -> list[str]:
    """Every version of the prover `system` is a version of: the current one, then the earlier
    ones, by name from the last to the first."""
    head = current(root, system)
    found = [p.parent.name for p in (root / "systems").glob("*/system.yaml")]
    return [head, *sorted((s for s in found if s != head and current(root, s) == head),
                          reverse=True)]  # fmt: skip


def pin(root: Path, system: str) -> str | None:
    """The upstream commit the version is at."""
    upstream = _doc(root, system).get("upstream")
    commit = upstream.get("commit") if isinstance(upstream, dict) else None
    return commit if isinstance(commit, str) else None


def session_identity(root: Path, system: str) -> str | None:
    """The prover identity the version's row is at (§5.1, §11.1)."""
    found = _doc(root, system).get("identity")
    session = found.get("session") if isinstance(found, dict) else None
    return session if isinstance(session, str) else None


def problems(root: Path, system: str) -> list[str]:
    """What `system/1` cannot check of `earlier_version_of`: it names the prover's current
    version, a system of the same repository at another commit."""
    head = current(root, system)
    if head == system:
        named = _doc(root, system).get("earlier_version_of")
        return [] if named is None else ["names itself"]
    if not _doc(root, head):
        return [f"{head!r} has no systems/{head}/system.yaml"]
    if is_earlier(root, head):
        return [f"{head!r} is an earlier version itself: name the current one"]
    ours, theirs = (_doc(root, s).get("upstream") for s in (system, head))
    repos = [u.get("repo") if isinstance(u, dict) else None for u in (ours, theirs)]
    if repos[0] != repos[1]:
        return [f"{head!r} is at {repos[1]}, not at {repos[0]}"]
    return [f"{head!r} is at the same commit"] if pin(root, system) == pin(root, head) else []
