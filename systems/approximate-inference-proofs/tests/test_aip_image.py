"""The adapter image on CPU: the Dockerfile rules, the pins, and the paths the adapter calls."""

import ast
import re
from pathlib import Path
from types import ModuleType

import pytest
import yaml
from aip_fixtures import ROOT, SYSTEM, load

from iproofs.provenance import dockerfile_problems

DOCKERFILE = (SYSTEM / "Dockerfile").read_text()
LOCK = (SYSTEM / "inputs.lock").read_text()


@pytest.fixture
def adapter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    return load(tmp_path, monkeypatch)


def test_dockerfile_rules() -> None:
    assert dockerfile_problems(DOCKERFILE, LOCK) == []


def test_every_locked_input_is_fetched_at_its_digest() -> None:
    rows = [ln.split("\t") for ln in LOCK.splitlines() if ln and ln[0] != "#"]
    assert len({url for _, url, _ in rows}) == len(rows) == 11
    assert all(url in DOCKERFILE for _, url, _ in rows)
    assert all(f"--checksum={digest} {url} " in DOCKERFILE for _, url, digest in rows[1:])


def test_one_upstream_commit_everywhere(adapter: ModuleType) -> None:
    pin = adapter.UPSTREAM_COMMIT
    assert re.fullmatch(r"[0-9a-f]{40}", pin)
    assert f"{adapter.NAME}.git#{pin} {'/opt/' + adapter.NAME}\n" in DOCKERFILE
    assert f'test "$(git rev-parse HEAD)" = {pin}' in DOCKERFILE
    assert f"{adapter.NAME}.git#{pin}" in LOCK
    for name in ("system", "claim", "properties"):
        assert yaml.safe_load((SYSTEM / f"{name}.yaml").read_text())["upstream"]["commit"] == pin
    plan = yaml.safe_load((SYSTEM / "plan.yaml").read_text())
    assert plan["identity"]["upstream"]["commit"] == pin
    assert pin in (SYSTEM / "weight_change.py").read_text()


def test_the_image_has_every_file_the_adapter_runs() -> None:
    flat = DOCKERFILE.replace("\\\n", " ")
    copied = re.search(r"COPY (approximate-inference-proofs/entrypoint .*) /opt/adapter/", flat)
    assert copied is not None
    names = {Path(p).name for p in copied[1].split()}
    assert names == {"entrypoint", *(p.name for p in SYSTEM.glob("*.py"))}
    for word in ("strace", "m4", "protobuf-compiler", "python -m venv .venv", "target/avx512"):
        assert word in DOCKERFILE
    assert DOCKERFILE.rstrip().endswith(
        'USER 10001\nENTRYPOINT ["python3", "/opt/adapter/entrypoint"]'
    )


def test_the_adapter_runs_on_the_images_python() -> None:
    """The image has Python 3.11, which upstream's converter asks for; these tests run on
    a newer one.
    Syntax newer than 3.11 is refused here, and `array[float]`, which 3.11 cannot evaluate, is only
    an annotation."""
    assert "# python:3.11-bookworm" in DOCKERFILE
    for path in (SYSTEM / "entrypoint", *SYSTEM.glob("*.py")):
        ast.parse(path.read_text(), feature_version=(3, 11))
    assert "from __future__ import annotations" in (SYSTEM / "weight_change.py").read_text()


def test_the_manifest_and_the_adapter_agree(adapter: ModuleType) -> None:
    system = yaml.safe_load((SYSTEM / "system.yaml").read_text())
    assert (system["name"], system["profile"]) == (adapter.NAME, adapter.PROFILE)
    assert system["workloads"] == adapter.WORKLOADS
    code = "".join(p.read_text() for p in (SYSTEM / "entrypoint", *SYSTEM.glob("*.py")))
    assert [flag for flag in system["forbidden_flags"] if flag in code] == []
    level = yaml.safe_load((ROOT / "levels/L1.yaml").read_text())
    (rung,) = [r for r in level["rungs"] if r["id"] == "gpt-2"]
    assert rung["workloads"][adapter.NAME] == adapter.WORKLOADS[0]
