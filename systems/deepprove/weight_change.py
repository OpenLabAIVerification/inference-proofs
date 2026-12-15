"""The MODEL check's weight change for DeepProve (STANDARD.md §6.2; levels/L1.yaml
systems.deepprove.model_change), on a CPU, standard library only.

DeepProve does not commit the FP32 weights as stored: it rewrites them, then quantizes the
result (U is https://github.com/Lagrange-Labs/deep-prove/blob/
f79de4324971855517f98f1bad96be33ed87d058). The worker and setup derive the provable model with
`into_provable_llm_with_transform::<GPT2>` (U/deep-prove/src/bin/worker/immediate.rs#L582-L587,
U/zkml/src/model/llm.rs#L269-L298), which applies GPT-2's rewrite (U/zkml/src/quantization/
llm_quant/gpt2.rs#L28-L131) and then quantizes. The tensor changed here is
`h.0.mlp.c_proj.weight`, block 0's MLP down projection, F32 [n_inner, n_embd], used as stored
(`X(sp)@WD(pe)`, U/zkml/src/parser/llm/transformer/feed_forward.rs#L122-L132,
U/zkml/src/parser/llm/models/gpt2/decoder/mod.rs#L142-L161) and read on every token. The rewrite
does two things to it, in this order:

1. It centers each row (`modify_matrix_subtract_mean`), since the tensor writes the residual
   stream that the next LayerNorm, now an RMSNorm, reads (U/zkml/src/model/transform/impls/
   gpt2rmsnorm.rs#L120-L152, #L191-L266).
2. It rotates each row (`post_hadamard_einsum_layer`, U/zkml/src/quantization/llm_quant/
   gpt2.rs#L101-L110, #L280-L328). With n = n_embd and b = n - 2^floor(log2 n) (256 for 768),
   the row is cut into n / b blocks. Each block is multiplied on the right by the unnormalized
   Sylvester Hadamard matrix of size b. The permutation then puts element k + (n / b) i at
   position b k + i. The Hadamard blocks are applied again, and the result is scaled by 1 / b
   (U/zkml/src/quantization/llm_quant/rotation.rs#L9-L32, #L105-L180). The rotation R is
   orthogonal: R^-1 = R^T.

Then the rewritten tensor takes one scale: a = max |w| over all of it, s = (a - (-a)) / (MAX - MIN),
with codes MIN to MAX for the default 16 bits (U/zkml/src/layers/einsum/quantise.rs#L79-L100,
U/zkml/src/quantization/mod.rs#L27-L33, #L56-L77). A code is round(w / s), clamped
(U/zkml/src/tensor/burn_wrapper.rs#L2065-L2072). The calibration only sets activation scales.

So the representation DeepProve commits is the rotated, quantized tensor, and one of its
weights moves by one step when row i of the stored tensor changes by sign * s * R^T e_k
(sign toward zero, e_k the k-th unit row). One stored F32 weight cannot do it: each moves all
n rotated values of its row by about the same amount, so a second code would cross a boundary
about 1/n code later, closer than float32 rounding. Centering subtracts the change's mean, so
the other values of the row also move, by a known fraction of a code (about 1/n), computed here.

The worker computes the rewrite in float32 on the GPU, and this file computes it in float64.
Each value then carries a rounding error proportional to its row's norm. TAU is the clearance
asked for, as a fraction of the norm: 1e-7. On GPT-2 at the workload's revision, float32 on a CPU
against float64 erred by 1e-8 of a value's row norm at the median and 1.7e-7 at the largest of
its 2.4 million values; no row keeps all its values 1.7e-7 of its norm from a boundary. The row
is the one whose values lie farthest, relative to its norm, from a rounding boundary, before the
change and after; the row holding the abs max is not eligible. The change is refused unless
every value of the row, the moved one included, is at least TAU times the norm from a boundary
before and after, and the scale is unchanged.

The digests are DeepProve's own model digest, the one its SetupId records and C3's refusal
prints: SHA-256 over model.safetensors then config.json (U/deep-prove/src/bin/worker/
immediate.rs#L465-L499), computed here from the files.
"""

import hashlib
import json
import math
import os
import shutil
import struct
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

UPSTREAM = ("https://github.com/Lagrange-Labs/deep-prove/blob/"
            "f79de4324971855517f98f1bad96be33ed87d058")  # fmt: skip
TENSOR = "h.0.mlp.c_proj.weight"
MODEL, CONFIG = "model.safetensors", "config.json"
# levels/L1.yaml systems.deepprove.model_change, the words that say what changes
CHANGE = ("one quantized weight of a block-0 dense layer changed by one step in DeepProve's own "
          "quantized representation")  # fmt: skip
BIT_LEN = 16  # quantization/mod.rs L27-L33, the default when ZKML_BIT_LEN is unset
MIN, MAX = -(1 << (BIT_LEN - 1)), (1 << (BIT_LEN - 1)) - 1  # -32768, 32767
TAU = 1e-7  # the float32 rounding bound, a fraction of a row's norm
CHUNK = 1 << 24


def f32(x: float) -> float:
    """x rounded to float32, ties to even."""
    return float(struct.unpack("<f", struct.pack("<f", x))[0])


def hadamard(block: Sequence[float]) -> list[float]:
    """The block times the unnormalized Sylvester Hadamard matrix of its length, which is
    symmetric: the fast Walsh-Hadamard transform in natural order."""
    v, h = list(block), 1
    while h < len(v):
        for start in range(0, len(v), 2 * h):
            for i in range(start, start + h):
                x, y = v[i], v[i + h]
                v[i], v[i + h] = x + y, x - y
        h *= 2
    return v


def block_size(n: int) -> int:
    """b = n - 2^floor(log2 n), which must cut n into whole power-of-two blocks."""
    b = n - (1 << (n.bit_length() - 1))
    if b < 2 or b & (b - 1) or n % b:
        raise SystemExit(f"deepprove: n_embd {n} does not cut into the rotation's blocks")
    return b


def rotate(row: Sequence[float], inverse: bool = False) -> list[float]:
    """apply_hadamard_with_perm::<true, INVERT> on one row: Hadamard blocks, the permutation
    (transposed for the inverse), Hadamard blocks, times 1 / b."""
    n = len(row)
    b = block_size(n)
    blocks = n // b
    y = [x for k in range(blocks) for x in hadamard(row[k * b : (k + 1) * b])]
    where = [k + blocks * i for k in range(blocks) for i in range(b)]  # permuted[p] = y[where[p]]
    permuted = [0.0] * n
    for p, q in enumerate(where):
        if inverse:
            permuted[q] = y[p]
        else:
            permuted[p] = y[q]
    z = [x for k in range(blocks) for x in hadamard(permuted[k * b : (k + 1) * b])]
    return [x / b for x in z]


def rewritten(row: Sequence[float]) -> list[float]:
    """One row as DeepProve commits it, before quantization: centered, then rotated."""
    mean = math.fsum(row) / len(row)
    return rotate([x - mean for x in row])


def scale_of(a: float) -> float:
    """ScalingFactor::from_absolute_max(a) in float32: (a - (-a)) / (MAX - MIN)."""
    a = f32(a)
    return f32(f32(a + a) / (MAX - MIN))


def code(x: float, s: float) -> int:
    return max(MIN, min(MAX, round(x / s)))


def to_boundary(u: float) -> float:
    """How far u, in codes, lies from the nearest rounding boundary."""
    return 0.5 - abs(u - round(u))


@dataclass(frozen=True)
class Change:
    row: int
    col: int  # the moved element of the rewritten row
    old: tuple[float, ...]  # the stored row, F32
    new: tuple[float, ...]
    code_old: int
    code_new: int
    clearance: float  # codes: the least distance of a value of the row to a boundary


def changed_row(row: Sequence[float], k: int, sign: float, s: float) -> tuple[float, ...]:
    """The stored row moved by sign * s * R^T e_k, each weight rounded to F32."""
    unit = [0.0] * len(row)
    unit[k] = 1.0
    back = rotate(unit, inverse=True)
    return tuple(f32(w + sign * s * d) for w, d in zip(row, back, strict=True))


def try_row(row: Sequence[float], rot: Sequence[float], i: int, a: float, s: float,
            least: float) -> Change | None:  # fmt: skip
    """The change in row i, if one holds every value `least` codes from a boundary."""
    u = [x / s for x in rot]
    # the moved value: the one farthest from a boundary among the nonzero codes
    k = max((j for j in range(len(u)) if round(u[j])), key=lambda j: to_boundary(u[j]),
            default=None)  # fmt: skip
    if k is None:
        return None
    sign = -1.0 if u[k] > 0 else 1.0
    new = changed_row(row, k, sign, s)
    after = [x / s for x in rewritten(new)]
    if max(abs(x) for x in after) * s >= a:
        return None
    moved = [j for j in range(len(u)) if code(u[j] * s, s) != code(after[j] * s, s)]
    clearance = min(to_boundary(x) for x in (*u, *after))
    if moved != [k] or clearance < least:
        return None
    return Change(i, k, tuple(row), new, round(u[k]), round(after[k]), clearance)


def search(values: Sequence[float], m: int, n: int) -> tuple[Change, float, list[list[float]]]:
    """The change, the rewritten tensor's abs max, and its rows."""
    rows = [list(values[i * n : (i + 1) * n]) for i in range(m)]
    rot = [rewritten(r) for r in rows]
    a = max(abs(x) for r in rot for x in r)
    if not (math.isfinite(a) and a > 0):
        raise SystemExit(f"deepprove: {TENSOR} rewritten has abs max {a!r}, not a positive "
                         "finite number")  # fmt: skip
    s = scale_of(a)
    norm = [math.sqrt(math.fsum(x * x for x in r)) / s for r in rot]  # codes
    eligible = [i for i in range(m) if max(abs(x) for x in rot[i]) < a and norm[i] > 0]
    # rows by the least distance of a value to a boundary, relative to the row's norm
    score = {i: min(to_boundary(x / s) for x in rot[i]) / norm[i] for i in eligible}
    for i in sorted(eligible, key=lambda i: (-score[i], i)):
        if score[i] < TAU:
            break
        made = try_row(rows[i], rot[i], i, a, s, TAU * norm[i])
        if made is not None:
            return made, a, rot
    raise SystemExit(f"deepprove: no row of {TENSOR} holds every rewritten value {TAU} of its "
                     "norm from a rounding boundary, before and after the change")  # fmt: skip


def read_tensor(path: Path, m: int, n: int) -> tuple[int, tuple[float, ...]]:
    """(file offset of element 0, the values) of TENSOR, which must be F32 [m, n]: a safetensors
    file is an 8-byte little-endian header length, the JSON header, then the data."""
    with path.open("rb") as f:
        size = int.from_bytes(f.read(8), "little")
        info = json.loads(f.read(size)).get(TENSOR)
        if info is None:
            raise SystemExit(f"deepprove: {path.name} holds no {TENSOR}")
        start, end = info["data_offsets"]
        if info["dtype"] != "F32" or info["shape"] != [m, n] or end - start != 4 * m * n:
            raise SystemExit(f"deepprove: {TENSOR} is {info['dtype']} {info['shape']}, not F32 "
                             f"[{m}, {n}] (n_inner, n_embd)")  # fmt: skip
        offset = 8 + size + start
        f.seek(offset)
        data = f.read(4 * m * n)
    return offset, struct.unpack(f"<{m * n}f", data)


def dims(model_dir: Path) -> tuple[int, int]:
    """(n_inner, n_embd); GPT-2's config leaves n_inner null for 4 n_embd."""
    config = json.loads((model_dir / CONFIG).read_text())
    n = config.get("n_embd")
    m = config.get("n_inner") or (4 * n if isinstance(n, int) else None)
    if not (isinstance(m, int) and isinstance(n, int) and m > 0 and n > 0):
        raise SystemExit(f"deepprove: {CONFIG} gives n_inner {m!r}, n_embd {n!r}")
    return m, n


def model_digest(model_dir: Path) -> str:
    """DeepProve's SetupId model digest: SHA-256 over model.safetensors then config.json."""
    h = hashlib.sha256()
    for name in (MODEL, CONFIG):
        with (model_dir / name).open("rb") as f:
            for block in iter(lambda: f.read(CHUNK), b""):
                h.update(block)
    return "sha256:" + h.hexdigest()


def differs_only_in(a: Path, b: Path, start: int, end: int) -> bool:
    """Whether files a and b have one size and equal bytes outside [start, end)."""
    if a.stat().st_size != b.stat().st_size:
        return False
    with a.open("rb") as f, b.open("rb") as g:
        pos = 0
        while x := f.read(CHUNK):
            y = g.read(CHUNK)
            lo, hi = max(start - pos, 0), max(min(end - pos, len(x)), 0)
            if x[:lo] + x[hi:] != y[:lo] + y[hi:]:
                return False
            pos += len(x)
    return True


def check(src: Path, dst: Path, m: int, n: int, a: float, rot: Sequence[Sequence[float]],
          change: Change) -> None:  # fmt: skip
    """W' read back and rewritten again: the abs max, so the scale, unchanged; one code of the
    rewritten tensor moved by one; and the file differs from W's only in the changed row."""
    offset, values = read_tensor(dst, m, n)
    i = change.row
    row = values[i * n : (i + 1) * n]
    after = rewritten(row)
    s = scale_of(a)
    if max(abs(x) for x in after) >= a:
        raise SystemExit(f"deepprove: W' row {i} reaches the rewritten abs max {a!r}")
    moved = [j for j in range(n) if code(rot[i][j], s) != code(after[j], s)]
    if moved != [change.col] or code(after[change.col], s) != change.code_new:
        raise SystemExit(f"deepprove: W' moves the codes of row {i} at {moved[:8]}, not "
                         f"{change.col} to {change.code_new}")  # fmt: skip
    if abs(change.code_new - change.code_old) != 1 or abs(change.code_new) > abs(change.code_old):
        raise SystemExit(f"deepprove: code {change.code_old} to {change.code_new} is not one "
                         "step toward zero")  # fmt: skip
    at = offset + 4 * i * n
    if not differs_only_in(src, dst, at, at + 4 * n) or tuple(row) != change.new:
        raise SystemExit(f"deepprove: W' differs from W outside bytes {at} to {at + 4 * n - 1}")


def perturbation(model_dir: Path, out_dir: Path, change: str) -> dict[str, object]:
    """§6.2: write W' (model_dir with one 16-bit code of the tensor DeepProve commits for
    TENSOR moved one step toward zero) to out_dir, file names kept, and return the change's
    record. Nothing is written when the change is refused."""
    if "ZKML_BIT_LEN" in os.environ:
        raise SystemExit("deepprove: ZKML_BIT_LEN is set; the change is made for the default "
                         f"{BIT_LEN}-bit codes, which every counted run uses")  # fmt: skip
    if CHANGE not in change:
        raise SystemExit(f"deepprove: perturb makes the level's change ({CHANGE}), not "
                         f"{change!r}")  # fmt: skip
    m, n = dims(model_dir)
    block_size(n)
    offset, values = read_tensor(model_dir / MODEL, m, n)
    if not all(math.isfinite(w) for w in values):
        raise SystemExit(f"deepprove: {TENSOR} holds a value that is not finite")
    made, a, rot = search(values, m, n)
    at = offset + 4 * made.row * n
    shutil.copytree(model_dir, out_dir, copy_function=shutil.copyfile, dirs_exist_ok=True)
    # copytree copies a directory's mode, and /models is read-only: the harness moves W' out of
    # /io/perturbed afterwards, which needs writable directories (runner.py _perturb)
    for q in [out_dir, *out_dir.rglob("*")]:
        q.chmod(0o755 if q.is_dir() else 0o644)
    with (out_dir / MODEL).open("r+b") as f:
        f.seek(at)
        f.write(struct.pack(f"<{n}f", *made.new))
    check(model_dir / MODEL, out_dir / MODEL, m, n, a, rot, made)
    s = scale_of(a)
    tool = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    return {
        "tensor": TENSOR,
        "index": made.row * n + made.col,
        "old": made.code_old,
        "new": made.code_new,
        "unit": f"one step of DeepProve's {BIT_LEN}-bit code toward zero in the tensor it "
                f"commits for {TENSOR} (each row centered, then rotated): code {made.code_old} "
                f"to {made.code_new} at row {made.row}, column {made.col}, at the scale "
                f"{s!r} (rewritten abs max {a!r}), unchanged. Made by moving stored row "
                f"{made.row} by the inverse rotation of that step, bytes {at} to "
                f"{at + 4 * n - 1} of {MODEL}; every rewritten value of the row stays "
                f"{made.clearance:.4f} codes or more from a rounding boundary, before and after",
        "digest_w": model_digest(model_dir),
        "digest_w_prime": model_digest(out_dir),
        "digest_tool": "DeepProve's SetupId model digest, SHA-256 over model.safetensors then "
                       f"config.json ({UPSTREAM}/deep-prove/src/bin/worker/immediate.rs#L465-"
                       f"L499), computed by systems/deepprove/weight_change.py (sha256:{tool})",
    }  # fmt: skip
