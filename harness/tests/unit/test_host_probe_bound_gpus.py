"""docs/runbooks/host-probe.py: a profile of several GPUs is judged on every GPU a job binds
(the first `gpu_count` by index, STANDARD.md §4.6), and the hostname scrub leaves the report's own
keys and other words alone."""

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

ROOT = Path(__file__).resolve().parents[3]


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "host_probe", ROOT / "docs/runbooks/host-probe.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PROBE = _load()


def device(index: int, *, memory: int = 143771, busy: int = 0) -> dict[str, Any]:
    return {"index": index, "name": "NVIDIA H200", "memory_total_mib": memory,
            "compute_processes": busy, "numa_node": 0, "driver_version": "580.95.05"}  # fmt: skip


def rows(devices: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    report = {"gpus": {"devices": devices, "count": len(devices)},
              "numa": {"allowed_cpus_per_node": {"0": 48, "1": 48}}}  # fmt: skip
    found = PROBE.requirements(report, PROBE.PROFILES["serving-h200x4-hosted"])
    return {r["id"]: r for r in found}


def test_every_bound_gpu_is_checked() -> None:
    idle = [device(i) for i in range(4)] + [device(4, busy=2)]  # GPU 4 is not bound
    assert rows(idle)["gpu_idle"]["status"] == "pass"
    assert rows(idle)["gpu_memory_mib"]["status"] == "pass"
    busy = [device(0), device(1), device(2, busy=1), device(3)]
    assert rows(busy)["gpu_idle"]["status"] == "fail"
    small = [device(0), device(1), device(2), device(3, memory=81559)]
    assert (rows(small)["gpu_memory_mib"]["status"], rows(small)["gpu_memory_mib"]["found"]) == (
        "fail", 81559)  # fmt: skip


def test_scrub_keeps_keys_and_other_words() -> None:
    """A short hostname inside a key or a word stays; the hostname as a value or a path part
    goes."""
    doc = {"gpus": {"count": 1}, "gpu": "gpu", "path": "/srv/gpu/work", "name": "gpus-x"}
    out = json.loads(json.dumps(PROBE.scrub_values(doc, "gpu")))
    assert out == {"gpus": {"count": 1}, "gpu": "<redacted>", "path": "/srv/<redacted>/work",
                   "name": "gpus-x"}  # fmt: skip
