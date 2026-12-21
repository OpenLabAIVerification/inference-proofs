"""docs/runbooks/hf-job.sh, the job script of docs/runbooks/hf-jobs.md: it refuses a checkout
that is not the asked commit, stops when the harness install fails, and always writes its log
and tries the upload on exit, without a token in the log (AGENTS.md rule 7)."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "docs/runbooks/hf-job.sh"

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("git") is None, reason="needs bash and git"
)


# A test's commits name their own author and date: a CI runner has no git identity.
GIT_AUTHOR = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
              "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
              "GIT_AUTHOR_DATE": "2026-12-18T00:00:00Z",
              "GIT_COMMITTER_DATE": "2026-12-18T00:00:00Z"}  # fmt: skip


def checkout(tmp_path: Path, files: dict[str, str] | None = None) -> tuple[Path, str]:
    """A one-commit repository laid out as the job clones it: <work>/inference-proofs."""
    repo = tmp_path / "work" / "inference-proofs"
    (repo / "docs/runbooks").mkdir(parents=True)
    shutil.copy(SCRIPT, repo / "docs/runbooks/hf-job.sh")
    for rel, text in (files or {}).items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)
    env = {**os.environ, **GIT_AUTHOR}
    for argv in (["init", "-q"], ["add", "."], ["commit", "-q", "-m", "x"]):
        subprocess.run(["git", "-C", str(repo), *argv], check=True, env=env)
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True,
                          capture_output=True, text=True).stdout.strip()  # fmt: skip
    return repo, head


def log_of(repo: Path, last: str) -> str:
    """job.log once its last line is written (tee may finish just after the script)."""
    path = repo.parent / "out/job.log"
    for _ in range(50):
        text = path.read_text() if path.is_file() else ""
        if last in text:
            return text
        time.sleep(0.1)
    return text


def job(repo: Path, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
    """The script as a job runs it; IPROOFS_JOB_BUDGET_S as launch sets it, unless given."""
    base = {"PATH": os.environ["PATH"], "HOME": str(repo.parent), "HF_TOKEN": "hf_secret_x",
            "IPROOFS_JOB_BUDGET_S": "1200"}  # fmt: skip
    return subprocess.run(["bash", str(repo / "docs/runbooks/hf-job.sh"), *args],
                          check=False, capture_output=True, text=True, timeout=60,
                          env=base | env)  # fmt: skip


def test_wrong_commit_stops_and_logs(tmp_path: Path) -> None:
    repo, _ = checkout(tmp_path)
    done = job(repo, "probe", IPROOFS_COMMIT="0" * 40)
    assert done.returncode == 2
    log = log_of(repo, "upload: skipped")
    assert "is not IPROOFS_COMMIT; stopping" in log
    assert "upload: skipped" in log  # no IPROOFS_UPLOAD
    assert "hf_secret_x" not in log + done.stdout + done.stderr


def test_failed_install_stops_after_the_probe(tmp_path: Path) -> None:
    """With the right commit the probe step runs (here it is missing, and the job goes on) and
    the install fails: the fake checkout has no lockfile. The job stops, logged."""
    repo, head = checkout(tmp_path)
    done = job(repo, "run", "sash", IPROOFS_COMMIT=head, IPROOFS_JOB_BUDGET_S="120")
    assert done.returncode != 0
    log = log_of(repo, "upload: skipped")
    assert f"commit {head}" in log
    assert "probe exit" in log
    assert "bound GPU 0" in log  # no probe.json to read: the default, never an empty --gpu
    assert "stopping" in log
    assert "hf_secret_x" not in log


def test_the_install_names_every_extra_a_run_needs() -> None:
    """gpu (NVML), fetch (fetch-model) and prompts (tokenizers: every workload's prompts are
    materialised with its tokenizer.json); stage 1 imports all three."""
    text = SCRIPT.read_text()
    assert "uv sync --frozen --no-dev --extra gpu --extra fetch --extra prompts" in text
    assert "import huggingface_hub, pynvml, tokenizers" in text


def test_upload_to_a_mounted_bucket_prunes_a_stopped_run(tmp_path: Path) -> None:
    """A run stopped at the deadline leaves io/ (a weights copy), scratch directories and the
    commitment store (a prover key) in its staging directory: they never leave the job; its logs
    and lock do, with job.log and the probe, into a folder of the mounted bucket."""
    repo, _ = checkout(tmp_path)
    staging = repo.parent / "out/dev-results/v0.1/flashprove/.staging-r1"
    for part in ("io/fit", "prover-ro", "verify", "controls-io", "commitment/prover", "logs"):
        (staging / part).mkdir(parents=True)
    (staging / "io/fit/weights.bin").write_bytes(b"w" * 1024)
    (staging / "commitment/prover/isk.tar").write_bytes(b"k")
    (staging / "logs/harness.jsonl").write_text("{}\n")
    (staging / "job.lock").write_text("{}")
    bucket = tmp_path / "bucket"
    bucket.mkdir()
    done = job(repo, "probe", IPROOFS_COMMIT="0" * 40, IPROOFS_UPLOAD_DIR=str(bucket),
               IPROOFS_LABEL="probe-x")  # fmt: skip
    assert done.returncode == 2
    log = log_of(repo, "upload: done")
    assert "upload bucket" not in log  # the commit check comes first
    assert "prune: " in log
    assert ".staging-r1/commitment" in log
    (folder,) = (bucket / "runs").iterdir()
    assert folder.name.endswith("-probe-x")
    copied = folder / "dev-results/v0.1/flashprove/.staging-r1"
    assert (copied / "logs/harness.jsonl").is_file()
    assert (copied / "job.lock").is_file()
    for part in ("io", "prover-ro", "verify", "controls-io", "commitment"):
        assert not (copied / part).exists(), part
    assert (folder / "job.log").is_file()
    assert "hf_secret_x" not in (folder / "job.log").read_text() + log


def test_development_run_keeps_io(tmp_path: Path) -> None:
    """A development install's io holds the engine's responses and log, never weights (the
    adapter reads /models from the cache): a stopped run keeps it for the capture, and still
    drops the scratch directories and the commitment store."""
    repo, _ = checkout(tmp_path)
    staging = repo.parent / "out/dev-results/v0.1/ref-serve/.staging-r1"
    for part in ("io", "verify", "commitment"):
        (staging / part).mkdir(parents=True)
    (staging / "io/responses.jsonl").write_text("{}\n")
    weights = repo.parent / "out/dev-results/v0.1/other/.staging-r2/io"
    weights.mkdir(parents=True)
    (weights / "fit.gguf").write_bytes(b"w")  # another system's io with a weights file
    bucket = tmp_path / "bucket"
    bucket.mkdir()
    done = job(repo, "probe", IPROOFS_COMMIT="0" * 40, IPROOFS_UPLOAD_DIR=str(bucket),
               IPROOFS_DEV_IMAGE=DEV_IMAGE)  # fmt: skip
    assert done.returncode == 2
    log = log_of(repo, "upload: done")
    assert ".staging-r1/io (development run)" in log
    assert "prune: io of a development run holds io/fit.gguf: not kept" in log
    (folder,) = (bucket / "runs").iterdir()
    copied = folder / "dev-results/v0.1/ref-serve/.staging-r1"
    assert (copied / "io/responses.jsonl").is_file()
    assert not (copied / "verify").exists()
    assert not (copied / "commitment").exists()
    assert not (folder / "dev-results/v0.1/other/.staging-r2/io").exists()


def test_development_run_installs_and_passes_the_engine_image() -> None:
    """IPROOFS_DEV_IMAGE: the system's dev_install.py from the checkout, then every run with
    `--image` (recorded as local/<image>) and `--keep-io`; uv from its pinned, checked release
    only for such a run."""
    text = SCRIPT.read_text()
    assert 'python3 "systems/$SYSTEM/dev_install.py" "$IPROOFS_DEV_IMAGE"' in text
    assert 'image_args=(--image "$IPROOFS_DEV_IMAGE" --keep-io)' in text
    assert '${image_args[@]+"${image_args[@]}"}' in text
    assert "sha256sum -c --quiet" in text
    assert "if ! command -v uv >/dev/null; then" in text


DEV_IMAGE = "docker.io/vllm/vllm-openai@sha256:" + "a" * 64

# Stand-ins for the tools hf-job.sh calls, each logging its arguments to $STUB_LOG: uv, the
# harness's python and iproofs, the system's dev_install.py, and huggingface_hub's HfApi.
STUB_UV = """#!/usr/bin/env bash
echo "uv $*" >> "$STUB_LOG"
"""
STUB_PYTHON = """#!/usr/bin/env bash
echo "python $*" >> "$STUB_LOG"
if [ "${1:-}" = - ] && [ $# -gt 1 ]; then cat > /dev/null; exit 0; fi  # the binding check
case "${2:-}" in
  *shm_gib_min*) echo "${STUB_SHM_NEED:-0}"; exit 0 ;;  # the profile's PC-SHM minimum
  *record_for*) echo "${STUB_RECORD:-}"; exit 0 ;;  # the serving record of a serve-role step
  *fetch_corpus*) echo "corpus: stub"; exit 0 ;;  # a level step's corpus check
esac
exec "$STUB_REAL_PYTHON" "$@"  # the extras' import and the dataset upload, on stub modules
"""
STUB_IPROOFS = """#!/usr/bin/env bash
echo "iproofs $*" >> "$STUB_LOG"
[ "${1:-}" = machine-record ] && { echo '{}'; exit "${STUB_SELFTEST_RC:-0}"; }
exit 0
"""
STUB_DEV_INSTALL = """import os, sys
with open(os.environ["STUB_LOG"], "a") as f:
    f.write("dev_install " + " ".join(sys.argv[1:]) + "\\n")
rc = "STUB_TOK_RC" if sys.argv[1:2] == ["--tokenizer-check"] else "STUB_DEV_RC"
sys.exit(int(os.environ.get(rc, "0")))
"""
STUB_HF = """import json, os
class HfApi:
    def upload_folder(self, **kw):
        with open(os.environ["STUB_HF_LOG"], "a") as f:
            f.write(json.dumps(kw) + "\\n")
"""


def stubbed(tmp_path: Path) -> tuple[Path, str, dict[str, str]]:
    """A checkout with a stub dev_install.py for ref-serve, the stubs, and their env."""
    repo, head = checkout(tmp_path, {"systems/ref-serve/dev_install.py": STUB_DEV_INSTALL})
    bin_dir, venv, mods = tmp_path / "bin", repo / ".venv/bin", tmp_path / "mods"
    for path, text in ((bin_dir / "uv", STUB_UV), (venv / "python", STUB_PYTHON),
                       (venv / "iproofs", STUB_IPROOFS)):  # fmt: skip
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(0o755)
    for name, text in (("huggingface_hub", STUB_HF), ("pynvml", ""), ("tokenizers", "")):
        (mods / name).mkdir(parents=True)
        (mods / name / "__init__.py").write_text(text)
    env = {"PATH": f"{bin_dir}:{os.environ['PATH']}", "PYTHONPATH": str(mods),
           "STUB_LOG": str(tmp_path / "stub.log"), "STUB_HF_LOG": str(tmp_path / "hf.log"),
           "STUB_REAL_PYTHON": sys.executable, "IPROOFS_DEV_IMAGE": DEV_IMAGE}  # fmt: skip
    return repo, head, env


def calls(tmp_path: Path) -> list[str]:
    path = tmp_path / "stub.log"
    return path.read_text().splitlines() if path.is_file() else []


def test_development_run_installs_then_runs_with_the_engine_image(tmp_path: Path) -> None:
    """IPROOFS_DEV_IMAGE: after the binding check, the system's dev_install.py with the image
    and the bound GPU (it checks the engine there), then fetch-model, then every run with
    `--image <image> --keep-io`; uv is not downloaded when the image has one."""
    repo, head, env = stubbed(tmp_path)
    done = job(repo, "run", "ref-serve", "fp-maverick-w1024-b1:1", IPROOFS_COMMIT=head,
               IPROOFS_JOB_BUDGET_S="5000", **env)  # fmt: skip
    log = log_of(repo, "upload: skipped")
    assert done.returncode == 0, log
    seen = calls(tmp_path)
    binding = seen.index("python - 0 prover-h200-hosted v0.1")
    install = seen.index(f"dev_install {DEV_IMAGE} 0")
    fetch = seen.index("iproofs fetch-model fp-maverick-w1024-b1")
    (run,) = [c for c in seen if c.startswith("iproofs run ")]
    assert binding < install < fetch < seen.index(run)
    assert run.endswith(f"--allow-nonconforming --results {repo.parent}/out/dev-results"
                        f" --image {DEV_IMAGE} --keep-io")  # fmt: skip
    assert "--system ref-serve --workload fp-maverick-w1024-b1" in run
    assert "uv: not in the image" not in log


def test_failed_development_install_stops_before_the_weights(tmp_path: Path) -> None:
    repo, head, env = stubbed(tmp_path)
    done = job(repo, "run", "ref-serve", "fp-maverick-w1024-b1:1", IPROOFS_COMMIT=head,
               IPROOFS_JOB_BUDGET_S="5000", STUB_DEV_RC="1", **env)  # fmt: skip
    assert done.returncode == 3
    log = log_of(repo, "upload: skipped")
    assert "engine check failed" in log
    assert f"dev_install {DEV_IMAGE} 0" in calls(tmp_path)
    assert not [c for c in calls(tmp_path) if c.startswith(("iproofs fetch-model", "iproofs run"))]


@pytest.mark.parametrize("mode", ["run", "setup"])
def test_a_failed_selftest_stops_a_run(tmp_path: Path, mode: str) -> None:
    """STANDARD.md §5.2: a failed self-test stops the job before the install, the weights and
    the run (exit 5); a timer that fails its self-test cannot time a session."""
    repo, head, env = stubbed(tmp_path)
    step = "fp-maverick-w1024-b1" + (":1" if mode == "run" else "")
    done = job(repo, mode, "ref-serve", step, IPROOFS_COMMIT=head, IPROOFS_JOB_BUDGET_S="5000",
               STUB_SELFTEST_RC="1", **env)  # fmt: skip
    log = log_of(repo, "upload: skipped")
    later = [c for c in calls(tmp_path) if c.startswith(("dev_install", "iproofs fetch-model",
                                                          "iproofs run"))]  # fmt: skip
    assert done.returncode == 5, log
    assert not later


def test_a_job_without_a_budget_stops(tmp_path: Path) -> None:
    """IPROOFS_JOB_BUDGET_S comes from the plan through launch: no default (STANDARD.md §10.2)."""
    repo, head, env = stubbed(tmp_path)
    done = job(repo, "run", "ref-serve", "fp-maverick-w1024-b1:1", IPROOFS_COMMIT=head,
               IPROOFS_JOB_BUDGET_S="", **env)  # fmt: skip
    log_of(repo, "upload: skipped")
    assert done.returncode == 2
    assert not [c for c in calls(tmp_path) if c.startswith("iproofs")]


@pytest.mark.parametrize("dev", [True, False])
def test_dataset_upload_keeps_io_only_for_a_development_run(tmp_path: Path, dev: bool) -> None:
    """The fallback upload (a dataset) sends a development run's kept io/ as the bucket copy
    does; for any other run io/ never leaves the job."""
    repo, _, env = stubbed(tmp_path)
    if not dev:
        del env["IPROOFS_DEV_IMAGE"]
    staging = repo.parent / "out/dev-results/v0.1/ref-serve/.staging-r1"
    (staging / "io").mkdir(parents=True)
    (staging / "io/responses.jsonl").write_text("{}\n")
    done = job(repo, "probe", IPROOFS_COMMIT="0" * 40, IPROOFS_UPLOAD="ns/ds", **env)
    assert done.returncode == 2
    log_of(repo, "upload: done")
    first, runs = (json.loads(x) for x in (tmp_path / "hf.log").read_text().splitlines())
    assert first["allow_patterns"] == ["*.json", "job.log", "controls/**"]
    assert ("**/.staging-*/io/**" in runs["ignore_patterns"]) is not dev
    assert "**/.staging-*/commitment/**" in runs["ignore_patterns"]


def test_serving_profile_binds_every_gpu(tmp_path: Path) -> None:
    """§4.6: IPROOFS_PROFILE=serving-h200x4-hosted binds GPUs 0 to 3 for the binding
    check, the self-test, the development install's engine check and every run (`--gpus`)."""
    repo, head, env = stubbed(tmp_path)
    done = job(repo, "run", "ref-serve", "fp-maverick-w1024-b24:1", IPROOFS_COMMIT=head,
               IPROOFS_JOB_BUDGET_S="5000", IPROOFS_PROFILE="serving-h200x4-hosted",
               **env)  # fmt: skip
    log = log_of(repo, "upload: skipped")
    assert done.returncode == 0, log
    seen = calls(tmp_path)
    assert "python - 0,1,2,3 serving-h200x4-hosted v0.1" in seen
    assert f"dev_install {DEV_IMAGE} 0,1,2,3" in seen
    (record,) = [c for c in seen if c.startswith("iproofs machine-record")]
    assert "--hosted --gpus 0,1,2,3 " in record
    (run,) = [c for c in seen if c.startswith("iproofs run ")]
    assert "--profile serving-h200x4-hosted --hosted --gpus 0,1,2,3 " in run
    assert "profile serving-h200x4-hosted; bound GPUs 0,1,2,3" in log


def test_step_fields_high_and_replay(tmp_path: Path) -> None:
    """A step's `:high` is a high-load production-serving job and `:from=DIR` replays the run
    DIR of the mounted bucket (§3.2, §4.5); an unknown field stops the job."""
    repo, head, env = stubbed(tmp_path)
    step = "fp-maverick-w1024-b24:1:high:from=runs/t/dev-results/v0.1/flashprove/r1"
    done = job(repo, "run", "ref-serve", step, IPROOFS_COMMIT=head, IPROOFS_JOB_BUDGET_S="5000",
               IPROOFS_PROFILE="serving-h200x4-hosted", IPROOFS_GPUS="4,5,6,7", **env)  # fmt: skip
    assert done.returncode == 0, log_of(repo, "upload: skipped")
    (run,) = [c for c in calls(tmp_path) if c.startswith("iproofs run ")]
    assert "--gpus 4,5,6,7 " in run
    assert "--load high --prompts-from /upload/runs/t/dev-results/v0.1/flashprove/r1" in run
    repo2, head2, env2 = stubbed(tmp_path / "again")
    bad = job(repo2, "run", "ref-serve", "fp-maverick-w1024-b24:1:fast", IPROOFS_COMMIT=head2,
              IPROOFS_JOB_BUDGET_S="5000", **env2)  # fmt: skip
    assert bad.returncode == 2
    assert "unknown step field fast" in log_of(repo2, "upload: skipped")


def test_serving_shm_below_the_profile_stops_before_the_weights(tmp_path: Path) -> None:
    """PC-SHM on a serving profile of several GPUs: /dev/shm below `shm_gib_min` (or
    unread) stops the job before any weights are fetched; a 1-GPU profile needs none."""
    repo, head, env = stubbed(tmp_path)
    done = job(repo, "run", "ref-serve", "fp-maverick-w1024-b24:1", IPROOFS_COMMIT=head,
               IPROOFS_JOB_BUDGET_S="5000", IPROOFS_PROFILE="serving-h200x4-hosted",
               STUB_SHM_NEED=str(10**18), **env)  # fmt: skip
    assert done.returncode == 3
    assert "stopping before any weights" in log_of(repo, "upload: skipped")
    assert not [c for c in calls(tmp_path) if c.startswith(("iproofs fetch-model", "iproofs run"))]


def test_serving_record_tokenizer_check_then_one_fetch(tmp_path: Path) -> None:
    """A serve-role step's record: its files without the weights and the engine's tokenizer
    load first, then the weights once; a later step on the same record fetches nothing (the
    run rehashes them). A failed tokenizer check fetches no weights."""
    repo, head, env = stubbed(tmp_path)
    steps = ("fp-maverick-w1024-b24:1", "fp-maverick-w1024-b24:1:high")
    done = job(repo, "run", "ref-serve", *steps, IPROOFS_COMMIT=head, IPROOFS_JOB_BUDGET_S="5000",
               IPROOFS_PROFILE="serving-h200x4-hosted", STUB_RECORD="rec", **env)  # fmt: skip
    log = log_of(repo, "upload: skipped")
    assert done.returncode == 0, log
    seen = calls(tmp_path)
    small = f"{repo.parent}/no-weights/rec"
    order = [seen.index(f"iproofs fetch-model --serving rec --no-weights {small}"),
             seen.index(f"dev_install --tokenizer-check {small}"),
             seen.index("iproofs fetch-model --serving rec")]  # fmt: skip
    assert order == sorted(order)
    assert [c for c in seen if c.startswith("iproofs fetch-model")] == [
        f"iproofs fetch-model --serving rec --no-weights {small}",
        "iproofs fetch-model --serving rec",
    ]
    assert len([c for c in seen if c.startswith("iproofs run ")]) == 2
    assert "done by an earlier step; the run rehashes it" in log
    repo2, head2, env2 = stubbed(tmp_path / "again")
    bad = job(repo2, "run", "ref-serve", steps[0], IPROOFS_COMMIT=head2,
              IPROOFS_JOB_BUDGET_S="5000", STUB_RECORD="rec", STUB_TOK_RC="1", **env2)  # fmt: skip
    assert bad.returncode == 1
    assert "the tokenizer check of rec failed" in log_of(repo2, "upload: skipped")
    seen = calls(tmp_path / "again")
    assert "iproofs fetch-model --serving rec" not in seen
    assert not [c for c in seen if c.startswith("iproofs run ")]


def test_keep_io_is_refused_for_flashprove_before_the_probe(tmp_path: Path) -> None:
    """keep-io uploads io/ and the commitment store; FlashProve's hold a weights copy and the
    prover's secret key, so the step is refused before anything is installed."""
    repo, head = checkout(tmp_path)
    done = job(repo, "run", "flashprove", "fp-maverick-w1024-b1:1:controls:keep-io",
               IPROOFS_COMMIT=head)  # fmt: skip
    assert done.returncode == 2
    log = log_of(repo, "upload: skipped")
    assert "keep-io is refused for flashprove" in log
    assert "probe exit" not in log


RUN_PATH = "runs/x/dev-results/v0.1/sash/r-1"


def stored(bucket: Path, *, done: bool = True, kept: bool = True, seed: bool = True) -> Path:
    """A run stored in the bucket by a keep-io job: run.json, manifest.json, io/proofs and
    commitment/, its folder's upload.done, and the split suite's seed record."""
    run = bucket / RUN_PATH
    for part in ("io/proofs", "commitment") if kept else ():
        (run / part).mkdir(parents=True)
    run.mkdir(parents=True, exist_ok=True)
    (run / "run.json").write_text("{}")
    (run / "manifest.json").write_text("{}")
    if done:
        (bucket / "runs/x/upload.done").write_text("dev-results bytes 1\n")
    if seed:
        (run / "controls-seed.json").write_text('{"control_seed": "0x0000000000000001"}')
    return run


@pytest.mark.parametrize(
    ("mode", "args", "setup", "message"),
    [
        ("controls", ["sash", RUN_PATH], {}, "usage: hf-job.sh controls"),
        ("controls", ["sash", RUN_PATH, "C1"], None, "set IPROOFS_UPLOAD_DIR"),
        (
            "controls",
            ["sash", RUN_PATH.replace("sash", "flashprove"), "C1"],
            {},
            "RUN_PATH must be",
        ),
        ("controls", ["sash", "runs/y/dev-results/v0.1/sash/r-1", "C1"], {}, "no stored run at"),
        ("controls", ["sash", RUN_PATH, "C1"], {"done": False}, "did not finish (no upload.done)"),
        ("controls", ["sash", RUN_PATH, "C1"], {"kept": False}, "no kept run at"),
        ("controls", ["sash", RUN_PATH, "C1"], {"seed": False}, "draw it once with hf-job.sh seed"),
        ("controls", ["sash", RUN_PATH, "C1,C9"], {}, "unknown control id 'C9'"),
        ("controls", ["sash", RUN_PATH, "sash-unsound-x"], {}, "unknown control id"),
        ("seed", ["sash"], {}, "usage: hf-job.sh seed SYSTEM RUN_PATH"),
        ("seed", ["sash", RUN_PATH], {}, "already has controls-seed.json"),
        ("merge", ["sash", RUN_PATH], {"seed": False}, "no part can have run"),
        ("publish", ["sash"], {}, "usage: hf-job.sh publish SYSTEM RUN_PATH"),
        ("publish", ["sash", RUN_PATH], {"done": False}, "did not finish (no upload.done)"),
        ("publish", ["sash", RUN_PATH], {}, "publish needs IPROOFS_PUBLISH_REPO"),
    ],
)
def test_stored_run_modes_refuse_before_the_probe(
    tmp_path: Path, mode: str, args: list[str], setup: dict[str, bool] | None, message: str
) -> None:
    """seed, controls and merge read a run kept with keep-io from the mounted bucket; what they
    cannot use is refused before the probe, the install and any copy."""
    repo, head = checkout(tmp_path)
    bucket = tmp_path / "bucket"
    bucket.mkdir()
    if setup is not None:
        stored(bucket, **setup)
    env = {"IPROOFS_UPLOAD_DIR": str(bucket)} if setup is not None else {}
    done = job(repo, mode, *args, IPROOFS_COMMIT=head, **env)
    assert done.returncode == 2
    log = log_of(repo, "upload:")
    assert message in log
    assert "probe exit" not in log
    assert "install the harness" not in log


def test_a_controlled_run_is_never_controlled_again(tmp_path: Path) -> None:
    repo, head = checkout(tmp_path)
    bucket = tmp_path / "bucket"
    (stored(bucket) / "controls.json").write_text("{}")
    for mode, args in (("controls", ["C1"]), ("seed", []), ("merge", [])):
        done = job(repo, mode, "sash", RUN_PATH, *args, IPROOFS_COMMIT=head,
                   IPROOFS_UPLOAD_DIR=str(bucket))  # fmt: skip
        assert done.returncode == 2
        assert "already has controls.json" in log_of(repo, "upload:")


def test_a_published_run_is_never_published_again(tmp_path: Path) -> None:
    repo, head = checkout(tmp_path)
    bucket = tmp_path / "bucket"
    (stored(bucket) / "published.json").write_text("{}")
    done = job(repo, "publish", "sash", RUN_PATH, IPROOFS_COMMIT=head,
               IPROOFS_UPLOAD_DIR=str(bucket), IPROOFS_PUBLISH_REPO="o/p",
               HF_TOKEN="hf_secret_x")  # fmt: skip
    assert done.returncode == 2
    log = log_of(repo, "upload:")
    assert "already has published.json" in log
    assert "install the harness" not in log


def test_controls_part_and_logs_are_uploaded(tmp_path: Path) -> None:
    """What a controls job leaves in out/controls (its part and the run's logs) goes to the
    bucket with the small files, before the run directories; a complete upload ends with
    upload.done."""
    repo, _ = checkout(tmp_path)
    part = repo.parent / "out/controls/controls-part-0000000000000001-abcdefabcdef.json"
    part.parent.mkdir(parents=True)
    part.write_text("{}")
    bucket = tmp_path / "bucket"
    bucket.mkdir()
    done = job(repo, "probe", IPROOFS_COMMIT="0" * 40, IPROOFS_UPLOAD_DIR=str(bucket))
    assert done.returncode == 2
    log_of(repo, "upload: done")
    (folder,) = (bucket / "runs").iterdir()
    assert (folder / "controls" / part.name).is_file()
    assert (folder / "upload.done").read_text().startswith("dev-results bytes ")


def test_keep_io_uploads_the_run_without_the_archive_copy(tmp_path: Path) -> None:
    """With keep-io, io/proofs holds the proof that .archive/ holds again as a tar: the upload
    leaves the tar out, logs its size, and copies the self-test record and the run."""
    repo, head = checkout(tmp_path)
    dev = repo.parent / "out/dev-results"
    (dev / ".archive/v0.1/sash").mkdir(parents=True)
    (dev / ".archive/v0.1/sash/r-1-p.tar").write_bytes(b"t" * 2048)
    (dev / "v0.1/sash/r-1/io/proofs/p").mkdir(parents=True)
    (dev / "v0.1/sash/r-1/io/proofs/p/part.bin").write_bytes(b"p" * 2048)
    (dev / ".selftest.json").write_text("{}")
    bucket = tmp_path / "bucket"
    bucket.mkdir()
    done = job(repo, "run", "sash", "sash-l31-8b-c1024:1:keep-io", IPROOFS_COMMIT=head,
               IPROOFS_UPLOAD_DIR=str(bucket))  # fmt: skip
    assert done.returncode == 3  # the install fails in this checkout; the upload still runs
    log = log_of(repo, "upload: done")
    assert "upload: .archive left out" in log
    (folder,) = (bucket / "runs").iterdir()
    assert (folder / "dev-results/v0.1/sash/r-1/io/proofs/p/part.bin").is_file()
    assert (folder / "dev-results/.selftest.json").is_file()
    assert not (folder / "dev-results/.archive").exists()
    assert (folder / "upload.done").is_file()


def test_keep_proofs_uploads_proofs_and_nothing_of_state(tmp_path: Path) -> None:
    """keep-proofs (STANDARD.md §10.5): the run keeps io/, then its upload keeps the proofs, the
    prompts and the commit and prove outputs, and the verifier side of the commitment store;
    the prover's state, a weights copy and the prover side never leave the job."""
    repo, head, env = stubbed(tmp_path)
    del env["IPROOFS_DEV_IMAGE"]
    run = repo.parent / "out/dev-results/v0.1/flashprove/r-1"
    kept = ["io/proofs/p/part.bin", "io/prompts.jsonl", "io/commit.out.json",
            "io/prove.out.json", "commitment/verifier/vk.bin"]  # fmt: skip
    dropped = ["io/state/s.bin", "io/fit/weights.gguf", "io/.hidden", "commitment/prover/isk"]
    for rel in kept + dropped:
        (run / rel).parent.mkdir(parents=True, exist_ok=True)
        (run / rel).write_bytes(b"x")
    bucket = tmp_path / "bucket"
    bucket.mkdir()
    done = job(repo, "run", "flashprove", "l1-maverick-p512-o512:1:keep-proofs",
               IPROOFS_COMMIT=head, IPROOFS_JOB_BUDGET_S="5000", IPROOFS_UPLOAD_DIR=str(bucket),
               **env)  # fmt: skip
    log = log_of(repo, "upload: done")
    assert done.returncode == 0, log
    (copied,) = (bucket / "runs").iterdir()
    copied_run = copied / "dev-results/v0.1/flashprove/r-1"
    assert [rel for rel in kept if not (copied_run / rel).is_file()] == []
    assert [rel for rel in dropped if (copied_run / rel).exists()] == []
    (run_call,) = [c for c in calls(tmp_path) if c.startswith("iproofs run ")]
    assert "--keep-io" in run_call


def test_the_controls_step_runs_one_part_in_this_container() -> None:
    text = SCRIPT.read_text()
    assert '"$IP" controls "$RUN" --hosted ${extra[@]+"${extra[@]}"}' in text
    assert '--provider "$PROVIDER" --only "$IDS" ${seed_args[@]+"${seed_args[@]}"}' in text
    assert 'SEED=$(record_seed "$READ_FROM/controls-seed.json")' in text  # never typed
    # a GPU host proves P1's trials only; without one, verifier-cpu-hosted runs every id (§6.4)
    assert 'extra=("${GPU_ARGS[@]}" --prove)' in text  # --gpu, or --gpus for several
    assert '--only P1 --prove --hosted "${GPU_ARGS[@]}"' in text  # a session step's `controls`
    assert "keep-io|keep-proofs) extra+=(--keep-io) ;;" in text
    assert "--control-suite" not in text  # a GPU job verifies nothing
    assert '"$IP" controls "$LOCAL" --draw-seed' in text
    assert '"$IP" controls "$LOCAL" --merge "${parts[@]}"' in text


@pytest.mark.parametrize("profile", ["prover-h200-hosted", "serving-h200x4-hosted"])
def test_every_job_uploads_through_the_bucket_api(tmp_path: Path, profile: str) -> None:
    """With HF_TOKEN and IPROOFS_UPLOAD_BUCKET, a production-serving job uploads as a prover
    job does: `hf buckets sync` twice (the records first), then the check file by file; the
    mounted bucket, still there for --prompts-from, gets a copy only when that check fails."""
    repo, head, env = stubbed(tmp_path)
    bucket = tmp_path / "bucket"
    bucket.mkdir()
    done = job(repo, "run", "ref-serve", "fp-maverick-w1024-b24:1", IPROOFS_COMMIT=head,
               IPROOFS_JOB_BUDGET_S="2000", IPROOFS_PROFILE=profile,
               IPROOFS_UPLOAD_BUCKET="ns/b", IPROOFS_UPLOAD_DIR=str(bucket),
               IPROOFS_LABEL="serving-x", **env)  # fmt: skip
    log = log_of(repo, "upload: FAILED or incomplete")
    assert done.returncode == 0, log
    syncs = [c for c in calls(tmp_path) if " hf buckets sync " in c]
    assert len(syncs) == 2, syncs
    assert all(" hf://buckets/ns/b/runs/" in c and "-serving-x " in c for c in syncs)
    assert "--exclude */io/*" in syncs[0]
    assert [c for c in calls(tmp_path) if " hf buckets ls ns/b --recursive" in c]
    assert "upload: out/ through the bucket API" in log
    # the stub bucket lists nothing back, so the check fails: the mount gets an unchecked copy,
    # with no upload.done, which no later job takes as a whole upload
    [folder] = (bucket / "runs").iterdir()
    assert (folder / "job.log").is_file()
    assert not (folder / "upload.done").exists()
    assert "hf_secret_x" not in log


def test_keep_io_sends_each_released_proof_and_retries_a_failed_upload(tmp_path: Path) -> None:
    """keep-io through the bucket API: a released proof (io/proofs/<id>) goes up on its own,
    under the run id, while one not yet released (.tmp-<id>) does not; a failed upload is tried
    again every IPROOFS_UPLOAD_RETRY_S until IPROOFS_UPLOAD_RETRY_STOP_S before the budget ends
    (10 min and 30 min in a job; seconds here)."""
    repo, head, env = stubbed(tmp_path)
    del env["IPROOFS_DEV_IMAGE"]
    staging = repo.parent / "out/dev-results/v0.1/sash/.staging-r-1/io/proofs"
    (staging / "req-0").mkdir(parents=True)
    (staging / "req-0/part.bin").write_bytes(b"p")
    (staging / ".tmp-req-1").mkdir()
    done = job(repo, "run", "sash", "sash-l31-8b-c1024:1:keep-io", IPROOFS_COMMIT=head,
               IPROOFS_JOB_BUDGET_S="4300", IPROOFS_UPLOAD_BUCKET="ns/b",
               IPROOFS_UPLOAD_RETRY_S="1", IPROOFS_UPLOAD_RETRY_STOP_S="4296",
               IPROOFS_LABEL="kept", **env)  # fmt: skip
    log = log_of(repo, "upload: FAILED or incomplete")
    assert done.returncode == 0, log
    syncs = [c for c in calls(tmp_path) if " hf buckets sync " in c]
    proof = [c for c in syncs if "/io/proofs/" in c]
    assert len(proof) == 1, proof
    assert proof[0].split()[-2].endswith("/dev-results/v0.1/sash/r-1/io/proofs/req-0")
    assert "-kept/dev-results/" in proof[0]
    assert "upload: proof r-1/req-0 sent" in log
    assert "upload: large files FAILED; next try in 1 s" in log  # the stub bucket lists nothing
    assert "upload: large files FAILED; no time left for another try" in log


def test_a_setup_job_makes_one_setup_and_uploads_its_archive(tmp_path: Path) -> None:
    """`hf-job.sh setup SYSTEM WORKLOAD[:level=ID]`: probe, install and binding check as a run,
    then one `iproofs run --make-setup` (no repetitions, no prompts, the development image
    without --keep-io), and the archive goes up with the record."""
    repo, head, env = stubbed(tmp_path)
    done = job(repo, "setup", "ref-serve", "l1-l31-8b-p512-o512:level=L1", IPROOFS_COMMIT=head,
               IPROOFS_JOB_BUDGET_S="2000", IPROOFS_UPLOAD_BUCKET="ns/b", **env)  # fmt: skip
    log = log_of(repo, "upload: FAILED or incomplete")  # the stub bucket lists nothing back
    assert done.returncode == 0, log
    seen = calls(tmp_path)
    (made,) = [c for c in seen if c.startswith("iproofs run ")]
    assert seen.index("iproofs fetch-model l1-l31-8b-p512-o512") < seen.index(made)
    assert "--workload l1-l31-8b-p512-o512 " in made
    assert "--make-setup --level L1" in made
    assert made.endswith(f"--image {DEV_IMAGE}")  # never --keep-io
    assert "--repetitions" not in made
    assert "--session" not in made
    syncs = [c for c in seen if " hf buckets sync " in c]
    assert syncs
    assert "--exclude *.tar" not in syncs[-1]


@pytest.mark.parametrize(("args", "message"), [
    (["sash"], "usage: hf-job.sh setup SYSTEM WORKLOAD"),
    (["flashprove", "fp-maverick-w1024-b1"], "setup is refused for flashprove"),
    (["sash", "l1-l31-8b-p512-o512:level=L1:session=1"], "a setup takes level=ID only"),
    (["sash", "l1-l31-8b-p512-o512:keep-io"], "a setup takes level=ID only"),
])  # fmt: skip
def test_a_setup_job_refuses_before_the_probe(
    tmp_path: Path, args: list[str], message: str
) -> None:
    repo, head = checkout(tmp_path)
    done = job(repo, "setup", *args, IPROOFS_COMMIT=head)
    assert done.returncode == 2
    log = log_of(repo, "upload: skipped")
    assert message in log
    assert "probe exit" not in log


SETUP_PATH = "runs/s/dev-results/v1.0/sash/_setups/2026-11-26-setup-sash-w-p-1"


def stored_setup(
    bucket: Path, *, done: bool = True, files: bool = True, path: str = SETUP_PATH
) -> None:
    folder = bucket / path
    folder.mkdir(parents=True)
    if files:
        (folder / "setup.json").write_text("{}")
        (folder / "state.tar").write_bytes(b"t")
    if done:
        (bucket / "runs/s/upload.done").write_text("dev-results bytes 1\n")


@pytest.mark.parametrize(("path", "store", "mounted", "message"), [
    (SETUP_PATH, {}, False, "set IPROOFS_UPLOAD_DIR"),
    ("runs/s/dev-results/v1.0/sash/r-1", {}, True, "setup= must be runs/"),
    (SETUP_PATH, {"done": False}, True, "did not finish (no upload.done)"),
    (SETUP_PATH, {"files": False}, True, "no setup at"),
])  # fmt: skip
def test_a_run_step_naming_a_setup_refuses_before_the_probe(
    tmp_path: Path, path: str, store: dict[str, bool], mounted: bool, message: str
) -> None:
    repo, head = checkout(tmp_path)
    bucket = tmp_path / "bucket"
    bucket.mkdir()
    stored_setup(bucket, done=store.get("done", True), files=store.get("files", True))
    env = {"IPROOFS_UPLOAD_DIR": str(bucket)} if mounted else {}
    step = f"l1-l31-8b-p512-o512:1:level=L1:session=1:keep-proofs:setup={path}"
    done = job(repo, "run", "sash", step, IPROOFS_COMMIT=head, **env)
    assert done.returncode == 2
    log = log_of(repo, "upload:")
    assert message in log
    assert "probe exit" not in log


@pytest.mark.parametrize("opts", ["level=L1:session=1", "level=L1:session=1:controls", "controls"])
def test_a_step_that_needs_its_kept_proofs_is_refused_without_them(
    tmp_path: Path, opts: str
) -> None:
    """§5.1, §6.4: a session verifies on verifier-cpu-hosted, and P1's trials prove from the
    run's kept state, so neither runs on a run that keeps nothing."""
    repo, head = checkout(tmp_path)
    done = job(repo, "run", "sash", f"l1-l31-8b-p512-o512:1:{opts}", IPROOFS_COMMIT=head)
    assert done.returncode == 2
    log = log_of(repo, "upload:")
    assert "add keep-proofs" in log
    assert "probe exit" not in log


def test_a_run_step_copies_its_setup_before_the_weights(tmp_path: Path) -> None:
    repo, head, env = stubbed(tmp_path)
    bucket = tmp_path / "bucket"
    bucket.mkdir()
    path = SETUP_PATH.replace("/sash/", "/ref-serve/")
    stored_setup(bucket, path=path)
    step = f"fp-maverick-w1024-b1:1:setup={path}"
    done = job(repo, "run", "ref-serve", step, IPROOFS_COMMIT=head, IPROOFS_JOB_BUDGET_S="5000",
               IPROOFS_UPLOAD_DIR=str(bucket), **env)  # fmt: skip
    log = log_of(repo, "upload: ")
    assert done.returncode == 0, log
    seen = calls(tmp_path)
    (run,) = [c for c in seen if c.startswith("iproofs run ")]
    local = repo.parent / "setups" / path.replace("/", "__")
    assert f"--setup {local} " in run
    assert (local / "state.tar").read_bytes() == b"t"
    assert "copy setup " in log
    assert log.index("copy setup ") < log.index("fetch-model fp-maverick-w1024-b1")


def test_two_setups_of_one_id_from_two_jobs_are_two_copies(tmp_path: Path) -> None:
    repo, head, env = stubbed(tmp_path)
    bucket = tmp_path / "bucket"
    bucket.mkdir()
    first = SETUP_PATH.replace("/sash/", "/ref-serve/")
    second = first.replace("runs/s/", "runs/t/")
    stored_setup(bucket, path=first)
    (bucket / second).mkdir(parents=True)
    (bucket / second / "setup.json").write_text("{}")
    (bucket / second / "state.tar").write_bytes(b"u")
    (bucket / "runs/t/upload.done").write_text("dev-results bytes 1\n")
    steps = [f"fp-maverick-w1024-b1:1:setup={p}" for p in (first, second)]
    done = job(repo, "run", "ref-serve", *steps, IPROOFS_COMMIT=head,
               IPROOFS_JOB_BUDGET_S="5000", IPROOFS_UPLOAD_DIR=str(bucket), **env)  # fmt: skip
    assert done.returncode == 0, log_of(repo, "upload: ")
    runs = [c for c in calls(tmp_path) if c.startswith("iproofs run ")]
    locals_ = [repo.parent / "setups" / p.replace("/", "__") for p in (first, second)]
    assert [f"--setup {local} " in run for run, local in zip(runs, locals_, strict=True)] == [
        True, True]  # fmt: skip
    assert [(local / "state.tar").read_bytes() for local in locals_] == [b"t", b"u"]


def test_upload_prunes_a_stopped_setup_run(tmp_path: Path) -> None:
    repo, _ = checkout(tmp_path)
    staging = repo.parent / "out/dev-results/v1.0/sash/_setups/.staging-s1"
    (staging / "io/state").mkdir(parents=True)
    (staging / "io/state/witness.bin").write_bytes(b"w" * 1024)
    (staging / "state.tar").write_bytes(b"partial")
    (staging / "logs").mkdir()
    (staging / "logs/harness.jsonl").write_text("{}\n")
    bucket = tmp_path / "bucket"
    bucket.mkdir()
    done = job(repo, "probe", IPROOFS_COMMIT="0" * 40, IPROOFS_UPLOAD_DIR=str(bucket))
    assert done.returncode == 2
    log_of(repo, "upload: done")
    (folder,) = (bucket / "runs").iterdir()
    copied = folder / "dev-results/v1.0/sash/_setups/.staging-s1"
    assert (copied / "logs/harness.jsonl").is_file()
    assert not (copied / "io").exists()
    assert not (copied / "state.tar").exists()


def test_prover_profile_of_eight_gpus_binds_every_gpu(tmp_path: Path) -> None:
    """§4.6: IPROOFS_PROFILE=prover-h200x8-hosted binds GPUs 0 to 7 (the count its id names)
    for the binding check, the self-test, the run and the commit of W' (`--gpus`)."""
    repo, head, env = stubbed(tmp_path)
    done = job(repo, "run", "ref-serve", "fp-maverick-w1024-b24:1:perturbed", IPROOFS_COMMIT=head,
               IPROOFS_JOB_BUDGET_S="5000", IPROOFS_PROFILE="prover-h200x8-hosted",
               **env)  # fmt: skip
    log = log_of(repo, "upload: skipped")
    assert done.returncode == 0, log
    seen, gpus = calls(tmp_path), ",".join(str(i) for i in range(8))
    assert f"python - {gpus} prover-h200x8-hosted v0.1" in seen
    (record,) = [c for c in seen if c.startswith("iproofs machine-record")]
    assert f"--hosted --gpus {gpus} " in record
    (perturbed,) = [c for c in seen if c.startswith("iproofs controls --prepare-perturbed")]
    assert f"--hosted --gpus {gpus} " in perturbed
    (run,) = [c for c in seen if c.startswith("iproofs run ")]
    assert f"--profile prover-h200x8-hosted --hosted --gpus {gpus} " in run
    assert " --gpu " not in " ".join(seen)
    assert f"profile prover-h200x8-hosted; bound GPUs {gpus}" in log


# What the campaign, lean-build and IPROOFS_LEAN tests need of `iproofs`: the records a setup
# run and each session write (a session's io/state a link into the in-place root, as the runner
# makes it), and the real `iproofs inputs`.
STUB_IPROOFS_RECORDS = """#!/usr/bin/env bash
echo "iproofs $*" >> "$STUB_LOG"
[ "${1:-}" = fetch-model ] && echo "fetch-model HF_TOKEN ${HF_TOKEN:+set}" >> "$STUB_LOG"
[ "${1:-}" = machine-record ] && { echo '{}'; exit 0; }
[ "${1:-}" = inputs ] && exec "$STUB_REAL_IPROOFS" "$@"
[ "${1:-}" = handoff ] && exec "$STUB_REAL_IPROOFS" "$@"
results="" in_place="" session="" make_setup=0 args=("$@")
for ((i = 0; i < ${#args[@]}; i++)); do
  case "${args[$i]}" in
    --results) results=${args[$((i + 1))]} ;;
    --in-place) in_place=${args[$((i + 1))]} ;;
    --session) session=${args[$((i + 1))]} ;;
    --make-setup) make_setup=1 ;;
  esac
done
if [ "${1:-}" = run ] && [ "$make_setup" = 1 ]; then
  mkdir -p "$results/v1.0/flashprove/_setups/S" "$in_place/setup/state"
  echo '{}' > "$results/v1.0/flashprove/_setups/S/setup.json"
  echo key > "$in_place/setup/state/private"
fi
if [ "${1:-}" = run ] && [ -n "$session" ]; then
  run="$results/v1.0/flashprove/r-$session"
  mkdir -p "$run/io/proofs/req-0" "$run/commitment/prover" "$run/commitment/verifier" "$run/logs"
  echo '{"status": "completed"}' > "$run/run.json"
  printf '{"session": {"slot": %s}, "commitment": {"commitment_id": "c-1"}}' "$session" \
    > "$run/manifest.json"
  echo "proof $session" > "$run/io/proofs/req-0/proof"
  echo '{"prompt": [5]}' > "$run/io/prompts.jsonl"
  echo vk > "$run/commitment/verifier/public.tar"
  echo sk > "$run/commitment/prover/private"
  echo '{}' > "$run/logs/harness.jsonl"
  ln -s "$in_place/setup/state" "$run/io/state"
fi
if [ "${1:-}" = controls ] && [ "${2:-}" = --prepare-perturbed ]; then
  mkdir -p "$results/v1.0/flashprove/_controls/$3" "$in_place/perturbed/state"
  echo '{"w_prime": "stub"}' > "$results/v1.0/flashprove/_controls/$3/perturbed.json"
  echo key > "$in_place/perturbed/state/private"
  exit "${STUB_PERTURB_RC:-0}"
fi
if [ "${1:-}" = controls ] && [ "${3:-}" = --only ] && [ "${4:-}" = P1 ]; then
  # P1 reads W''s perturbed commitment beside the run, as runner._perturbed does
  [ -f "$(dirname "$2")/_controls/l1-maverick-p512-o512-b120/perturbed.json" ] || exit 7
  mkdir -p "$2/controls-p1"
  echo '{"trials": 1}' > "$2/controls-p1/p1.json"
fi
exit 0
"""

# `uv` with `hf buckets sync|cp|ls` over a local folder, $STUB_BUCKET, which holds the bucket
# ns/b: what the bucket API would hold, listed as huggingface_hub 2.4.0 lists it.
STUB_UV_BUCKET = """#!/usr/bin/env python3
import fnmatch, os, shutil, sys
from pathlib import Path

args = sys.argv[1:]
with open(os.environ["STUB_LOG"], "a") as f:
    f.write("uv " + " ".join(args) + "\\n")
if args[:2] != ["tool", "run"] or "hf" not in args or "buckets" not in args:
    sys.exit(0)
bucket = Path(os.environ["STUB_BUCKET"])
words = args[args.index("buckets") + 1:]
command, words = words[0], words[1:]
excludes = [words[i + 1] for i, w in enumerate(words) if w == "--exclude"]
paths = [w for i, w in enumerate(words) if not w.startswith("-") and words[i - 1] != "--exclude"]


def remote(uri):
    for head in ("hf://buckets/ns/b", "ns/b"):
        if uri == head or uri.startswith(head + "/"):
            return bucket / uri[len(head):].strip("/")
    return None


if command == "ls":
    top = remote(paths[0])
    files = sorted(p for p in top.rglob("*") if p.is_file()) if top and top.is_dir() else []
    for p in files:
        print(f"{p.stat().st_size:>12}  2026-12-18 00:00:00  {p.relative_to(bucket).as_posix()}")
    sys.exit(0 if files or (top and top.exists()) else 1)
src, dst = paths
if command == "cp":
    origin, target = remote(src) or Path(src), remote(dst) or Path(dst)
    if not origin.is_file():
        sys.exit(1)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(origin, target)
    sys.exit(0)
origin, target = remote(src) or Path(src), remote(dst) or Path(dst)
if not origin.is_dir():
    sys.exit(1)
for p in origin.rglob("*"):
    rel = p.relative_to(origin).as_posix()
    if p.is_file() and not any(fnmatch.fnmatch(rel, x) for x in excludes):
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, target / rel)
"""


def recording(
    tmp_path: Path, files: dict[str, str] | None = None
) -> tuple[Path, str, dict[str, str]]:
    """`stubbed`, for a prover image (no development install), with STUB_IPROOFS_RECORDS."""
    repo, head, env = stubbed(tmp_path)
    for rel, text in (files or {}).items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)
    (repo / ".venv/bin/iproofs").write_text(STUB_IPROOFS_RECORDS)
    del env["IPROOFS_DEV_IMAGE"]
    env["STUB_REAL_IPROOFS"] = str(Path(sys.executable).parent / "iproofs")
    return repo, head, env


def bucket_api(tmp_path: Path, env: dict[str, str], bucket: Path) -> None:
    """`stubbed`'s uv answering `hf buckets` from `bucket`, the bucket ns/b."""
    shebang = STUB_UV_BUCKET.replace("/usr/bin/env python3", sys.executable, 1)
    (tmp_path / "bin/uv").write_text(shebang)
    env["STUB_BUCKET"] = str(bucket)


def with_bucket(tmp_path: Path, env: dict[str, str]) -> Path:
    """`bucket_api` on a new tmp_path/api-bucket."""
    bucket = tmp_path / "api-bucket"
    bucket.mkdir()
    bucket_api(tmp_path, env, bucket)
    return bucket


def test_a_campaign_sets_up_in_place_then_runs_its_sessions_and_p1(tmp_path: Path) -> None:
    """§10.5: `hf-job.sh campaign SYSTEM WORKLOAD:level=ID:perturbed` on prover-h200x8-hosted: one
    setup run in place, sessions 1 to 3 on it with their proofs kept and sent as released, W'
    set up in place, P1's trials proved on the first completed session; the records go up after
    each part, never io/ or the prover's side; the in-place state and every link to it are gone
    before the upload."""
    workload = "workloads/l1-maverick-p512-o512-b120.yaml"
    repo, head, env = recording(tmp_path, {workload: (ROOT / workload).read_text()})
    bucket = with_bucket(tmp_path, env)
    work = repo.parent
    done = job(repo, "campaign", "flashprove", "l1-maverick-p512-o512-b120:level=L1:perturbed",
               IPROOFS_COMMIT=head, IPROOFS_JOB_BUDGET_S="5000", IPROOFS_UPLOAD_BUCKET="ns/b",
               IPROOFS_PROFILE="prover-h200x8-hosted", IPROOFS_UPLOAD_RETRY_S="1",
               IPROOFS_UPLOAD_RETRY_STOP_S="4999", IPROOFS_LABEL="fp2", **env)  # fmt: skip
    log = log_of(repo, "upload: done")
    assert done.returncode == 0, log
    seen, gpus = calls(tmp_path), ",".join(str(i) for i in range(8))
    root, dev = work / "in-place", work / "out/dev-results"
    adapter_calls = [c for c in seen if c.startswith(("iproofs run ", "iproofs controls "))]
    assert len(adapter_calls) == 6, adapter_calls
    setup, *sessions, perturbed, p1 = adapter_calls
    assert f"--hosted --gpus {gpus} " in setup
    assert setup.endswith(f"--level L1 --in-place {root} --make-setup")
    for k, session in enumerate(sessions, 1):
        assert session.endswith(f"--level L1 --in-place {root} --session {k} --setup "
                                f"{dev}/v1.0/flashprove/_setups/S --keep-io")  # fmt: skip
    assert perturbed.startswith("iproofs controls --prepare-perturbed l1-maverick-p512-o512-b120")
    assert f"--gpus {gpus} --level L1 --results {dev} --in-place {root}" in perturbed
    assert p1.startswith(f"iproofs controls {dev}/v1.0/flashprove/r-1 --only P1 --prove")
    assert p1.endswith(f"--in-place {root}")
    assert seen.index("iproofs fetch-model l1-maverick-p512-o512-b120") < seen.index(setup)
    # Meta's repository is gated: fetch-model alone gets the token, no adapter run does
    assert "fetch-model HF_TOKEN set" in seen
    records = [c for c in seen if f" hf buckets sync {work}/out " in c]
    assert len(records) >= 5  # after the setup, each session and W', then the final upload
    for sync in records[:5]:
        assert "-fp2 " in sync
        for part in ("*/io/*", "*/commitment/prover/*", "*/prover-ro/*", "*/.staging-*"):
            assert f"--exclude {part}" in sync, sync
    for k in (1, 2, 3):
        assert f"upload: proof r-{k}/req-0 sent" in log
    assert not os.path.lexists(root)
    for k in (1, 2, 3):
        run = dev / f"v1.0/flashprove/r-{k}"
        assert not os.path.lexists(run / "io/state")
        assert (run / "io/proofs/req-0").is_dir()
        assert not (run / "commitment/prover").exists()  # keep-proofs
    assert "hf_secret_x" not in log
    # the hand-off: the pointer, then each session's kept files and record, nothing of the state
    (folder,) = (bucket / "runs").iterdir()
    pointer = json.loads((bucket / "handoff/fp2.json").read_text())
    assert (pointer["folder"], pointer["commit"]) == (f"runs/{folder.name}", head)
    for k in (1, 2, 3):
        record = json.loads((folder / f"sessions/slot-{k}.json").read_text())
        assert (record["slot"], record["commitment_id"]) == (k, "c-1")
        assert sorted(record["files"]) == [
            "commitment/verifier/public.tar", "io/prompts.jsonl", "io/proofs/req-0/proof",
            "logs/harness.jsonl", "manifest.json", "run.json"]  # fmt: skip
        stored = folder / record["run_path"]
        assert (stored / "commitment/verifier/public.tar").read_text() == "vk\n"  # a tar goes up
    assert not [p for p in bucket.rglob("*") if p.name in {"private", "state"}]


def test_a_stopped_campaign_never_uploads_its_in_place_state(tmp_path: Path) -> None:
    """The exit trap deletes the in-place root and the links to it before any upload, whatever
    stopped the job."""
    repo, _ = checkout(tmp_path)
    root = repo.parent / "in-place/setup/state"
    root.mkdir(parents=True)
    (root / "private").write_text("key")
    run = repo.parent / "out/dev-results/v1.0/flashprove/r-1/io"
    run.mkdir(parents=True)
    (run / "state").symlink_to(root)
    bucket = tmp_path / "bucket"
    bucket.mkdir()
    done = job(repo, "probe", IPROOFS_COMMIT="0" * 40, IPROOFS_UPLOAD_DIR=str(bucket))
    assert done.returncode == 2
    log = log_of(repo, "upload: done")
    assert "in-place: " in log
    assert not os.path.lexists(repo.parent / "in-place")
    assert not os.path.lexists(run / "state")
    (folder,) = (bucket / "runs").iterdir()
    assert not [p for p in folder.rglob("*") if p.name == "private"]


@pytest.mark.parametrize(("args", "message"), [
    (["flashprove"], "usage: hf-job.sh campaign SYSTEM WORKLOAD"),
    (["flashprove", "l1-maverick-p512-o512-b120:probe"], "add level=ID"),
    (["flashprove", "l1-maverick-p512-o512-b120:level=L1:prompt=18"], "with probe"),
    (["flashprove", "l1-maverick-p512-o512-b120:level=L1:probe:prompt=x"], "with probe"),
    (["flashprove", "l1-maverick-p512-o512-b120:level=L1:keep-io"], "a campaign takes level=ID"),
    (["flashprove", "l1-maverick-p512-o512-b120:level=L1:campaign=c"], "a campaign takes level=ID"),
    (["flashprove", "l1-maverick-p512-o512-b120:level=L1:sessions=1,1"], "lists slots once each"),
    (["flashprove", "l1-maverick-p512-o512-b120:level=L1"], "IPROOFS_UPLOAD_BUCKET"),
])  # fmt: skip
def test_a_campaign_refuses_before_the_probe(tmp_path: Path, args: list[str], message: str) -> None:
    repo, head = checkout(tmp_path)
    done = job(repo, "campaign", *args, IPROOFS_COMMIT=head)
    assert done.returncode == 2
    log = log_of(repo, "upload: skipped")
    assert message in log
    assert "probe exit" not in log


W_PRIME = "l1-maverick-p512-o512-b120:level=L1:campaign=campaign"


@pytest.mark.parametrize(("args", "env", "message"), [
    (["flashprove", "l1-maverick-p512-o512-b120:level=L1"], {}, "give level=ID and campaign"),
    (["flashprove", "l1-maverick-p512-o512-b120:campaign=c"], {}, "give level=ID and campaign"),
    (["flashprove", f"{W_PRIME}:sessions=1"], {}, "a w-prime job takes level=ID and campaign"),
    (["flashprove", W_PRIME], {"IPROOFS_UPLOAD_BUCKET": "ns/b"}, "IPROOFS_HANDOFF_WAIT_S"),
    (["flashprove", W_PRIME], {"IPROOFS_UPLOAD_BUCKET": "ns/b", "IPROOFS_HANDOFF_WAIT_S": "60",
                               "IPROOFS_HANDOFF_POLL_S": "0"}, "IPROOFS_HANDOFF_POLL_S"),
    (["flashprove", W_PRIME], {"IPROOFS_UPLOAD_RESERVE_S": "x"}, "IPROOFS_UPLOAD_RESERVE_S"),
])  # fmt: skip
def test_a_w_prime_job_refuses_before_the_probe(
    tmp_path: Path, args: list[str], env: dict[str, str], message: str
) -> None:
    repo, head = checkout(tmp_path)
    done = job(repo, "w-prime", *args, IPROOFS_COMMIT=head, **env)
    assert done.returncode == 2
    log = log_of(repo, "upload: skipped")
    assert message in log
    assert "probe exit" not in log


LEAN_BUILD = """#!/usr/bin/env bash
set -euo pipefail
echo "building into $1"
mkdir -p "$1/programs/tree"
printf 'klv' > "$1/programs/klv" && chmod 755 "$1/programs/klv"
printf 'lower' > "$1/programs/tree/lower"
[ "${STUB_LEAN_RC:-0}" = 0 ] || exit "$STUB_LEAN_RC"
"""


def test_a_lean_build_job_stores_the_programs_by_digest(tmp_path: Path) -> None:
    """`hf-job.sh lean-build SYSTEM`: no probe, no GPU; the system's lean-build.sh writes
    OUT/programs, stored under out/inputs/lean/<hex> (MANIFEST's sha256), and uploaded."""
    repo, head, env = recording(tmp_path, {"systems/flashprove/lean-build.sh": LEAN_BUILD})
    bucket = tmp_path / "bucket"
    bucket.mkdir()
    done = job(repo, "lean-build", "flashprove", IPROOFS_COMMIT=head,
               IPROOFS_UPLOAD_DIR=str(bucket), **env)  # fmt: skip
    log = log_of(repo, "upload: done")
    assert done.returncode == 0, log
    assert "probe exit" not in log
    assert not [c for c in calls(tmp_path) if c.startswith(("python -", "iproofs machine-record"))]
    assert "building into" in (repo.parent / "out/lean-build.log").read_text()
    (stored,) = (repo.parent / "out/inputs/lean").iterdir()
    manifest = (stored / "MANIFEST").read_bytes()
    assert stored.name == hashlib.sha256(manifest).hexdigest()
    assert [line.split()[1:] for line in manifest.decode().splitlines()] == [
        ["0755", "klv"], ["0644", "tree/lower"]]  # fmt: skip
    assert f"lean-build: stored as inputs/lean/{stored.name}" in log
    (folder,) = (bucket / "runs").iterdir()
    assert (folder / "inputs/lean" / stored.name / "programs/tree/lower").read_text() == "lower"


def test_a_failed_lean_build_stores_nothing(tmp_path: Path) -> None:
    repo, head, env = recording(tmp_path, {"systems/flashprove/lean-build.sh": LEAN_BUILD})
    done = job(repo, "lean-build", "flashprove", IPROOFS_COMMIT=head, STUB_LEAN_RC="1", **env)
    log_of(repo, "upload: skipped")
    assert done.returncode == 1
    assert not (repo.parent / "out/inputs").exists()


def stored_lean(bucket: Path, *, done: bool = True) -> str:
    """A lean-build job's upload in the mounted bucket; returns IPROOFS_LEAN."""
    from iproofs.inputs import pack  # noqa: PLC0415

    programs = bucket.parent / "programs"
    (programs / "tree").mkdir(parents=True)
    (programs / "klv").write_text("klv")
    (programs / "klv").chmod(0o755)
    (programs / "tree/lower").write_text("lower")
    into = bucket / "runs/L/inputs/lean"
    into.mkdir(parents=True)
    hexdigest = pack(programs, into).removeprefix("sha256:")
    for path in (into / hexdigest).rglob("*"):  # the bucket keeps no modes
        path.chmod(0o755 if path.is_dir() else 0o644)
    if done:
        (bucket / "runs/L/upload.done").write_text("dev-results bytes 0\n")
    return f"runs/L/inputs/lean/{hexdigest}"


def test_iproofs_lean_is_loaded_and_checked_before_the_weights(tmp_path: Path) -> None:
    """IPROOFS_LEAN: the stored input is copied from the mounted bucket and checked file by file
    (its modes back from MANIFEST) before any weights, and every run is given it (--inputs)."""
    workload = "workloads/sash-l31-8b-c1024.yaml"
    repo, head, env = recording(tmp_path, {workload: (ROOT / workload).read_text()})
    bucket = tmp_path / "bucket"
    bucket.mkdir()
    lean = stored_lean(bucket)
    done = job(repo, "run", "sash", "sash-l31-8b-c1024:1", IPROOFS_COMMIT=head,
               IPROOFS_JOB_BUDGET_S="5000", IPROOFS_UPLOAD_DIR=str(bucket), IPROOFS_LEAN=lean,
               **env)  # fmt: skip
    log = log_of(repo, "upload: done")
    assert done.returncode == 0, log
    seen, inputs = calls(tmp_path), repo.parent / "inputs"
    (load,) = [c for c in seen if c.startswith("iproofs inputs load ")]
    assert load == f"iproofs inputs load {bucket}/{lean} {inputs}/lean"
    (run,) = [c for c in seen if c.startswith("iproofs run ")]
    assert seen.index(load) < seen.index("iproofs fetch-model sash-l31-8b-c1024") < seen.index(run)
    assert "fetch-model HF_TOKEN " in seen  # an ungated licence: fetched without the token
    assert run.endswith(f"--inputs {inputs}")
    klv = inputs / "lean/programs/klv"
    assert (klv.read_text(), klv.stat().st_mode & 0o777) == ("klv", 0o755)


@pytest.mark.parametrize(("mode", "lean", "message"), [
    ("run", "runs/L/lean", "IPROOFS_LEAN must be runs/<folder>/inputs/lean/<hex>"),
    ("run", None, "did not finish (no upload.done)"),
    ("probe", None, "IPROOFS_LEAN is for the modes that run the adapter"),
])  # fmt: skip
def test_iproofs_lean_refuses_before_the_probe(
    tmp_path: Path, mode: str, lean: str | None, message: str
) -> None:
    repo, head = checkout(tmp_path)
    bucket = tmp_path / "bucket"
    bucket.mkdir()
    stored = stored_lean(bucket, done=False)
    args = ["sash", "sash-l31-8b-c1024:1"] if mode == "run" else []
    done = job(repo, mode, *args, IPROOFS_COMMIT=head, IPROOFS_UPLOAD_DIR=str(bucket),
               IPROOFS_LEAN=lean or stored)  # fmt: skip
    assert done.returncode == 2
    log = log_of(repo, "upload: done")
    assert message in log
    assert "probe exit" not in log


MAVERICK = "workloads/l1-maverick-p512-o512-b120.yaml"
H200X8 = {"IPROOFS_JOB_BUDGET_S": "5000", "IPROOFS_UPLOAD_BUCKET": "ns/b",
          "IPROOFS_PROFILE": "prover-h200x8-hosted", "IPROOFS_UPLOAD_RETRY_S": "1",
          "IPROOFS_UPLOAD_RETRY_STOP_S": "4999"}  # fmt: skip


def campaign_in(tmp_path: Path, bucket: Path, *flags: str) -> tuple[str, str]:
    """A campaign job of plan job `campaign` (label flashprove-campaign) in its own checkout,
    uploading to `bucket`; returns its commit and log."""
    repo, head, env = recording(tmp_path, {MAVERICK: (ROOT / MAVERICK).read_text()})
    bucket_api(tmp_path, env, bucket)
    step = ":".join(("l1-maverick-p512-o512-b120", *flags))
    done = job(repo, "campaign", "flashprove", step, IPROOFS_COMMIT=head,
               IPROOFS_LABEL="flashprove-campaign", **H200X8, **env)  # fmt: skip
    log = log_of(repo, "upload: done")
    assert done.returncode == 0, log
    return head, log


def w_prime_in(
    tmp_path: Path, bucket: Path, head: str, later: str | None = None, **extra: str
) -> tuple[subprocess.CompletedProcess[str], str, list[str]]:
    """The w-prime job of that campaign in its own checkout: its result, log and calls. With
    `later`, a path: the job runs a commit after the campaign's that changes that file, and
    names the campaign's commit in IPROOFS_HANDOFF_COMMIT."""
    repo, mine, env = recording(tmp_path, {MAVERICK: (ROOT / MAVERICK).read_text()})
    assert mine == head  # one commit, as launch gives both jobs
    if later is not None:
        (repo / later).parent.mkdir(parents=True, exist_ok=True)
        (repo / later).write_text("a later commit's\n")
        for argv in (["add", later], ["commit", "-q", "-m", "later"]):
            subprocess.run(["git", "-C", str(repo), *argv], check=True, env={**env, **GIT_AUTHOR})
        mine = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True,
                              capture_output=True, text=True).stdout.strip()  # fmt: skip
        extra = {"IPROOFS_HANDOFF_COMMIT": head, **extra}
    bucket_api(tmp_path, env, bucket)
    done = job(repo, "w-prime", "flashprove", W_PRIME, IPROOFS_COMMIT=mine,
               IPROOFS_LABEL="flashprove-w-prime", IPROOFS_HANDOFF_WAIT_S="2",
               IPROOFS_HANDOFF_POLL_S="1", **(H200X8 | extra), **env)  # fmt: skip
    return done, log_of(repo, "upload: "), calls(tmp_path)


def test_a_w_prime_job_proves_p1_on_the_session_its_campaign_hands_off(tmp_path: Path) -> None:
    """§10.5: the campaign on one host hands off session 1 through the bucket; the W' job on
    another sets W' up in place, takes that session (its pointer at the job's commit, every file
    checked against its record), proves P1's trials on it and uploads W''s commitment and the
    trials in the run's layout, nothing of either state."""
    bucket = tmp_path / "api-bucket"
    bucket.mkdir()
    head, _ = campaign_in(tmp_path / "a", bucket, "level=L1", "sessions=1")
    done, log, seen = w_prime_in(tmp_path / "b", bucket, head)
    assert done.returncode == 0, log
    work = tmp_path / "b/work"
    perturb = [c for c in seen if c.startswith("iproofs controls --prepare-perturbed ")]
    p1 = [c for c in seen if c.startswith("iproofs controls ") and " --only P1 --prove " in c]
    assert len(perturb) == len(p1) == 1
    assert seen.index(perturb[0]) < seen.index(p1[0])
    copy = work / "handoff-copy/dev-results/v1.0/flashprove/r-1"
    assert p1[0].startswith(f"iproofs controls {copy} --only P1 --prove --hosted --gpus 0,1")
    assert p1[0].endswith(f"--in-place {work}/in-place")
    assert "every file checked against its record" in log
    folder = next(p for p in (bucket / "runs").iterdir() if p.name.endswith("-flashprove-w-prime"))
    mine = folder / "dev-results/v1.0/flashprove"
    assert (mine / "_controls/l1-maverick-p512-o512-b120/perturbed.json").is_file()
    assert json.loads((mine / "r-1/controls-p1/p1.json").read_text()) == {"trials": 1}
    assert (folder / "upload.done").is_file()
    assert not [p for p in bucket.rglob("*") if p.name in ("private", "state")]
    assert not os.path.lexists(work / "in-place")


@pytest.mark.parametrize(
    ("later", "takes"),
    [
        ("systems/flashprove/plan.yaml", True),
        ("harness/src/iproofs/adapter.py", True),
        ("systems/flashprove/adapter.py", False),
    ],
)
def test_a_w_prime_job_takes_an_earlier_commits_campaign_only_if_it_runs_the_same_code(
    tmp_path: Path, later: str, takes: bool
) -> None:
    """A W' launched after its campaign, at a commit that fills in the plan: it names the
    campaign's commit (IPROOFS_HANDOFF_COMMIT) and proves P1 on its session, also when the later
    commit changes the harness (recorded, never keyed); one that changes the adapter stops the
    job before any weights."""
    bucket = tmp_path / "api-bucket"
    bucket.mkdir()
    head, _ = campaign_in(tmp_path / "a", bucket, "level=L1", "sessions=1")
    done, log, seen = w_prime_in(tmp_path / "b", bucket, head, later=later)
    p1 = [c for c in seen if c.startswith("iproofs controls ") and " --only P1 --prove " in c]
    if takes:
        assert done.returncode == 0, log
        assert len(p1) == 1
    else:
        assert done.returncode == 2, log
        assert not p1
        assert not [c for c in seen if c.startswith("iproofs fetch-model ")]


@pytest.mark.parametrize("case", ["no campaign", "another commit", "earlier launch",
                                  "changed file"])  # fmt: skip
def test_a_w_prime_job_takes_only_its_campaigns_session_as_handed_off(
    tmp_path: Path, case: str
) -> None:
    """No pointer, a pointer of another commit or of a campaign that started over
    IPROOFS_HANDOFF_SKEW_S before the job (an earlier launch's), or a stored file unlike its
    record: the job waits IPROOFS_HANDOFF_WAIT_S, proves nothing, and still uploads W''s
    commitment (C3)."""
    bucket = tmp_path / "api-bucket"
    bucket.mkdir()
    if case == "no campaign":
        head = recording(tmp_path / "c", {MAVERICK: (ROOT / MAVERICK).read_text()})[1]
    else:
        head, _ = campaign_in(tmp_path / "a", bucket, "level=L1", "sessions=1")
    if case == "another commit":
        pointer = bucket / "handoff/flashprove-campaign.json"
        pointer.write_text(pointer.read_text().replace(head, "f" * 40))
    if case == "earlier launch":
        pointer = bucket / "handoff/flashprove-campaign.json"
        doc = json.loads(pointer.read_text())
        pointer.write_text(json.dumps(doc | {"started": int(doc["started"]) - 3601}))
    if case == "changed file":
        (proof,) = bucket.glob("runs/*/dev-results/v1.0/flashprove/r-1/io/proofs/req-0/proof")
        proof.write_text("other bytes\n")
    done, log, seen = w_prime_in(tmp_path / "b", bucket, head)
    assert done.returncode == 4, log
    assert not [c for c in seen if " --only P1 " in c]
    wanted = "does not match its record" if case == "changed file" else "no session of flashprove"
    assert wanted in log
    (folder,) = [p for p in (bucket / "runs").iterdir() if p.name.endswith("-flashprove-w-prime")]
    assert (folder / "dev-results/v1.0/flashprove/_controls/l1-maverick-p512-o512-b120"
            "/perturbed.json").is_file()  # fmt: skip


def test_a_campaign_probe_proves_one_prompt_and_hands_nothing_off(tmp_path: Path) -> None:
    """`probe:prompt=I`: each session the probe of §10.4 on the slot's prompt I alone; a probe
    is not a counted session, so no pointer and no session record."""
    bucket = tmp_path / "api-bucket"
    bucket.mkdir()
    campaign_in(tmp_path, bucket, "level=L1", "sessions=1", "probe", "prompt=18")
    (session,) = [c for c in calls(tmp_path) if c.startswith("iproofs run ") and "--session" in c]
    assert "--session 1 --probe --probe-prompt 18 --setup " in session
    assert not (bucket / "handoff").exists()
    assert not list(bucket.glob("runs/*/sessions"))


def test_a_campaign_outside_a_level_runs_the_workload_once_per_slot(tmp_path: Path) -> None:
    """Without level=, a trial (a toy's): each slot one run of the workload on the setup's
    state, no level, no hand-off."""
    bucket = tmp_path / "api-bucket"
    bucket.mkdir()
    repo, head, env = recording(tmp_path, {MAVERICK: (ROOT / MAVERICK).read_text()})
    bucket_api(tmp_path, env, bucket)
    done = job(repo, "campaign", "flashprove", "l1-maverick-p512-o512-b120:sessions=1,2",
               IPROOFS_COMMIT=head, **H200X8, **env)  # fmt: skip
    log = log_of(repo, "upload: done")
    assert done.returncode == 0, log
    runs = [c for c in calls(tmp_path) if c.startswith("iproofs run ")]
    assert len(runs) == 3
    assert not [c for c in runs if "--level" in c or "--session" in c]
    assert [c.count("--repetitions 1 --setup ") for c in runs] == [0, 1, 1]
    assert not (bucket / "handoff").exists()


def stored_handed_off(bucket: Path) -> None:
    """RUN_PATH as a campaign hands it off: its kept files and sessions/slot-1.json, before its
    folder's upload.done."""
    stored(bucket, done=False)
    (bucket / "runs/x/sessions").mkdir(parents=True)
    record = {"run_path": RUN_PATH.removeprefix("runs/x/"), "slot": 1}
    (bucket / "runs/x/sessions/slot-1.json").write_text(json.dumps(record))


def test_a_handed_off_session_is_stored_before_its_campaign_ends(tmp_path: Path) -> None:
    """§10.5: verify and the controls run per session while later sessions run: a session its
    campaign handed off counts as stored without the folder's upload.done."""
    repo, head, env = recording(tmp_path)
    bucket = tmp_path / "bucket"
    stored_handed_off(bucket)
    done = job(repo, "controls", "sash", RUN_PATH, "C1", IPROOFS_COMMIT=head,
               IPROOFS_UPLOAD_DIR=str(bucket), IPROOFS_PROFILE="verifier-cpu-hosted",
               **env)  # fmt: skip
    log = log_of(repo, "upload: ")
    assert "did not finish" not in log
    assert [c for c in calls(tmp_path) if c.startswith(f"iproofs controls {repo.parent}/stored/")]
    assert done.returncode == 0, log


def w_prime_folder(bucket: Path, *, p1: bool = True, done: bool = True) -> str:
    """A W' job's upload in the mounted bucket for RUN_PATH's system and release."""
    mine = bucket / "runs/w/dev-results/v0.1/sash"
    (mine / "_controls/wl").mkdir(parents=True)
    (mine / "_controls/wl/perturbed.json").write_text('{"w_prime": 1}')
    if p1:
        (mine / "r-1/controls-p1").mkdir(parents=True)
        (mine / "r-1/controls-p1/p1.json").write_text('{"trials": 1}')
        (mine / "r-1/controls-raw").mkdir()
        (mine / "r-1/controls-raw/raw.txt").write_text("raw")
    if done:
        (bucket / "runs/w/upload.done").write_text("dev-results bytes 1\n")
    return "runs/w"


STUB_IPROOFS_SEES = """#!/usr/bin/env bash
echo "iproofs $*" >> "$STUB_LOG"
[ "${1:-}" = machine-record ] && { echo '{}'; exit 0; }
if [ "${1:-}" = controls ]; then  # what the controls step finds beside and in its copy
  ls "$(dirname "$2")/_controls/wl" "$2/controls-p1" "$2/controls-raw" >> "$STUB_LOG" 2>&1
fi
exit 0
"""


def test_a_controls_job_reads_w_primes_commitment_and_trials(tmp_path: Path) -> None:
    """IPROOFS_W_PRIME on a verifier host: the W' job's perturbed commitment goes beside the
    copy, its P1 trials of this run into it, for C3 and P1's verify."""
    repo, head, env = recording(tmp_path)
    (repo / ".venv/bin/iproofs").write_text(STUB_IPROOFS_SEES)
    bucket = tmp_path / "bucket"
    stored(bucket)
    done = job(repo, "controls", "sash", RUN_PATH, "C3,P1", IPROOFS_COMMIT=head,
               IPROOFS_UPLOAD_DIR=str(bucket), IPROOFS_PROFILE="verifier-cpu-hosted",
               IPROOFS_W_PRIME=w_prime_folder(bucket), **env)  # fmt: skip
    log = log_of(repo, "upload: ")
    assert done.returncode == 0, log
    seen = calls(tmp_path)
    for name in ("perturbed.json", "p1.json", "raw.txt"):
        assert name in seen
    assert "P1's trials: runs/w/dev-results/v0.1/sash/r-1/controls-p1" in log


@pytest.mark.parametrize(("folder", "p1", "done", "message"), [
    ("runs/w/dev-results", True, True, "a W' job's upload folder"),
    ("runs/w", True, False, "its W' may be partial"),
])  # fmt: skip
def test_a_controls_job_refuses_a_w_prime_folder_it_cannot_use(
    tmp_path: Path, folder: str, p1: bool, done: bool, message: str
) -> None:
    repo, head = checkout(tmp_path)
    bucket = tmp_path / "bucket"
    stored(bucket)
    w_prime_folder(bucket, p1=p1, done=done)
    result = job(repo, "controls", "sash", RUN_PATH, "C3,P1", IPROOFS_COMMIT=head,
                 IPROOFS_UPLOAD_DIR=str(bucket), IPROOFS_W_PRIME=folder)  # fmt: skip
    assert result.returncode == 2
    log = log_of(repo, "upload: ")
    assert message in log
    assert "probe exit" not in log


def test_a_controls_job_needs_the_w_prime_jobs_trials_for_p1(tmp_path: Path) -> None:
    repo, head, env = recording(tmp_path)
    bucket = tmp_path / "bucket"
    stored(bucket)
    result = job(repo, "controls", "sash", RUN_PATH, "C3,P1", IPROOFS_COMMIT=head,
                 IPROOFS_UPLOAD_DIR=str(bucket), IPROOFS_PROFILE="verifier-cpu-hosted",
                 IPROOFS_W_PRIME=w_prime_folder(bucket, p1=False), **env)  # fmt: skip
    assert result.returncode == 2
    assert "no controls-p1/ for" in log_of(repo, "upload: ")
    assert not [c for c in calls(tmp_path) if c.startswith("iproofs controls ")]


UPSTREAM_TOY = """#!/usr/bin/env bash
echo "toy into $1 on $2 GPUs"
mkdir -p "$1/direct/example" && echo proof > "$1/direct/example/proof"
echo '{"step": "start.py demo", "exit_code": 3, "wanted": 0}' > "$1/steps.jsonl"
echo "client: PASSED"
echo "${STUB_TOY_LAST:-upstream-toy: done}"
exit "${STUB_TOY_RC:-0}"
"""


@pytest.mark.parametrize("rc", [0, 3])
def test_an_upstream_toy_job_stores_the_toys_folder_and_its_end(tmp_path: Path, rc: int) -> None:
    """`hf-job.sh upstream-toy SYSTEM`: after the probe and the self-test, the system's
    upstream-toy.sh on the bound GPUs; its folder, log, exit code and last lines are uploaded,
    whatever the toy ends with, and no run record is made."""
    repo, head, env = recording(tmp_path, {"systems/flashprove/upstream-toy.sh": UPSTREAM_TOY})
    bucket = tmp_path / "bucket"
    bucket.mkdir()
    done = job(repo, "upstream-toy", "flashprove", IPROOFS_COMMIT=head,
               IPROOFS_UPLOAD_DIR=str(bucket), IPROOFS_PROFILE="prover-h200-hosted",
               IPROOFS_UPLOAD_RESERVE_S="300", STUB_TOY_RC=str(rc),
               STUB_TOY_LAST="upstream-toy: done" if rc == 0 else "MISSING: 1 H100",
               **env)  # fmt: skip
    log = log_of(repo, "upload: done")
    assert done.returncode == rc, log
    seen = calls(tmp_path)
    assert "iproofs machine-record" in " ".join(seen)
    assert not [c for c in seen if c.startswith(("iproofs run ", "iproofs fetch-model"))]
    (folder,) = (bucket / "runs").iterdir()
    summary = json.loads((folder / "upstream-toy.json").read_text())
    assert (summary["exit_code"], summary["gpus"]) == (rc, 1)
    assert summary["steps"] == [{"step": "start.py demo", "exit_code": 3, "wanted": 0}]
    assert summary["last_lines"][-1] == ("upstream-toy: done" if rc == 0 else "MISSING: 1 H100")
    assert (folder / "upstream-toy/direct/example/proof").read_text() == "proof\n"
    assert "toy into" in (folder / "upstream-toy.log").read_text()


def test_an_upstream_toy_job_needs_the_systems_script(tmp_path: Path) -> None:
    repo, head = checkout(tmp_path)
    done = job(repo, "upstream-toy", "flashprove", IPROOFS_COMMIT=head)
    assert done.returncode == 2
    log = log_of(repo, "upload: ")
    assert "has no upstream-toy.sh" in log
    assert "probe exit" not in log


PROBE_FAILS_FLASHPROVE = """import json
print(json.dumps({"failed": [], "failed_flashprove": ["flashprove_read_only_host_register"]}))
"""


def test_a_host_failing_the_systems_own_requirements_stops_before_the_weights(
    tmp_path: Path,
) -> None:
    """probe.json's failed_<system> (FlashProve 2: read-only host registration, ECC, swap,
    MemTotal) stops the job with exit 3 after the probe, before fetch-model or any setup."""
    workload = "workloads/l1-maverick-p512-o512-b120.yaml"
    repo, head, env = recording(
        tmp_path,
        {
            workload: (ROOT / workload).read_text(),
            "docs/runbooks/host-probe.py": PROBE_FAILS_FLASHPROVE,
        },
    )
    with_bucket(tmp_path, env)
    done = job(repo, "campaign", "flashprove", "l1-maverick-p512-o512-b120:level=L1",
               IPROOFS_COMMIT=head, IPROOFS_JOB_BUDGET_S="5000", IPROOFS_UPLOAD_BUCKET="ns/b",
               IPROOFS_PROFILE="prover-h200x8-hosted", IPROOFS_UPLOAD_RETRY_S="1",
               IPROOFS_UPLOAD_RETRY_STOP_S="4999", **env)  # fmt: skip
    log = log_of(repo, "upload: done")
    assert done.returncode == 3, log
    assert "fails flashprove's own requirements (flashprove_read_only_host_register" in log
    assert not [c for c in calls(tmp_path) if c.startswith(("iproofs fetch-model", "iproofs run"))]
