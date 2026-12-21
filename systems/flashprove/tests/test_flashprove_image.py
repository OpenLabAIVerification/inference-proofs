"""FlashProve 2 image on CPU: the Dockerfile rules, the pins, the requirements lock against
upstream's at the pin, and the inputs record (B5) the image writes from inputs.lock, as `info`
returns it."""

import hashlib
import importlib.machinery
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from iproofs.provenance import dockerfile_problems
from iproofs.schema import SchemaRegistry

HERE = Path(__file__).resolve().parent
SYSTEM = HERE.parent
ROOT = SYSTEM.parents[1]
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")
COMMIT = "c0b901329435f3060a9b98720529ef1d5575ae69"
# requirements.txt at the pin, and the one line ours changes (no file on PyPI has the upstream
# line's hash; certifi 2026.10.19's wheel has PyPI's hash below, read 2026-12-18).
UPSTREAM_REQUIREMENTS_SHA256 = "fe3d744cf0b1cf33aad7ca2efb27121fe7014573e2a824958422b5a8a8449af1"
UPSTREAM_CERTIFI = (
    "certifi==2026.10.19.post1 "
    "--hash=sha256:1324c476b4811eff41a8bc2122cd0bbd4d9c7234c725446d99ab1612b3a7fdd2"
)
PYPI_CERTIFI = (
    "certifi==2026.10.19 "
    "--hash=sha256:42d35340cc5b9ba78e818ddbff0c5b1c2b779de448a340fd1b989f5fa8670e1b"
)


def lock_rows() -> list[list[str]]:
    return [line.split("\t") for line in (SYSTEM / "inputs.lock").read_text().splitlines()
            if line and not line.startswith("#")]  # fmt: skip


def written_inputs(tmp_path: Path) -> Path:
    """/opt/iproofs/inputs.json as the image's last RUN writes it (fake/write_inputs.py)."""
    out = tmp_path / "inputs.json"
    subprocess.run([sys.executable, str(ROOT / "systems/fake/write_inputs.py"),
                    str(SYSTEM / "inputs.lock"), str(out), "flashprove=0.20.0"],
                   check=True)  # fmt: skip
    return out


@pytest.fixture
def adapter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.setenv("IPROOFS_IO", str(tmp_path / "io"))
    monkeypatch.setenv("IPROOFS_INPUTS", str(written_inputs(tmp_path)))
    (tmp_path / "io").mkdir()
    loader = importlib.machinery.SourceFileLoader("flashprove", str(SYSTEM / "entrypoint"))
    spec = importlib.util.spec_from_loader("flashprove", loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def test_dockerfile_rules() -> None:
    """B1 and B2: every FROM by digest, every download in the fetch stage with the lock's
    checksum."""
    lock = (SYSTEM / "inputs.lock").read_text()
    assert dockerfile_problems((SYSTEM / "Dockerfile").read_text(), lock) == []


def test_upstream_pinned_and_checked() -> None:
    """INV-ADAPTER-2: the fetch stage adds the pin and checks it with `git rev-parse HEAD`; B4:
    nothing after the fetch stage edits upstream source; the build stage builds route 5's exact
    programs and build/dry, and checks the Rust programs against upstream's SUMS."""
    dockerfile = (SYSTEM / "Dockerfile").read_text()
    assert f"FlashProve.git#{COMMIT}" in dockerfile
    assert f'test "$(git -C /src rev-parse HEAD)" = {COMMIT}' in dockerfile
    build = dockerfile.split("\nFROM fetch\n", 1)[1]
    assert "patch" not in build
    assert "sed -i" not in build
    assert "python3 start.py build client verifier" in build
    assert "python3 start.py build gpu writer" in build
    assert "make -s build/dry" in build
    assert "make -q build/prove build/write build/dry" in build
    assert '" SUMS ||' in build
    assert "strace=" in build  # STANDARD.md §6.4


def test_requirements_lock_is_upstreams_but_certifi() -> None:
    """Our requirements.txt is upstream's at the pin with the certifi line alone changed."""
    ours = (SYSTEM / "requirements.txt").read_text()
    lines = ours.splitlines(keepends=True)
    changed = [n for n, line in enumerate(lines) if line.startswith("certifi==")]
    assert len(changed) == 1
    assert lines[changed[0]] == PYPI_CERTIFI + "\n"
    lines[changed[0]] = UPSTREAM_CERTIFI + "\n"
    restored = "".join(lines).encode()
    assert hashlib.sha256(restored).hexdigest() == UPSTREAM_REQUIREMENTS_SHA256
    pins = [line for line in ours.splitlines() if line and not line.startswith("#")]
    assert len(pins) == 50
    assert all(" --hash=sha256:" in pin and "==" in pin.split()[0] for pin in pins)


def test_inputs_record_is_the_lock(tmp_path: Path) -> None:
    """B5: inputs.json lists every lock line in order, with the toolchains named."""
    written = json.loads(written_inputs(tmp_path).read_text())
    assert [[i["name"], i["url"], i["digest"]] for i in written["inputs"]] == lock_rows()
    assert written["toolchains"]["flashprove"] == "0.20.0"
    assert lock_rows()[0] == [
        "FlashProve",
        f"https://github.com/anthropics/FlashProve.git#{COMMIT}",
        "sha256:9894b6ad9fa2f422e4932bb94747172bc2b2521d4f0ee6fe22e302328cca970b",
    ]


def run(adapter: ModuleType, sub: str) -> dict[str, Any]:
    io = adapter.host("/io")
    job = {"schema": "adapter-job/1", "contract": "adapter/1", "subcommand": sub, "run_id": "r",
           "workload": {"id": "l1-maverick-p512-o512", "version": 1}}  # fmt: skip
    (io / "job.json").write_text(json.dumps(job))
    adapter.sys.argv = ["entrypoint", sub, "/io/job.json", "/io/out.json"]
    assert adapter.main() == 0
    out: dict[str, Any] = json.loads((io / "out.json").read_text())
    assert REGISTRY.errors("adapter-out/1", out) == []
    return out


def test_info_returns_the_image_inputs(adapter: ModuleType) -> None:
    out = run(adapter, "info")
    assert (out["system"], out["upstream_commit"]) == ("flashprove", COMMIT)
    assert [[i["name"], i["url"], i["digest"]] for i in out["image_inputs"]] == lock_rows()
