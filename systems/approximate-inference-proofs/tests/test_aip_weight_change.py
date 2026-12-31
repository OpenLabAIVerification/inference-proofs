"""perturb and weight_change.py on CPU (STANDARD.md §6.2)."""

import json
import struct
from array import array
from pathlib import Path
from types import ModuleType

import pytest
import yaml
from aip_fixtures import ROOT, load, model_bytes
from test_aip_adapter import PERTURBATION, prove, step, verify


@pytest.fixture
def adapter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    return load(tmp_path, monkeypatch)


@pytest.fixture
def change(adapter: ModuleType) -> ModuleType:
    module: ModuleType = adapter.adapter_module("weight_change")
    return module


def perturb(adapter: ModuleType, change: str, out: str = "/io/perturbed") -> dict[str, object]:
    record: dict[str, object] = step(
        adapter, "perturb", model_dir="/models", out_dir=out, change=change
    )["perturbation"]
    return record


def test_one_weight_moves_by_one_committed_step(adapter: ModuleType, change: ModuleType) -> None:
    """By hand: -0.003 as F32 is -12884902 / 2^32 exactly, so W' has -12884901."""
    record = perturb(adapter, change.CHANGE)
    assert (record["index"], record["old"], record["new"]) == (5, -12884902, -12884901)
    before = adapter.host("/models/model.safetensors").read_bytes()
    after = adapter.host("/io/perturbed/model.safetensors").read_bytes()
    assert before == model_bytes()
    assert before[:-128] == after[:-128]
    a, b = (struct.unpack("<32f", x[-128:]) for x in (before, after))
    assert [i for i in range(32) if a[i] != b[i]] == [5]
    assert (a[5] * 2**32, b[5] * 2**32) == (-12884902, -12884901)


def test_the_change_is_the_same_every_time(adapter: ModuleType, change: ModuleType) -> None:
    assert perturb(adapter, change.CHANGE) == perturb(adapter, change.CHANGE, "/io/again")


def test_the_digests_are_the_commitments(adapter: ModuleType, change: ModuleType) -> None:
    record = perturb(adapter, change.CHANGE)
    step(adapter, "commit", model_dir="/models")
    cm = json.loads(adapter.host("/io/state/theta/cm.json").read_text())["cm"]
    assert record["digest_w"] == f"sha256:{cm}" != record["digest_w_prime"]


def test_c3_and_p1_on_w_prime(adapter: ModuleType, change: ModuleType) -> None:
    """The two MODEL controls on the W' that perturb writes: W's honest proof is refused under the
    commitment of W' (C3), and a proof made with W' is refused under W's (P1)."""
    control = {"perturbation": PERTURBATION}
    perturb(adapter, change.CHANGE)
    w = step(adapter, "commit", model_dir="/models")
    honest = prove(adapter, w, 1)["proofs"][0]
    assert verify(adapter, w, honest) == "accept"
    w_prime = adapter.host("/io/perturbed/model.safetensors").read_bytes()
    adapter.host("/models/model.safetensors").write_bytes(w_prime)
    adapter.host("/io/proofs/req-0").rename(adapter.host("/io/proofs/honest"))
    forged = prove(adapter, w, 1, control={"id": "P1", **control})["proofs"][0]
    assert verify(adapter, w, forged) == "reject"
    adapter.shutil.rmtree(adapter.host("/io/state"))
    c3 = step(adapter, "commit", model_dir="/models", control={"id": "C3", **control})
    assert c3["commitment_id"] != w["commitment_id"]
    assert verify(adapter, c3, honest, proof_dir="/io/proofs/honest") == "reject"
    assert verify(adapter, c3, forged) == "accept"


def test_a_session_refuses_a_changed_model(adapter: ModuleType) -> None:
    """Outside a control, upstream's converter makes the graph, from the published files only."""
    adapter.host("/models/model.safetensors").write_bytes(model_bytes(change=9))
    with pytest.raises(SystemExit, match="not the expected one"):
        step(adapter, "commit", model_dir="/models")


def test_only_a_weight_with_a_one_unit_step_is_chosen(change: ModuleType) -> None:
    """2^-9 and 2^-8 themselves are out: below 2^-9 the F32 step is half a unit."""
    made = change.choose(array("f", [0.5, 2.0**-9, 2.0**-8, 0.0, 2.0**-9 + 2.0**-32]), 100)
    assert (made.index, made.at, made.code(made.old), made.code(made.new)) == (
        4,
        116,
        2**23 + 1,
        2**23,
    )
    with pytest.raises(SystemExit):
        change.choose(array("f", [0.5, 2.0**-9]), 0)


def test_a_second_difference_is_refused(change: ModuleType, tmp_path: Path) -> None:
    made = change.choose(array("f", [0.003]), 0)
    old, half = made.code(made.old), 1 << 37
    for name, words in (
        ("w", [old + half, 7]),
        ("p", [old - 1 + half, 7]),
        ("q", [old - 1 + half, 8]),
    ):
        (tmp_path / name).mkdir()
        (tmp_path / name / "t_plus.u64").write_bytes(struct.pack("<2Q", *words))
        (tmp_path / name / "cm.json").write_text(json.dumps({"cm": name}))
    assert change.record(made, tmp_path / "w", tmp_path / "p")["new"] == old - 1
    with pytest.raises(SystemExit):
        change.record(made, tmp_path / "w", tmp_path / "q")


def test_the_level_asks_for_this_change(adapter: ModuleType, change: ModuleType) -> None:
    level = yaml.safe_load((ROOT / "levels/L1.yaml").read_text())
    assert change.CHANGE in level["systems"][adapter.NAME]["model_change"]
    with pytest.raises(SystemExit):
        perturb(adapter, "every weight of block 3")
