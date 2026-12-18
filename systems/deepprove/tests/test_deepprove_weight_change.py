"""weight_change.py against hand-computed cases (STANDARD.md §6.2), on a GPT-2-shaped tensor
small enough to follow: n_embd 12, so the rotation's blocks are b = 12 - 8 = 4, three of them.

By hand, for n = 12:
- R e_0: the first Hadamard blocks give [1, 1, 1, 1, 0, ...]; the permutation puts y[k + 3 i] at
  4 k + i, so the ones at 0..3 land at 0, 1 (k 0, i 0 and 1), 4 (k 1, i 0) and 8 (k 2, i 0);
  the second Hadamard blocks give [2, 0, 2, 0], [1, 1, 1, 1], [1, 1, 1, 1]; times 1/4.
- R 1 (all ones): the first blocks give 4 at 0, 4 and 8; the permutation moves them to 0, 5
  and 10; the second blocks give rows 0, 1 and 2 of H4 times 4; times 1/4: H4's rows 0 to 2.
- The 16-bit scale for an abs max of 1: fl32(2 / 65535) = 2^-15 (1 + 2^-16 + 2^-32 + ...);
  the mantissa keeps 2^-16 (0x80) and drops the rest, below half a unit: 0x38000080."""

import hashlib
import importlib.machinery
import importlib.util
import json
import shutil
import struct
from pathlib import Path
from types import ModuleType

import pytest

from iproofs.level import load_level
from iproofs.schema import SchemaRegistry

SYSTEM = Path(__file__).resolve().parents[1]
ROOT = SYSTEM.parents[1]
TENSOR = "h.0.mlp.c_proj.weight"
N, M = 12, 4  # n_embd, n_inner
BIAS = 4 * N  # the bias tensor's bytes come first in the data
H4 = [[1, 1, 1, 1], [1, -1, 1, -1], [1, 1, -1, -1], [1, -1, -1, 1]]


def f32(x: float) -> float:
    return float(struct.unpack("<f", struct.pack("<f", x))[0])


# row 0 holds the abs max; the other rows are generic values
VALUES = [f32(((7 * i + 3 * j) % 11) / 20 - 0.25 + (0.9 if (i, j) == (0, 5) else 0.0)
               + 0.001 * j * j) for i in range(M) for j in range(N)]  # fmt: skip


@pytest.fixture
def tool(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.delenv("ZKML_BIT_LEN", raising=False)
    path = SYSTEM / "weight_change.py"
    loader = importlib.machinery.SourceFileLoader("deepprove_weight_change", str(path))
    spec = importlib.util.spec_from_loader("deepprove_weight_change", loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


@pytest.fixture
def change() -> str:
    """The level's own words, read as `iproofs controls --prepare-perturbed --level` reads them."""
    return load_level(ROOT, "L1").systems["deepprove"].model_change


def write_model(d: Path, values: list[float], dtype: str = "F32",
                shape: tuple[int, int] = (M, N), n_embd: int = N) -> int:  # fmt: skip
    """A model directory as /models holds it; returns the file offset of the weight's data."""
    d.mkdir()
    header = json.dumps({
        "h.0.mlp.c_proj.bias": {"dtype": "F32", "shape": [N], "data_offsets": [0, BIAS]},
        TENSOR: {"dtype": dtype, "shape": list(shape),
                 "data_offsets": [BIAS, BIAS + 4 * len(values)]},
    }).encode()  # fmt: skip
    data = struct.pack(f"<{N}f", *[0.01] * N) + struct.pack(f"<{len(values)}f", *values)
    (d / "model.safetensors").write_bytes(len(header).to_bytes(8, "little") + header + data)
    (d / "config.json").write_text(json.dumps({"n_embd": n_embd, "n_inner": M, "n_layer": 1}))
    (d / "tokenizer.json").write_text("{}")
    return 8 + len(header) + BIAS


def dense_rewrite(row: list[float]) -> list[float]:
    """The same rewrite as matrices, independently of the tool: center, then x H P H / 4 with H
    block-diagonal H4 and P the permutation (x P)[4 k + i] = x[k + 3 i]."""
    mean = sum(row) / len(row)
    x = [v - mean for v in row]

    def blocks(v: list[float]) -> list[float]:
        return [sum(v[4 * k + r] * H4[r][c] for r in range(4)) for k in range(3) for c in range(4)]

    y = blocks(x)
    return [v / 4 for v in blocks([y[k + 3 * i] for k in range(3) for i in range(4)])]


def test_rotation_by_hand(tool: ModuleType) -> None:
    e0 = [1.0] + [0.0] * (N - 1)
    assert tool.rotate(e0) == [0.5, 0, 0.5, 0, 0.25, 0.25, 0.25, 0.25, 0.25, 0.25, 0.25, 0.25]
    assert tool.rotate([1.0] * N) == [1, 1, 1, 1, 1, -1, 1, -1, 1, 1, -1, -1]
    v = [0.1 * j - 0.3 for j in range(N)]
    assert tool.rotate(tool.rotate(v), inverse=True) == pytest.approx(v, abs=1e-15)
    assert tool.rewritten(v) == pytest.approx(dense_rewrite(v), abs=1e-15)


def test_scale_by_hand(tool: ModuleType) -> None:
    assert struct.pack("<f", tool.scale_of(1.0)) == struct.pack("<I", 0x38000080)
    assert [tool.code(x, 1.0) for x in (2.5, 3.5, -2.5, 40000.0, -40000.0)] == [
        2, 4, -2, 32767, -32768]  # fmt: skip


def test_block_size(tool: ModuleType) -> None:
    assert (tool.block_size(768), tool.block_size(12)) == (256, 4)
    for n in (8, 7, 1024):  # no blocks, or blocks of 3
        with pytest.raises(SystemExit):
            tool.block_size(n)


def test_perturbation(tool: ModuleType, change: str, tmp_path: Path) -> None:
    src, out = tmp_path / "models", tmp_path / "perturbed"
    data = write_model(src, VALUES)
    record = tool.perturbation(src, out, change)

    w, w_prime = (src / "model.safetensors").read_bytes(), (out / "model.safetensors").read_bytes()
    assert len(w_prime) == len(w)
    _, before = tool.read_tensor(src / "model.safetensors", M, N)
    _, after = tool.read_tensor(out / "model.safetensors", M, N)
    rows = [i for i in range(M) if before[i * N : (i + 1) * N] != after[i * N : (i + 1) * N]]
    assert len(rows) == 1
    assert rows[0] != 0  # not the row holding the abs max
    i = rows[0]
    changed = [k for k in range(len(w)) if w[k] != w_prime[k]]
    assert data + 4 * i * N <= changed[0]
    assert changed[-1] < data + 4 * (i + 1) * N

    # the rewritten tensor, computed as matrices: one code moved, one step toward zero
    rewrite = [dense_rewrite(list(before[r * N : (r + 1) * N])) for r in range(M)]
    rewrite_p = [dense_rewrite(list(after[r * N : (r + 1) * N])) for r in range(M)]
    a = max(abs(x) for r in rewrite for x in r)
    assert max(abs(x) for r in rewrite_p for x in r) == a
    s = tool.scale_of(a)
    moved = [(r, k) for r in range(M) for k in range(N)
             if round(rewrite[r][k] / s) != round(rewrite_p[r][k] / s)]  # fmt: skip
    assert moved == [(i, record["index"] - i * N)]
    r, k = moved[0]
    old, new = round(rewrite[r][k] / s), round(rewrite_p[r][k] / s)
    assert (record["old"], record["new"]) == (old, new)
    assert abs(new - old) == 1
    assert abs(new) < abs(old)
    assert record["tensor"] == TENSOR

    assert sorted(p.name for p in out.iterdir()) == sorted(p.name for p in src.iterdir())
    for name in ("config.json", "tokenizer.json"):
        assert (out / name).read_bytes() == (src / name).read_bytes()
    config = (src / "config.json").read_bytes()
    assert record["digest_w"] == "sha256:" + hashlib.sha256(w + config).hexdigest()
    assert record["digest_w_prime"] == "sha256:" + hashlib.sha256(w_prime + config).hexdigest()

    doc = {"schema": "adapter-out/1", "contract": "adapter/1", "subcommand": "perturb",
           "phases": [], "warnings": [], "perturbation": record}  # fmt: skip
    assert SchemaRegistry.from_tree(ROOT / "schema").errors("adapter-out/1", doc) == []


def test_perturbation_from_read_only_models(tool: ModuleType, change: str, tmp_path: Path) -> None:
    """/models is read-only on the host: W' must still move out of /io/perturbed, as the
    harness moves it (runner.py _perturb), across file systems (copy then delete)."""
    src, out = tmp_path / "models", tmp_path / "perturbed"
    write_model(src, VALUES)
    for q in [*src.iterdir(), src]:
        q.chmod(0o555 if q.is_dir() else 0o444)
    try:
        tool.perturbation(src, out, change)
        moved = tmp_path / "cache" / "w-prime"
        shutil.copytree(out, moved)
        shutil.rmtree(out)  # what shutil.move does across file systems
    finally:
        for q in [src, *src.iterdir()]:
            q.chmod(0o755 if q.is_dir() else 0o644)
    assert not out.exists()
    assert sorted(p.name for p in moved.iterdir()) == sorted(p.name for p in src.iterdir())


@pytest.mark.parametrize("damage", ["twice", "abs max", "other row", "outside"])
def test_check_refuses_another_change(tool: ModuleType, tmp_path: Path, damage: str) -> None:
    """The self-check after writing W', given a W' that is not the chosen change alone."""
    data = write_model(tmp_path / "models", VALUES)
    src = tmp_path / "models" / "model.safetensors"
    _, values = tool.read_tensor(src, M, N)
    made, a, rot = tool.search(values, M, N)
    good = bytearray(src.read_bytes())
    at = data + 4 * made.row * N
    good[at : at + 4 * N] = struct.pack(f"<{N}f", *made.new)
    dst = tmp_path / "w-prime.safetensors"
    dst.write_bytes(good)
    tool.check(src, dst, M, N, a, rot, made)  # the chosen change alone passes
    bad = bytearray(good)
    if damage == "twice":  # the step taken twice: the code moves by two
        twice = [2 * y - x for x, y in zip(made.old, made.new, strict=True)]
        bad[at : at + 4 * N] = struct.pack(f"<{N}f", *twice)
    elif damage == "abs max":
        bad[at : at + 4] = struct.pack("<f", 5.0)
    elif damage == "other row":
        other = data + 4 * ((made.row + 1) % M) * N
        bad[other : other + 4] = struct.pack("<f", 0.123)
    else:  # a byte of the bias, outside the tensor
        bad[data - 4 : data] = struct.pack("<f", 0.9)
    dst.write_bytes(bad)
    with pytest.raises(SystemExit):
        tool.check(src, dst, M, N, a, rot, made)


@pytest.mark.parametrize(
    ("values", "dtype", "shape", "n_embd"),
    [
        (VALUES, "F16", (M, N), N),  # not F32
        (VALUES, "F32", (N, M), N),  # not [n_inner, n_embd]
        (VALUES, "F32", (6, 8), 8),  # n_embd a power of two: no blocks
        ([0.0] * (M * N), "F32", (M, N), N),  # no scale
    ],
)
def test_refused_tensor(tool: ModuleType, change: str, tmp_path: Path, values: list[float],
                        dtype: str, shape: tuple[int, int], n_embd: int) -> None:  # fmt: skip
    write_model(tmp_path / "models", values, dtype, shape, n_embd)
    with pytest.raises(SystemExit):
        tool.perturbation(tmp_path / "models", tmp_path / "perturbed", change)
    assert not (tmp_path / "perturbed").exists()


def test_refused_bit_len(
    tool: ModuleType, change: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_model(tmp_path / "models", VALUES)
    monkeypatch.setenv("ZKML_BIT_LEN", "12")
    with pytest.raises(SystemExit):
        tool.perturbation(tmp_path / "models", tmp_path / "perturbed", change)
    assert not (tmp_path / "perturbed").exists()


def test_refused_other_change(tool: ModuleType, tmp_path: Path) -> None:
    write_model(tmp_path / "models", VALUES)
    other = load_level(ROOT, "L1").systems["sash"].model_change
    with pytest.raises(SystemExit):
        tool.perturbation(tmp_path / "models", tmp_path / "perturbed", other)
    assert not (tmp_path / "perturbed").exists()
