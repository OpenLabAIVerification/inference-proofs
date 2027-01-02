"""The MODEL check's weight change (STANDARD.md §6.2), standard library only.

Upstream commits to integers: each F32 weight w becomes t = round_half_even(2^32 w), and `cm`
commits to t + 2^37 at every position of the store (U/nizk/bitz/src/bin/theta_commit.rs, round_to;
U is https://github.com/OpenLabAIVerification/approximate-inference-proofs/blob/
c371242af32a243cbf6c74a368d0dbc1fa99229d). One unit of what it commits is therefore 2^-32.

A stored F32 weight with 2^-9 < |w| < 2^-8 has a last place of exactly 2^-32. So its neighbour
toward zero is one unit away, and W' is one F32 step that is also one step of the committed integer.
The tensor is block 0's MLP down projection, which every token reads.

`record` then reads the stores `theta-commit` wrote from W and W', and refuses the change unless
they differ in one integer, by that one step.
"""

from __future__ import annotations  # the image has Python 3.11, where array[float] is no type

import hashlib
import json
import shutil
import struct
from array import array
from dataclasses import dataclass
from pathlib import Path

TENSOR = "h.0.mlp.c_proj.weight"
MODEL = "model.safetensors"
VALUES, PIN = "t_plus.u64", "cm.json"  # of a store (U/circuit/v2/store.py)
# the words of this system's model_change in levels/L1.yaml that say what changes
CHANGE = "one F32 weight of h.0.mlp.c_proj.weight moved by one F32 step toward zero"
F_THETA, B_THETA = 32, 38  # the parameters `commit` gives theta-commit
CHUNK = 1 << 24


@dataclass(frozen=True)
class Change:
    index: int
    old: float
    new: float
    at: int  # byte offset in model.safetensors

    def code(self, w: float) -> int:
        """The committed integer, exact here: w is a multiple of 2^-32."""
        return int(w * 2**F_THETA)


def toward_zero(w: float) -> float:
    """The F32 neighbour of a nonzero F32 weight on the side of zero."""
    (bits,) = struct.unpack("<I", struct.pack("<f", w))
    return float(struct.unpack("<f", struct.pack("<I", bits - 1))[0])


def read_tensor(path: Path) -> tuple[int, array[float]]:
    """(file offset of element 0, the values): a safetensors file is an 8-byte little-endian header
    length, the JSON header, then the data."""
    with path.open("rb") as f:
        size = int.from_bytes(f.read(8), "little")
        info = json.loads(f.read(size)).get(TENSOR)
        if info is None or info["dtype"] != "F32":
            raise SystemExit(f"approximate-inference-proofs: {path.name} holds no F32 {TENSOR}")
        start, end = info["data_offsets"]
        f.seek(8 + size + start)
        values = array("f")
        values.frombytes(f.read(end - start))
    return 8 + size + start, values


def choose(values: array[float], offset: int) -> Change:
    """The first weight whose F32 step is one unit of the commitment."""
    for i, w in enumerate(values):
        if 2.0**-9 < abs(w) < 2.0**-8:
            return Change(i, w, toward_zero(w), offset + 4 * i)
    raise SystemExit(f"approximate-inference-proofs: no weight of {TENSOR} moves by one unit")


def write(model_dir: Path, out_dir: Path, change: str) -> Change:
    """W' in out_dir: model_dir's files, names kept, with the one weight changed."""
    if CHANGE not in change:
        raise SystemExit(
            f"approximate-inference-proofs: perturb makes the level's change ({CHANGE}), "
            f"not {change!r}"
        )
    offset, values = read_tensor(model_dir / MODEL)
    made = choose(values, offset)
    shutil.copytree(model_dir, out_dir, copy_function=shutil.copyfile, dirs_exist_ok=True)
    # copytree copies modes, and /models is read-only: the harness moves W' afterwards
    for p in [out_dir, *out_dir.rglob("*")]:
        p.chmod(0o755 if p.is_dir() else 0o644)
    with (out_dir / MODEL).open("r+b") as f:
        f.seek(made.at)
        f.write(struct.pack("<f", made.new))
    return made


def differing(a: Path, b: Path, most: int = 8) -> list[tuple[int, int, int]]:
    """The first `most` (position, integer of a, integer of b) at which two stores differ."""
    if a.stat().st_size != b.stat().st_size:
        raise SystemExit("approximate-inference-proofs: the stores of W and W' differ in size")
    out: list[tuple[int, int, int]] = []
    with a.open("rb") as f, b.open("rb") as g:
        base = 0
        while (x := f.read(CHUNK)) and len(out) < most:
            y = g.read(CHUNK)
            if x != y:
                words = (struct.unpack(f"<{len(z) // 8}Q", z) for z in (x, y))
                pairs = enumerate(zip(*words, strict=True), start=base)
                out += [(i, p, q) for i, (p, q) in pairs if p != q]
            base += len(x) // 8
    return out[:most]


def record(made: Change, w: Path, w_prime: Path) -> dict[str, object]:
    """The perturbation record (§6.2), from the stores theta-commit wrote of W and W'."""
    old, new, half = made.code(made.old), made.code(made.new), 1 << (B_THETA - 1)
    found = differing(w / VALUES, w_prime / VALUES)
    if [(p, q) for _, p, q in found] != [(old + half, new + half)] or abs(old) - abs(new) != 1:
        raise SystemExit(
            f"approximate-inference-proofs: the stores differ at {found}, not only in {old} to "
            f"{new}"
        )
    pins = [json.loads((d / PIN).read_text())["cm"] for d in (w, w_prime)]
    tool = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    return {
        "tensor": TENSOR,
        "index": made.index,
        "old": old,
        "new": new,
        "unit": f"one step of the committed integer t = 2^32 w toward zero, at position "
        f"{found[0][0]} of the weight store and the only one that differs; the stored F32 weight "
        f"moves from {made.old!r} to {made.new!r}, byte {made.at} of {MODEL}",
        "digest_w": f"sha256:{pins[0]}",
        "digest_w_prime": f"sha256:{pins[1]}",
        "digest_tool": "upstream's weight commitment cm, the SHA-256 Merkle root theta-commit "
        f"writes to cm.json; the change is made by weight_change.py (sha256:{tool})",
    }
