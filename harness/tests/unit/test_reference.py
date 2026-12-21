from pathlib import Path

import pytest

from iproofs.errors import IProofsError
from iproofs.model import ProverProfile, VerifierProfile, load_reference
from iproofs.schema import SchemaRegistry

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")


def test_reference_valid() -> None:
    """TC-REF-VALID: the committed v0.1 file loads with its prover and verifier profiles."""
    ref = load_reference("v0.1", ROOT, REGISTRY)
    prover = ref.profiles["prover-h200"]
    verifier = ref.profiles["verifier-cpu"]
    assert isinstance(prover, ProverProfile)
    assert isinstance(verifier, VerifierProfile)
    assert prover.gpu is not None
    assert prover.gpu.count == 1
    assert prover.cpu.logical_cpus_on_gpu_numa_node == 24
    assert verifier.cpu.logical_cpus == 8
    assert verifier.emulation.allowed_on == (
        "prover-h200", "prover-h200-hosted", "prover-h100", "prover-h100-hosted"
    )  # fmt: skip


def test_reference_placeholders_are_visible() -> None:
    """The drivers are unpinned and say so."""
    ref = load_reference("v0.1", ROOT, REGISTRY)
    for pid in ("prover-h100", "prover-h200", "prover-h200-hosted"):
        assert ref.profiles[pid].driver == "unpinned"  # type: ignore[union-attr]


def test_reference_ci_profile_has_no_gpu() -> None:
    ci = load_reference("ci", ROOT, REGISTRY).profiles["ci-cpu"]
    assert isinstance(ci, ProverProfile)
    assert ci.gpu is None


def test_reference_unknown_release() -> None:
    with pytest.raises(IProofsError, match="no reference file"):
        load_reference("v9.9", ROOT, REGISTRY)


@pytest.mark.parametrize("release", ["v1.0", "v1.1"])
def test_the_eight_gpu_prover_profile_loads(release: str) -> None:
    """§4.6: prover-h200x8-hosted, FlashProve 2's host: 8 H200, at least 15 CPUs on each bound
    GPU's node and 180 in all, 1,741 GiB (upstream's MemTotal of 1.7 TiB, 1.7 x 1,024 rounded
    up) and 4,000 GiB of disk."""
    found = load_reference(release, ROOT, REGISTRY).profiles["prover-h200x8-hosted"]
    assert isinstance(found, ProverProfile)
    assert found.gpu is not None
    assert (found.gpu.model, found.gpu.count) == ("NVIDIA H200", 8)
    assert (found.cpu.logical_cpus_on_gpu_numa_node, found.cpu.logical_cpus_total_min) == (15, 180)
    assert found.host_memory_gib_min == 1741 >= 1.7 * 1024
    assert found.disk.free_gib_min == 4000


def test_a_prover_profiles_gpu_count_is_the_one_its_id_names(tmp_path: Path) -> None:
    """A count above 1 without x<count> in the id, or an id naming another count, is refused
    (docs/runbooks/hf-job.sh binds the GPUs its id names)."""
    text = (ROOT / "reference/v1.0.yaml").read_text()
    (tmp_path / "reference").mkdir()
    for old, new in (("prover-h200x8-hosted:", "prover-h200-many-hosted:"),
                     ("prover-h200x8-hosted:", "prover-h200x4-hosted:")):  # fmt: skip
        assert old in text
        (tmp_path / "reference/v1.0.yaml").write_text(text.replace(old, new, 1))
        with pytest.raises(IProofsError, match="x<count>"):
            load_reference("v1.0", tmp_path, REGISTRY)
