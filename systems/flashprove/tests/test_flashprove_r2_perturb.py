"""perturb for FlashProve 2 (STANDARD.md §6.2): W' is the checkpoint with fastest's `ten`
conversion beside it, in which one integer of layer0/o moved one step toward zero, the only byte
that differs; its digests are `run/convert.py sum`'s. The C3 commit sets up from that conversion
and no other commit may. Hand-made digit planes check the step; the stub's conversion checks the
calls and the files."""

import contextlib
import io
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import flashprove_stub as stub
import pytest
from flashprove_fixtures import commands, lay_state, load, run_step, scripts

CHANGE = "one integer of layer0/o moved by one step toward zero"
PERTURBED = "/io/perturbed"


@pytest.fixture
def adapter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    return load(tmp_path, monkeypatch)


def perturb(adapter: ModuleType, change: str = CHANGE) -> dict[str, Any]:
    return run_step(adapter, "perturb", change=change, model_dir="/models", out_dir=PERTURBED)


def planes(values: list[int]) -> bytes:
    """Two digit planes of 8 bits as save() writes them (U/functions/ints/convert.py L196-L204):
    digit 0 is int8 of x, digit 1 is int8 of (x + 128) >> 8."""
    return bytes(v & 0xFF for v in values) + bytes(((v + 128) >> 8) & 0xFF for v in values)


def fresh_conversion(adapter: ModuleType, into: Path) -> Path:
    with contextlib.redirect_stdout(io.StringIO()):
        stub.convert(["ten", str(adapter.host("/models")), str(into)])
    return into


# ------------------------------------------------------------------ the step, by hand


def test_one_step_moves_the_first_integer_whose_low_digit_alone_moves(
    adapter: ModuleType, tmp_path: Path
) -> None:
    """[0, 128, -3, 5]: 0 has no step toward zero; 128 is digits (-128, 1), and 127 would need
    a low digit of -129; -3 is digits (-3, 0) and goes to -2 by its low digit, byte 2."""
    path = tmp_path / "o"
    path.write_bytes(planes([0, 128, -3, 5]))
    assert adapter.one_step(path, 2) == (2, -3, -2)
    assert path.read_bytes() == planes([0, 128, -2, 5])


def test_one_step_moves_a_positive_integer_down(adapter: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / "o"
    path.write_bytes(planes([0, 300, -3]))  # 300 is digits (44, 1)
    assert adapter.one_step(path, 2) == (1, 300, 299)
    assert path.read_bytes() == planes([0, 299, -3])


def test_one_step_on_one_plane(adapter: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / "o"
    path.write_bytes(bytes([0, 0xFF, 7]))  # 0, -1, 7
    assert adapter.one_step(path, 1) == (1, -1, 0)
    assert path.read_bytes() == bytes([0, 0, 7])


def test_one_step_refuses_a_file_with_no_such_integer(adapter: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / "o"
    path.write_bytes(planes([0, 0, 128]))
    with pytest.raises(SystemExit, match="no integer"):
        adapter.one_step(path, 2)
    path.write_bytes(b"\x00" * 3)
    with pytest.raises(SystemExit, match="not 2 planes"):
        adapter.one_step(path, 2)


@pytest.mark.parametrize(("settings", "layer", "digits"), [
    ({}, {}, 2),  # 9 bits: (9 + 7) // 8
    ({"bits": {"o": 8}}, {}, 1),
    ({"bits": {"o": 8}}, {"bits": {"o": 10}}, 2),  # the layer's own bits come last
    ({"bits": {"o": 17}}, {"bits": {"down": 10}}, 3),
])  # fmt: skip
def test_o_digits_follows_the_bits_the_conversion_wrote(
    adapter: ModuleType, tmp_path: Path, settings: dict[str, Any], layer: dict[str, Any],
    digits: int,
) -> None:  # fmt: skip
    (tmp_path / "settings.json").write_text(json.dumps(settings))
    (tmp_path / "layer0.json").write_text(json.dumps(layer))
    assert adapter.o_digits(tmp_path) == digits


# ------------------------------------------------------------------ perturb end to end


def test_perturb_writes_w_prime_one_byte_from_ws_conversion(
    adapter: ModuleType, tmp_path: Path
) -> None:
    out = perturb(adapter)
    py, w_prime = "/opt/venv/bin/python3", adapter.host(PERTURBED)
    assert commands(adapter) == [
        [py, "/src/run/convert.py", "ten", "/models", f"{PERTURBED}/ten"],
        [py, "/src/run/convert.py", "sum", f"{PERTURBED}/ten"],
    ]
    models = adapter.host("/models")
    for f in models.iterdir():  # the checkpoint's files, unchanged
        assert (w_prime / f.name).read_bytes() == f.read_bytes()
    w = fresh_conversion(adapter, tmp_path / "w-ten")
    changed = [(p.relative_to(w_prime / "ten"), i)
               for p in sorted((w_prime / "ten").rglob("*")) if p.is_file()
               for i, (a, b) in enumerate(zip(p.read_bytes(),
                                              (w / p.relative_to(w_prime / "ten")).read_bytes(),
                                              strict=True)) if a != b]  # fmt: skip
    record = out["perturbation"]
    assert changed == [(Path("layer0/o"), record["index"])]
    assert record["tensor"] == "ten/layer0/o"
    assert record["digest_w"] == stub.summed(w).split(":")[0]
    assert record["digest_w_prime"] == stub.summed(w_prime / "ten").split(":")[0]
    assert record["digest_w"] != record["digest_w_prime"]
    assert not (w_prime / "ten/.own").exists()  # this call's mark is no part of W'
    assert not any(p.is_symlink() for p in w_prime.rglob("*"))
    assert out["warnings"] == []


def test_the_step_is_the_first_integer_a_step_moves_alone(adapter: ModuleType) -> None:
    """The stub's layer0/o begins 0, 128 (low digit -128): the third integer is the one moved."""
    record = perturb(adapter)["perturbation"]
    values = stub.o_values(stub.tree_digest(adapter.host("/models")))
    old = values[2]
    assert (record["index"], record["old"]) == (2, old)
    assert record["new"] == old - (old > 0) + (old < 0)


def test_an_unlisted_conversion_of_w_is_a_warning(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("IPROOFS_FLASHPROVE_STUB_UNLISTED", "1")
    assert len(perturb(adapter)["warnings"]) == 1


def test_perturb_refuses_another_change_and_a_w_prime_already_there(adapter: ModuleType) -> None:
    with pytest.raises(SystemExit, match="changes layer0/o"):
        perturb(adapter, "one weight of the embedding")
    assert commands(adapter) == []
    adapter.host(PERTURBED).mkdir()
    with pytest.raises(SystemExit, match="exists"):
        perturb(adapter)
    assert commands(adapter) == []


# ------------------------------------------------------------------ the C3 commit


def w_prime_at_models(adapter: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    record = perturb(adapter)["perturbation"]
    monkeypatch.setenv("IPROOFS_MODELS", str(adapter.host(PERTURBED)))
    lay_state(tmp_path, adapter.host("/io"), "perturbed")
    return record


def test_c3_sets_up_from_w_primes_own_conversion(
    adapter: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    honest = run_step(adapter, "commit", model_dir="/models")
    record = w_prime_at_models(adapter, tmp_path, monkeypatch)
    before = len(commands(adapter))
    c3 = run_step(adapter, "commit", model_dir="/models",
                  control={"id": "C3", "perturbation": record})  # fmt: skip
    assert scripts(adapter)[before:] == ["run/kit.py plan", "run/lean.py keep", "run/setup.py",
                                         "run/lean.py keep", "run/lean.py offer"]  # fmt: skip
    setup = commands(adapter)[before + 2]
    assert setup[setup.index("--converted") + 1] == "/models/ten"
    plan = commands(adapter)[before]
    assert plan[plan.index("--settings") + 1] == "/models/ten"
    assert c3["commitment_id"] != honest["commitment_id"]
    assert "converted_digest" not in c3  # W''s site converted nothing


def test_a_conversion_beside_the_checkpoint_is_c3s_alone(
    adapter: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = w_prime_at_models(adapter, tmp_path, monkeypatch)
    before = len(commands(adapter))
    with pytest.raises(SystemExit, match="only C3"):
        run_step(adapter, "commit", model_dir="/models")
    monkeypatch.setenv("IPROOFS_MODELS", str(tmp_path / "models"))  # W, which holds none
    with pytest.raises(SystemExit, match="holds none"):
        run_step(adapter, "commit", model_dir="/models",
                 control={"id": "C3", "perturbation": record})  # fmt: skip
    assert len(commands(adapter)) == before


def test_an_honest_commit_on_an_unlisted_conversion_warns(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("IPROOFS_FLASHPROVE_STUB_UNLISTED", "1")
    c = run_step(adapter, "commit", model_dir="/models")
    assert len(c["warnings"]) == 1
    kept = json.loads((adapter.state() / "flashprove.json").read_text())
    assert kept["conversion"]["listed"] is None


def test_commit_reports_the_setups_conversion_and_perturb_converts_w_to_it(
    adapter: ModuleType,
) -> None:
    """§6.2: the setup's commit, and a session's that finds its site, report `run/convert.py
    ten`'s sum as converted_digest, which perturb's digest_w equals when its conversion of W is
    the setup's (the harness gives C3 and P1 no W' otherwise); C3's commit converts nothing."""
    made = run_step(adapter, "commit", model_dir="/models")
    found = run_step(adapter, "commit", model_dir="/models")
    record = perturb(adapter)["perturbation"]
    assert made["converted_digest"] == found["converted_digest"] == record["digest_w"]
