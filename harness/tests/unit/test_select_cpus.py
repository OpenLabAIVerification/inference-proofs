"""CPU and memory selection (STANDARD.md §4.6): TC-CPU-2SOCKET-SMT, TC-CPU-SMALL-NODE,
TC-CPU-SMT-OFF."""

from pathlib import Path

import pytest

from iproofs.errors import IProofsError
from iproofs.provenance import (
    Cpu,
    Host,
    Topology,
    machine_record,
    read_topology,
    select_cpus,
)

ROOT = Path(__file__).resolve().parents[3]


def two_sockets(smt: bool = True, cores: int = 24) -> Topology:
    """Linux numbering: first threads of socket 0 then socket 1, then their SMT siblings."""
    cpus = [Cpu(s * cores + c, s, c, s) for s in (0, 1) for c in range(cores)]
    if smt:
        cpus += [Cpu(2 * cores + s * cores + c, s, c, s) for s in (0, 1) for c in range(cores)]
    return Topology(tuple(cpus))


def test_select_cpus_two_sockets_smt() -> None:
    """TC-CPU-2SOCKET-SMT: GPU on node 1; one prover CPU per physical core of node 1, and no
    verifier CPU on a host holding a GPU (§6.4)."""
    b = select_cpus(two_sockets(), gpu_numa_node=1, n_prover=24)
    assert b.prover == tuple(range(24, 48))
    assert b.mems == (1,)
    assert select_cpus(two_sockets(), gpu_numa_node=1, n_prover=30).prover == (
        *range(24, 48), *range(72, 78)
    )  # node 1's SMT siblings follow its cores  # fmt: skip


def test_select_cpus_small_node() -> None:
    """TC-CPU-SMALL-NODE: a node with 16 logical CPUs gives the prover its 16 (PC-CPU-NUMA
    records the shortfall)."""
    b = select_cpus(two_sockets(cores=8), gpu_numa_node=0, n_prover=24)
    assert b.prover == (*range(8), *range(16, 24))


def test_select_cpus_smt_off() -> None:
    """TC-CPU-SMT-OFF: no siblings; the second pass is empty and the result is the same."""
    b = select_cpus(two_sockets(smt=False), gpu_numa_node=0, n_prover=24)
    assert b.prover == tuple(range(24))
    assert select_cpus(two_sockets(smt=False), gpu_numa_node=0, n_prover=24) == b


def test_select_cpus_no_cpu_on_the_gpu_node() -> None:
    topo = Topology(tuple(Cpu(i, 0, i, 0) for i in range(4)))
    with pytest.raises(IProofsError, match="no CPU on GPU NUMA node 1"):
        select_cpus(topo, gpu_numa_node=1, n_prover=2)


def test_select_cpus_from_the_fixture_host_and_into_the_record() -> None:
    topo = read_topology(ROOT / "harness/tests/fixtures/host")
    assert [(c.id, c.package, c.core, c.node) for c in topo.cpus] == [
        (0, 0, 0, 0), (1, 0, 1, 0), (2, 1, 0, 1), (3, 1, 1, 1)
    ]  # fmt: skip
    b = select_cpus(topo, gpu_numa_node=1, n_prover=2)
    assert (b.prover, b.mems) == ((2, 3), (1,))
    host = Host(ROOT / "harness/tests/fixtures/host", run=lambda argv: None, nvml=lambda i: None,
                dev_of=lambda p: (259, 0))  # fmt: skip
    record = machine_record(host, results=ROOT, gpu_index=None, cpus={"prover": b.prover},
                            mems=b.mems, provider="p")  # fmt: skip
    cpu, numa = record["cpu"], record["numa"]
    assert isinstance(cpu, dict)
    assert isinstance(numa, dict)
    assert (cpu["bound_prover"], cpu["bound_verifier"]) == ([2, 3], [])
    assert "bound_verifier_single" not in cpu
    assert numa["bound_mems"] == [1]
