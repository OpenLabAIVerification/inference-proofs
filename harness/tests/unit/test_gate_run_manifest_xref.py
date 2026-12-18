"""XREF-2 (STANDARD.md §13): a manifest and its sibling run.json agree; CLAIM-REF on manifests; and
a malformed run.json fails with its G2 finding instead of crashing the later gates."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from iproofs.errors import ErrorKind
from iproofs.schema import SchemaRegistry
from iproofs.validate import Finding
from iproofs.validate.tree import g2_xref, validate_tree

ROOT = Path(__file__).resolve().parents[3]
RUN_DIR = "results/v0.1/fake/2026-11-20-fake-fake-tiny-ci-ci-cpu-1"
RUN = {
    "schema": "run/1",
    "run_id": "2026-11-20-fake-fake-tiny-ci-ci-cpu-1",
    "control": False,
    "release": "v0.1",
    "system": "fake",
    "workload": {"id": "fake-tiny-ci", "version": 1},
    "profile": "ci-cpu",
}
MANIFEST = {
    "schema": "manifest/1",
    "run_id": RUN["run_id"],
    "control": False,
    "release": "v0.1",
    "system": {"name": "fake"},
    "workload": {"id": "fake-tiny-ci", "version": 1},
    "profile": {"prover": "ci-cpu"},
}


def pair(root: Path, run: dict[str, object], manifest: dict[str, object]) -> list[str]:
    (root / RUN_DIR).mkdir(parents=True, exist_ok=True)
    (root / RUN_DIR / "run.json").write_text(json.dumps(run))
    (root / RUN_DIR / "manifest.json").write_text(json.dumps(manifest))
    return [f"{RUN_DIR}/manifest.json"]


def test_matching_pair_passes(tmp_path: Path) -> None:
    assert g2_xref(tmp_path, pair(tmp_path, RUN, MANIFEST)) == []


@pytest.mark.parametrize(
    ("field", "value", "pointer"),
    [
        ("control", True, "/control"),  # a control manifest beside a measured run.json
        ("system", {"name": "deepprove"}, "/system/name"),  # another system's forbidden flags
        ("run_id", "2026-11-20-fake-fake-tiny-ci-ci-cpu-2", "/run_id"),
        ("profile", {"prover": "prover-h100"}, "/profile/prover"),
    ],
)
def test_disagreeing_manifest_fails(
    tmp_path: Path, field: str, value: object, pointer: str
) -> None:
    found = g2_xref(tmp_path, pair(tmp_path, RUN, {**MANIFEST, field: value}))
    assert [(f.rule, f.pointer) for f in found] == [("XREF-2", pointer)]


def test_manifest_naming_no_card_fails(tmp_path: Path) -> None:
    registry = SchemaRegistry.from_tree(ROOT / "schema")
    claim = {"system": "fake", "configuration": "nope", "card_version": 1}
    files = pair(tmp_path, RUN, {**MANIFEST, "claim": claim})
    assert [f.rule for f in g2_xref(tmp_path, files, registry)] == ["CLAIM-REF"]


def test_malformed_run_does_not_crash_the_gates(tmp_path: Path) -> None:
    for rel in ["schema", "systems/fake", "workloads/fake-tiny-ci.yaml", "reference"]:
        src, dst = ROOT / rel, tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, dst) if src.is_dir() else shutil.copy(src, dst)
    (tmp_path / RUN_DIR).mkdir(parents=True)
    (tmp_path / RUN_DIR / "run.json").write_text('{"schema": "run/1"}')  # no workload, no system
    subprocess.run(["git", "-C", str(tmp_path), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    found = validate_tree(tmp_path)  # G2 XREF, G4, G5 and G6 read it without crashing
    rules = {(f.gate, f.rule) for f in found if f.path == f"{RUN_DIR}/run.json"}
    assert rules - {("G3", "FMT-1")} == {("G2", "SCHEMA")}


def test_finding_splits_its_line() -> None:
    """`--format json` reports a text gate's line apart from the file."""
    g9 = Finding("G9", "results/v0.1/x/logs/a.log:12", "SEC-5", "m", ErrorKind.POLICY)
    g2 = Finding("G2", "results/v0.1/x/run.json", "SCHEMA", "m", ErrorKind.CONFIG)
    assert g9.path_and_line() == ("results/v0.1/x/logs/a.log", 12)
    assert g2.path_and_line() == ("results/v0.1/x/run.json", None)
