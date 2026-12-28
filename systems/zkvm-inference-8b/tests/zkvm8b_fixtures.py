"""Shared fixtures: the zkvm-inference-8b entrypoint loaded in process, /io, /models and the image's
folders on tmp dirs, a synthetic model in the files of Llama 3.1 8B Instruct, and every upstream
process run through zkvm8b_stub.py.

Test modules wrap these in their own fixtures: a conftest.py here would shadow
harness/tests/conftest.py, which tests import as `conftest`. pytest's default import mode puts this
folder on sys.path and imports its modules by their bare names, so no name here is one of
systems/zkvm-inference/tests, whose modules the same run imports."""

import importlib.machinery
import importlib.util
import json
import stat
import struct
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from iproofs.schema import SchemaRegistry

HERE = Path(__file__).resolve().parent
SYSTEM = HERE.parent
ROOT = SYSTEM.parents[1]
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")
RUN_ID = "2026-12-21-zkvm-inference-8b-l1-l31-8b-p512-o512-prover-h200-hosted-1"
WORKLOAD = "l1-l31-8b-p512-o512"
SHAPE = {"prompt_tokens": 512, "output_tokens": 512, "batch_size": 1, "batches_per_session": 5,
         "context_window": 1024}  # fmt: skip
TENSOR = "model.layers.0.self_attn.o_proj.weight"
INDEX = "model.safetensors.index.json"
SHARDS = tuple(f"model-0000{i}-of-00004.safetensors" for i in range(1, 5))
ROWS, COLS = 3, 8  # the synthetic output projection: [output, input], a row an output channel
# Row 0 of it. The largest magnitude is 127/64 (twice, with both signs), so the scale is 2^-6 and an
# entry's int8 code is 64 times the entry: 12, 127, -9, 32, 0, -127, 0 (64 * 2^-7 = 0.5 rounds to
# the even 0) and 16.
ROW0 = (0.1875, 127 / 64, -0.140625, 0.5, 0.0, -127 / 64, 2**-7, 0.25)
# a stand-in for the description the image holds (zkvm8b_stub.py, PINNED): its model and semantics
DESCRIPTION_TEXT = ("# A stand-in for descriptions/llama-3.1-8b-instruct.txt in CPU tests.\n"
                    "format 1\nmodel llama-3.1-8b-instruct\nsemantics intllama3-v1\n")  # fmt: skip


def bf16_bits(x: float) -> int:
    """The bfloat16 bit pattern of `x`, which must be one (the upper half of its float32)."""
    bits = int(struct.unpack("<I", struct.pack("<f", x))[0])
    assert bits & 0xFFFF == 0, f"{x} is not a bfloat16"
    return bits >> 16


def o_proj_values() -> list[float]:
    """Row-major [ROWS, COLS]: ROW0, then rows of eighths."""
    rest = [((r * 5 + j * 3) % 9 - 4) / 8 for r in range(1, ROWS) for j in range(COLS)]
    return [*ROW0, *rest]


def tensor_bytes(dtype: str, values: list[float]) -> bytes:
    if dtype == "BF16":
        return struct.pack(f"<{len(values)}H", *map(bf16_bits, values))
    return struct.pack(f"<{len(values)}f", *values)


def safetensors(tensors: dict[str, tuple[str, list[int], list[float]]]) -> bytes:
    """A safetensors file: an 8-byte header length, the JSON header, the data."""
    header: dict[str, Any] = {"__metadata__": {"format": "pt"}}
    data = b""
    for name, (dtype, shape, values) in tensors.items():
        raw = tensor_bytes(dtype, values)
        offsets = [len(data), len(data) + len(raw)]
        header[name] = {"dtype": dtype, "shape": shape, "data_offsets": offsets}
        data += raw
    head = json.dumps(header).encode()
    return len(head).to_bytes(8, "little") + head + data


def write_model(models: Path, dtype: str = "BF16") -> None:
    """The model folder: the index, four shards (block 0's output projection, of `dtype`, in the
    first, where the pinned index has it), config.json and a file the converter does not read."""

    def eighths(n: int, k: int) -> list[float]:
        return [((i * 3 + k) % 7 - 3) / 8 for i in range(n)]

    shards = {
        SHARDS[0]: {"model.embed_tokens.weight": ("BF16", [4, COLS], eighths(4 * COLS, 1)),
                    TENSOR: (dtype, [ROWS, COLS], o_proj_values()),
                    "model.layers.0.input_layernorm.weight": ("BF16", [COLS], [1.0] * COLS)},
        SHARDS[1]: {"model.layers.0.self_attn.q_proj.weight": ("BF16", [2, COLS], eighths(16, 2))},
        SHARDS[2]: {"model.layers.0.mlp.down_proj.weight": ("BF16", [2, COLS], eighths(16, 3))},
        SHARDS[3]: {"lm_head.weight": ("BF16", [4, COLS], eighths(4 * COLS, 4)),
                    "model.norm.weight": ("BF16", [COLS], [1.0] * COLS)},
    }  # fmt: skip
    models.mkdir(parents=True, exist_ok=True)
    weight_map = {}
    for shard, tensors in shards.items():
        (models / shard).write_bytes(safetensors(tensors))
        weight_map.update(dict.fromkeys(tensors, shard))
    (models / INDEX).write_text(json.dumps({"metadata": {"total_size": 0},
                                            "weight_map": weight_map}, indent=2))  # fmt: skip
    # 32 blocks, as the model has: CARD_MEMORY=21 must be below it (zkvm8b_stub.py, settings)
    (models / "config.json").write_text('{"model_type": "llama", "num_hidden_layers": 32}\n')
    (models / "generation_config.json").write_text('{"do_sample": false}\n')


def load(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    io, models, convert = tmp_path / "io", tmp_path / "models", tmp_path / "convert"
    descriptions = tmp_path / "descriptions"
    io.mkdir()
    (convert / "calibration").mkdir(parents=True)
    (convert / "calibration/llama3.calibration.tokens.txt").write_text("c0 128000 9906 1917\n")
    descriptions.mkdir()
    (descriptions / "llama-3.1-8b-instruct.txt").write_text(DESCRIPTION_TEXT)
    write_model(models)
    stub = HERE / "zkvm8b_stub.py"
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    inputs = tmp_path / "inputs.json"  # what the image's build writes from inputs.lock (B5)
    subprocess.run([sys.executable, str(SYSTEM.parent / "fake/write_inputs.py"),
                    str(SYSTEM / "inputs.lock"), str(inputs)], check=True)  # fmt: skip
    monkeypatch.setenv("IPROOFS_IO", str(io))
    monkeypatch.setenv("IPROOFS_MODELS", str(models))
    monkeypatch.setenv("IPROOFS_INPUTS", str(inputs))
    monkeypatch.setenv("IPROOFS_ZKVM_CONVERT", str(convert))
    monkeypatch.setenv("IPROOFS_ZKVM_DESCRIPTIONS", str(descriptions))
    monkeypatch.setenv("IPROOFS_ZKVM_EXEC", str(stub))
    # The host's own CPU never chooses the build in a test: a runner with AVX-512 would run
    # tensor-v4, a laptop without /proc/cpuinfo tensor. No file here, so the x86-64-v3 build,
    # unless a test writes one.
    monkeypatch.setenv("IPROOFS_CPUINFO", str(tmp_path / "cpuinfo"))
    # nothing of the host's reaches the stub but what the adapter sets
    for var in ("IPROOFS_ZKVM_STUB_FAIL", "IPROOFS_ZKVM_STUB_SECONDS", "IPROOFS_ZKVM_BIN",
                "IPROOFS_ZKVM_PYTHON", "IPROOFS_ADAPTER_COMMIT", "IPROOFS_ADAPTER_DIRTY",
                "CUDA_VISIBLE_DEVICES", "DESCRIPTION", "CARD_TREES", "CARD_TREES_PIECE",
                "CARD_WITNESS", "CARD_MEMORY", "CARD_SP1"):  # fmt: skip
        monkeypatch.delenv(var, raising=False)
    name = "zkvm_inference_8b"
    loader = importlib.machinery.SourceFileLoader(name, str(SYSTEM / "entrypoint"))
    spec = importlib.util.spec_from_loader(name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def run_step(adapter: ModuleType, sub: str, **fields: Any) -> dict[str, Any]:
    """Write a schema-valid job.json, run one subcommand in process, return its schema-checked
    out.json."""
    io = adapter.host("/io")
    job = {"schema": "adapter-job/1", "contract": "adapter/1", "subcommand": sub, "run_id": RUN_ID,
           "workload": {"id": WORKLOAD, "version": 1}, "control": False, "shape": SHAPE,
           **fields}  # fmt: skip
    assert REGISTRY.errors("adapter-job/1", job) == []
    (io / "job.json").write_text(json.dumps(job))
    adapter.sys.argv = ["entrypoint", sub, "/io/job.json", "/io/out.json"]
    assert adapter.main() == 0
    out: dict[str, Any] = json.loads((io / "out.json").read_text())
    assert REGISTRY.errors("adapter-out/1", out) == []
    return out


def logged(adapter: ModuleType) -> list[dict[str, Any]]:
    """The lines of /io/commands.jsonl."""
    path = adapter.host("/io/commands.jsonl")
    return [json.loads(line) for line in path.read_text().splitlines()] if path.is_file() else []


def commands(adapter: ModuleType) -> list[list[str]]:
    return [line["argv"] for line in logged(adapter)]
