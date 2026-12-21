import json
import re
from pathlib import Path

import pytest

from iproofs.adapter import (
    SHM_SIZE,
    DockerRunner,
    InProcessRunner,
    StepResult,
    check_image,
    docker_create_argv,
    parse_shm_size,
)
from iproofs.errors import ErrorKind, IProofsError
from iproofs.model import AdapterOut
from iproofs.schema import SchemaRegistry

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")
IMAGE = "ghcr.io/example/iproofs-fake@sha256:" + "a" * 64
FAKE = ROOT / "systems/fake"
JOB = {
    "schema": "adapter-job/1",
    "contract": "adapter/1",
    "run_id": "2026-11-20-fake-fake-tiny-ci-ci-cpu-1",
    "workload": {"id": "fake-tiny-ci", "version": 1},
    "shape": {
        "prompt_tokens": 8,
        "output_tokens": 1,
        "batch_size": 2,
        "batches_per_session": 3,
        "context_window": 8,
    },
    "control": False,
}


def argv(subcommand: str, **kw: object) -> list[str]:
    args: dict[str, object] = {
        "models_dir": Path("/srv/models"),
        "gpu": 0,
        "cpuset": "0-23",
        "mems": "0",
        "memory": None,
        **kw,
    }
    return docker_create_argv(IMAGE, subcommand, Path("/srv/io"), **args)  # type: ignore[arg-type]


def test_docker_argv_isolation_flags() -> None:
    a = " ".join(argv("prove"))
    for flag in [
        "--network none",
        "--read-only",
        "--cap-drop ALL",
        "--security-opt no-new-privileges",
        "--pids-limit 4096",
        "--user 10001:10001",
        "--cpuset-cpus 0-23",
        "--cpuset-mems 0",
        "--tmpfs /tmp:rw,",
        "--shm-size 8g",
        "-v /srv/io:/io:rw",
        "-v /srv/models:/models:ro",
        "--gpus device=0",
    ]:
        assert flag in a, flag
    assert a.endswith(f"{IMAGE} prove /io/job.json /io/out.json")
    verify = " ".join(argv("verify"))
    assert "--gpus" not in verify
    assert "/models" not in verify  # a verifier never sees the weights
    assert "--memory 32g" in verify
    assert "--shm-size 8g" in verify


def test_mounts_are_absolute(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A relative path after -v is a named volume to docker, not a host directory."""
    monkeypatch.chdir(tmp_path)
    a = docker_create_argv(
        IMAGE,
        "prove",
        Path("results/io"),
        models_dir=Path("m"),
        gpu=None,
        cpuset="0",
        mems="0",
        memory=None,
    )
    mounts = [a[i + 1] for i, x in enumerate(a) if x == "-v"]
    assert mounts == [
        f"{tmp_path.resolve()}/results/io:/io:rw",
        f"{tmp_path.resolve()}/m:/models:ro",
    ]


def test_recorded_commitment_mounted_read_only() -> None:
    a = argv("prove", ro_mounts=[(Path("/srv/store/pk.bin"), "/io/state/pk.bin")])
    i = a.index("/srv/io:/io:rw")
    assert a[i + 1 : i + 3] == ["-v", "/srv/store/pk.bin:/io/state/pk.bin:ro"]  # after /io


def test_local_image_goes_to_docker_by_id() -> None:
    image_id = "sha256:" + "b" * 64
    a = docker_create_argv(
        f"local/fake@{image_id}",
        "info",
        Path("/srv/io"),
        models_dir=None,
        gpu=None,
        cpuset="0",
        mems="0",
        memory=None,
    )
    assert a[-4:] == [image_id, "info", "/io/job.json", "/io/out.json"]


def test_no_gpu_without_index() -> None:
    assert "--gpus" not in argv("commit", gpu=None)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("8g", 8 * 1024**3),
        ("8G", 8 * 1024**3),
        ("512m", 512 * 1024**2),
        ("64K", 64 * 1024),
        ("4096b", 4096),
        ("4096", 4096),
    ],
)
def test_parse_shm_size_valid(raw: str, expected: int) -> None:
    assert parse_shm_size(raw) == expected


@pytest.mark.parametrize(
    "bad",
    ["", "0", "0g", "08g", "-1g", "3.5g", "8gb", "8t", "8g ", " 8g", "8g\n", "8g --privileged"],
)
def test_parse_shm_size_rejects_invalid(bad: str) -> None:
    with pytest.raises(IProofsError) as e:
        parse_shm_size(bad)
    assert e.value.kind is ErrorKind.CONFIG
    with pytest.raises(IProofsError) as e:
        argv("prove", shm_size=bad)
    assert e.value.kind is ErrorKind.CONFIG
    with pytest.raises(IProofsError) as e:
        DockerRunner(REGISTRY, shm_size=bad)
    assert e.value.kind is ErrorKind.CONFIG


def test_docker_shm_size_default_and_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from iproofs.measure import CallTiming  # noqa: PLC0415

    default_a = argv("prove")
    i = default_a.index("--shm-size")
    assert default_a[i + 1] == SHM_SIZE == "8g"
    override_a = argv("prove", shm_size="16g")
    assert override_a[override_a.index("--shm-size") + 1] == "16g"

    seen: list[list[str]] = []

    def fake_timed_call(cmd: list[str], timeout_s: float, **kw: object) -> CallTiming:
        seen.append(cmd)
        return CallTiming(start_ns=1, end_ns=2, exit_code=1, container_id="", stdout="", stderr="")

    monkeypatch.setattr("iproofs.adapter.timed_call", fake_timed_call)
    runner = DockerRunner(REGISTRY, shm_size="16g")
    assert (runner.shm_size, runner.shm_bytes) == ("16g", 16 * 1024**3)
    res = runner.run(
        IMAGE,
        "prove",
        tmp_path,
        models_dir=None,
        gpu=0,
        cpuset="0",
        mems="0",
        memory=None,
        timeout_s=30,
    )
    assert len(seen) == 1
    assert seen[0][seen[0].index("--shm-size") + 1] == "16g"
    assert res.argv[res.argv.index("--shm-size") + 1] == "16g"


def test_perturb_gets_the_jobs_gpus() -> None:
    """perturb sees the job's GPUs and the read-only weights, as commit does (§6.2); the
    verifier's calls see no GPU."""
    a = argv("perturb", gpu="0,1")
    assert a[a.index("--gpus") + 1] == '"device=0,1"'
    assert "/srv/models:/models:ro" in a
    for sub in ("verify", "mutate_reply", "verifier_setup"):
        assert "--gpus" not in argv(sub, gpu="0,1"), sub


def test_tag_only_image_rejected() -> None:
    for bad in ["ghcr.io/example/iproofs-fake:latest", "iproofs-fake", "x@sha256:abc"]:
        with pytest.raises(IProofsError) as e:
            check_image(bad)
        assert e.value.kind is ErrorKind.CONFIG


def run_fake(
    tmp_path: Path, entrypoint: Path, subcommand: str, job: dict[str, object]
) -> StepResult:
    (tmp_path / "job.json").write_text(json.dumps({**JOB, "subcommand": subcommand, **job}))
    runner = InProcessRunner(entrypoint, REGISTRY, env={"IPROOFS_FAKE_DELAY_S": "0"})
    return runner.run(
        IMAGE,
        subcommand,
        tmp_path,
        models_dir=FAKE / "model",
        gpu=None,
        cpuset="0",
        mems="0",
        memory=None,
        timeout_s=30,
    )


def test_inprocess_runner_same_contract(tmp_path: Path) -> None:
    result = run_fake(tmp_path, FAKE / "entrypoint", "commit", {"model_dir": "/models"})
    assert result.exit_code == 0
    out = result.out
    assert isinstance(out, AdapterOut)
    assert re.fullmatch(r"[0-9a-f]{64}", str(out.commitment_id))
    assert result.ended_mono_ns >= result.started_mono_ns


def fake_writing(tmp_path: Path, body: str) -> Path:
    script = tmp_path / "bad-entrypoint"
    script.write_text(
        f"import os, sys\nopen(os.environ['IPROOFS_IO'] + '/out.json', 'w').write({body})\n"
    )
    return script


def test_out_json_over_16_mib_is_adapter_error(tmp_path: Path) -> None:
    script = fake_writing(tmp_path, "'x' * (128 * 1024 * 1024 + 1)")
    with pytest.raises(IProofsError) as e:
        run_fake(tmp_path, script, "setup", {})
    assert e.value.kind is ErrorKind.ADAPTER
    assert "larger than" in e.value.message


def test_invalid_out_json_is_adapter_error(tmp_path: Path) -> None:
    script = fake_writing(tmp_path, '\'{"schema": "adapter-out/1", "subcommand": "setup"}\'')
    with pytest.raises(IProofsError) as e:
        run_fake(tmp_path, script, "setup", {})
    assert e.value.kind is ErrorKind.ADAPTER
    assert "invalid" in e.value.message


def test_nonzero_exit_has_no_out(tmp_path: Path) -> None:
    script = tmp_path / "failing"
    script.write_text("import sys\nprint('upstream crashed', file=sys.stderr)\nsys.exit(3)\n")
    result = run_fake(tmp_path, script, "setup", {})
    assert (result.exit_code, result.out) == (3, None)
    assert result.stderr_tail == ("upstream crashed",)


def test_only_adapter_and_measure_touch_docker() -> None:
    # INV-ARCH-3: adapter builds the argv, measure.timed_call runs it. The machine record
    # (provenance) may only ask the daemon what it is: `docker version` and `docker info`.
    offenders = []
    for p in (ROOT / "harness/src/iproofs").rglob("*.py"):
        text = p.read_text()
        if p.name in {"adapter.py", "measure.py"} or '"docker"' not in text:
            continue
        calls = re.findall(r'"docker",\s*"(\w+)"', text)
        if p.name != "provenance.py" or set(calls) - {"version", "info"} or not calls:
            offenders.append(p.name)
    assert offenders == []
