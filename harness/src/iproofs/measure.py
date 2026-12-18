"""Clock events, container-call timing, release watcher, sampling, proof sizes (STANDARD.md §4.2).

INV-ARCH-4: durations are read here, from the monotonic clock only (§4.2, C-1).
"""

import contextlib
import ctypes
import ctypes.util
import hashlib
import itertools
import math
import os
import posixpath
import queue
import re
import select
import signal
import stat
import struct
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import IO, Literal, Protocol

from iproofs.derive import span_seconds
from iproofs.errors import ErrorKind, IProofsError

KILL_WAIT_S = 30  # after a time limit (§10.2): wait for the killed container to exit

__all__ = [
    "LOG_HEAD_BYTES",
    "LOG_TAIL_BYTES",
    "CallTiming",
    "Capture",
    "CgroupReader",
    "CgroupSlice",
    "ContainerCgroupReader",
    "EventLog",
    "GpuBackend",
    "GpuSample",
    "NullCgroupReader",
    "NvmlBackend",
    "Release",
    "ReleaseWatcher",
    "Sampler",
    "SamplerSummary",
    "SelfTestCheck",
    "SliceCgroupReader",
    "StepResources",
    "check_gpu_free",
    "drain",
    "gpu_backend",
    "job_hash",
    "join_all",
    "kill_group",
    "nvml_available",
    "parse_strace",
    "pin_harness_cpu",
    "reduce_strace",
    "select_readers",
    "span_seconds",
    "st_cgroup",
    "st_cgroup_hosted",
    "st_clock",
    "st_jitter",
    "st_nvml",
    "st_oom",
    "st_sampler",
    "st_watch",
    "stop_stale_holds",
    "summarize",
    "timed_call",
]


@dataclass(frozen=True, slots=True)
class CallTiming:
    start_ns: int  # read after `docker create` returned, before `docker start` is spawned
    end_ns: int  # read after the `docker start --attach` process is reaped
    exit_code: int
    container_id: str  # T-3: kept in memory only; never logged or written
    stdout: str
    stderr: str


# ---------------------------------------------------------------- resource readers (§4.2 #12)


class CgroupReader(Protocol):
    """§4.2 #12 cgroup accounting; a reading is None where the host cannot take it."""

    def memory_peak(self) -> int | None: ...
    def memory_anon(self) -> int | None: ...
    def cpu_usage_usec(self) -> int | None: ...
    def oom_kills(self) -> int | None: ...


class NullCgroupReader:
    """No cgroup v2 slice (non-Linux hosts, hosted CI, fake system
    only). Every reading is None, so host-memory and CPU metrics are null, `not_applicable`."""

    def memory_peak(self) -> int | None:
        return None

    def memory_anon(self) -> int | None:
        return None

    def cpu_usage_usec(self) -> int | None:
        return None

    def oom_kills(self) -> int | None:
        return None


@dataclass(frozen=True, slots=True)
class StepResources:
    """What the GPU sampler and the cgroup reader saw over one call; None where nothing was
    read. The runner turns each field into its labelled metric (§12)."""

    gpu_memory_peak_mib: float | None = None
    gpu_util_mean_pct: float | None = None
    gpu_util_p95_pct: float | None = None
    gpu_energy_j: float | None = None
    host_memory_peak_kernel: int | None = None
    host_memory_peak_anon: int | None = None
    cpu_seconds: float | None = None
    degraded: bool = False  # S-5: the GPU readings had gaps over 5 % of the call, or none


def nvml_available() -> bool:
    try:
        import pynvml  # noqa: PLC0415 (optional extra, INV-ARCH-6)

        pynvml.nvmlInit()
    except Exception:
        return False
    with contextlib.suppress(Exception):  # the init answered; a failed shutdown changes nothing
        pynvml.nvmlShutdown()
    return True


def select_readers(
    *,
    gpu_profile: bool,
    hosted: bool = False,
    nvml: Callable[[], bool] = nvml_available,
    cgroup_root: Path = Path("/sys/fs/cgroup"),
) -> CgroupReader:
    """Hosted execution reads its own container's cgroup on every profile, with a GPU or
    without one (§4.2 #12, §4.6). Null readers only for a local profile without a GPU
    (`ci-cpu`). A GPU profile never falls back to them: without NVML it is an `environment`
    failure before any timed step."""
    if gpu_profile and not nvml():
        raise IProofsError(
            ErrorKind.ENVIRONMENT,
            "the profile needs a GPU but NVML is unavailable on this host (§4.2 #12)",
        )
    if hosted:
        if not (cgroup_root / "cpu.stat").is_file():
            raise IProofsError(ErrorKind.ENVIRONMENT, f"no cgroup v2 counters at {cgroup_root}")
        return ContainerCgroupReader(cgroup_root)
    if not gpu_profile:
        return NullCgroupReader()
    raise IProofsError(
        ErrorKind.ENVIRONMENT,
        "GPU and cgroup sampling are not implemented yet (issues #114, #115)",
    )


class SliceCgroupReader:
    """§4.2 #12 cgroup accounting: counters of a harness-owned parent slice (cgroup v2),
    which outlive the container's own cgroup."""

    def __init__(self, slice_path: Path) -> None:
        self.path = slice_path

    def _int(self, name: str) -> int:
        return int((self.path / name).read_text().strip())

    def _field(self, name: str, key: str) -> int:
        for line in (self.path / name).read_text().splitlines():
            k, _, v = line.partition(" ")
            if k == key:
                return int(v)
        raise IProofsError(ErrorKind.ENVIRONMENT, f"{name} of {self.path.name} has no {key}")

    def memory_peak(self) -> int:
        return self._int("memory.peak")

    def memory_anon(self) -> int:
        return self._field("memory.stat", "anon")

    def cpu_usage_usec(self) -> int:
        return self._field("cpu.stat", "usage_usec")

    def oom_kills(self) -> int:
        return self._field("memory.events", "oom_kill")


class ContainerCgroupReader(SliceCgroupReader):
    """Hosted execution: the counters of the container the harness runs in. The CPU time and
    OOM kills are read as differences over a call and `anon` is sampled during it; the kernel
    peak is the container's since it started, so it is not a step's and is not read."""

    def memory_peak(self) -> int | None:  # type: ignore[override]
        return None


def job_hash(run_id: str) -> str:
    """G-1: the first 12 hex digits of sha256 of the run id."""
    return hashlib.sha256(run_id.encode()).hexdigest()[:12]


class CgroupSlice:
    """G-1 to G-4 for one step: a placeholder scope keeps `iproofs-<hash>-<step>.slice` alive,
    the container is created with `--cgroup-parent` set to it, and the slice's counters are
    read before and after the call. `run` and `popen` are replaced in tests."""

    def __init__(
        self,
        run_id: str,
        step: str,
        *,
        cgroup_root: Path = Path("/sys/fs/cgroup"),
        run: Callable[[list[str]], str] | None = None,
        popen: Callable[[list[str]], object] | None = None,
    ) -> None:
        self.name = f"iproofs-{job_hash(run_id)}-{step}.slice"
        self.unit = f"iproofs-{job_hash(run_id)}-{step}-hold"
        self.root = cgroup_root
        self.run = run or _systemctl
        self.popen = popen or (lambda argv: subprocess.Popen(argv, stdout=subprocess.DEVNULL))
        self.hold: object = None  # the systemd-run process, reaped in finish
        self.reader: SliceCgroupReader | None = None
        self.baseline_bytes = 0
        self.cpu_baseline_usec = 0
        self.oom_baseline = 0

    def start(self) -> SliceCgroupReader:
        """G-1 and G-3: create the slice, then read its baseline. G-7: no slice or no
        `memory.peak` is an environment failure, before any timed step."""
        self.hold = self.popen(["systemd-run", "--scope", f"--slice={self.name}",
                                f"--unit={self.unit}", "sleep", "infinity"])  # fmt: skip
        deadline = time.monotonic() + SLICE_WAIT_S
        while True:  # systemd-run registers the scope after it was spawned
            group = self.run(["systemctl", "show", "-p", "ControlGroup", "--value", self.name])
            path = self.root / group.strip().lstrip("/")
            if group.strip() and (path / "memory.peak").is_file():
                break
            if time.monotonic() >= deadline or _exited(self.hold):
                self._release_hold()
                raise IProofsError(
                    ErrorKind.ENVIRONMENT,
                    f"cgroup slice {self.name} or its memory.peak is missing (PC-CGROUP, G-7)",
                )
            time.sleep(0.05)
        self.reader = SliceCgroupReader(path)
        self.baseline_bytes = self.reader.memory_peak()
        self.cpu_baseline_usec = self.reader.cpu_usage_usec()
        self.oom_baseline = self.reader.oom_kills()
        return self.reader

    def finish(self) -> tuple[int, float]:
        """G-4 and G-6: (`host_memory_peak_kernel` bytes, `cpu_seconds`) after the call; an OOM
        kill in the slice during the call is a `resource` failure whatever the exit code."""
        assert self.reader is not None
        try:
            peak = self.reader.memory_peak()
            cpu = (self.reader.cpu_usage_usec() - self.cpu_baseline_usec) / 1e6
            oom = self.reader.oom_kills() - self.oom_baseline
        finally:
            self._release_hold()
        if oom > 0:
            raise IProofsError(ErrorKind.RESOURCE, f"{oom} OOM kill(s) in {self.name} (G-6)")
        return peak, cpu

    def _release_hold(self) -> None:
        """Stop the placeholder scope and reap its systemd-run process."""
        self.run(["systemctl", "stop", f"{self.unit}.scope"])
        if isinstance(self.hold, subprocess.Popen):
            try:
                self.hold.wait(timeout=SLICE_WAIT_S)
            except subprocess.TimeoutExpired:
                self.hold.kill()
                self.hold.wait()


SLICE_WAIT_S = 2.0  # how long a new slice may take to appear, and its hold to exit


def _exited(hold: object) -> bool:
    return isinstance(hold, subprocess.Popen) and hold.poll() is not None


def stop_stale_holds(run: Callable[[list[str]], str] | None = None) -> list[str]:
    """Placeholder scopes a crashed runner left behind; stopped before conformance."""
    run = run or _systemctl
    listing = run(["systemctl", "list-units", "--plain", "--no-legend", "iproofs-*-hold.scope"])
    units = [line.split()[0] for line in listing.splitlines() if line.strip()]
    for unit in units:
        run(["systemctl", "stop", unit])
    return units


def _systemctl(argv: list[str]) -> str:
    done = subprocess.run(argv, capture_output=True, text=True, check=False)
    return done.stdout


# ---------------------------------------------------------------- GPU sampler (§4.2 #12)

GAP_NS = 150_000_000  # S-5: a gap is an interval between samples above 150 ms
MAX_SAMPLE_ERRORS = 10  # failed reads in a row after which the sampler stops
DEGRADED_FRACTION = 0.05  # S-5: degraded when gaps cover more than 5 % of the call


class GpuBackend(Protocol):
    """What the sampler reads from the bound GPU (NVML on a host, a fake in tests)."""

    def memory_used_mib(self) -> float: ...
    def util_pct(self) -> int: ...
    def energy_mj(self) -> int | None: ...  # None where the device does not support it (S-6)
    def compute_processes(self) -> int: ...


def gpu_backend(gpu: int | Sequence[int]) -> GpuBackend:
    """One GPU's NVML backend, or the bound GPUs of a serving job read as one (`ManyGpus`)."""
    if isinstance(gpu, int):
        return NvmlBackend(gpu)
    return NvmlBackend(gpu[0]) if len(gpu) == 1 else ManyGpus([NvmlBackend(i) for i in gpu])


class NvmlBackend:
    """`nvidia-ml-py` (the `[gpu]` extra), imported lazily (INV-ARCH-6), bound to one GPU."""

    def __init__(self, index: int) -> None:
        import pynvml  # noqa: PLC0415

        pynvml.nvmlInit()
        self.nvml = pynvml
        self.handle = pynvml.nvmlDeviceGetHandleByIndex(index)

    def memory_used_mib(self) -> float:
        return float(self.nvml.nvmlDeviceGetMemoryInfo(self.handle).used) / (1024 * 1024)

    def util_pct(self) -> int:
        return int(self.nvml.nvmlDeviceGetUtilizationRates(self.handle).gpu)

    def energy_mj(self) -> int | None:
        try:
            return int(self.nvml.nvmlDeviceGetTotalEnergyConsumption(self.handle))
        except self.nvml.NVMLError:  # not supported, or a failed read: no energy (S-6)
            return None

    def compute_processes(self) -> int:
        return len(self.nvml.nvmlDeviceGetComputeRunningProcesses(self.handle))


class ManyGpus:
    """The bound GPUs of a serving job read as one: memory
    the maximum over the GPUs, utilisation the mean over them at each sample (so `_util_mean`
    and `_p95` are over samples of that mean), energy the sum, compute processes the sum."""

    def __init__(self, backends: Sequence[GpuBackend]) -> None:
        self.backends = list(backends)

    def memory_used_mib(self) -> float:
        return max(b.memory_used_mib() for b in self.backends)

    def util_pct(self) -> int:
        return round(sum(b.util_pct() for b in self.backends) / len(self.backends))

    def energy_mj(self) -> int | None:
        values = [b.energy_mj() for b in self.backends]
        return None if any(v is None for v in values) else sum(v for v in values if v is not None)

    def compute_processes(self) -> int:
        return sum(b.compute_processes() for b in self.backends)


@dataclass(frozen=True, slots=True)
class GpuSample:
    mono_ns: int
    memory_used_mib: float
    util_gpu_pct: int
    energy_mj: int | None = None


@dataclass(frozen=True, slots=True)
class SamplerSummary:
    """§4.2 #12 GPU sampler; GPU fields are None when the call has no GPU (S-8)."""

    samples: int
    target_hz: float
    achieved_hz: float
    gaps_over_150ms: int
    gap_fraction: float
    max_gap_ms: float
    degraded: bool
    memory_peak_mib: float | None
    memory_baseline_mib: float | None
    util_mean_pct: float | None
    util_p95_pct: float | None
    energy_j: float | None
    anon_peak_bytes: int | None


def summarize(
    samples: Sequence[GpuSample],
    start_ns: int,
    end_ns: int,
    *,
    target_hz: float,
    baseline_mib: float | None,
    energy: tuple[int | None, int | None] = (None, None),
    anon: Sequence[int] = (),
) -> SamplerSummary:
    """S-1 window, S-4 peak, baseline and time-weighted mean, p95 by nearest rank, S-5 gaps."""
    inside = sorted(
        (s for s in samples if start_ns <= s.mono_ns <= end_ns), key=lambda s: s.mono_ns
    )
    duration = max(end_ns - start_ns, 1)
    stamps = [start_ns, *(s.mono_ns for s in inside), end_ns]
    gaps = [b - a for a, b in itertools.pairwise(stamps) if b - a > GAP_NS]
    fraction = sum(gaps) / duration
    peak = max((s.memory_used_mib for s in inside), default=None)
    utils = [s.util_gpu_pct for s in inside]
    mean = p95 = None
    if inside:
        weights = [b - a for a, b in itertools.pairwise(stamps[1:])]  # each sample to the next
        if not sum(weights):  # every sample at the call's end: no time to weight them by
            weights = [1] * len(utils)
        mean = sum(u * w for u, w in zip(utils, weights, strict=True)) / sum(weights)
        ranked = sorted(utils)
        p95 = float(ranked[math.ceil(0.95 * len(ranked)) - 1])
    e0, e1 = energy
    return SamplerSummary(
        samples=len(inside),
        target_hz=target_hz,
        achieved_hz=len(inside) / (duration / 1e9),
        gaps_over_150ms=len(gaps),
        gap_fraction=fraction,
        max_gap_ms=max(gaps, default=0) / 1e6,
        degraded=fraction > DEGRADED_FRACTION,
        memory_peak_mib=peak,
        memory_baseline_mib=baseline_mib,
        util_mean_pct=mean,
        util_p95_pct=p95,
        energy_j=(e1 - e0) / 1000 if e0 is not None and e1 is not None else None,
        anon_peak_bytes=max(anon, default=None),
    )


class Sampler:
    """S-1 to S-3: one thread per call on absolute deadlines `t0 + i * period`; a missed
    deadline is skipped, not caught up, so a stall shows as a gap (S-2). The cgroup `anon`
    is read at every sample, with or without a GPU (§4.2 #12: 20 Hz during the call)."""

    def __init__(
        self,
        gpu_index: int | Sequence[int] | None,
        cgroup: CgroupReader,
        target_hz: float = 20.0,
        *,
        backend: GpuBackend | None = None,
        clock: Callable[[], int] = time.monotonic_ns,
    ) -> None:
        self.gpu = backend if backend is not None or gpu_index is None else gpu_backend(gpu_index)
        self.cgroup = cgroup
        self.target_hz = target_hz
        self.clock = clock
        self.samples: list[GpuSample] = []
        self.anon: list[int] = []
        self.lateness_ns: list[int] = []  # sample time minus its deadline (ST-JITTER)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._baseline: float | None = None
        self._energy_start: int | None = None
        self.errors = 0  # consecutive failed reads
        self.failed = False  # stopped after MAX_SAMPLE_ERRORS failed reads in a row

    def start(self) -> None:
        if self.gpu is not None:
            try:  # a failed read leaves no baseline (and no energy), never fails the call
                self._baseline = self.gpu.memory_used_mib()
                self._energy_start = self.gpu.energy_mj()
            except Exception:
                self.errors += 1
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        period = int(1e9 / self.target_hz)
        t0, i = self.clock(), 0
        while not self._stop.is_set():
            now = self.clock()
            deadline = t0 + i * period
            if now < deadline:
                self._stop.wait((deadline - now) / 1e9)
                continue
            self.lateness_ns.append(now - deadline)
            i = (now - t0) // period + 1  # S-2: skip missed deadlines
            try:
                self._read(now)
            except Exception:  # a failed read is skipped and shows as a gap
                self.errors += 1
                if self.errors >= MAX_SAMPLE_ERRORS:
                    self.failed = True
                    return
            else:
                self.errors = 0

    def _read(self, now: int) -> None:
        if self.gpu is not None:
            self.samples.append(GpuSample(now, self.gpu.memory_used_mib(), self.gpu.util_pct()))
        if (anon := self.cgroup.memory_anon()) is not None:
            self.anon.append(anon)

    def stop(self, start_ns: int, end_ns: int) -> SamplerSummary:
        """The summary over the call window [start_ns, end_ns] (S-1). The sampler stopped by
        failed reads marks the summary degraded."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
        end_energy = self.gpu.energy_mj() if self.gpu is not None else None
        summary = summarize(
            self.samples, start_ns, end_ns, target_hz=self.target_hz,
            baseline_mib=self._baseline, energy=(self._energy_start, end_energy), anon=self.anon,
        )  # fmt: skip
        return replace(summary, degraded=True) if self.failed else summary

    def halt(self) -> None:
        """Stop after a failed call: nothing is summarised, and nothing read can raise."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join()

    def write_trace(self, path: Path) -> None:
        """1 Hz trace, the maximum per second, as CSV (§4.2 #12)."""
        if not self.samples:
            return
        t0 = self.samples[0].mono_ns
        rows: dict[int, tuple[float, int]] = {}
        for s in self.samples:
            sec = (s.mono_ns - t0) // 1_000_000_000
            mem, util = rows.get(sec, (0.0, 0))
            rows[sec] = (max(mem, s.memory_used_mib), max(util, s.util_gpu_pct))
        lines = ["second,memory_used_mib_max,util_gpu_pct_max\n"]
        lines += [f"{sec},{mem:.1f},{util}\n" for sec, (mem, util) in sorted(rows.items())]
        path.write_text("".join(lines))


class IdleWatch:
    """PC-GPU-IDLE during a step (§4.6): every visible unbound GPU read on its own thread once
    per `period_s` (1 s) while the call runs, beside the bound GPUs' sampler. `read(index)`
    returns NVML's compute-process count, memory used (MiB) and utilisation (%) of one GPU, or
    None when it cannot be read. `stop()` returns each GPU's maxima over its readings, in the
    machine record's `unbound_samples` form. A use shorter than the period can fall between
    two readings; the machine records before `info` and after the last step are taken too."""

    def __init__(
        self,
        indices: Sequence[int],
        read: Callable[[int], Mapping[str, object] | None],
        period_s: float = 1.0,
    ) -> None:
        self.indices, self.read, self.period_s = list(indices), read, period_s
        self.maxima: dict[int, dict[str, object]] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _sample(self) -> None:
        for i in self.indices:
            got = self.read(i)
            if got is None:
                continue
            row = self.maxima.setdefault(i, {"index": i, "samples": 0,
                                             "compute_processes_max": 0,
                                             "memory_used_mib_max": 0,
                                             "util_percent_max": 0.0})  # fmt: skip
            row["samples"] = int(str(row["samples"])) + 1
            for key, top in (("compute_processes", "compute_processes_max"),
                             ("memory_used_mib", "memory_used_mib_max"),
                             ("util_percent", "util_percent_max")):  # fmt: skip
                value = got.get(key)
                if isinstance(value, int | float) and value > float(str(row[top])):
                    row[top] = value

    def _loop(self) -> None:
        while True:
            self._sample()
            if self._stop.wait(self.period_s):
                return

    def start(self) -> None:
        if self.indices:
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()

    def stop(self) -> list[dict[str, object]]:
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
            self._sample()  # one reading at the call's end
        return [self.maxima[i] for i in sorted(self.maxima)]


# ---------------------------------------------------------------- self-test checks (§5.2)

MIB = 1024 * 1024


@dataclass(frozen=True, slots=True)
class SelfTestCheck:
    name: str  # ST-*
    passed: bool
    detail: str


def st_clock(reads: Sequence[int]) -> SelfTestCheck:
    """100,000 consecutive monotonic reads: never decreasing, median step at most 1 us."""
    steps = [b - a for a, b in itertools.pairwise(reads)]
    median = sorted(steps)[len(steps) // 2] if steps else 0
    ok = bool(steps) and min(steps) >= 0 and median <= 1_000
    return SelfTestCheck(
        "ST-CLOCK",
        ok,
        f"{len(reads)} reads, min step {min(steps, default=0)} ns, median {median} ns",
    )


def st_sampler(summary: SamplerSummary) -> SelfTestCheck:
    """5 s at 20 Hz on the bound GPU: at least 10 Hz achieved, no gap above 150 ms."""
    ok = summary.achieved_hz >= 10 and summary.gaps_over_150ms == 0
    return SelfTestCheck(
        "ST-SAMPLER",
        ok,
        f"{summary.achieved_hz:.1f} Hz, {summary.gaps_over_150ms} gaps over 150 ms",
    )


def st_jitter(lateness_ns: Sequence[int]) -> SelfTestCheck:
    """The same run: p99 lateness at most 10 ms."""
    ranked = sorted(lateness_ns)
    p99 = ranked[math.ceil(0.99 * len(ranked)) - 1] if ranked else None
    ok = p99 is not None and p99 <= 10_000_000
    return SelfTestCheck("ST-JITTER", ok, f"p99 lateness {None if p99 is None else p99 / 1e6} ms")


def st_cgroup(kernel_peak: int, anon_peak: int | None, cpu_seconds: float) -> SelfTestCheck:
    """A probe touching 256 MiB under a harness slice: both peaks at least 256 MiB, CPU up."""
    ok = kernel_peak >= 256 * MIB and (anon_peak or 0) >= 256 * MIB and cpu_seconds > 0
    return SelfTestCheck(
        "ST-CGROUP",
        ok,
        f"memory.peak {kernel_peak} B, anon peak {anon_peak} B, cpu {cpu_seconds} s",
    )


def st_cgroup_hosted(anon_rise: int | None, cpu_seconds: float | None) -> SelfTestCheck:
    """Hosted execution (§4.6): a probe process touching 256 MiB in the harness's own
    container; the sampled `anon` rises at least 256 MiB over its baseline and `cpu.stat` grows.
    The container's `memory.peak` covers its whole life and is not read."""
    ok = (anon_rise or 0) >= 256 * MIB and (cpu_seconds or 0) > 0
    return SelfTestCheck("ST-CGROUP", ok, f"hosted: anon rise {anon_rise} B, cpu {cpu_seconds} s")


def st_watch(release_ns: Sequence[int], mechanism: str) -> SelfTestCheck:
    """3 renames 200 ms apart: 3 releases, steps 200 ms +- 20 ms, seen by inotify."""
    steps = [b - a for a, b in itertools.pairwise(sorted(release_ns))]
    ok = (
        len(release_ns) == 3
        and mechanism == "inotify"
        and all(abs(d - 200_000_000) <= 20_000_000 for d in steps)
    )
    return SelfTestCheck(
        "ST-WATCH",
        ok,
        f"{len(release_ns)} releases by {mechanism}, steps {[d / 1e6 for d in steps]} ms",
    )


def st_nvml(backend: GpuBackend) -> SelfTestCheck:
    """NVML init and the bound GPU's handle (done by the caller), then the busy check."""
    busy = backend.compute_processes()
    energy = backend.energy_mj() is not None
    return SelfTestCheck(
        "ST-NVML", busy == 0, f"{busy} foreign process(es); energy supported: {energy}"
    )


def st_oom(oom_kills: int) -> SelfTestCheck:
    """A probe over a 64 MiB limit: the slice's `oom_kill` delta is seen."""
    return SelfTestCheck("ST-OOM", oom_kills > 0, f"oom_kill delta {oom_kills}")


def check_gpu_free(backend: GpuBackend) -> None:
    """S-7 and PC-GPU-BUSY (§4.6): no foreign compute process on the bound GPU before
    `info` and before each GPU step; otherwise the job fails with `environment`."""
    if (n := backend.compute_processes()) > 0:
        raise IProofsError(
            ErrorKind.ENVIRONMENT, f"{n} compute process(es) already on the bound GPU (PC-GPU-BUSY)"
        )


# ---------------------------------------------------------------- bounded output capture

LOG_HEAD_BYTES = 256 * 1024  # per log file, first 256 KiB ...
LOG_TAIL_BYTES = 768 * 1024  # ... and last 768 KiB
CHUNK = 64 * 1024


def omitted_marker(k: int) -> bytes:
    return f"[iproofs: {k} bytes omitted, full digest in digests.txt]\n".encode()


class Capture:
    """One output stream kept as its first and last bytes, with the sha256 and length of all
    of it, so a runaway adapter cannot fill memory or disk."""

    def __init__(self, head: int = LOG_HEAD_BYTES, tail: int = LOG_TAIL_BYTES) -> None:
        self.head_limit, self.tail_limit = head, tail
        self.head, self.tail = bytearray(), bytearray()
        self.total = 0
        self._sha = hashlib.sha256()
        self._lock = threading.Lock()

    def feed(self, chunk: bytes) -> None:
        with self._lock:
            self.total += len(chunk)
            self._sha.update(chunk)
            room = self.head_limit - len(self.head)
            if room > 0:
                self.head += chunk[:room]
                chunk = chunk[room:]
            self.tail += chunk
            if len(self.tail) > self.tail_limit:
                del self.tail[: len(self.tail) - self.tail_limit]

    @property
    def digest(self) -> str:
        return "sha256:" + self._sha.hexdigest()

    @property
    def elided(self) -> int:
        return self.total - len(self.head) - len(self.tail)

    def kept(self) -> bytes:
        middle = omitted_marker(self.elided) if self.elided else b""
        return bytes(self.head) + middle + bytes(self.tail)

    def text(self) -> str:
        return self.kept().decode("utf-8", errors="replace")


def _pump(stream: IO[bytes], sinks: Sequence[Capture]) -> None:
    while chunk := stream.read1(CHUNK) if hasattr(stream, "read1") else stream.read(CHUNK):
        for sink in sinks:
            sink.feed(chunk)


def drain(
    proc: "subprocess.Popen[bytes]", out: Sequence[Capture], err: Sequence[Capture]
) -> list[threading.Thread]:
    """Read both pipes on threads into bounded captures; join the threads after the wait."""
    threads = [
        threading.Thread(target=_pump, args=(pipe, sinks), daemon=True)
        for pipe, sinks in ((proc.stdout, out), (proc.stderr, err))
        if pipe is not None
    ]
    for t in threads:
        t.start()
    return threads


PIPE_JOIN_S = 30.0  # how long the pipe readers may take to finish once the call is over


def join_all(threads: Sequence[threading.Thread], timeout_s: float = PIPE_JOIN_S) -> None:
    """Join the pipe readers within one bound: a process the harness could not kill that still
    holds a pipe open leaves its (daemon) reader behind rather than hang the run."""
    deadline = time.monotonic() + timeout_s
    for t in threads:
        t.join(max(deadline - time.monotonic(), 0))


def kill_group(proc: "subprocess.Popen[bytes]") -> None:
    """SIGKILL the session a call was started in (`start_new_session`), so nothing it spawned
    outlives it, as a container's removal does; then reap the call's own process."""
    with contextlib.suppress(ProcessLookupError, PermissionError):  # nothing left in it
        os.killpg(proc.pid, signal.SIGKILL)
    if proc.returncode is None:
        proc.wait()


def timed_call(
    argv_create: Sequence[str],
    timeout_s: float,
    on_started: Callable[[str], None] = lambda cid: None,
    clock: Callable[[], int] = time.monotonic_ns,
    sinks: Sequence[Capture] = (),
) -> CallTiming:
    """Time one adapter call: `docker create` untimed, `docker start --attach` timed (T-1).
    `sinks` (stdout, stderr) also receive the output: the run's per-file log captures."""
    created = subprocess.run(list(argv_create), capture_output=True, text=True, check=False)
    if created.returncode != 0:
        raise IProofsError(
            ErrorKind.ENVIRONMENT,
            f"docker create failed: {created.stderr.strip()}",
            exit_code=created.returncode,
        )
    cid = created.stdout.strip()
    out, err = Capture(), Capture()
    start = clock()
    proc = subprocess.Popen(
        ["docker", "start", "--attach", cid], stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    threads = drain(proc, [out, *sinks[:1]], [err, *sinks[1:2]])
    try:
        on_started(cid)  # samplers attach to the container's cgroup here (§4.2 #12)
        proc.wait(timeout=timeout_s)
    except BaseException as e:  # a timeout, an interrupt or a failed hook: the container goes
        subprocess.run(
            ["docker", "kill", "--signal", "KILL", cid], capture_output=True, check=False
        )
        try:
            proc.wait(timeout=KILL_WAIT_S)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        join_all(threads)
        _remove(cid)
        if not isinstance(e, subprocess.TimeoutExpired):
            raise
        raise IProofsError(
            ErrorKind.TIMEOUT,
            f"step exceeded {timeout_s} s",
            last_lines=tuple(err.text().splitlines()[-50:]),
        ) from e
    end = clock()
    join_all(threads)
    stdout, stderr = out.text(), err.text()
    oom = proc.returncode != 0 and _oom_killed(cid)
    _remove(cid)
    if oom:
        raise IProofsError(
            ErrorKind.RESOURCE,
            "container killed: out of memory",
            exit_code=proc.returncode,
            last_lines=tuple(stderr.splitlines()[-50:]),
        )
    return CallTiming(start, end, proc.returncode, cid, stdout, stderr)


def _remove(cid: str) -> None:
    subprocess.run(["docker", "rm", "-f", cid], capture_output=True, check=False)


def _oom_killed(cid: str) -> bool:
    inspect = subprocess.run(
        ["docker", "inspect", "--format", "{{.State.OOMKilled}}", cid],
        capture_output=True,
        text=True,
        check=False,
    )
    return inspect.stdout.strip() == "true"


@dataclass(slots=True)
class EventLog:
    """Lifecycle events stored in run.json `events` as {event, mono_ns} (§4.2, C-2)."""

    clock: Callable[[], int] = time.monotonic_ns
    events: list[dict[str, object]] = field(default_factory=list)

    def record(self, name: str, mono_ns: int | None = None) -> int:
        stamp = self.clock() if mono_ns is None else mono_ns
        self.events.append({"event": name, "mono_ns": stamp})
        return stamp

    def first(self) -> dict[str, int]:
        """Event name -> first timestamp, the input of `iproofs.derive.scope_seconds`."""
        out: dict[str, int] = {}
        for e in self.events:
            out.setdefault(str(e["event"]), int(str(e["mono_ns"])))
        return out

    def releases(self) -> list[int]:
        return [int(str(e["mono_ns"])) for e in self.events if e["event"] == "proof.released"]


def pin_harness_cpu(job_cpus: Iterable[int]) -> int | None:
    """C-3: pin the harness to one logical CPU outside the job's cpusets (Linux only)."""
    if not sys.platform.startswith("linux"):
        return None
    taken = set(job_cpus)
    free = sorted(set(os.sched_getaffinity(0)) - taken)
    if not free:
        raise IProofsError(ErrorKind.ENVIRONMENT, "no CPU left for the harness outside the job")
    os.sched_setaffinity(0, {free[-1]})
    return free[-1]


# ---------------------------------------------------------------- proof release watcher

IN_CREATE = 0x00000100
IN_MOVED_TO = 0x00000080
IN_ONLYDIR = 0x01000000
IN_ISDIR = 0x40000000
_IN_NONBLOCK = 0o4000
_IN_CLOEXEC = 0o2000000
_EVENT_HEADER = struct.Struct("iIII")  # wd, mask, cookie, len


@dataclass(frozen=True, slots=True)
class Release:
    proof_id: str
    mono_ns: int


class ReleaseWatcher:
    """Timestamps each proof directory as it appears under /io/proofs (§4.2, W-1 to W-5).

    Adapters rename `.tmp-<id>` to `<id>`; on Linux the rename is read from inotify in a
    thread, elsewhere `os.scandir` polls every `poll_interval_s`. With `names`, it times files
    of those names instead, each renamed into place (§4.3 generation marks).
    """

    def __init__(
        self,
        proofs_dir: Path,
        poll_interval_s: float = 0.010,
        *,
        incremental_proofs: bool = True,
        force_poll: bool = False,
        clock: Callable[[], int] = time.monotonic_ns,
        names: Collection[str] | None = None,
    ) -> None:
        self.dir = proofs_dir
        self.names = None if names is None else frozenset(names)
        self.interval = poll_interval_s
        self.incremental = incremental_proofs
        self.clock = clock
        self._mechanism: Literal["inotify", "poll"] = "poll"
        self._libc = None if force_poll or not sys.platform.startswith("linux") else _libc()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._releases: dict[str, tuple[int, int]] = {}  # proof id -> (mono_ns, batch)
        # W-3, §5.2: each part's (bytes, sha256) as released, hashed on a
        # worker thread so the watcher never stalls on a large proof
        self.parts: dict[str, dict[str, tuple[int, str]]] = {}
        self._hashes: queue.Queue[str | None] = queue.Queue()
        self._hasher: threading.Thread | None = None
        self._halted: list[Release] | None = None
        self.nonatomic: list[str] = []  # W-3: logged as release.nonatomic

    @property
    def mechanism(self) -> Literal["inotify", "poll"]:
        return self._mechanism

    @property
    def observable(self) -> bool:
        """W-4: false for non-incremental systems or when every release came in one batch."""
        batches = {batch for _, batch in self._releases.values()}
        return self.incremental and len(batches) > 1

    def start(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        if self.names is None:
            self._hasher = threading.Thread(target=self._hash_loop, name="release-hasher",
                                            daemon=True)  # fmt: skip
            self._hasher.start()
        fd = self._inotify() if self._libc is not None else None
        self._mechanism = "inotify" if fd is not None else "poll"
        target = self._run_inotify if fd is not None else self._run_poll
        self._thread = threading.Thread(
            target=target, args=(fd,) if fd is not None else (), name="release-watcher", daemon=True
        )
        self._thread.start()

    def stop(self, call_end_ns: int | None = None) -> list[Release]:
        """Stop after the prove call; W-5: a release after `call_end_ns` is an adapter error."""
        releases = self.halt()
        self.check_late(releases, call_end_ns)
        return releases

    def halt(self) -> list[Release]:
        """Stop watching and hashing, once (later calls return the same releases); never raises
        W-5, so it can run in a `finally` without hiding the call's own failure."""
        if self._halted is not None:
            return self._halted
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
        self._scan(batch=-1)  # anything the reader had not yet seen
        if self._hasher is not None:
            self._hashes.put(None)
            self._hasher.join()
        self._halted = sorted(
            (Release(pid, ns) for pid, (ns, _) in self._releases.items()),
            key=lambda r: (r.mono_ns, r.proof_id),
        )
        return self._halted

    def check_late(self, releases: Sequence[Release], call_end_ns: int | None) -> None:
        """W-5. A release is observed up to one poll interval (or one inotify read) after it
        happens, so only observations clearly after the call ended count."""
        lag_ns = int(max(2 * self.interval, 0.05) * 1e9)
        late = [
            r.proof_id
            for r in releases
            if call_end_ns is not None and r.mono_ns > call_end_ns + lag_ns
        ]
        if late:
            raise IProofsError(
                ErrorKind.ADAPTER, f"W-5: proofs released after prove exited: {late}", step="prove"
            )

    def tmp_left(self) -> list[str]:
        """`.tmp-*` directories still present: logged as proof.tmp_left."""
        return sorted(p.name for p in self.dir.iterdir() if p.name.startswith(".tmp-"))

    def check_unchanged(
        self, now: Mapping[str, Mapping[str, tuple[int, str]]] | None = None
    ) -> None:
        """W-3: a proof whose parts differ in bytes or sha256 from those taken at its release
        fails the job with kind adapter. `now` is each proof's parts as hashed after the call
        (the runner's proof sizes); without it they are hashed here."""
        for pid, released in sorted(self.parts.items()):
            current = now.get(pid) if now is not None else _part_digests(self.dir / pid)
            if current is None or dict(current) != released:
                raise IProofsError(
                    ErrorKind.ADAPTER, f"W-3: proof {pid} changed after release", step="prove"
                )

    def _release(self, name: str, batch: int, atomic: bool) -> None:
        if name.startswith(".tmp-") or name in self._releases:
            return
        if self.names is not None and name not in self.names:
            return
        self._releases[name] = (self.clock(), batch)
        if self.names is None:  # a proof directory; a mark is a file and is not hashed
            if self._hasher is not None and self._hasher.is_alive():
                self._hashes.put(name)
            else:
                self.parts[name] = _part_digests(self.dir / name)
        if not atomic:
            self.nonatomic.append(name)

    def _hash_loop(self) -> None:
        while (name := self._hashes.get()) is not None:
            self.parts[name] = _part_digests(self.dir / name)

    def _scan(self, batch: int) -> None:
        with os.scandir(self.dir) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False) or (
                    self.names is not None and entry.is_file(follow_symlinks=False)
                ):
                    self._release(entry.name, batch, atomic=True)

    def _run_poll(self) -> None:
        batch = 0
        while not self._stop.is_set():
            self._scan(batch)
            batch += 1
            self._stop.wait(self.interval)

    def _inotify(self) -> int | None:
        assert self._libc is not None
        fd = int(self._libc.inotify_init1(_IN_NONBLOCK | _IN_CLOEXEC))
        if fd < 0:
            return None
        wd = self._libc.inotify_add_watch(
            fd, os.fsencode(self.dir), IN_MOVED_TO | IN_CREATE | IN_ONLYDIR
        )
        if wd < 0:
            os.close(fd)
            return None
        return fd

    def _run_inotify(self, fd: int) -> None:
        batch = 0
        try:
            while not self._stop.is_set():
                ready, _, _ = select.select([fd], [], [], self.interval)
                if ready and self._read_events(fd, batch):
                    batch += 1
            while self._read_events(fd, batch):  # events queued before the stop (M-14)
                batch += 1
        finally:
            os.close(fd)

    def _read_events(self, fd: int, batch: int) -> bool:
        """One read of the non-blocking inotify fd, each event a release; False when empty."""
        try:
            data = os.read(fd, 1 << 16)
        except BlockingIOError:
            return False
        offset = 0
        while offset < len(data):
            _, mask, _, length = _EVENT_HEADER.unpack_from(data, offset)
            name_bytes = data[offset + _EVENT_HEADER.size : offset + _EVENT_HEADER.size + length]
            offset += _EVENT_HEADER.size + length
            name = name_bytes.rstrip(b"\0").decode(errors="replace")
            if mask & IN_MOVED_TO:
                self._release(name, batch, atomic=True)
            elif mask & IN_CREATE and (mask & IN_ISDIR or self.names is not None):
                self._release(name, batch, atomic=False)  # created without a .tmp- stage
        return bool(data)


def _part_digests(proof: Path) -> dict[str, tuple[int, str]]:
    """(bytes, sha256) of each regular file in a proof directory, read without following a
    link; a part that cannot be read is left out, so a later comparison fails."""
    parts: dict[str, tuple[int, str]] = {}
    try:
        entries = sorted(proof.iterdir())
    except OSError:  # gone, a file, or unreadable: no parts, so a later comparison fails
        return parts
    for part in entries:
        try:
            fd = os.open(part, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError:
            continue
        with os.fdopen(fd, "rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                continue
            h, size = hashlib.sha256(), 0
            try:
                while chunk := f.read(1 << 20):
                    h.update(chunk)
                    size += len(chunk)
            except OSError:
                continue
        parts[part.name] = (size, "sha256:" + h.hexdigest())
    return parts


def _libc() -> ctypes.CDLL | None:
    try:
        libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
    except OSError:
        return None
    return libc if hasattr(libc, "inotify_init1") else None


# ------------------------------------------------------------ proof sizes (§4.2 #14, Z-1 to Z-3)


@dataclass(frozen=True, slots=True)
class ProofSize:
    bytes: int
    digest: str  # the proof digest (§5.2), computed in the same pass
    parts: tuple[tuple[str, int, str], ...]  # (name, bytes, sha256 digest) per part


def _regular_inside(path: Path, io_root: Path, what: str) -> None:
    mode = path.lstat().st_mode
    if stat.S_ISLNK(mode) or not stat.S_ISREG(mode):
        raise IProofsError(ErrorKind.ADAPTER, f"Z-1: {what} is not a regular file", step="prove")
    if not path.resolve().is_relative_to(io_root.resolve()):
        raise IProofsError(ErrorKind.ADAPTER, f"Z-1: {what} resolves outside /io", step="prove")


def proof_size(proof_dir: Path, io_root: Path) -> ProofSize:
    """Bytes as stored of every part of one proof, with per-part sha256 and the proof digest."""
    parts = []
    lines = []
    for part in sorted(proof_dir.iterdir(), key=lambda p: p.name.encode()):
        _regular_inside(part, io_root, f"/io/proofs/{proof_dir.name}/{part.name}")
        h = hashlib.sha256()
        size = 0
        with part.open("rb") as f:
            while chunk := f.read(1 << 20):
                h.update(chunk)
                size += len(chunk)
        parts.append((part.name, size, "sha256:" + h.hexdigest()))
        lines.append(f"{part.name}\t{h.hexdigest()}\n")
    digest = "sha256:" + hashlib.sha256("".join(lines).encode()).hexdigest()
    return ProofSize(sum(size for _, size, _ in parts), digest, tuple(parts))


def proof_bytes(proof_dir: Path, io_root: Path) -> int:
    return proof_size(proof_dir, io_root).bytes


def files_bytes(paths: Sequence[str], io_root: Path) -> int:
    """Total bytes of adapter files named by container path (verifier or prover files, Z-2)."""
    total = 0
    for container_path in paths:
        rel = container_path.removeprefix("/io/")
        if rel == container_path or ".." in Path(rel).parts:
            raise IProofsError(
                ErrorKind.ADAPTER, f"Z-1: {container_path} is outside /io", step="commit"
            )
        host = io_root / rel
        _regular_inside(host, io_root, container_path)
        total += host.stat().st_size
    return total


# ---------------------------------------------------------------- file-open trace (§6.4)

# `strace -f -o FILE` lines: an optional pid (`1234  ` in a file, `[pid 1234] ` on a terminal),
# then a call, a call left `<unfinished ...>` by another thread, or its `<... X resumed>` end.
_STRACE_PID = re.compile(r"^(?:\[pid\s+(\d+)\]\s*|(\d+)\s+)?(.*)$")
_STRACE_CALL = re.compile(r"^(open|openat|openat2)\((.*)$")
_STRACE_RESUMED = re.compile(r"^<\.\.\. (open|openat|openat2) resumed>(.*)$")
_STRACE_STRING = re.compile(r'"((?:[^"\\]|\\.)*)"')
_STRACE_ESCAPES = {"n": 10, "t": 9, "r": 13, "v": 11, "f": 12, "a": 7, "b": 8, "\\": 92, '"': 34}
# `strace -y` decorates a descriptor with its path: `AT_FDCWD</cwd>`, `3</models>`, `= 4</x>`.
_STRACE_DIRFD = re.compile(r"^\s*(?:AT_FDCWD|-?\d+)(?:<((?:[^<>\\]|\\.)*)>)?\s*,")
_STRACE_FD_PATH = re.compile(r"\) = \d+<((?:[^<>\\]|\\.)*)>\s*$")
# every NVIDIA node (nvidia0, nvidiactl, nvidia-uvm, nvidia-caps/...) and DRM render nodes
_GPU_NODE = re.compile(r"^/dev/(?:nvidia.*|dri/renderD\d+)$")


@dataclass(frozen=True, slots=True)
class TracedOpen:
    """One open call of a trace: the path as the process gave it (a relative one joined to the
    directory `-y` names), whether it succeeded, the path of the descriptor it returned, and
    whether it stayed relative because no directory was known."""

    path: str
    ok: bool
    fd_path: str | None = None
    relative: bool = False


def _strace_unescape(text: str) -> str:
    """A path as strace quotes it (C escapes, octal or `\\x` hex bytes), decoded as UTF-8."""
    out = bytearray()
    i = 0
    while i < len(text):
        if text[i] != "\\" or i + 1 == len(text):
            out += text[i].encode("utf-8", "surrogateescape")
            i += 1
            continue
        nxt = text[i + 1]
        octal = re.match(r"[0-7]{1,3}", text[i + 1 :])
        if nxt == "x" and re.fullmatch(r"[0-9a-fA-F]{2}", text[i + 2 : i + 4]):
            out.append(int(text[i + 2 : i + 4], 16))
            i += 4
        elif octal:
            out.append(int(octal[0], 8) & 0xFF)
            i += 1 + len(octal[0])
        else:
            out.append(_STRACE_ESCAPES.get(nxt, ord(nxt) if nxt.isascii() else 63))
            i += 2
    return out.decode("utf-8", "replace")


def _strace_result_ok(tail: str) -> bool:
    """`... ) = 3` (or `= 3</path>`) succeeded; `= -1 ENOENT (...)` or `= ?` did not."""
    if _STRACE_FD_PATH.search(tail):
        return True
    at = tail.rfind(" = ")
    if at < 0:
        return False
    value = tail[at + 3 :].split(maxsplit=1)[:1]
    return bool(value) and value[0].isdigit()


def _traced_open(given: str, directory: str | None, tail: str) -> TracedOpen:
    """One open from its path argument, the directory of its dirfd if strace named it, and the
    rest of its line (its result)."""
    returned = _STRACE_FD_PATH.search(tail)
    fd_path = _strace_unescape(returned[1]) if returned else None
    ok = _strace_result_ok(tail)
    if posixpath.isabs(given):
        return TracedOpen(given, ok, fd_path)
    if directory is not None:
        return TracedOpen(posixpath.join(directory, given), ok, fd_path)
    if fd_path is not None:
        return TracedOpen(fd_path, ok, fd_path)
    return TracedOpen(given, ok, None, relative=True)


def parse_strace(text: str) -> list[TracedOpen]:
    """Every open, openat and openat2 call of an `strace -f` output, in output order. A call
    another thread interrupted (`<unfinished ...>`) is completed by its `<... resumed>` line of
    the same pid; signals, exits and other lines are skipped."""
    pending: dict[tuple[str, str], tuple[str, str | None]] = {}
    found = []
    for line in text.splitlines():
        head = _STRACE_PID.match(line)
        assert head is not None  # the pattern matches any line
        pid, rest = head[1] or head[2] or "", head[3]
        if resumed := _STRACE_RESUMED.match(rest):
            started = pending.pop((pid, resumed[1]), None)
            if started is not None:
                found.append(_traced_open(*started, resumed[2]))
            continue
        call = _STRACE_CALL.match(rest)
        if call is None:
            continue
        args, directory = call[2], None
        if call[1] != "open" and (dirfd := _STRACE_DIRFD.match(args)):
            args = args[dirfd.end() :]  # the dirfd, and the directory -y names, come first
            directory = _strace_unescape(dirfd[1]) if dirfd[1] is not None else None
        quoted = _STRACE_STRING.search(args)  # the path is the call's first string
        if quoted is None:
            continue
        path, tail = _strace_unescape(quoted[1]), args[quoted.end() :]
        if tail.rstrip().endswith("<unfinished ...>"):
            pending[(pid, call[1])] = (path, directory)
        else:
            found.append(_traced_open(path, directory, tail))
    return found


@dataclass(frozen=True, slots=True)
class TraceReduction:
    """What a verify-trace record keeps of a trace: the paths opened (unique, first-open order),
    how many other paths were tried and not opened, every attempt at a model file with its
    result, and the GPU device nodes opened."""

    opened: tuple[str, ...]
    failed: int
    model_files: tuple[TracedOpen, ...]
    gpu_devices: tuple[str, ...]
    unresolved: tuple[str, ...] = ()  # relative paths no directory was known for


def is_model_path(
    path: str,
    files: Collection[str],
    dirs: Collection[str],
    realpath: Callable[[str], str] = lambda p: p,
) -> bool:
    """§6.4: a path is a model file when it, or its realpath, is one of the workload's
    model files or lies under the model directory. A relative path is matched as given."""
    for candidate in {posixpath.normpath(path), realpath(path)}:
        if candidate in files or any(candidate.startswith(d.rstrip("/") + "/") for d in dirs):
            return True
    return False


def reduce_strace(
    text: str,
    files: Collection[str],
    dirs: Collection[str],
    realpath: Callable[[str], str] = lambda p: p,
) -> TraceReduction:
    """The verify-trace reduction of one `strace -f` output (§6.4)."""
    calls = parse_strace(text)
    opened = list(dict.fromkeys(c.path for c in calls if c.ok))
    tried = {c.path for c in calls if not c.ok} - set(opened)
    model = [
        c
        for c in calls
        if any(is_model_path(p, files, dirs, realpath) for p in (c.path, c.fd_path) if p)
    ]
    nodes = (posixpath.normpath(p) for c in calls if c.ok for p in (c.path, c.fd_path) if p)
    gpus = list(dict.fromkeys(p for p in nodes if _GPU_NODE.match(p)))
    unresolved = tuple(dict.fromkeys(c.path for c in calls if c.relative))
    return TraceReduction(tuple(opened), len(tried), tuple(dict.fromkeys(model)), tuple(gpus),
                          unresolved)  # fmt: skip
