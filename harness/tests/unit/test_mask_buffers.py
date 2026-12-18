"""STANDARD.md §7.1: the copy of a GPT-2 release without its causal-mask buffers, against a
hand-built safetensors file."""

import json
import struct
from pathlib import Path

import pytest

from iproofs.errors import IProofsError
from iproofs.mask_buffers import FILE, drop_mask_buffers, mask_bytes
from iproofs.provenance import file_digest

# the mask of size 3, row by row: 1 0 0 / 1 1 0 / 1 1 1
MASK3 = struct.pack("<9f", 1, 0, 0, 1, 1, 0, 1, 1, 1)
WEIGHT = struct.pack("<4f", 0.5, -1.25, 3.0, 7.0)
BIAS = struct.pack("<2f", 0.125, -2.0)


def write(path: Path, tensors: list[tuple[str, str, list[int], bytes]], metadata: bool) -> None:
    header: dict[str, object] = {"__metadata__": {"format": "pt"}} if metadata else {}
    at = 0
    for name, dtype, shape, data in tensors:
        header[name] = {"dtype": dtype, "shape": shape, "data_offsets": [at, at + len(data)]}
        at += len(data)
    text = json.dumps(header).encode()
    path.write_bytes(struct.pack("<Q", len(text)) + text + b"".join(t[3] for t in tensors))


def read(path: Path) -> tuple[dict[str, dict[str, list[int]]], bytes]:
    raw = path.read_bytes()
    (n,) = struct.unpack("<Q", raw[:8])
    return json.loads(raw[8 : 8 + n]), raw[8 + n :]


def release(tmp_path: Path, mask: bytes = MASK3) -> Path:
    source = tmp_path / "release"
    source.mkdir()
    (source / "config.json").write_text('{"n_ctx": 3}')
    write(source / FILE, [("h.0.attn.c_attn.weight", "F32", [2, 2], WEIGHT),
                          ("h.0.attn.bias", "F32", [1, 1, 3, 3], mask),
                          ("h.0.attn.c_attn.bias", "F32", [2], BIAS)], metadata=True)  # fmt: skip
    return source


def test_mask_bytes_by_hand() -> None:
    assert mask_bytes(3, "F32") == MASK3
    assert mask_bytes(2, "U8") == b"\x01\x00\x01\x01"


def test_the_copy_leaves_out_the_mask_and_nothing_else(tmp_path: Path) -> None:
    source = release(tmp_path)
    record = drop_mask_buffers(source, tmp_path / "copy")
    assert record == {"file": FILE, "dropped": ["h.0.attn.bias"],
                      "release_sha256": file_digest(source / FILE),
                      "copy_sha256": file_digest(tmp_path / "copy" / FILE)}  # fmt: skip
    header, data = read(tmp_path / "copy" / FILE)
    assert header == {"__metadata__": {"format": "pt"},
                      "h.0.attn.c_attn.weight": {"dtype": "F32", "shape": [2, 2],
                                                 "data_offsets": [0, 16]},
                      "h.0.attn.c_attn.bias": {"dtype": "F32", "shape": [2],
                                               "data_offsets": [16, 24]}}  # fmt: skip
    assert data == WEIGHT + BIAS  # the learned tensors' bytes, unchanged and in order
    assert (len((tmp_path / "copy" / FILE).read_bytes()) - len(data)) % 8 == 0
    assert (tmp_path / "copy" / "config.json").read_text() == '{"n_ctx": 3}'
    assert read(source / FILE)[1] == WEIGHT + MASK3 + BIAS  # the release is not touched


def test_a_tensor_of_that_name_that_is_not_the_mask_stops_the_run(tmp_path: Path) -> None:
    learned = struct.pack("<9f", 1, 0, 0, 1, 1, 0, 1, 1, 0.5)
    with pytest.raises(IProofsError, match=r"h\.0\.attn\.bias is not the causal mask"):
        drop_mask_buffers(release(tmp_path, learned), tmp_path / "copy")


def test_a_mask_shaped_otherwise_is_not_dropped(tmp_path: Path) -> None:
    source = tmp_path / "release"
    source.mkdir()
    write(source / FILE, [("h.0.attn.bias", "F32", [3, 3], MASK3)], metadata=False)
    with pytest.raises(IProofsError, match="not the causal mask"):
        drop_mask_buffers(source, tmp_path / "copy")


def test_no_buffer_no_copy(tmp_path: Path) -> None:
    source = tmp_path / "release"
    source.mkdir()
    assert drop_mask_buffers(source, tmp_path / "copy") is None  # no model.safetensors
    write(source / FILE, [("h.0.attn.c_attn.bias", "F32", [2], BIAS)], metadata=False)
    assert drop_mask_buffers(source, tmp_path / "copy") is None
    assert not (tmp_path / "copy").exists()
