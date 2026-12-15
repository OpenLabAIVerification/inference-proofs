"""Shared fixtures: the zkvm-inference entrypoint loaded in process, /io and /models on tmp dirs,
a synthetic model, and every upstream process run through zkvm_stub.py.

Test modules wrap these in their own fixtures: a conftest.py here would shadow
harness/tests/conftest.py, which tests import as `conftest`."""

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
FIXTURES = HERE / "fixtures" / "verifier"
RUN_ID = "2026-12-14-zkvm-inference-l1-gpt2-p512-o512-prover-h200-hosted-1"
SHAPE = {"prompt_tokens": 512, "output_tokens": 512, "batch_size": 1, "batches_per_session": 5,
         "context_window": 1024}  # fmt: skip
TENSOR = "h.0.attn.c_attn.weight"
ROWS_IN, COLS = 4, 6  # the synthetic Conv1D weight: [in, out]


def synthetic_values() -> list[float]:
    """Row-major [4, 6]; each column (a row of the integer matrix) has one largest entry."""
    return [((i * 7 + j * 3) % 11 - 5) / 8 + (0.0625 if (i, j) == (2, 0) else 0.0)
            for i in range(ROWS_IN) for j in range(COLS)]  # fmt: skip


def safetensors(tensors: dict[str, tuple[list[int], list[float]]]) -> bytes:
    """A safetensors file of F32 tensors: an 8-byte header length, the JSON header, the data."""
    header: dict[str, Any] = {}
    data = b""
    for name, (shape, values) in tensors.items():
        raw = struct.pack(f"<{len(values)}f", *values)
        offsets = [len(data), len(data) + len(raw)]
        header[name] = {"dtype": "F32", "shape": shape, "data_offsets": offsets}
        data += raw
    head = json.dumps(header).encode()
    return len(head).to_bytes(8, "little") + head + data


def write_model(models: Path) -> None:
    models.mkdir(parents=True, exist_ok=True)
    (models / "model.safetensors").write_bytes(safetensors({
        "h.0.attn.c_attn.bias": ([COLS], [0.0] * COLS),
        TENSOR: ([ROWS_IN, COLS], synthetic_values()),
    }))  # fmt: skip
    (models / "config.json").write_text('{"n_layer": 1}\n')


def load(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    io, models, convert = tmp_path / "io", tmp_path / "models", tmp_path / "convert"
    io.mkdir()
    convert.mkdir()
    write_model(models)
    stub = HERE / "zkvm_stub.py"
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    inputs = tmp_path / "inputs.json"  # what the image's build writes from inputs.lock (B5)
    subprocess.run([sys.executable, str(SYSTEM.parent / "fake/write_inputs.py"),
                    str(SYSTEM / "inputs.lock"), str(inputs)], check=True)  # fmt: skip
    monkeypatch.setenv("IPROOFS_IO", str(io))
    monkeypatch.setenv("IPROOFS_MODELS", str(models))
    monkeypatch.setenv("IPROOFS_INPUTS", str(inputs))
    monkeypatch.setenv("IPROOFS_ZKVM_CONVERT", str(convert))
    monkeypatch.setenv("IPROOFS_ZKVM_EXEC", str(stub))
    # The host's own CPU never chooses the build in a test: a runner with AVX-512 would run
    # tensor-v4, a laptop without /proc/cpuinfo tensor. No file here, so the x86-64-v3 build,
    # unless a test writes one.
    monkeypatch.setenv("IPROOFS_CPUINFO", str(tmp_path / "cpuinfo"))
    for var in ("IPROOFS_ZKVM_STUB_FAIL", "IPROOFS_ZKVM_BIN", "IPROOFS_ZKVM_PYTHON",
                "IPROOFS_ADAPTER_COMMIT", "IPROOFS_ADAPTER_DIRTY",
                "CUDA_VISIBLE_DEVICES"):  # fmt: skip
        monkeypatch.delenv(var, raising=False)
    loader = importlib.machinery.SourceFileLoader("zkvm_inference", str(SYSTEM / "entrypoint"))
    spec = importlib.util.spec_from_loader("zkvm_inference", loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def run_step(adapter: ModuleType, sub: str, **fields: Any) -> dict[str, Any]:
    """Write a schema-valid job.json, run one subcommand in process, return its schema-checked
    out.json."""
    io = adapter.host("/io")
    job = {"schema": "adapter-job/1", "contract": "adapter/1", "subcommand": sub, "run_id": RUN_ID,
           "workload": {"id": "l1-gpt2-p512-o512", "version": 1}, "control": False,
           "shape": SHAPE, **fields}  # fmt: skip
    assert REGISTRY.errors("adapter-job/1", job) == []
    (io / "job.json").write_text(json.dumps(job))
    adapter.sys.argv = ["entrypoint", sub, "/io/job.json", "/io/out.json"]
    assert adapter.main() == 0
    out: dict[str, Any] = json.loads((io / "out.json").read_text())
    assert REGISTRY.errors("adapter-out/1", out) == []
    return out


def commands(adapter: ModuleType) -> list[list[str]]:
    path = adapter.host("/io/commands.jsonl")
    lines = path.read_text().splitlines() if path.is_file() else []
    return [json.loads(line)["argv"] for line in lines]


def captured(case: str) -> tuple[int, str, str]:
    """(exit code, stdout, stderr) of one captured call of the real verifier."""
    return (int((FIXTURES / f"{case}.exit").read_text()), (FIXTURES / f"{case}.stdout").read_text(),
            (FIXTURES / f"{case}.stderr").read_text())  # fmt: skip
