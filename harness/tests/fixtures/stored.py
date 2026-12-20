"""The level the stored v1.0 records ran under (STANDARD.md §3.1): today's level file, each rung
naming the workloads of the file every v1.0 manifest records (`levels/archive/`, by its digest).
A system re-pinned since may run another workload on its rung; its stored sessions count under
the workload they ran, and at the prover identity they ran at (§5.1, `v1_identities`)."""

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from iproofs import board, checks
from iproofs.identity import of_run
from iproofs.level import Level, archive_file, level_file
from iproofs.serialize import load_yaml


def v1_level(root: Path) -> Level:
    """levels/L1.yaml with each rung's workloads as results/v1.0's level file names them."""
    manifests = sorted((root / "results" / "v1.0").glob("*/*/manifest.json"))
    (stored,) = {(m["level"]["id"], m["level"]["digest"])
                 for m in (json.loads(p.read_text()) for p in manifests)}  # fmt: skip
    archived: Any = load_yaml(archive_file(root, *stored))
    ran = {r["id"]: r["workloads"] for r in archived["rungs"]}
    level: Any = load_yaml(level_file(root, stored[0]))
    for rung in level["rungs"]:
        rung["workloads"] = ran.get(rung["id"], rung["workloads"])
    return Level.from_tree(level)


def v1_identities(monkeypatch: pytest.MonkeyPatch, root: Path) -> None:
    """The row identity of a system whose `system.yaml` names a later one (a re-pin, §11.3): the
    identity most of its stored v1.0 sessions ran at, so they count as they did in v1.0."""
    declared = checks.row_identity

    def stored(tree: Path, system: str) -> str | None:
        now = declared(tree, system)
        manifests = sorted((root / "results" / "v1.0" / system).glob("*/manifest.json"))
        ran = Counter(of_run(json.loads(p.read_text())) for p in manifests)
        if not ran or now in ran:
            return now
        return ran.most_common(1)[0][0]

    monkeypatch.setattr(checks, "row_identity", stored)
    monkeypatch.setattr(board, "row_identity", stored)
