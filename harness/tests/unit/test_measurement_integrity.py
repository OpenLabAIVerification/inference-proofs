"""Measurement integrity: release digests (W-3), commitment bytes from the record (Z-2), the
hosted read-only copies, sampler errors and the degraded flag (S-5, S-7), process groups and
bounded joins, the slice hold, the perturbed cache, crash recovery, the single-thread verdict
and the Dockerfile rules (B1, B2)."""

import dataclasses
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from iproofs import measure, serialize
from iproofs import runner as runner_module
from iproofs.adapter import HostedRunner, InProcessRunner, StepResult, docker_create_argv
from iproofs.errors import ErrorKind, IProofsError
from iproofs.measure import (
    CgroupSlice,
    GpuSample,
    NullCgroupReader,
    ReleaseWatcher,
    Sampler,
    StepResources,
    proof_size,
    summarize,
    timed_call,
)
from iproofs.model import PerturbedCommitmentRecord
from iproofs.provenance import dockerfile_problems, model_digest
from iproofs.runner import JobSpec, Runner, _max_anon, perturbed_weights
from iproofs.schema import SchemaRegistry

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")
ENV = {"IPROOFS_FAKE_UPSTREAM": "64168df9fd0706dfd955b6795fa6f535872dff78",
       "IPROOFS_FAKE_DELAY_S": "0"}  # fmt: skip
IMAGE = "local/x@sha256:" + "0" * 64


def fake_runner(**kw: Any) -> Runner:
    containers = InProcessRunner(ROOT / "systems/fake/entrypoint", REGISTRY, env=ENV)
    return Runner(containers, root=ROOT, registry=REGISTRY, image=IMAGE, **kw)


def spec(results: Path, controls: bool = False) -> JobSpec:
    return JobSpec("fake", "fake-tiny-ci", 1, "ci-cpu", 1, controls, str(results), "v0.1")


def released(root: Path, name: str, data: bytes) -> None:
    tmp = root / f".tmp-{name}"
    tmp.mkdir()
    (tmp / "body.bin").write_bytes(data)
    tmp.rename(root / name)


# ---------------------------------------------------------------- W-3, W-5 (H-6, M-14)


def test_same_size_rewrite_after_release_fails_w3(tmp_path: Path) -> None:
    """A part rewritten in place with as many bytes after its release is caught by digest."""
    w = ReleaseWatcher(tmp_path, force_poll=True)
    w.start()
    released(tmp_path, "req-0", b"a" * 64)
    time.sleep(0.05)
    w.halt()
    now = {"req-0": {n: (b, d) for n, b, d in proof_size(tmp_path / "req-0", tmp_path).parts}}
    w.check_unchanged(now)  # unchanged: no error
    (tmp_path / "req-0/body.bin").write_bytes(b"b" * 64)
    with pytest.raises(IProofsError, match="W-3") as e:
        w.check_unchanged()
    assert e.value.kind is ErrorKind.ADAPTER
    after = {"req-0": {n: (b, d) for n, b, d in proof_size(tmp_path / "req-0", tmp_path).parts}}
    with pytest.raises(IProofsError, match="W-3"):
        w.check_unchanged(after)


def test_halt_never_raises_w5(tmp_path: Path) -> None:
    """A late release is W-5 when checked, never from the stop that runs in a `finally`."""
    w = ReleaseWatcher(tmp_path, force_poll=True)
    w.start()
    end = time.monotonic_ns()
    time.sleep(0.2)
    released(tmp_path, "late", b"x")
    time.sleep(0.03)
    releases = w.halt()
    assert [r.proof_id for r in releases] == ["late"]
    assert w.halt() == releases  # once
    with pytest.raises(IProofsError, match="W-5"):
        w.check_late(releases, end)


# ---------------------------------------------------------------- Z-2 and read-only copies (H-8)


class EmptiesItsKey:
    """The fake adapter with a 32-byte verifier key at commit, which its prove empties."""

    def __init__(self) -> None:
        self.inner = InProcessRunner(ROOT / "systems/fake/entrypoint", REGISTRY, env=ENV)

    def run(self, image: str, sub: str, io: Path, **kw: Any) -> StepResult:
        result = self.inner.run(image, sub, io, **kw)
        assert result.out is not None
        if sub == "commit":
            (io / "state/vk.bin").write_bytes(b"k" * 32)
            out = dataclasses.replace(result.out, verifier_files=("/io/state/vk.bin",))
            result = dataclasses.replace(result, out=out)
        if sub == "prove":
            (io / "state/vk.bin").write_bytes(b"")
        return result


def test_commitment_bytes_come_from_the_record(tmp_path: Path) -> None:
    """Z-2: a prove that empties /io's verifier key leaves verifier_download_bytes at 32."""
    runner = Runner(EmptiesItsKey(), root=ROOT, registry=REGISTRY, image=IMAGE)  # type: ignore[arg-type]
    run_dir = runner.run(spec(tmp_path))
    doc = json.loads((run_dir / "run.json").read_text())
    assert doc["status"] == "completed"
    assert doc["metrics"]["verifier_download_bytes"]["value"] == 32


def test_hosted_call_starts_from_the_recorded_copy(tmp_path: Path) -> None:
    """The copy replaces what an earlier call left at its /io target. It stays writable: SASH's
    pinned prove rewrites a prover file in place (audit H-5)."""
    io = tmp_path / "io"
    target = io / "state/zk/tokens.bin"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"changed by an earlier call")
    copy = tmp_path / "prover-ro/tokens.bin"
    copy.parent.mkdir()
    copy.write_bytes(b"recorded")
    runner = HostedRunner(["python3", "/opt/x/entrypoint"], REGISTRY, {"PATH": "/usr/bin"})
    runner._command("prove", io, None, None, "0", [(copy, "/io/state/zk/tokens.bin")])
    assert target.read_bytes() == b"recorded"
    assert target.stat().st_mode & 0o200
    assert copy.stat().st_mode & 0o777 == 0o444


def test_docker_refuses_a_colon_in_a_read_only_mount(tmp_path: Path) -> None:
    with pytest.raises(IProofsError) as e:
        docker_create_argv(IMAGE, "prove", tmp_path, models_dir=None, gpu=None, cpuset="0",
                           mems="0", memory=None,
                           ro_mounts=[(tmp_path / "k", "/io/state/k:rw")])  # fmt: skip
    assert e.value.kind is ErrorKind.ADAPTER


# ---------------------------------------------------------------- sampler (H-15)


class Gpu:
    """A GPU backend whose reads fail from the `fail_after`-th on; `busy` foreign processes."""

    def __init__(self, fail_after: int | None = None, busy: int = 0) -> None:
        self.reads, self.fail_after, self.busy = 0, fail_after, busy

    def memory_used_mib(self) -> float:
        self.reads += 1
        if self.fail_after is not None and self.reads > self.fail_after:
            raise OSError("NVML read failed")
        return 100.0

    def util_pct(self) -> int:
        return 50

    def energy_mj(self) -> int | None:
        return 1000

    def compute_processes(self) -> int:
        return self.busy


def test_sampler_read_errors_stop_it_degraded() -> None:
    """§4.6: failed reads are skipped; ten in a row stop the sampler, marked degraded."""
    sampler = Sampler(None, NullCgroupReader(), target_hz=200.0, backend=Gpu(fail_after=1))
    start = time.monotonic_ns()
    sampler.start()
    time.sleep(0.2)
    summary = sampler.stop(start, time.monotonic_ns())
    assert sampler.failed
    assert summary.degraded


def test_one_failed_read_does_not_stop_the_sampler() -> None:
    gpu = Gpu()
    reads = iter(range(1_000_000))

    def flaky() -> float:
        if next(reads) == 1:  # the first read is the baseline; the second fails
            raise OSError("once")
        return 100.0

    gpu.memory_used_mib = flaky  # type: ignore[method-assign]
    sampler = Sampler(None, NullCgroupReader(), target_hz=200.0, backend=gpu)
    start = time.monotonic_ns()
    sampler.start()
    time.sleep(0.1)
    summary = sampler.stop(start, time.monotonic_ns())
    assert not sampler.failed
    assert summary.samples > 5


def test_degraded_sampler_flags_gpu_metrics_and_logs_a_gap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S-5: a step whose sampler degraded flags its GPU metrics and logs `sampler.gap`."""

    def sampler(gpu: object, readers: Any) -> Sampler:  # each call's baseline read answers
        return Sampler(None, readers, backend=Gpu(fail_after=1))

    monkeypatch.setattr("iproofs.runner.Sampler", sampler)
    run_dir = fake_runner().run(spec(tmp_path))
    doc = json.loads((run_dir / "run.json").read_text())
    assert doc["status"] == "completed"
    energy = doc["metrics"]["prove_gpu_energy"]
    assert energy["value"] == 0.0
    assert energy["quality"] == {"degraded": True}
    assert "quality" not in doc["metrics"]["prove_cpu_seconds"]
    events = [json.loads(line) for line in (run_dir / "logs/harness.jsonl").open()]
    assert any(e["event"] == "sampler.gap" and e["step"] == "prove" for e in events)


def test_foreign_gpu_process_before_info_fails_the_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S-7, PC-GPU-BUSY."""
    busy = Gpu(busy=1)
    monkeypatch.setattr("iproofs.runner.Sampler",
                        lambda gpu, readers: Sampler(None, readers, backend=busy))  # fmt: skip
    doc = json.loads((fake_runner().run(spec(tmp_path)) / "run.json").read_text())
    assert doc["status"] == "failed"
    assert (doc["failure"]["kind"], doc["failure"]["step"]) == ("environment", "info")


def test_single_sample_at_the_end_keeps_its_utilisation() -> None:
    summary = summarize([GpuSample(1_000, 10.0, 80)], 0, 1_000, target_hz=20.0, baseline_mib=0.0)
    assert summary.util_mean_pct == 80.0


def test_verify_memory_is_the_peak_over_calls() -> None:
    first = StepResources(host_memory_peak_anon=900)
    later = StepResources(host_memory_peak_anon=300)
    assert _max_anon(_max_anon(None, first), later).host_memory_peak_anon == 900
    assert _max_anon(later, first).host_memory_peak_anon == 900


# ---------------------------------------------------------------- process groups (H-17)

LEAVES_A_CHILD = """
import subprocess, sys, time
from pathlib import Path
child = subprocess.Popen(["sleep", "60"])  # holds the call's stdout and stderr
Path(sys.argv[1]).write_text(str(child.pid))
time.sleep(float(sys.argv[2]))
sys.exit(3)
"""


def child_runner(tmp_path: Path, pid_file: Path, linger: float) -> InProcessRunner:
    script = tmp_path / "entry.py"
    script.write_text(LEAVES_A_CHILD)
    runner = InProcessRunner(script, REGISTRY)

    def command(*_: object) -> tuple[list[str], dict[str, str]]:
        return [sys.executable, str(script), str(pid_file), str(linger)], dict(os.environ)

    runner._command = command  # type: ignore[method-assign,assignment]
    return runner


def gone(pid: int) -> bool:
    for _ in range(100):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.02)
    return False


@pytest.mark.parametrize("linger", [0.0, 30.0])
def test_call_leaves_nothing_running_and_returns(tmp_path: Path, linger: float) -> None:
    """A child that keeps the pipes open neither outlives the call nor hangs it, on a normal
    exit (linger 0) or on a timeout (linger 30 s, timeout 1 s)."""
    pid_file = tmp_path / "child.pid"
    runner = child_runner(tmp_path, pid_file, linger)
    start = time.monotonic()
    kw: dict[str, Any] = {"models_dir": None, "gpu": None, "cpuset": "0", "mems": "0",
                          "memory": None, "timeout_s": 1.0}  # fmt: skip
    if linger:
        with pytest.raises(IProofsError) as e:
            runner.run(IMAGE, "prove", tmp_path, **kw)
        assert e.value.kind is ErrorKind.TIMEOUT
    else:
        assert runner.run(IMAGE, "prove", tmp_path, **kw).exit_code == 3
    assert time.monotonic() - start < 20
    assert gone(int(pid_file.read_text()))


def test_timed_call_removes_the_container_on_any_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """A failed hook (or an interrupt) kills and removes the container, then raises."""
    seen: list[list[str]] = []

    def docker(argv: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        seen.append(list(argv))
        return subprocess.CompletedProcess(argv, 0, "cid\n", "")

    real = subprocess.Popen
    monkeypatch.setattr(subprocess, "run", docker)
    monkeypatch.setattr(subprocess, "Popen",
                        lambda argv, **kw: real(["sleep", "30"], **kw))  # fmt: skip
    monkeypatch.setattr(measure, "KILL_WAIT_S", 0.1)

    def hook(cid: str) -> None:
        raise RuntimeError("sampler failed to attach")

    with pytest.raises(RuntimeError):
        timed_call(["docker", "create", "x"], 60.0, on_started=hook)
    assert ["docker", "kill", "--signal", "KILL", "cid"] in seen
    assert ["docker", "rm", "-f", "cid"] in seen


# ---------------------------------------------------------------- slice hold (M-17)


def test_slice_start_waits_for_the_scope_and_reaps_its_hold(tmp_path: Path) -> None:
    group = tmp_path / "iproofs.slice/x.slice"
    group.mkdir(parents=True)
    for name, text in (("memory.peak", "1\n"), ("cpu.stat", "usage_usec 1\n"),
                       ("memory.events", "oom_kill 0\n")):  # fmt: skip
        (group / name).write_text(text)
    answers = iter(["", "", "/iproofs.slice/x.slice\n"])  # not registered on the first reads

    def run(argv: list[str]) -> str:
        return next(answers, "") if argv[:2] == ["systemctl", "show"] else ""

    s = CgroupSlice("r", "prove", cgroup_root=tmp_path, run=run,
                    popen=lambda argv: subprocess.Popen(["sleep", "0.5"]))  # fmt: skip
    s.start()
    s.finish()
    assert isinstance(s.hold, subprocess.Popen)
    assert s.hold.returncode is not None


# ---------------------------------------------------------------- perturbed cache (M-19)


def test_perturbed_weights_are_kept_per_system(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two systems perturbing the same source weights each find their own W'."""
    monkeypatch.setenv("IPROOFS_CACHE", str(tmp_path))
    source = "sha256:" + "1" * 64
    for system, data in (("a", b"A"), ("b", b"B")):
        d = tmp_path / "perturbed" / system / source[7:]
        d.mkdir(parents=True)
        (d / "w.bin").write_bytes(data)

    def record(system: str) -> PerturbedCommitmentRecord:
        made = model_digest(tmp_path / "perturbed" / system / source[7:])
        return PerturbedCommitmentRecord(schema="perturbed-commitment/1", release="v0.1",
                                         system=system, workload={}, source_model_digest=source,
                                         model_digest=made, perturbation={}, commitment={},
                                         image=IMAGE, harness_version="0")  # fmt: skip

    assert perturbed_weights(record("a")) == tmp_path / "perturbed/a" / source[7:]
    assert perturbed_weights(record("b")) == tmp_path / "perturbed/b" / source[7:]


# ---------------------------------------------------------------- crash recovery (L-7)


def test_recovery_reads_past_a_cut_log_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = serialize.write_json

    def crash(path: Path, obj: object) -> str:
        if path.name == "run.json":
            raise KeyboardInterrupt
        return real(path, obj)  # type: ignore[arg-type]

    monkeypatch.setattr(runner_module, "write_json", crash)
    with pytest.raises(KeyboardInterrupt):
        fake_runner().run(spec(tmp_path))
    monkeypatch.setattr(runner_module, "write_json", real)
    staging = next((tmp_path / "v0.1/fake").glob(".staging-*"))
    lock = json.loads((staging / "job.lock").read_text())
    (staging / "job.lock").write_text(json.dumps({**lock, "pid": 2**22 + 7}))
    with (staging / "logs/harness.jsonl").open("a") as f:
        f.write('{"event": "job.state", "to": "wri')  # the crash cut the last line
    [recovered] = fake_runner().recover(tmp_path)
    assert json.loads((recovered / "run.json").read_text())["status"] == "failed"


def test_cut_job_lock_is_a_named_failure(tmp_path: Path) -> None:
    staging = tmp_path / "v0.1/fake/.staging-x"
    staging.mkdir(parents=True)
    (staging / "job.lock").write_text('{"pid": 1, "run_')
    with pytest.raises(IProofsError) as e:
        fake_runner().recover(tmp_path)
    assert e.value.kind is ErrorKind.INTERNAL


# ---------------------------------------------------------------- single-thread verdict (L-5)


# ---------------------------------------------------------------- Dockerfile rules (M-15)

DIGEST = "@sha256:" + "a" * 64
LOCK = "src\thttps://x.org/a.tar\tsha256:" + "b" * 64 + "\n"


@pytest.mark.parametrize(
    ("dockerfile", "rule"),
    [
        # a '#' that is not a git commit pin does not excuse the checksum
        (f"FROM img{DIGEST} AS fetch\nADD https://x.org/a.tar#frag /a\n", "B2"),
        (f'FROM img{DIGEST}\nADD ["https://x.org/a.tar", "/a"]\n', "B2"),  # exec form
        (f"FROM img{DIGEST}\nCOPY --from=other/img:latest /x /x\n", "B1"),
        ("FROM img@sha256:short\n", "B1"),
        (f"FROM img{DIGEST} AS fetch\nFROM img{DIGEST} AS fetch\n", "B2"),
    ],
)
def test_dockerfile_rules_catch(dockerfile: str, rule: str) -> None:
    lock = LOCK.replace("a.tar\t", "a.tar#frag\t") if "#frag" in dockerfile else LOCK
    assert any(f" {rule} " in p for p in dockerfile_problems(dockerfile, lock))


def test_dockerfile_rules_pass_a_pinned_fetch() -> None:
    commit = "c" * 40
    text = (f"FROM img{DIGEST} AS fetch\n"
            f"ADD --checksum=sha256:{'b' * 64} https://x.org/a.tar /a\n"
            f"ADD https://github.com/o/r.git#{commit} /src\n"
            f"FROM fetch\nCOPY --from=fetch /a /a\nCOPY --from=uv/uv{DIGEST} /uv /uv\n"
            "RUN --network=none make\n")  # fmt: skip
    lock = LOCK + f"r\thttps://github.com/o/r.git#{commit}\tsha256:" + "d" * 64 + "\n"
    assert dockerfile_problems(text, lock) == []
