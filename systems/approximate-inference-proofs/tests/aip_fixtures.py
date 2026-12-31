"""Shared fixtures: the entrypoint loaded in process, with /io and /models on temporary folders."""

import importlib.machinery
import importlib.util
import json
import shutil
import struct
from pathlib import Path
from types import ModuleType
from typing import Any

HERE = Path(__file__).resolve().parent
SYSTEM = HERE.parent
ROOT = SYSTEM.parents[1]
REAL_STATEMENT = HERE / "fixtures/statement-512.bin"
SHAPE = {"prompt_tokens": 512, "output_tokens": 512, "batch_size": 1, "batches_per_session": 5,
         "context_window": 1024}  # fmt: skip
PROMPTS = [[(i * 1013 + k * 37) % 50257 for k in range(512)] for i in range(5)]


def statement_bytes(prompt: list[int], reply: list[int]) -> bytes:
    """statement.bin with the head of a real one: fixtures/statement-512.bin is upstream's own file
    from a 512 + 512 proof its verifier accepted (c395393, 2026-12-30, slot 1's first prompt)."""
    ids = b"".join(struct.pack("<I", len(x)) + b"".join(struct.pack("<Q", t) for t in x)
                   for x in (prompt, reply))  # fmt: skip
    return REAL_STATEMENT.read_bytes()[:44] + ids


def model_bytes(change: int | None = None) -> bytes:
    """A tiny model.safetensors: `h.0.mlp.c_proj.weight` as F32 [8, 4]. Weight 5 is the first one in
    (2^-9, 2^-8); `change` doubles one weight, which makes another model."""
    values = [(k % 7 - 3) / 8 for k in range(32)]
    values[5], values[9] = -0.003, 0.0025
    if change is not None:
        values[change] *= 2
    entry = {"dtype": "F32", "shape": [8, 4], "data_offsets": [0, 128]}
    header = json.dumps({"h.0.mlp.c_proj.weight": entry}).encode()
    return len(header).to_bytes(8, "little") + header + struct.pack("<32f", *values)


def load(tmp_path: Path, monkeypatch: Any) -> ModuleType:
    for name in ("io", "models", "src/circuit"):
        (tmp_path / name).mkdir(parents=True)
    (tmp_path / "models/model.safetensors").write_bytes(model_bytes())
    stub = HERE / "aip_stub.py"
    stub.chmod(0o755)
    env = {
        "IO": tmp_path / "io",
        "MODELS": tmp_path / "models",
        "INPUTS": tmp_path / "none",
        "AIP_SRC": tmp_path / "src",
        "AIP_EXEC": stub,
        "AIP_PYTHON": "/opt/python",
    }
    for key, value in env.items():
        monkeypatch.setenv(f"IPROOFS_{key}", str(value))
    monkeypatch.delenv("IPROOFS_AIP_STUB", raising=False)
    loader = importlib.machinery.SourceFileLoader("aip", str(SYSTEM / "entrypoint"))
    spec = importlib.util.spec_from_loader("aip", loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def recorded(adapter: ModuleType, c: dict[str, Any]) -> list[str]:
    """What the harness does between jobs: the verifier files alone, in a folder of their own."""
    folder = adapter.host("/io/verifier")
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir()
    for f in c["verifier_files"]:
        shutil.copyfile(adapter.host(f), folder / Path(f).name)
    return [f"/io/verifier/{Path(f).name}" for f in c["verifier_files"]]


def write_prompts(adapter: ModuleType, prompts: list[list[int]]) -> str:
    adapter.host("/io/prompts.jsonl").write_text("".join(json.dumps(p) + "\n" for p in prompts))
    return "/io/prompts.jsonl"
