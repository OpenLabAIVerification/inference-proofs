"""zkvm-inference-8b's image on CPU: the Dockerfile rules, the pins, and `info`, in process."""

from pathlib import Path
from types import ModuleType

import pytest
import yaml
from zkvm8b_fixtures import SYSTEM, load, run_step

from iproofs.provenance import dockerfile_problems

COMMIT = "9737e4b6e1294e170d3ed1a86b4f66b3570e9397"


@pytest.fixture
def adapter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    return load(tmp_path, monkeypatch)


def test_dockerfile_rules() -> None:
    lock = (SYSTEM / "inputs.lock").read_text()
    assert dockerfile_problems((SYSTEM / "Dockerfile").read_text(), lock) == []


def test_upstream_pinned_and_checked() -> None:
    """INV-ADAPTER-2: the fetch stage adds the pin and checks it with `git rev-parse HEAD`;
    B4: nothing after the fetch stage edits upstream source; the recorded programs are checked by
    upstream's own script, the whole request's guest is the recorded file, and the built command
    must print the recorded program's line (scripts/m20-gpu.sh L258-L269 at the pin)."""
    dockerfile = (SYSTEM / "Dockerfile").read_text()
    assert f"zkvm-inference.git#{COMMIT}" in dockerfile
    assert f'test "$(git -C /src rev-parse HEAD)" = {COMMIT}' in dockerfile
    build = dockerfile.split("FROM fetch", 1)[1]
    assert "patch" not in build
    assert "sed -i" not in build
    assert "scripts/place-programs.sh --check" in build
    assert "SP1_SKIP_PROGRAM_BUILD=true CARD_ARCH=sm_90" in build
    assert "--features card,cuda" in build
    # S1: two builds of the same source, the build's checks below run with the x86-64-v3 one
    assert build.count('RUSTFLAGS="-C target-cpu=x86-64-v3"') == 1
    assert build.count('RUSTFLAGS="-C target-cpu=x86-64-v4"') == 1
    # the v4 build names its target: RUSTFLAGS then miss the build scripts, which run on the runner
    assert "--features card,cuda --target x86_64-unknown-linux-gnu )" in build
    assert (
        "cp crates/tensor-host/target/x86_64-unknown-linux-gnu/release/tensor "
        "/usr/local/bin/tensor-v4"
    ) in build
    v4 = build.index('x86-64-v4"')
    assert build.index("/usr/local/bin/tensor model-program") > v4
    assert "/usr/local/bin/tensor-v4 model-program" not in build
    place = "cp programs/tensor-model-guest crates/tensor-model-guest/target/elf-compilation/"
    assert place in build
    assert "/usr/local/bin/tensor model-program > /opt/zkvm-inference/model-program.txt" in build
    assert 'grep -q "^RESULT model_program bytes=$(sed -n' in build
    assert "tensor-model-verify program" in build
    assert "strace=" in dockerfile  # STANDARD.md §6.4


def test_the_image_holds_the_description_and_converter_the_adapter_names(
    adapter: ModuleType,
) -> None:
    """The build checks the SHA-256 of the description the adapter hands every `tensor` call and
    `tensor-model-verify` (INTEGRATION.md L190-L215 at the pin), keeps /src, where the adapter
    reads it, and the converter's folder with its Llama 3 calibration; the converter's Python
    imports upstream's Llama 3 converter."""
    build = (SYSTEM / "Dockerfile").read_text().split("FROM fetch", 1)[1]
    name = Path(adapter.DESCRIPTION).name
    assert adapter.DESCRIPTIONS == "/src/descriptions"
    assert Path(adapter.DESCRIPTION).parent.as_posix() == adapter.DESCRIPTIONS
    assert f"test \"$(sha256sum descriptions/{name} | cut -d' ' -f1)\"" in build
    assert f"= {adapter.DESCRIPTION_SHA256}" in build
    assert "WORKDIR /src" in build
    assert "rm -rf /src" not in build
    assert "cp -r convert /opt/zkvm-inference/convert" in build
    assert adapter.CALIBRATION.startswith(adapter.CONVERT + "/calibration/")
    assert "intgpt2.llama3.convert" in build


def test_one_pin_everywhere(adapter: ModuleType) -> None:
    system = yaml.safe_load((SYSTEM / "system.yaml").read_text())
    claim = yaml.safe_load((SYSTEM / "claim.yaml").read_text())
    properties = yaml.safe_load((SYSTEM / "properties.yaml").read_text())
    lock = (SYSTEM / "inputs.lock").read_text()
    assert system["upstream"]["commit"] == claim["upstream"]["commit"] == COMMIT
    assert properties["upstream"]["commit"] == adapter.UPSTREAM_COMMIT == COMMIT
    assert f"zkvm-inference.git#{COMMIT}" in lock
    assert set(system["forbidden_flags"]) == set(claim["forbidden_flags"])
    assert system["workloads"] == adapter.WORKLOADS


def test_info(adapter: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IPROOFS_ADAPTER_COMMIT", "a" * 40)
    monkeypatch.setenv("IPROOFS_ADAPTER_DIRTY", "false")
    out = run_step(adapter, "info")
    assert (out["system"], out["upstream_commit"]) == ("zkvm-inference-8b", COMMIT)
    assert out["workloads"] == ["l1-l31-8b-p512-o512"]
    assert out["profile"] == "prover-h200-hosted"
    assert out["optional_subcommands"] == ["perturb"]
    assert (out["adapter_commit"], out["adapter_dirty"]) == ("a" * 40, False)
    names = [i["name"] for i in out["image_inputs"]]
    assert names == ["zkvm-inference", "rust-1.99.0", "succinct-rust-1.96.0-64bit-v3",
                     "protoc-29.4", "sp1-gpu-server-6.10.0", "numpy-2.5.5",
                     "safetensors-0.8.0"]  # fmt: skip
