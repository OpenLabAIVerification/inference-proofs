"""STANDARD.md §6.2 MODEL on the fake: W' from the adapter's `perturb`, its stored commitment,
C3 and P1."""

import dataclasses
import io
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from iproofs import cli
from iproofs.adapter import InProcessRunner, StepResult
from iproofs.errors import IProofsError
from iproofs.provenance import model_digest
from iproofs.runner import JobSpec, Runner, prepare_perturbed
from iproofs.schema import SchemaRegistry

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")
ENV = {"IPROOFS_FAKE_UPSTREAM": "64168df9fd0706dfd955b6795fa6f535872dff78",
       "IPROOFS_FAKE_DELAY_S": "0", "IPROOFS_FAKE_L1": "1"}  # fmt: skip
IMAGE = "local/in-process@sha256:" + "0" * 64
CHANGE = "byte 0 of weights.bin raised by one"


def repo(tmp_path: Path) -> Path:
    """A repository copy holding the fakes, their workload and the reference files, committed."""
    r = tmp_path / "repo"
    copied = [
        "schema",
        "systems/fake",
        "systems/fake-broken",
        "workloads/fake-tiny-ci.yaml",
        "reference",
        "harness/tests/fixtures/prompts",
        "uv.lock",
        "pyproject.toml",
    ]
    for rel in copied:
        src, dst = ROOT / rel, r / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, dst) if src.is_dir() else shutil.copy(src, dst)
    commit(r, "fixture")
    return r


def commit(r: Path, message: str) -> None:
    git = ["git", "-C", str(r), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    if not (r / ".git").is_dir():
        subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", message, "--no-gpg-sign"], check=True)


def pin_w_prime(r: Path, digest: str) -> None:
    """Record `digest` as the fake's W' in its system.yaml (§6.2)."""
    path = r / "systems/fake/system.yaml"
    path.write_text(yaml.safe_dump({**yaml.safe_load(path.read_text()), "w_prime": digest}))
    commit(r, "w_prime")


@pytest.fixture
def cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("IPROOFS_CACHE", str(tmp_path / "cache"))
    return tmp_path / "cache"


def runner(r: Path) -> Runner:
    containers = InProcessRunner(r / "systems/fake/entrypoint", REGISTRY, env=ENV)
    return Runner(containers, root=r, registry=REGISTRY, image=IMAGE)


def spec(r: Path, control_suite: bool) -> JobSpec:
    return JobSpec("fake", "fake-tiny-ci", 1, "ci-cpu", 1, control_suite, str(r / "results"),
                   "v0.1")  # fmt: skip


def control(doc: dict[str, object], cid: str) -> dict[str, object]:
    return next(c for c in doc["controls"] if c["id"] == cid)  # type: ignore[attr-defined]


def test_prover_side_p1_and_c3_reject_perturbed_weights(tmp_path: Path, cache: Path) -> None:
    r = repo(tmp_path)
    stored = prepare_perturbed(runner(r), spec(r, False), cache, CHANGE)
    record = json.loads(stored.read_text())
    assert stored == r / "results/v0.1/fake/_controls/fake-tiny-ci/perturbed.json"
    assert REGISTRY.errors("perturbed-commitment/1", record) == []
    assert (record["change"], record["perturbation"]["tensor"]) == (CHANGE, "weights.bin")
    assert record["model_digest"] != record["source_model_digest"]
    assert (
        model_digest(cache / "perturbed" / "fake" / record["source_model_digest"][7:])
        == record["model_digest"]
    )
    with pytest.raises(IProofsError, match="already holds"):
        prepare_perturbed(runner(r), spec(r, False), cache, CHANGE)  # once per workload

    run_dir = runner(r).run(spec(r, True))
    doc = json.loads((run_dir / "controls.json").read_text())
    assert REGISTRY.errors("controls/1", doc) == []
    assert doc["perturbed_commitment"] == {
        "commitment_id": record["commitment"]["commitment_id"],
        "model_digest": record["model_digest"],
    }
    assert [c["id"] for c in doc["controls"]] == ["C1", "C2", "C3", "P1"]
    p1, c3 = control(doc, "P1"), control(doc, "C3")
    assert (p1["side"], p1["outcome"], p1["passed"]) == ("prover", "rejected", True)
    assert (c3["outcome"], c3["passed"]) == ("rejected", True)
    manifest = json.loads((run_dir / "manifest.json").read_text())
    made_at = {"session": manifest["identity"]["digest"], "verifier": IMAGE,
               "w_prime": record["model_digest"]}  # fmt: skip
    assert {json.dumps(c["identity"]) for c in doc["controls"]} == {json.dumps(made_at)}
    run = json.loads((run_dir / "run.json").read_text())
    assert sorted(p["proof_id"] for p in run["proofs"]) == [f"req-{i}" for i in range(6)]  # no P1


def test_a_w_prime_other_than_system_yaml_records_is_refused(tmp_path: Path, cache: Path) -> None:
    """§6.2: W' must be the one system.yaml records: perturb making another is refused, and a
    stored W' of another digest gives C3 and P1 no W'."""
    r = repo(tmp_path)
    stored = prepare_perturbed(runner(r), spec(r, False), cache, CHANGE)
    made = json.loads(stored.read_text())["model_digest"]
    pin_w_prime(r, "sha256:" + "e" * 64)
    doc = json.loads((runner(r).run(spec(r, True)) / "controls.json").read_text())
    for cid in ("C3", "P1"):
        assert control(doc, cid)["outcome"] == "not_applicable"
        assert "is not the W' system.yaml records" in str(control(doc, cid)["note"])
    other = repo(tmp_path / "other")
    pin_w_prime(other, "sha256:" + "e" * 64)
    with pytest.raises(IProofsError, match=f"perturb made W' {made}"):
        prepare_perturbed(runner(other), spec(other, False), cache, CHANGE)
    assert not (other / "results/v0.1/fake/_controls").exists()


class Keyed:
    """The fake adapter, whose commit also leaves a verifier key and a prover key in /io/state."""

    def __init__(self, r: Path) -> None:
        self.inner = InProcessRunner(r / "systems/fake/entrypoint", REGISTRY, env=ENV)

    def run(self, image: str, sub: str, io: Path, **kw: Any) -> StepResult:
        result = self.inner.run(image, sub, io, **kw)
        if sub != "commit" or result.out is None:
            return result
        (io / "state/vk.bin").write_bytes(b"verifier key")
        (io / "state/pk.bin").write_bytes(b"prover key")
        out = dataclasses.replace(result.out, verifier_files=("/io/state/vk.bin",),
                                  prover_files=("/io/state/pk.bin",))  # fmt: skip
        return dataclasses.replace(result, out=out)


def test_perturbed_commitment_stores_no_prover_file(tmp_path: Path, cache: Path) -> None:
    """A prover key can run to gigabytes: the stored perturbed commitment keeps its digest in
    the record, its verifier files for C3, and no prover file; C3 and P1 still run."""
    r = repo(tmp_path)
    keyed = Runner(Keyed(r), root=r, registry=REGISTRY, image=IMAGE)  # type: ignore[arg-type]
    stored = prepare_perturbed(keyed, spec(r, False), cache, CHANGE)
    record = json.loads(stored.read_text())
    assert [f["name"] for f in record["commitment"]["prover_files"]] == ["pk.bin"]
    kept = stored.parent / "commitment"
    assert sorted(str(p.relative_to(kept)) for p in kept.rglob("*")) == [
        "verifier", "verifier/vk.bin"
    ]  # fmt: skip
    doc = json.loads((keyed.run(spec(r, True)) / "controls.json").read_text())
    for cid in ("C3", "P1"):
        assert (control(doc, cid)["outcome"], control(doc, cid)["passed"]) == ("rejected", True)


class Converted:
    """The fake adapter, whose commit also reports W as its setup converted it (§6.2), the way
    an adapter whose committed form is made on the prover's GPUs does."""

    def __init__(self, r: Path, digest: str) -> None:
        self.inner = InProcessRunner(r / "systems/fake/entrypoint", REGISTRY, env=ENV)
        self.digest = digest

    def run(self, image: str, sub: str, io: Path, **kw: Any) -> StepResult:
        result = self.inner.run(image, sub, io, **kw)
        if sub != "commit" or result.out is None:
            return result
        return dataclasses.replace(
            result, out=dataclasses.replace(result.out, converted_digest=self.digest)
        )


@pytest.mark.parametrize("same", [True, False])
def test_w_prime_counts_only_from_the_conversion_the_session_committed(
    tmp_path: Path, cache: Path, same: bool
) -> None:
    """§6.2: where the commit reports W's converted digest, C3 and P1 run only on a W' whose
    perturb converted W to that digest; another gives them no W', with the reason recorded."""
    r = repo(tmp_path)
    stored = prepare_perturbed(runner(r), spec(r, False), cache, CHANGE)
    digest_w = str(json.loads(stored.read_text())["perturbation"]["digest_w"])
    reported = digest_w if same else "f" * 64
    converted = Runner(Converted(r, reported), root=r, registry=REGISTRY, image=IMAGE)  # type: ignore[arg-type]
    doc = json.loads((converted.run(spec(r, True)) / "controls.json").read_text())
    for cid in ("C3", "P1"):
        if same:
            assert (control(doc, cid)["outcome"], control(doc, cid)["passed"]) == ("rejected", True)
        else:
            assert control(doc, cid)["outcome"] == "not_applicable"
            assert digest_w in str(control(doc, cid)["note"])


def test_prover_side_without_perturbed_commitment(tmp_path: Path, cache: Path) -> None:
    """With no perturbed commitment C3 and P1 do not apply: the record keeps the reason, the
    command that makes one goes to the progress stream, never into the published note."""
    r = repo(tmp_path)
    run = runner(r)
    run.progress = io.StringIO()
    doc = json.loads((run.run(spec(r, True)) / "controls.json").read_text())
    assert doc["perturbed_commitment"] is None
    for cid in ("C3", "P1"):
        assert control(doc, cid)["outcome"] == "not_applicable"
        assert control(doc, cid)["note"] == "no perturbed commitment for this workload"
    assert "iproofs controls --prepare-perturbed fake-tiny-ci" in run.progress.getvalue()


def test_prover_side_weights_missing_on_host(tmp_path: Path, cache: Path) -> None:
    r = repo(tmp_path)
    prepare_perturbed(runner(r), spec(r, False), cache, CHANGE)
    shutil.rmtree(cache / "perturbed")
    doc = json.loads((runner(r).run(spec(r, True)) / "controls.json").read_text())
    p1 = control(doc, "P1")
    assert (p1["outcome"], p1["note"]) == (
        "not_applicable",
        "the perturbed weights are not on this host",
    )
    assert control(doc, "C3")["outcome"] == "rejected"  # C3 needs only the stored record


def test_prepare_perturbed_needs_a_level(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """W' comes from the adapter's perturb with a level's model change only (§6.2)."""
    monkeypatch.chdir(ROOT)
    argv = ["controls", "--prepare-perturbed", "fake-tiny-ci", "--system", "fake", "--profile",
            "ci-cpu", "--in-process", "--results", str(tmp_path / "results")]  # fmt: skip
    assert cli.main(argv) == 2
    assert "--prepare-perturbed takes --system, --profile and --level" in capsys.readouterr().err
    assert not (tmp_path / "results").exists()


class Stopped:
    """The fake adapter, whose commit is stopped mid-call (the job budget's SIGTERM, which
    cli.main turns into SystemExit) after upstream wrote raw output and the adapter a line."""

    def __init__(self, r: Path) -> None:
        self.inner = InProcessRunner(r / "systems/fake/entrypoint", REGISTRY, env=ENV)

    def run(self, image: str, sub: str, io: Path, **kw: Any) -> StepResult:
        if sub != "commit":
            return self.inner.run(image, sub, io, **kw)
        (io / "raw").mkdir(exist_ok=True)
        (io / "raw/commit-000-setup.py.out").write_bytes(b"walked 12 of 48\n")
        (io / "raw/commit-000-setup.py.err").write_bytes(b"")
        kw["log_sinks"][1].feed(b"flashprove: setup.py still running\n")
        raise SystemExit(143)


def test_a_stopped_prepare_perturbed_keeps_its_evidence(tmp_path: Path, cache: Path) -> None:
    """A W' step stopped in its commit keeps upstream's raw output and the adapter's stderr
    beside `_controls/`, never in it, and stores no perturbed commitment."""
    r = repo(tmp_path)
    stopped = Runner(Stopped(r), root=r, registry=REGISTRY, image=IMAGE)  # type: ignore[arg-type]
    with pytest.raises(SystemExit):
        prepare_perturbed(stopped, spec(r, False), cache, CHANGE)
    system = r / "results/v0.1/fake"
    kept = system / "_controls-failed/fake-tiny-ci"
    assert (kept / "raw/io/commit-000-setup.py.out").read_bytes() == b"walked 12 of 48\n"
    assert (kept / "logs/commit.stderr").read_text() == "flashprove: setup.py still running\n"
    assert not (system / "_controls").exists()
