"""Device use during `prove` (STANDARD.md §4.2 #12): the cgroup's CPU time and anonymous memory
are read on a profile with no GPU as on one with a GPU, anonymous memory at every 20 Hz sample,
and the board's CPU figures recompute from the stored sessions they name."""

import json
import statistics
import time
from pathlib import Path
from typing import Any

import pytest

from fixtures.stored import v1_identities, v1_level
from iproofs.adapter import InProcessRunner
from iproofs.board import build_board
from iproofs.measure import Sampler, select_readers
from iproofs.runner import JobSpec, Runner
from iproofs.schema import SchemaRegistry
from iproofs.validate import resolve

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")
GIB = 2**30


class Cgroup:
    """A job cgroup whose CPU counter moves 2.5 s between two reads and whose anonymous
    memory climbs 1 GiB a sample from 1 GiB, capped at 3 GiB."""

    def __init__(self) -> None:
        self.usage_usec = 0
        self.anon_reads = 0

    def memory_peak(self) -> int | None:
        return None

    def memory_anon(self) -> int | None:
        self.anon_reads += 1
        return min(self.anon_reads, 3) * GIB

    def cpu_usage_usec(self) -> int | None:
        self.usage_usec += 2_500_000
        return self.usage_usec

    def oom_kills(self) -> int | None:
        return 0


def test_a_session_without_a_gpu_records_its_cpu_time_and_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`ci-cpu` (no GPU) read as a hosted job reads its container's cgroup: the prove call's
    CPU time is the counter's rise over the call, 2.5 s, and its anonymous memory peak the
    largest sample, 3 GiB."""
    cgroup = Cgroup()
    (tmp_path / "cgroup").mkdir()
    (tmp_path / "cgroup/cpu.stat").write_text("usage_usec 0\n")
    monkeypatch.setattr("iproofs.measure.ContainerCgroupReader", lambda root: cgroup)
    monkeypatch.setattr("iproofs.runner.select_readers",
                        lambda **kw: select_readers(**{**kw, "hosted": True},
                                                    cgroup_root=tmp_path / "cgroup"))  # fmt: skip
    env = {"IPROOFS_FAKE_UPSTREAM": "64168df9fd0706dfd955b6795fa6f535872dff78",
           "IPROOFS_FAKE_DELAY_S": "0.2"}  # fmt: skip
    containers = InProcessRunner(ROOT / "systems/fake/entrypoint", REGISTRY, env=env)
    runner = Runner(containers, root=ROOT, registry=REGISTRY, image="local/x@sha256:" + "0" * 64)
    spec = JobSpec("fake", "fake-tiny-ci", 1, "ci-cpu", 1, False, str(tmp_path / "r"), "v0.1")
    run = json.loads((runner.run(spec) / "run.json").read_text())
    assert run["status"] == "completed"
    cpu = run["metrics"]["prove_cpu_seconds"]
    assert (cpu["value"], cpu["unit"], cpu["scope"]) == (2.5, "s", "prove.session")
    assert run["metrics"]["prove_host_memory_peak_anon"]["value"] == 3 * GIB


def test_anonymous_memory_is_read_at_every_sample() -> None:
    """§4.2 #12: the sampler reads the cgroup's anonymous memory at each of its samples, with
    no GPU bound, not at every second one."""
    cgroup = Cgroup()
    sampler = Sampler(None, cgroup, target_hz=200.0)
    start = time.monotonic_ns()
    sampler.start()
    time.sleep(0.1)
    summary = sampler.stop(start, time.monotonic_ns())
    assert len(sampler.lateness_ns) >= 2
    assert len(sampler.anon) == len(sampler.lateness_ns) == cgroup.anon_reads
    assert summary.anon_peak_bytes == 3 * GIB


def test_the_device_figures_recompute_from_the_stored_sessions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """v1.0's stored FlashProve sessions, under the level file they ran at: CPU-seconds per
    reply is the mean of
    `prove_cpu_seconds` over the session's requests, mean CPUs busy the mean of
    `prove_cpu_seconds` over `prove_call_seconds`, host memory the mean anonymous peak in GiB,
    each read from the run.json files the board's figure names."""
    v1_identities(monkeypatch, ROOT)
    board: Any = build_board(ROOT, "v1.0", v1_level(ROOT), standard="f" * 40)
    (row,) = [r for rung in board["rungs"] for r in rung["rows"] if r["system"] == "flashprove"]
    device = row["device"]
    runs = [p.partition("#")[0] for p in device["cpu_seconds_per_reply"]["source"]["inputs"]]
    assert len(runs) == 3

    def metric(run: str, name: str) -> float:
        value = resolve(ROOT, f"{run}#/metrics/{name}/value")
        assert isinstance(value, int | float)
        return float(value)

    cpu = [metric(r, "prove_cpu_seconds") for r in runs]
    per_reply = [c / metric(r, "requests_count") for c, r in zip(cpu, runs, strict=True)]
    busy = [c / metric(r, "prove_call_seconds") for c, r in zip(cpu, runs, strict=True)]
    host = [metric(r, "prove_host_memory_peak_anon") / GIB for r in runs]
    assert device["cpu_seconds_per_reply"]["value"] == statistics.mean(per_reply)
    assert device["cpus_busy_mean"]["value"] == statistics.mean(busy)
    assert device["host_memory_peak"]["value"] == statistics.mean(host)
    stats = device["cpu_seconds_per_reply"]["stats"]
    assert (stats["min"], stats["max"]) == (min(per_reply), max(per_reply))
    models = {resolve(ROOT, f"{r.removesuffix('run.json')}manifest.json#/machine/cpu/model")
              for r in runs}  # fmt: skip
    assert device["cpu_model"] == ", ".join(sorted(str(m) for m in models))
