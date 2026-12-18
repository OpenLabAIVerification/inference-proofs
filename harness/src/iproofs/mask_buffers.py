"""STANDARD.md §7.1: a copy of a GPT-2 release without its causal-mask buffers.

At the level's llama.cpp pin, `convert_hf_to_gguf.py` stops on GPT-2's `h.N.attn.bias` tensors
(`ValueError: Can not map tensor 'h.0.attn.bias'`). They are the causal mask, a constant, and
llama.cpp builds its own. `drop_mask_buffers` writes a copy of the release whose
`model.safetensors` leaves them out, every other tensor's bytes unchanged, and says what it
dropped with the file's sha256 before and after. A tensor of that name that is not exactly the
mask stops the run: nothing learned is ever left out.

The safetensors layout (its README, "Format"): 8 bytes, the header's length N as an unsigned
little-endian integer; N bytes of JSON, name -> {dtype, shape, data_offsets [begin, end)} and an
optional `__metadata__`; then the tensors' bytes, offsets counted from the end of the header.
"""

import json
import os
import shutil
import struct
from pathlib import Path

from iproofs.errors import ErrorKind, IProofsError
from iproofs.provenance import file_digest

FILE = "model.safetensors"
SUFFIX = ".attn.bias"
ONE = {"F32": struct.pack("<f", 1.0), "U8": b"\x01", "BOOL": b"\x01"}
MAX_HEADER = 100 * 2**20  # the format's own bound on N
CHUNK = 2**24


def _header(path: Path) -> tuple[dict[str, dict[str, object]], int]:
    """The file's header and the offset at which its tensors' bytes start."""
    with path.open("rb") as f:
        head = f.read(8)
        if len(head) != 8:
            raise IProofsError(ErrorKind.INTEGRITY, f"{path}: no safetensors header")
        (n,) = struct.unpack("<Q", head)
        if n > MAX_HEADER:
            raise IProofsError(ErrorKind.INTEGRITY, f"{path}: a header of {n} bytes")
        header = json.loads(f.read(n))
    if not isinstance(header, dict):
        raise IProofsError(ErrorKind.INTEGRITY, f"{path}: the header is not an object")
    return header, 8 + n


def _offsets(path: Path, name: str, entry: dict[str, object]) -> tuple[int, int]:
    span = entry.get("data_offsets")
    if isinstance(span, list) and len(span) == 2:
        begin, end = span
        if isinstance(begin, int) and isinstance(end, int) and 0 <= begin <= end:
            return begin, end
    raise IProofsError(ErrorKind.INTEGRITY, f"{path}: {name} has no data_offsets")


def mask_bytes(n: int, dtype: str) -> bytes:
    """The causal mask of size n as stored: row i holds i + 1 ones, then zeros."""
    one = ONE[dtype]
    zero = bytes(len(one))
    return b"".join(one * (i + 1) + zero * (n - i - 1) for i in range(n))


def _is_mask(entry: dict[str, object], data: bytes) -> bool:
    shape, dtype = entry.get("shape"), entry.get("dtype")
    if not isinstance(shape, list) or len(shape) != 4 or shape[:2] != [1, 1]:
        return False
    if shape[2] != shape[3] or not isinstance(dtype, str) or dtype not in ONE:
        return False
    return data == mask_bytes(int(shape[2]), dtype)


def drop_mask_buffers(source: Path, copy: Path) -> dict[str, object] | None:
    """Writes `copy`, the directory `source` without the mask buffers of its
    `model.safetensors` (every other file is linked, or copied where a link cannot be made),
    and returns the record of it. None, and nothing written, when `source` has no such file or
    the file names no `*.attn.bias` tensor."""
    path = source / FILE
    if not path.is_file():
        return None
    header, start = _header(path)
    names = sorted(k for k in header if k.endswith(SUFFIX))
    if not names:
        return None
    tensors = {k: v for k, v in header.items() if k != "__metadata__"}
    offsets = {k: _offsets(path, k, v) for k, v in tensors.items()}
    order = sorted(tensors, key=lambda k: offsets[k][0])
    if copy.exists():
        shutil.rmtree(copy)
    copy.mkdir(parents=True)
    for other in sorted(p for p in source.rglob("*") if p.is_file() and p != path):
        target = copy / other.relative_to(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(other.resolve(), target)
        except OSError:
            shutil.copy2(other, target)
    kept: dict[str, object] = {}
    if "__metadata__" in header:
        kept["__metadata__"] = header["__metadata__"]
    at = 0
    spans: list[tuple[int, int]] = []
    with path.open("rb") as f:
        for name in order:
            entry = tensors[name]
            begin, end = offsets[name]
            if name in names:
                f.seek(start + begin)
                if not _is_mask(entry, f.read(end - begin)):
                    raise IProofsError(ErrorKind.INTEGRITY, f"{path}: {name} is not the causal "
                                       "mask (STANDARD.md §7.1 drops nothing else)")  # fmt: skip
                continue
            kept[name] = {**entry, "data_offsets": [at, at + end - begin]}
            spans.append((start + begin, end - begin))
            at += end - begin
        text = json.dumps(kept, separators=(",", ":")).encode()
        text += b" " * (-len(text) % 8)  # the header ends on an 8-byte boundary, as the library's
        with (copy / FILE).open("wb") as out:
            out.write(struct.pack("<Q", len(text)) + text)
            for offset, size in spans:
                f.seek(offset)
                left = size
                while left:
                    block = f.read(min(CHUNK, left))
                    if not block:
                        raise IProofsError(ErrorKind.INTEGRITY, f"{path}: ends before its data")
                    out.write(block)
                    left -= len(block)
    return {"file": FILE, "dropped": names,
            "release_sha256": file_digest(path),
            "copy_sha256": file_digest(copy / FILE)}  # fmt: skip
