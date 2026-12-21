"""STANDARD.md §10.1 last bullet, §10.5: FlashProve 2's campaign as its chain of jobs on CPU, every
hand-off through a bucket round trip that keeps file bytes only (no mode, no hard link, no link).

The jobs, as systems/flashprove/plan.yaml and docs/runbooks/hf-job.sh run them, each on the host
it uses: the Lean build, whose programs are stored by digest (`iproofs inputs pack`) and loaded by
every later job (`iproofs inputs load`); the campaign on eight GPUs, which sets up in place and
runs three sessions on that state, each completed session's kept files staged as hard links
(`iproofs handoff stage`), sent and named by `sessions/slot-<K>.json` (`iproofs handoff record`);
W''s job on another eight GPUs, which sets up W' in place (C3's commit) and proves P1's trials on
the lowest slot it is handed (`iproofs handoff check`); and on verifier-cpu-hosted, each on its
own copy from the bucket while the campaign goes on, session K's re-verify, then session 1's
seed, its C1 to C3 part, its P1 part and the merge. The sessions are then imported from the
bucket. The tree, the hosts and the adapter's stub are test_flashprove_board.py's."""

import json
import os
import shutil
import stat
from pathlib import Path
from typing import Any

import pytest
from test_flashprove_board import (
    GPUS,
    REGISTRY,
    RELEASE,
    SLOTS,
    WORKLOAD,
    Campaign,
    N,
    lean_build_output,
    load_lean,
    make_repo,
    read,
)

from iproofs.commands.results import import_run
from iproofs.handoff import check_copy, load_record, session_record, stage
from iproofs.inputs import pack
from iproofs.level import load_level
from iproofs.runner import (
    controls_for_run,
    draw_seed,
    merge_controls,
    p1_prove_for_run,
    prepare_perturbed,
    reverify_run,
)
from iproofs.runview import RunView
from iproofs.setups import load_setup
from iproofs.workloads import default_cache

CAMPAIGN, W_PRIME = "runs/campaign", "runs/w-prime"  # the two jobs' upload folders
DEV = f"dev-results/{RELEASE}/flashprove"  # a run's folder under its job's upload folder


def round_trip(src: Path, dst: Path) -> Path:
    """A bucket upload or download: each file's bytes alone, so modes and hard links are lost.
    No link is ever sent: one left in a run would lead to the prover's state."""
    links = [p for p in [src, *src.rglob("*")] if p.is_symlink()]
    assert links == [], links
    shutil.copytree(src, dst, copy_function=shutil.copyfile, dirs_exist_ok=True)
    return dst


def files(folder: Path) -> set[str]:
    return {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}


def send_new(copy: Path, given: set[str], stored: Path) -> list[str]:
    """A job's upload into the stored run: the files it wrote in its copy, none of those it was
    `given`; a stored file is never replaced (§12). Returns them, by path."""
    new = sorted(files(copy) - given)
    for rel in new:
        assert not (stored / rel).exists(), rel
        (stored / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(copy / rel, stored / rel)
    return new


def link_counts(folder: Path) -> set[int]:
    return {p.stat().st_nlink for p in folder.rglob("*") if p.is_file()}


class Bucket:
    """The upload bucket, and each job's folder of its own under tmp/<job>/."""

    def __init__(self, tmp: Path, lean: Path) -> None:
        self.root, self.tmp, self.lean = tmp / "bucket", tmp, lean

    def stored(self, folder: str, run_id: str) -> Path:
        return self.root / folder / DEV / run_id

    def copy(self, job: str, stored: Path) -> Path:
        """A job's copy of a stored run, under its own results root (`copy_stored`)."""
        return round_trip(stored, self.tmp / job / "results" / RELEASE / "flashprove" / stored.name)

    def inputs(self, job: str) -> Path:
        """A job's Lean programs, loaded from the bucket (IPROOFS_LEAN)."""
        return load_lean(self.lean, self.tmp / job / "work")


def lean_build_job(tmp: Path) -> Path:
    """`hf-job.sh lean-build flashprove`: lean-build.sh's programs packed into out/inputs/lean and
    sent up; returns the stored input's folder in the bucket (IPROOFS_LEAN)."""
    out = tmp / "lean-build/out/inputs/lean"
    out.mkdir(parents=True)
    digest = pack(lean_build_output(tmp / "lean-build/work"), out).removeprefix("sha256:")
    return round_trip(out / digest, tmp / "bucket/runs/lean/inputs/lean" / digest)


def hand_off(bucket: Bucket, run: Path) -> Path:
    """`handoff_session`: a completed session's kept files staged as hard links, sent, and its
    record written to `sessions/slot-<K>.json`; returns the record in the bucket."""
    record = session_record(run, f"{DEV}/{run.name}")
    files: dict[str, str] = record["files"]  # type: ignore[assignment]
    staged = bucket.tmp / "campaign/work/handoff" / run.name
    stage(run, files, staged)
    assert max(link_counts(staged)) > 1  # each staged file is the run's own, linked
    round_trip(staged, bucket.stored(CAMPAIGN, run.name))
    shutil.rmtree(staged)
    path = bucket.root / CAMPAIGN / "sessions" / f"slot-{record['slot']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record))
    return path


def w_prime_job(c: Campaign, bucket: Bucket, record_path: Path) -> None:
    """`hf-job.sh w-prime`: W' set up in place on its own host (`--prepare-perturbed`, C3's setup
    and commit), its records sent; the handed-off session copied and checked against its record,
    P1's trials proved on W''s state and sent beside the session in this job's folder."""
    job = c.tmp / "w-prime"
    inputs = bucket.inputs("w-prime")
    change = load_level(c.repo, "L1", registry=REGISTRY).systems["flashprove"].model_change
    runner = c.prover(inputs, in_place=job / "in-place")
    prepare_perturbed(runner, c.spec(job / "dev-results"), default_cache(), change)
    controls = job / "dev-results" / RELEASE / "flashprove" / "_controls"
    round_trip(controls, bucket.root / W_PRIME / DEV / "_controls")
    record = load_record(record_path)
    taken = round_trip(bucket.root / CAMPAIGN / record["run_path"],
                       job / "handoff-copy" / record["run_path"])  # fmt: skip
    assert check_copy(taken, record) == []
    (taken.parent / "_controls").symlink_to(controls)
    p1 = p1_prove_for_run(c.prover(inputs, in_place=job / "in-place"), taken)
    round_trip(p1, bucket.stored(W_PRIME, taken.name) / p1.name)


def reverify_job(c: Campaign, bucket: Bucket, stored: Path, k: int) -> None:
    copy = bucket.copy(f"reverify-{k}", stored)
    given = files(copy)
    reverify_run(c.verifier(bucket.inputs(f"reverify-{k}")), copy)
    send_new(copy, given, stored)


def controls_jobs(c: Campaign, bucket: Bucket, stored: Path) -> None:
    """seed-1, controls-1 (C1 and C2, with no W' beside the copy), controls-3 (C3, W''s
    commitment beside the copy), controls-2 (P1, its trials from W''s job) and merge-1, each on
    its own copy; each sends back what it wrote."""
    copy = bucket.copy("seed-1", stored)
    given = files(copy)
    draw_seed(REGISTRY, copy)
    send_new(copy, given, stored)
    perturbed = bucket.root / W_PRIME / DEV / "_controls"
    parts = []
    for job, only in (("controls-1", "C1,C2"), ("controls-3", "C3"), ("controls-2", "P1")):
        copy = bucket.copy(job, stored)
        if only != "C1,C2":
            round_trip(perturbed, copy.parent / "_controls")
        if only == "P1":
            round_trip(bucket.stored(W_PRIME, stored.name), copy)
        given = files(copy)
        part = controls_for_run(c.verifier(bucket.inputs(job)), copy, only=[only])
        parts.append(part.relative_to(copy))
        assert parts[-1].as_posix() in send_new(copy, given, stored)
    copy = bucket.copy("merge-1", stored)
    given = files(copy)
    merge_controls(REGISTRY, copy, [copy / part for part in parts])
    send_new(copy, given, stored)


def by_control(run: Path) -> dict[str, dict[str, Any]]:
    return {c["id"]: c for c in read(run / "controls.json")["controls"]}


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    repo = make_repo(tmp_path / "repo")
    monkeypatch.chdir(repo)
    monkeypatch.setenv("IPROOFS_CACHE", str(tmp_path / "cache"))
    return repo


def test_the_campaign_runs_as_its_jobs_through_the_bucket(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lean's programs lose their modes in the bucket and get them back at load; each session
    is handed off as it completes, its hard links lost on the way; W''s job proves P1's trials
    on slot 1's copy; every proof of the three sessions is accepted on its own verifier job, and
    session 1's suite refuses every trial of C1 (first, last, interior), C2, C3 and P1; the
    imported sessions hold the bucket's records and nothing of the prover's state."""
    c = Campaign(repo, tmp_path, monkeypatch)
    lean = lean_build_job(tmp_path)
    assert not os.access(lean / "programs/klv", os.X_OK)  # the bucket keeps no mode
    bucket = Bucket(tmp_path, lean)
    results = tmp_path / "campaign/results"
    inputs = load_lean(lean, tmp_path / "campaign/work")
    assert stat.S_IMODE((inputs / "lean/programs/klv").stat().st_mode) == 0o755
    monkeypatch.setattr("iproofs.commands.results.JOB_ROOT", f"{results}/")

    made = c.setup(results, inputs)
    commitment = load_setup(made, REGISTRY).commitment_id
    stored = []
    for k in range(1, SLOTS + 1):
        run = c.session(made, k, results, inputs)
        record = hand_off(bucket, run)
        stored.append(bucket.stored(CAMPAIGN, run.name))
        assert link_counts(stored[-1]) == {1}
        if k == 1:
            w_prime_job(c, bucket, record)  # it takes the lowest slot handed off
        reverify_job(c, bucket, stored[-1], k)  # before the next session starts
    controls_jobs(c, bucket, stored[0])

    imported = [import_run(run, repo / "results", RELEASE) for run in stored]
    for run in imported:
        manifest = read(run / "manifest.json")
        assert manifest["commitment"]["commitment_id"] == commitment
        assert len(manifest["machine"]["gpu"]["bound_indices"]) == GPUS
        assert list(RunView.read(run).verdicts().values()) == ["accept"] * N
        doc = read(run / "reverify/reverify.json")
        assert [s["commitment_id"] for s in doc["verifier_setups"]] == [commitment]
        assert not (run / "io/state").exists()
        assert not (run / "commitment/prover").exists()
    controls = by_control(imported[0])
    assert {t["detail"]["position"] for t in controls["C1"]["trials"]} == {
        "first", "last", "interior"}  # fmt: skip
    ran = ("C1", "C2", "C3", "P1")
    assert {i: (controls[i]["outcome"], controls[i]["passed"]) for i in ran} == dict.fromkeys(
        ran, ("rejected", True))  # fmt: skip
    perturbed = read(bucket.root / W_PRIME / DEV / "_controls" / WORKLOAD / "perturbed.json")
    assert perturbed["commitment"]["commitment_id"] != commitment
