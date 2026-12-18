"""STANDARD.md §3.1, §3.2: a level with no stored beacon record fails `level check`, and
`validate` checks the level file and its stored record as `level check` does."""

import json
import shutil
from pathlib import Path

import pytest
import yaml

from iproofs import level as level_module
from iproofs.level import check_level, load_level
from iproofs.validate.tree import g2_level

ROOT = Path(__file__).resolve().parents[3]
LEVEL = "levels/L1.yaml"


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """What `level check` reads: the schemas, the level and its beacon record, the workloads
    and serving records, the reference files and the systems the workloads name."""
    for rel in ("schema", "levels", "workloads", "reference"):
        shutil.copytree(ROOT / rel, tmp_path / rel)
    for system in ROOT.glob("systems/*/system.yaml"):
        (tmp_path / system.relative_to(ROOT)).parent.mkdir(parents=True)
        shutil.copy(system, tmp_path / system.relative_to(ROOT))
    return tmp_path


def test_level_without_its_beacon_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    level = load_level(ROOT)
    monkeypatch.setattr(level_module, "beacon_file", lambda root, lid="L1": tmp_path / "none.json")
    assert check_level(ROOT, level) == ["no none.json: fetch the round with `iproofs level beacon`"]


def test_tampered_beacon_record_fails_validate(tree: Path) -> None:
    assert g2_level(tree, ["levels/L1-beacon.json"]) == []
    record = json.loads((tree / "levels/L1-beacon.json").read_text())
    record["randomness"] = "0" * 64  # not sha256(signature)
    (tree / "levels/L1-beacon.json").write_text(json.dumps(record))
    assert [(f.path, f.rule) for f in g2_level(tree, ["levels/L1-beacon.json"])] == [
        (LEVEL, "LEVEL")
    ]


def test_a_level_with_a_null_control_revision_fails_validate(tree: Path) -> None:
    assert g2_level(tree, [LEVEL]) == []
    doc = yaml.safe_load((tree / LEVEL).read_text())
    control = next(c for c in doc["rungs"][0]["controls"] if c.get("source"))
    control["source"]["revision"] = None
    (tree / LEVEL).write_text(yaml.safe_dump(doc, sort_keys=False))
    assert [(f.path, f.rule) for f in g2_level(tree, [LEVEL])] == [(LEVEL, "LEVEL")]
