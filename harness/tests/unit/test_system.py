from pathlib import Path

import pytest

from iproofs.model import ReferenceWorkload, System, load
from iproofs.schema import SchemaRegistry

ROOT = Path(__file__).resolve().parents[3]
EXAMPLES = ROOT / "schema/system/examples/valid"


@pytest.fixture(scope="module")
def registry() -> SchemaRegistry:
    return SchemaRegistry.from_tree(ROOT / "schema")


def system(name: str, registry: SchemaRegistry) -> System:
    loaded = load(EXAMPLES / f"{name}.yaml", registry)
    assert isinstance(loaded, System)
    return loaded


def test_reference_workloads_are_objects(registry: SchemaRegistry) -> None:
    ref = system("ref-serve-shape", registry)
    assert isinstance(ref.workloads[0], ReferenceWorkload)
    want = ("--tensor-parallel-size", "1", "--max-model-len", "4608", "--max-num-seqs", "1")
    assert ref.workloads[0].engine_args == want
    assert (ref.workloads[0].load_point, ref.workloads[0].gpus) == ("matched", 1)
    assert ref.workload_ids() == ("sash-l31-8b-c4096", "sash-l31-8b-c4096", "l1-l31-8b-p512-o512")
    assert system("fake", registry).workload_ids() == ("fake-tiny-ci",)
