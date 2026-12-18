"""TC-CPU-DETERMINISTIC (STANDARD.md §4.6): same input, same output; distinct CPUs of the GPU
node."""

from hypothesis import given
from hypothesis import strategies as st

from iproofs.provenance import Cpu, Topology, select_cpus


@st.composite
def topologies(draw: st.DrawFn) -> tuple[Topology, int]:
    nodes = draw(st.integers(min_value=1, max_value=3))
    cores = draw(st.integers(min_value=1, max_value=20))
    smt = draw(st.integers(min_value=1, max_value=2))
    ids = draw(st.permutations(range(nodes * cores * smt)))
    cpus = [
        Cpu(ids[(n * cores + c) * smt + t], n, c, n)
        for n in range(nodes)
        for c in range(cores)
        for t in range(smt)
    ]
    return Topology(tuple(sorted(cpus, key=lambda c: c.id))), draw(st.integers(0, nodes - 1))


@given(topologies(), st.integers(1, 24))
def test_select_cpus_deterministic(tn: tuple[Topology, int], n_prover: int) -> None:
    topo, node = tn
    a = select_cpus(topo, node, n_prover)
    assert select_cpus(topo, node, n_prover) == a
    assert len(set(a.prover)) == len(a.prover)
    assert {c.node for c in topo.cpus if c.id in a.prover} == {node}
    assert set(a.prover) <= {c.id for c in topo.cpus}
    on_node = sum(c.node == node for c in topo.cpus)
    assert len(a.prover) == min(n_prover, on_node)  # a short node gives what it has (PC-CPU-NUMA)
