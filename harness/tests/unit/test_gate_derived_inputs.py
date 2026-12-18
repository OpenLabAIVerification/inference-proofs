"""G4 (STANDARD.md §13): pointers stay inside the repository, malformed inputs are findings, and a
release index's statistics across repetitions are recomputed."""

import json
from pathlib import Path

from iproofs.derive import measured, statistic
from iproofs.quantity import Unit
from iproofs.validate import check_derived, check_index_derived, resolve

STAT_REF = "derive:D-STAT@0.1.0"  # D-STAT at harness version 0.1.0


def test_pointer_outside_the_repository_resolves_to_nothing(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (tmp_path / "outside.json").write_text('{"a": 1}')
    assert resolve(root, "../outside.json#/a") is None
    assert resolve(root, f"{tmp_path / 'outside.json'}#/a") is None


def test_malformed_inputs_are_a_finding(tmp_path: Path) -> None:
    """One input where D-APT-S multiplies two: a DER-3 finding, not a crash of validate."""
    (tmp_path / "in.json").write_text(json.dumps({"a": measured(2.0, Unit.S, None, "x", None)}))
    q = {"value": 1.0, "unit": "s", "scope": None, "grade": "derived", "tier": "reported",
         "source": {"kind": "harness", "ref": "derive:D-APT-S@0.1.0", "inputs": ["in.json#/a"]},
         "null_reason": None}  # fmt: skip
    (tmp_path / "run.json").write_text(json.dumps({"metrics": {"x": q}}))
    assert [f.rule for f in check_derived(tmp_path / "run.json", tmp_path)] == ["DER-3"]


def test_index_statistic_is_recomputed(tmp_path: Path) -> None:
    pointers = []
    for i, v in enumerate([10.0, 14.0, 12.0]):
        run = f"results/r/s/run-{i}/run.json"
        (tmp_path / run).parent.mkdir(parents=True)
        q = measured(v, Unit.S, None, "x", None)
        (tmp_path / run).write_text(json.dumps({"metrics": {"t": q}}))
        pointers.append(f"{run}#/metrics/t")
    stat = statistic([(p, resolve(tmp_path, p)) for p in pointers], [], "0.1.0")  # type: ignore[misc]
    assert stat["source"]["ref"] == STAT_REF  # type: ignore[index]
    index = tmp_path / "releases/r/index.json"
    index.parent.mkdir(parents=True)
    index.write_text(json.dumps({"configurations": [{"statistics": {"t": stat}}]}))
    assert check_index_derived(index, tmp_path) == []
    tampered = {**stat, "value": 9.0}
    index.write_text(json.dumps({"configurations": [{"statistics": {"t": tampered}}]}))
    found = check_index_derived(index, tmp_path)
    assert [(f.rule, f.pointer) for f in found] == [("DER-1", "/configurations/0/statistics/t")]
