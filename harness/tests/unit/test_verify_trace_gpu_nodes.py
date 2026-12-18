"""C-3: a verify trace that opened a GPU control or render node is a valid record, so §6.4
reads it as a GPU open instead of failing the record's schema."""

import json
from pathlib import Path

import pytest

from iproofs.schema import SchemaRegistry

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")
TRACE = json.loads((ROOT / "schema/verify-trace/examples/valid/docker-traced.json").read_text())


@pytest.mark.parametrize(
    "node", ["/dev/nvidia0", "/dev/nvidiactl", "/dev/nvidia-uvm", "/dev/dri/renderD128"]
)
def test_gpu_nodes_are_valid(node: str) -> None:
    doc = {**TRACE, "gpu_devices_opened": [node], "gpu_visible": True}
    assert REGISTRY.errors("verify-trace/1", doc) == []


def test_other_paths_are_not_gpu_nodes() -> None:
    doc = {**TRACE, "gpu_devices_opened": ["/etc/passwd"], "gpu_visible": True}
    assert REGISTRY.errors("verify-trace/1", doc) != []
