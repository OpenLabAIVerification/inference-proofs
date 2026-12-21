"""Fake-system end-to-end runs (STANDARD.md §13: the fake systems end to end).

By default `docker` is the stand-in CLI in harness/tests/fixtures/fake-docker, so this module
runs anywhere. With IPROOFS_REAL_DOCKER=1 it builds the fake images from systems/*/Dockerfile
and runs real containers through the same DockerRunner (the fake-e2e CI job).
"""

import dataclasses
import json
import os
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from iproofs import cli
from iproofs.adapter import DockerRunner, InProcessRunner, StepResult
from iproofs.commands.results import import_run
from iproofs.level import CONSTANT_GROUPS
from iproofs.provenance import Host, file_records
from iproofs.runner import (
    JobSpec,
    LevelRun,
    Runner,
    VerifierEnvironment,
    controls_for_run,
    draw_seed,
    merge_controls,
    p1_prove_for_run,
    prepare_perturbed,
    reverify_run,
)
from iproofs.runview import RunView
from iproofs.schema import SchemaRegistry
from iproofs.setups import load_setup
from iproofs.validate import check_derived
from iproofs.validate.tree import validate_tree

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")
IMAGE = "local/in-process@sha256:" + "0" * 64
L1_CHANGE = "byte 0 of weights.bin raised by one"
REAL = os.environ.get("IPROOFS_REAL_DOCKER") == "1"
COPY = [
    "schema",
    "systems/fake",
    "systems/fake-broken",
    "workloads",
    "reference",
    "levels",
    "uv.lock",
    "pyproject.toml",
    "harness/tests/fixtures/prompts",
]
Image = Callable[..., str]


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A minimal repository holding the fake systems, so a run writes into its results/, and
    what the level names (its workloads and the other systems' system.yaml), so the level checks
    (no rung plan: its jobs' systems are not here)."""
    repo = tmp_path / "repo"
    named = [p.relative_to(ROOT).as_posix() for p in ROOT.glob("systems/*/system.yaml")]
    for rel in [*COPY, *named]:
        src, dst = ROOT / rel, repo / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        rung_plans = shutil.ignore_patterns("*-plan.yaml")
        shutil.copytree(src, dst, ignore=rung_plans) if src.is_dir() else shutil.copy(src, dst)
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", "fixture", "--no-gpg-sign"], check=True)
    monkeypatch.chdir(repo)
    monkeypatch.setenv("IPROOFS_FAKE_DELAY_S", "0.01")
    if not REAL:
        state = tmp_path / "docker-state"
        state.mkdir()
        fake_docker = ROOT / "harness/tests/fixtures/fake-docker"
        monkeypatch.setenv("PATH", f"{fake_docker}{os.pathsep}{os.environ['PATH']}")
        monkeypatch.setenv("FAKE_DOCKER_STATE", str(state))
    return repo


@pytest.fixture
def image(monkeypatch: pytest.MonkeyPatch) -> Image:
    """The image ID for a fake system, optionally with an injected prove fault."""

    def build(system: str, fault: str = "") -> str:
        pin = yaml.safe_load((ROOT / "systems" / system / "system.yaml").read_text())
        commit = pin["upstream"]["commit"]
        if not REAL:
            monkeypatch.setenv(
                "FAKE_DOCKER_ENTRYPOINT", str(ROOT / "systems" / system / "entrypoint")
            )
            monkeypatch.setenv("IPROOFS_FAKE_UPSTREAM", commit)
            monkeypatch.setenv("IPROOFS_FAKE_FAULT", fault)
            return "sha256:" + "0" * 64
        argv = ["docker", "build", "-q", "--build-arg", f"IPROOFS_FAKE_UPSTREAM={commit}"]
        argv += ["--build-arg", f"IPROOFS_FAKE_FAULT={fault}"] if fault else []
        argv += ["-f", str(ROOT / "systems" / system / "Dockerfile"), str(ROOT / "systems")]
        return subprocess.run(argv, check=True, capture_output=True, text=True).stdout.strip()

    return build


def iproofs_run(system: str, image_id: str, repetitions: int, *extra: str) -> int:
    """`iproofs run` as the end-to-end job writes it, plus the local image."""
    argv = ["run", "--system", system, "--workload", "fake-tiny-ci", "--profile", "ci-cpu"]
    argv += ["--repetitions", str(repetitions), "--results", "results", "--image", image_id]
    return cli.main([*argv, *extra])


def why(repo: Path) -> list[str]:
    """Failure messages of every run so far, for assertion messages."""
    runs = [json.loads(p.read_text()) for p in sorted((repo / "results").glob("*/*/*/run.json"))]
    return [f"{r['failure']['step']}: {r['failure']['message']}" for r in runs if r["failure"]]


def run_dirs(repo: Path, system: str) -> list[Path]:
    return sorted(p for p in (repo / "results/v0.1" / system).iterdir() if p.is_dir())


def read(run_dir: Path, name: str) -> dict[str, object]:
    doc: dict[str, object] = json.loads((run_dir / name).read_text())
    return doc


def controls(run_dir: Path) -> dict[str, str]:
    entries = read(run_dir, "controls.json")["controls"]
    assert isinstance(entries, list)
    return {c["id"]: c["outcome"] for c in entries}


def test_e2e_fake_and_fake_broken(repo: Path, image: Image) -> None:
    """Three sound runs, one weak-verifier run flagged, every record valid."""
    assert iproofs_run("fake", image("fake"), 3, "--control-suite") == 0, why(repo)
    assert iproofs_run("fake-broken", image("fake-broken"), 1, "--control-suite") == 0, why(repo)
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    assert validate_tree(repo) == []  # G2 to G9 over every produced file

    fake = run_dirs(repo, "fake")
    assert len(fake) == 3
    for d in fake:
        run = read(d, "run.json")
        assert run["status"] == "completed"
        manifest = read(d, "manifest.json")
        assert manifest["system"]["image"]["digest_kind"] == "config"  # type: ignore[index]
        metrics = run["metrics"]
        assert isinstance(metrics, dict)
        assert metrics["verdicts_accept_count"]["value"] == metrics["proofs_count"]["value"] == 6
        gpu = {k: v for k, v in metrics.items() if "gpu" in k}
        assert all(
            v["value"] is None and v["null_reason"] == "not_applicable" for v in gpu.values()
        )
        assert check_derived(d / "run.json", repo) == []  # iproofs derive --check

    # §6.2: the suite runs once per configuration, on the first successful repetition
    assert [(d / "controls.json").exists() for d in fake] == [True, False, False]
    found = controls(fake[0])
    applicable = {k: v for k, v in found.items() if v != "not_applicable"}
    # C5, C6 and C8 may end as invalid_call; every other applicable control must be rejected
    assert all(
        v == "rejected" or (k in {"C5", "C6", "C8"} and v == "invalid_call")
        for k, v in applicable.items()
    ), found

    (broken,) = run_dirs(repo, "fake-broken")
    found = controls(broken)
    outcomes = [v for v in found.values() if v != "not_applicable"]
    assert outcomes, found
    assert set(outcomes) == {"accepted"}, found  # the weak verifier is caught
    summary = read(broken, "controls.json")["summary"]
    assert isinstance(summary, dict)
    assert summary["passed"] == 0
    assert summary["accepted"] == len(outcomes)
    assert check_derived(broken / "run.json", repo) == []


def failure(repo: Path) -> dict[str, object]:
    (run_dir,) = run_dirs(repo, "fake")
    run = read(run_dir, "run.json")
    assert run["status"] == "failed"
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    assert validate_tree(repo) == []  # a failed run is a valid record
    found = run["failure"]
    assert isinstance(found, dict)
    return found


def test_failed_step_recorded(repo: Path, image: Image) -> None:
    assert iproofs_run("fake", image("fake", "exit"), 1) == 4
    found = failure(repo)
    assert (found["kind"], found["step"], found["exit_code"]) == ("adapter", "prove", 3), found[
        "message"
    ]
    assert "fake: injected prove failure" in found["last_lines"]  # type: ignore[operator]


def test_timeout_recorded(repo: Path, image: Image) -> None:
    system = repo / "systems/fake/system.yaml"
    system.write_text(system.read_text().replace("prove: 60", "prove: 2"))
    assert iproofs_run("fake", image("fake", "sleep"), 1) == 4
    found = failure(repo)
    assert (found["kind"], found["step"]) == ("timeout", "prove"), found["message"]


def test_path_traversal_rejected(repo: Path, image: Image) -> None:
    assert iproofs_run("fake", image("fake", "escape"), 1) == 4
    found = failure(repo)
    assert (found["kind"], found["step"]) == ("adapter", "prove"), found["message"]


def test_commitment_from_record(repo: Path, image: Image, monkeypatch: pytest.MonkeyPatch) -> None:
    """AGENTS.md rule 6: every verify call gets the commitment the harness recorded."""
    sent: list[dict[str, object]] = []
    used: list[list[dict[str, object]]] = []
    inner = DockerRunner.run

    def spy(self: DockerRunner, image: str, sub: str, io_dir: Path, **kw: Any) -> StepResult:
        if sub == "verify":
            sent.append(json.loads((io_dir / "job.json").read_text()))
            used.append(file_records(sorted((io_dir / "verifier").glob("*"))))
        return inner(self, image, sub, io_dir, **kw)

    monkeypatch.setattr(DockerRunner, "run", spy)
    assert iproofs_run("fake", image("fake"), 1) == 0, why(repo)
    (run_dir,) = run_dirs(repo, "fake")
    recorded = read(run_dir, "manifest.json")["commitment"]
    assert isinstance(recorded, dict)
    assert sent
    assert {job["commitment_id"] for job in sent} == {recorded["commitment_id"]}
    assert all(files == recorded["verifier_files"] for files in used)  # digests as recorded


@pytest.mark.skipif(not REAL, reason="needs real containers (IPROOFS_REAL_DOCKER=1)")
def test_network_none(repo: Path, image: Image) -> None:
    assert iproofs_run("fake", image("fake", "network"), 1) == 4
    found = failure(repo)
    assert (found["kind"], found["step"], found["exit_code"]) == ("adapter", "prove", 3), found[
        "message"
    ]
    assert any("network unreachable" in line for line in found["last_lines"])  # type: ignore[attr-defined]


# ---------------------------------------------------------------- §10.1: the campaign's job chain

L1_FAKE = {"IPROOFS_FAKE_UPSTREAM": "64168df9fd0706dfd955b6795fa6f535872dff78",
           "IPROOFS_FAKE_DELAY_S": "0", "IPROOFS_FAKE_L1": "1"}  # fmt: skip  # perturb, mutate
# the fake workload as a level asks for it: 8 + 1 tokens, 6 requests a session, slot 1
LEVEL = LevelRun("L1", "sha256:" + "b" * 64,
                 {g: "sha256:" + str(i) * 64 for i, g in enumerate(CONSTANT_GROUPS)},
                 "fake-rung", 1, 3, 6, 8, 1)  # fmt: skip


def round_trip(src: Path, dst: Path) -> Path:
    """A bucket upload or download: file bytes only, so modes and hard links are dropped."""
    shutil.copytree(src, dst, copy_function=shutil.copyfile, dirs_exist_ok=True)
    return dst


def test_campaign_chain(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """§10.1: setup, a counted session (kept proofs, no verify in its job), its re-verify on a
    verifier host, the controls seed, P1's prove trials on the session's host, the C1 to C3 and
    P1 parts on verifier hosts, the merge and the import, each job on its own copy of the run
    through a bucket round trip. The record holds the re-verify's verdicts and a passed suite,
    and the tree validates (§5.1, §6.2, §6.4)."""
    monkeypatch.setenv("IPROOFS_CACHE", str(tmp_path / "cache"))
    # the session job's results root, whose citations the import moves to results/
    monkeypatch.setattr("iproofs.commands.results.JOB_ROOT", f"{tmp_path / 'session/results'}/")
    host = Host(ROOT / "harness/tests/fixtures/host", run=lambda _: None, hosted=True)

    def runner(*, verifier: bool = False, **kw: Any) -> Runner:
        env = VerifierEnvironment(host, 3) if verifier else None
        containers = InProcessRunner(repo / "systems/fake/entrypoint", REGISTRY, env=L1_FAKE)
        return Runner(containers, root=repo, registry=REGISTRY, image=IMAGE, env=env, **kw)

    def job(name: str) -> Path:
        """A job's own copy of the run from the bucket, beside the release's W' record."""
        round_trip(tmp_path / "w", tmp_path / name / "results")
        return round_trip(bucket, tmp_path / name / "results/v0.1/fake" / bucket.name)

    def spec(results: Path) -> JobSpec:
        return JobSpec("fake", "fake-tiny-ci", 1, "ci-cpu", 1, False, str(results), "v0.1")

    prepare_perturbed(runner(level=LEVEL), spec(tmp_path / "w"), tmp_path / "cache", L1_CHANGE)
    setup = load_setup(runner(level=LEVEL).make_setup(spec(tmp_path / "setup")), REGISTRY)
    session = runner(level=LEVEL, setup=setup, replay_seed=7, keep_io=True)
    made = session.run(spec(tmp_path / "session/results"))
    assert read(made, "run.json")["status"] == "completed", read(made, "run.json")["failure"]
    proofs = read(made, "run.json")["proofs"]
    assert isinstance(proofs, list)
    assert {p["verdict"] for p in proofs} == {None}  # §6.4: no verify in the session's job
    bucket = round_trip(made, tmp_path / "bucket" / made.name)

    round_trip(reverify_run(runner(verifier=True), job("reverify")).parent.parent, bucket)
    round_trip(draw_seed(REGISTRY, job("seed")).parent, bucket)
    round_trip(p1_prove_for_run(runner(), job("p1-prove")).parent, bucket)
    parts = []
    for name, only in (("c1-c3", "C1,C2,C3"), ("p1", "P1")):
        part = controls_for_run(runner(verifier=True), job(name), only=[only])
        round_trip(part.parent, bucket)
        parts.append(bucket / part.name)
    round_trip(merge_controls(REGISTRY, job("merge"), parts).parent, bucket)

    imported = import_run(bucket, repo / "results", "v0.1")
    assert not list(imported.glob("controls-p1/*/proofs")) + list(imported.glob("io"))
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    found = validate_tree(repo)
    assert found == [], "\n".join(
        f"{f.gate} {f.rule} {f.path} {f.pointer} {f.message}" for f in found
    )
    view = RunView.read(imported)
    assert set(view.verdicts().values()) == {"accept"}
    assert len(view.verdicts()) == len(view.run["proofs"])  # type: ignore[arg-type]
    suite = read(imported, "controls.json")["controls"]
    assert isinstance(suite, list)
    by_id = {c["id"]: c for c in suite}
    assert list(by_id) == ["C1", "C2", "C3", "P1"]
    # C1 at the first and last position: a 1-token reply has no interior one
    assert [t["outcome"] for t in by_id["C1"]["trials"]] == ["rejected"] * 6
    assert [(by_id[c]["outcome"], by_id[c]["passed"]) for c in ("C2", "C3", "P1")] == [
        ("rejected", True)
    ] * 3


def test_in_place_campaign(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """§10.5: the in-place campaign of one job (hf-job.sh campaign): setup once with its state
    left in ROOT/setup/state, three sessions that link it and never set up again, each saved as
    it completes with its proofs, then W' set up in ROOT/perturbed/state and P1 proved there.
    The state is never copied: every session's io/state is the same folder, and no setup or
    record holds an archive of it."""
    monkeypatch.setenv("IPROOFS_CACHE", str(tmp_path / "cache"))
    root = tmp_path / "in-place"
    results = tmp_path / "job/results"
    spec = JobSpec("fake", "fake-tiny-ci", 1, "ci-cpu", 1, False, str(results), "v0.1")

    def runner(**kw: Any) -> Runner:
        containers = InProcessRunner(repo / "systems/fake/entrypoint", REGISTRY, env=L1_FAKE)
        return Runner(containers, root=repo, registry=REGISTRY, image=IMAGE, in_place=root, **kw)

    made = runner(level=LEVEL).make_setup(spec)
    assert not list(made.glob("*.tar"))
    assert not (made / "commitment/prover").exists()
    setup = load_setup(made, REGISTRY)
    assert setup.in_place
    assert setup.archive_digest is None
    state = root / "setup/state"
    inode = state.stat().st_ino
    sessions = []
    for k in (1, 2, 3):
        level = dataclasses.replace(LEVEL, slot=k)
        run = runner(level=level, setup=setup, replay_seed=7, keep_io=True).run(spec)
        doc = read(run, "run.json")
        assert doc["status"] == "completed", doc["failure"]
        assert (run / "io/state").resolve() == state.resolve()
        assert len(list((run / "io/proofs").iterdir())) == LEVEL.requests  # saved, kept
        phases = read(run, "io/commit.out.json")["phases"]
        assert isinstance(phases, list)
        assert [p["name"] for p in phases] == ["setup_check"]  # the site found, nothing remade
        assert doc["setup"]["archive_digest"] is None  # type: ignore[index]
        sessions.append(run)
    assert state.stat().st_ino == inode
    assert len({read(r, "run.json")["run_id"] for r in sessions}) == 3

    prepare_perturbed(runner(level=LEVEL), spec, tmp_path / "cache", L1_CHANGE)
    assert (root / "perturbed/made.json").is_file()
    trials = p1_prove_for_run(runner(), sessions[0])
    assert list(trials.glob("trial-*/prove.json"))
    assert (sessions[0] / "io/state").resolve() == state.resolve()  # P1 proved in its own io
