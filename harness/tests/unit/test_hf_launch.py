"""`docs/runbooks/hf-job.sh launch` (STANDARD.md §10, §13): on the laptop, `iproofs plan check
--job`, then a clean tree and a pushed HEAD, then one `hf jobs run` with the plan's flavor,
timeout, image and arguments. Each refusal exits before `hf` is called."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from iproofs.plan import IMAGE_PULL_S

ROOT = Path(__file__).resolve().parents[3]
IPROOFS = Path(sys.executable).parent / "iproofs"
IMAGE = ("ghcr.io/openlabaiverification/iproofs-fake@sha256:"
         "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")  # fmt: skip
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}  # fmt: skip

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("git") is None or not IPROOFS.is_file(),
    reason="needs bash, git and the iproofs entry point",
)

# `uv run --quiet iproofs ...` runs this environment's iproofs; `hf` logs its arguments and lists
# a bucket of 100 bytes.
STUB_UV = f"""#!/usr/bin/env bash
[ "$1 $2 $3" = "run --quiet iproofs" ] || exit 99
shift 3
exec "{IPROOFS}" "$@"
"""
STUB_HF = """#!/usr/bin/env bash
printf '%s\\n' "$*" >> "$STUB_HF_LOG"
[ "$1 $2" = "buckets ls" ] && echo "100  2026-12-01 00:00:00  runs/x/job.log"
exit 0
"""


def plan(estimate_s: float | None) -> dict[str, object]:
    """The fake adapter's plan with one job on the H200 flavor."""
    calls = ("info", "setup", "commit", "prove", "verify", "perturb", "mutate_reply")
    return {
        "schema": "plan/1",
        "system": "fake",
        "kind": "test",
        "time_limits_s": {"prover-h200-hosted": {c: 60 if c == "prove" else 30 for c in calls}},
        "campaign": {
            "release": "v1.0",
            "in_flight": 1,
            "bucket_quota_bytes": 10**9,
            "platform_max_timeout_s": 172800,
            "round_trip": "checked by the test",
            "anonymous_pull": "checked by the test",
        },
        "jobs": [
            {
                "id": "session",
                "computes": "one fake session",
                "mode": "run",
                "args": ["fake", "fake-tiny-ci:1:keep-proofs"],
                "flavor": "h200",
                "profile": "prover-h200-hosted",
                "image": IMAGE,
                "timeout_s": 3600,
                "estimate_s": estimate_s,
                "saves_partial": True,
                "counted": False,
                "probe": False,
                "expected_bytes": 1000,
                "repeats": "no stored work",
            }
        ],
    }


def git(repo: Path, *argv: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), *argv], check=True, capture_output=True,
                          text=True, env={**os.environ, **GIT_ENV})  # fmt: skip
    return done.stdout.strip()


def checkout(tmp_path: Path, estimate_s: float | None = 600) -> tuple[Path, dict[str, str]]:
    """A clone of the tree `launch` reads, pushed to a bare remote, with the stubs on PATH."""
    repo = tmp_path / "repo"
    for rel in (
        "schema",
        "reference/v1.0.yaml",
        "docs/runbooks/hf-job.sh",
        "docs/runbooks/hf-jobs.md",
    ):
        src, dst = ROOT / rel, repo / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, dst) if src.is_dir() else shutil.copy(src, dst)
    (repo / "systems/fake").mkdir(parents=True)
    shutil.copy(ROOT / "schema/system/examples/valid/fake.yaml", repo / "systems/fake/system.yaml")
    (repo / "systems/fake/plan.yaml").write_text(json.dumps(plan(estimate_s)))
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "x")
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "push", "-q", "origin", "main")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, text in (("uv", STUB_UV), ("hf", STUB_HF)):
        (bin_dir / name).write_text(text)
        (bin_dir / name).chmod(0o755)
    secrets = tmp_path / "hf-job.secrets"
    secrets.write_text("HF_TOKEN=hf_secret_x\n")
    env = {"PATH": f"{bin_dir}:{os.environ['PATH']}", "HOME": str(tmp_path),
           "STUB_HF_LOG": str(tmp_path / "hf.log"), "IPROOFS_UPLOAD_BUCKET": "ns/b",
           "IPROOFS_SECRETS_FILE": str(secrets)}  # fmt: skip
    return repo, env


def launch(repo: Path, env: dict[str, str], job: str = "session") -> int:
    done = subprocess.run(["bash", str(repo / "docs/runbooks/hf-job.sh"), "launch", "fake", job],
                          check=False, capture_output=True, text=True, timeout=120,
                          env=env)  # fmt: skip
    return done.returncode


def hf_calls(tmp_path: Path) -> list[str]:
    path = tmp_path / "hf.log"
    return path.read_text().splitlines() if path.is_file() else []


def test_a_complete_plan_starts_one_job_with_the_plans_flavor_timeout_and_image(
    tmp_path: Path,
) -> None:
    repo, env = checkout(tmp_path)
    assert launch(repo, env) == 0
    runs = [c.split() for c in hf_calls(tmp_path) if c.startswith("jobs run ")]
    assert len(runs) == 1
    (argv,) = runs
    assert argv[argv.index("--flavor") + 1] == "h200"
    assert argv[argv.index("--timeout") + 1] == "3600"
    assert argv[argv.index("--") - 1] == IMAGE
    assert f"IPROOFS_COMMIT={git(repo, 'rev-parse', 'HEAD')}" in argv
    assert f"IPROOFS_JOB_BUDGET_S={3600 - IMAGE_PULL_S}" in argv
    assert argv[-3:] == ["run", "fake", "fake-tiny-ci:1:keep-proofs"]


def test_an_incomplete_plan_is_refused_before_hf(tmp_path: Path) -> None:
    repo, env = checkout(tmp_path, estimate_s=None)
    assert launch(repo, env) == 2
    assert hf_calls(tmp_path) == []


def test_a_dirty_tree_is_refused_before_hf(tmp_path: Path) -> None:
    repo, env = checkout(tmp_path)
    (repo / "systems/fake/entrypoint").write_text("changed, not committed\n")
    assert launch(repo, env) == 2
    assert hf_calls(tmp_path) == []


def test_an_unpushed_head_is_refused_before_hf(tmp_path: Path) -> None:
    repo, env = checkout(tmp_path)
    (repo / "systems/fake/README.md").write_text("a commit not pushed\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "y")
    assert launch(repo, env) == 2
    assert hf_calls(tmp_path) == []


def test_a_bucket_without_room_is_refused_before_the_job(tmp_path: Path) -> None:
    """§10.5: the quota covers what the bucket holds and the job's bytes times the jobs in
    flight; the stub bucket holds 100 bytes of a 1,000-byte quota, and the job adds 1,000."""
    repo, env = checkout(tmp_path)
    doc = json.loads((repo / "systems/fake/plan.yaml").read_text())
    doc["campaign"]["bucket_quota_bytes"] = 1000
    (repo / "systems/fake/plan.yaml").write_text(json.dumps(doc))
    git(repo, "commit", "-qam", "quota")
    git(repo, "push", "-q", "origin", "main")
    assert launch(repo, env) == 2
    assert not [c for c in hf_calls(tmp_path) if c.startswith("jobs run ")]
