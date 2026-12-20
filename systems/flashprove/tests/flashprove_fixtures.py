"""Shared fixtures: the FlashProve 2 entrypoint loaded in process, /io and /models on tmp dirs,
/io/state a link to a campaign's state folder and /io/inputs to Lean's programs (as the harness
lays them, notes of STANDARD.md §10.5), and every upstream process run through
flashprove_stub.py.

Test modules wrap these in their own fixtures: a conftest.py here would shadow
harness/tests/conftest.py, which tests import as `conftest`."""

import importlib.machinery
import importlib.util
import json
import os
import stat
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

from iproofs.model import System
from iproofs.schema import SchemaRegistry

HERE = Path(__file__).resolve().parent
SYSTEM = HERE.parent
ROOT = SYSTEM.parents[1]
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")
RUN_ID = "2026-12-18-flashprove-l1-maverick-p512-o512-b120-prover-h200x8-hosted-1"
WORKLOAD = {"id": "l1-maverick-p512-o512-b120", "version": 1}
START = 200000  # the stub site's chat.json start, as examples/fastest.constraints L3 has it


def shape(batch_size: int) -> dict[str, int]:
    return {"prompt_tokens": 512, "output_tokens": 512, "batch_size": batch_size,
            "batches_per_session": 1, "context_window": 1025}  # fmt: skip


def proved_prompts(count: int) -> list[list[int]]:
    """What the harness writes to /io/proved-prompts.jsonl: the start token, then 512 ids."""
    return [[START, *[(i * 131 + k * 17) % 200000 for k in range(512)]] for i in range(count)]


def write_model(models: Path, salt: str = "") -> None:
    models.mkdir(parents=True, exist_ok=True)
    (models / "config.json").write_text('{"model_type": "llama4"}\n')
    (models / "model-00001-of-00001.safetensors").write_bytes(b"stub weights" + salt.encode())


def lay_state(tmp_path: Path, io: Path, name: str) -> Path:
    """/io/state as a campaign job lays it: a link to ROOT/<name>/state (B's in-place setup)."""
    target = tmp_path / "in-place" / name / "state"
    target.mkdir(parents=True, exist_ok=True)
    link = io / "state"
    if link.is_symlink():
        link.unlink()
    link.symlink_to(target)
    return target


def lay_lean(tmp_path: Path, io: Path) -> None:
    """/io/inputs as the harness links it: lean/MANIFEST and lean/programs/."""
    lean = tmp_path / "inputs" / "lean"
    (lean / "programs").mkdir(parents=True)
    (lean / "programs/klv").write_text("stub klv\n")
    (lean / "MANIFEST").write_text("0" * 64 + "  0644  klv\n")
    (io / "inputs").symlink_to(tmp_path / "inputs")


def load(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, lean: bool = True) -> ModuleType:
    io, models, src = tmp_path / "io", tmp_path / "models", tmp_path / "src"
    for folder in (io, src):
        folder.mkdir()
    write_model(models)
    lay_state(tmp_path, io, "setup")
    if lean:
        lay_lean(tmp_path, io)
    stub = HERE / "flashprove_stub.py"
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    inputs = tmp_path / "inputs.json"  # what the image's build writes from inputs.lock (B5)
    # sums as the Dockerfile writes it: here fv of this machine's plain class, which runs anywhere
    subprocess.run([sys.executable, str(SYSTEM.parent / "fake/write_inputs.py"),
                    str(SYSTEM / "inputs.lock"), str(inputs),
                    f"sums=x86_64/road x86_64/verifier {os.uname().machine}/fv"],
                   check=True)  # fmt: skip
    monkeypatch.setenv("IPROOFS_IO", str(io))
    monkeypatch.setenv("IPROOFS_MODELS", str(models))
    monkeypatch.setenv("IPROOFS_INPUTS", str(inputs))
    monkeypatch.setenv("IPROOFS_FLASHPROVE_SRC", str(src))
    monkeypatch.setenv("IPROOFS_FLASHPROVE_EXEC", str(stub))
    for var in ("IPROOFS_FLASHPROVE_STUB_FAIL", "IPROOFS_FLASHPROVE_STUB_CHECK",
                "IPROOFS_FLASHPROVE_STUB_IDS", "IPROOFS_FLASHPROVE_STUB_LINKED",
                "IPROOFS_FLASHPROVE_STUB_UNLISTED", "IPROOFS_FLASHPROVE_STUB_LOG",
                "IPROOFS_FLASHPROVE_PYTHON",
                "IPROOFS_ADAPTER_COMMIT", "IPROOFS_ADAPTER_DIRTY", "KL"):  # fmt: skip
        monkeypatch.delenv(var, raising=False)
    loader = importlib.machinery.SourceFileLoader("flashprove", str(SYSTEM / "entrypoint"))
    spec = importlib.util.spec_from_loader("flashprove", loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def run_step(adapter: ModuleType, sub: str, *, per_batch: int = 4,
             **fields: Any) -> dict[str, Any]:  # fmt: skip
    """Write a schema-valid job.json for a shape of `per_batch` requests a batch, run one
    subcommand in process, return its schema-checked out.json."""
    io = adapter.host("/io")
    job = {"schema": "adapter-job/1", "contract": "adapter/1", "subcommand": sub, "run_id": RUN_ID,
           "workload": WORKLOAD, "control": False, "shape": shape(per_batch),
           **fields}  # fmt: skip
    assert REGISTRY.errors("adapter-job/1", job) == []
    (io / "job.json").write_text(json.dumps(job))
    adapter.sys.argv = ["entrypoint", sub, "/io/job.json", "/io/out.json"]
    assert adapter.main() == 0
    out: dict[str, Any] = json.loads((io / "out.json").read_text())
    assert REGISTRY.errors("adapter-out/1", out) == []
    return out


def command_lines(adapter: ModuleType) -> list[dict[str, Any]]:
    path = adapter.host("/io/commands.jsonl")
    return [json.loads(ln) for ln in path.read_text().splitlines()] if path.is_file() else []


def commands(adapter: ModuleType) -> list[list[str]]:
    return [line["argv"] for line in command_lines(adapter)]


def scripts(adapter: ModuleType) -> list[str]:
    """Each logged call as its program and first word: `run/setup.py`, `run/lean.py keep`,
    `fp index`."""
    out = []
    for argv in commands(adapter):
        at = next(i for i, a in enumerate(argv) if a.startswith("/src/"))
        script = argv[at].removeprefix("/src/")
        worded = ("run/lean.py", "run/kit.py", "run/convert.py", "run/toy.py", "fp")
        out.append(f"{script} {argv[at + 1]}" if script in worded else script)
    return out


def system() -> System:
    return System.from_tree(yaml.safe_load((SYSTEM / "system.yaml").read_text()))
