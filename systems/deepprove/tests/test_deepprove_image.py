"""DeepProve adapter image on CPU: the Dockerfile rules and `info`/`setup`, in process."""

import hashlib
import re
from pathlib import Path
from types import ModuleType

import pytest
import yaml
from deepprove_fixtures import ROOT, SYSTEM, load, run_step

from iproofs.provenance import dockerfile_problems
from iproofs.schema import SchemaRegistry

COMMIT = "f79de4324971855517f98f1bad96be33ed87d058"
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")


@pytest.fixture
def adapter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    return load(tmp_path, monkeypatch)


def test_dockerfile_rules() -> None:
    lock = (SYSTEM / "inputs.lock").read_text()
    assert dockerfile_problems((SYSTEM / "Dockerfile").read_text(), lock) == []


def test_upstream_pinned_and_checked() -> None:
    """INV-ADAPTER-2: the fetch stage adds the pin and checks it with `git rev-parse HEAD`;
    B4: nothing after the fetch stage edits upstream source."""
    dockerfile = (SYSTEM / "Dockerfile").read_text()
    assert f"deep-prove.git#{COMMIT}" in dockerfile
    assert f'test "$(git -C /src rev-parse HEAD)" = {COMMIT}' in dockerfile
    build = dockerfile.split("FROM fetch", 1)[1]
    assert "patch" not in build
    assert "sed " not in build
    assert "strace=" in dockerfile  # STANDARD.md §6.4


def test_worker_on_gpu_verifier_on_cpu() -> None:
    """The worker is built with upstream's `cuda` feature and the cli with default features, in
    separate cargo calls from one checkout (Cargo unifies features within one call); the CUDA
    build gets the CUDARC_CUDA_VERSION upstream's CI sets (cudarc's bindings at CUDA 13.0) and
    ec-gpu kernels for the H200 (sm_90); the base is CUDA 13.0 devel, pinned by digest (B1,
    checked above), the bindings' version, where upstream's README asks for 12.x."""
    dockerfile = (SYSTEM / "Dockerfile").read_text()
    build = dockerfile.split("FROM fetch", 1)[1]
    calls = [c for c in re.split(r"&&|RUN", build.replace("\\\n", " ")) if "cargo build" in c]
    worker = [c for c in calls if "--bin deep-prove-worker" in c]
    cli = [c for c in calls if "--bin deep-prove-cli" in c]
    assert (len(worker), len(cli)) == (1, 1)
    assert worker != cli
    assert "--features cuda" in worker[0]
    assert "--features" not in cli[0]
    assert all("--locked" in c and "--offline" in c for c in calls)
    assert "CUDARC_CUDA_VERSION=13000" in worker[0]
    assert "code=sm_90" in worker[0]
    assert "! readelf -d /usr/local/bin/deep-prove-cli | grep -q libcuda" in build
    base = re.search(r"^FROM (\S+) AS fetch$", dockerfile, re.M)
    assert base is not None
    assert base[1].startswith("docker.io/nvidia/cuda@sha256:")


def test_profile_is_a_gpu_prover(adapter: ModuleType) -> None:
    """system.yaml and `info` name the same profile: one priced H200 in reference/v1.0.yaml."""
    system = yaml.safe_load((SYSTEM / "system.yaml").read_text())
    profiles = yaml.safe_load((ROOT / "reference" / "v1.0.yaml").read_text())["profiles"]
    assert system["profile"] == adapter.PROFILE == "prover-h200-hosted"
    profile = profiles[adapter.PROFILE]
    assert (profile["kind"], profile["gpu"]["count"]) == ("prover", 1)
    assert profile["gpu"]["model"] == "NVIDIA H200"


def test_ceremony_file_pinned_where_setup_reads_it(adapter: ModuleType) -> None:
    """The image holds the ptau at the path and name setup is given, fetched at the lock's
    sha256 and checked at build against the BLAKE2b-512 upstream checks at setup; the image
    carries weight_change.py and mutate_reply.py beside the entrypoint, which perturb and
    mutate_reply load."""
    dockerfile = (SYSTEM / "Dockerfile").read_text()
    lock = {
        line.split("\t")[0]: line.split("\t")[1:]
        for line in (SYSTEM / "inputs.lock").read_text().splitlines()
        if not line.startswith("#")
    }
    url, sha = lock["ppot-0080-20"]
    assert (url, sha) == (adapter.PTAU_URL, adapter.PTAU_SHA256)
    assert f"ADD --checksum={sha} {url} {adapter.PTAU}" in dockerfile
    assert f"= {adapter.PTAU_B2} \\" in dockerfile
    assert adapter.PTAU.rsplit("/", 1)[1] == adapter.PTAU_NAME
    assert (
        "COPY deepprove/entrypoint deepprove/weight_change.py deepprove/mutate_reply.py "
        "/opt/deepprove/"
    ) in dockerfile


def test_info_and_setup(adapter: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IPROOFS_ADAPTER_COMMIT", "a" * 40)
    monkeypatch.setenv("IPROOFS_ADAPTER_DIRTY", "false")
    out = run_step(adapter, "info")
    assert (out["system"], out["upstream_commit"]) == ("deepprove", COMMIT)
    assert out["workloads"] == ["l1-gpt2-p512-o512"]
    assert out["optional_subcommands"] == ["perturb", "mutate_reply"]
    mutate = (SYSTEM / "mutate_reply.py").read_bytes()
    assert out["mutate_reply_digest"] == "sha256:" + hashlib.sha256(mutate).hexdigest()
    assert (out["adapter_commit"], out["adapter_dirty"]) == ("a" * 40, False)
    assert [i["name"] for i in out["image_inputs"]] == [
        "deep-prove", "rust-nightly-2026-01-27", "ppot-0080-20"]  # fmt: skip
    assert run_step(adapter, "setup")["ready"] is True
