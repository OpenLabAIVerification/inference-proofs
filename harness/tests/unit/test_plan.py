"""Plans (STANDARD.md §10): a complete plan passes; each empty or unsafe entry refuses its job
with kind config; a limit below 3 times the slowest stored call is refused (§10.2); a job's cost
is its estimate times its profile's rate; a run whose plan names no prove limit stops before
any container."""

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from iproofs.adapter import InProcessRunner
from iproofs.errors import ErrorKind, IProofsError
from iproofs.plan import (
    call_limit,
    job_problems,
    load_plan,
    load_plan_file,
    measured_calls,
    plan_cost,
    plan_problems,
    require,
)
from iproofs.runner import JobSpec, Runner
from iproofs.schema import SchemaRegistry

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")
IMAGE = ("ghcr.io/openlabaiverification/iproofs-fake@sha256:"
         "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")  # fmt: skip
CALLS = ("info", "setup", "commit", "prove", "verify", "perturb", "mutate_reply")


def complete() -> dict[str, Any]:
    """The fake adapter's plan, every entry set, one run job on the H200 flavor."""
    return {
        "schema": "plan/1",
        "system": "fake",
        "kind": "test",
        "time_limits_s": {"prover-h200-hosted": {c: 60 if c == "prove" else 30 for c in CALLS}},
        "campaign": {
            "release": "v1.0",
            "in_flight": 2,
            "bucket_quota_bytes": 10**9,
            "platform_max_timeout_s": 172800,
            "round_trip": "a test",
            "anonymous_pull": "a test",
        },
        "jobs": [
            {
                "id": "session",
                "computes": "one fake session",
                "mode": "run",
                "args": ["fake", "fake-tiny-ci:1:level=L1:session=1:keep-proofs:perturbed"],
                "flavor": "h200",
                "profile": "prover-h200-hosted",
                "image": IMAGE,
                "timeout_s": 21600,
                "estimate_s": 7200,
                "saves_partial": True,
                "counted": True,
                "probe": False,
                "expected_bytes": 1000,
                "repeats": "no stored work",
            }
        ],
    }


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """The schemas, v1.0's profiles, the flavors' list rates and the fake system with an image
    pin."""
    for rel in ("schema", "reference/v1.0.yaml", "docs/runbooks/hf-jobs.md"):
        src, dst = ROOT / rel, tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, dst) if src.is_dir() else shutil.copy(src, dst)
    (tmp_path / "systems/fake").mkdir(parents=True)
    shutil.copy(ROOT / "schema/system/examples/valid/fake.yaml",
                tmp_path / "systems/fake/system.yaml")  # fmt: skip
    return tmp_path


def problems(tree: Path, doc: dict[str, Any], job: str = "session") -> list[str]:
    (tree / "systems/fake/plan.yaml").write_text(json.dumps(doc))
    return job_problems(load_plan(tree, "fake", REGISTRY), tree, REGISTRY, job)


def test_a_complete_plan_passes(tree: Path) -> None:
    assert problems(tree, complete()) == []


def _set(path: str, value: object) -> Callable[[dict[str, Any]], None]:
    def edit(doc: dict[str, Any]) -> None:
        *head, last = path.split(".")
        node: Any = doc
        for key in head:
            node = node[int(key)] if key.isdigit() else node[key]
        node[last] = value

    return edit


@pytest.mark.parametrize(
    "edit",
    [
        _set("jobs.0.estimate_s", None),  # an entry not known yet
        _set("jobs.0.repeats", None),  # §10.3: the row of §11.3 a repeat rests on
        _set("jobs.0.env", {"IPROOFS_LEAN": None}),  # a stored input not stored yet
        _set("campaign.bucket_quota_bytes", None),
        _set("time_limits_s.prover-h200-hosted.prove", None),  # §10.2: no default
        _set("time_limits_s.prover-h200-hosted.perturb", None),  # the session commits W'
        _set("jobs.0.image", IMAGE.replace("a" * 64, "b" * 64)),  # not the system's pin
        _set("jobs.0.timeout_s", 7200),  # below 3 x the estimate
        _set("jobs.0.saves_partial", False),  # no partial results: the platform's maximum
        _set("jobs.0.args", ["fake", "fake-tiny-ci:1:level=L1:session=1:perturbed"]),  # no keep
        _set("jobs.0.args", ["fake", "fake-tiny-ci:1:level=L1:session=1:keep-proofs"]),  # no W'
        _set("jobs.0.args", ["sash", "fake-tiny-ci:1:keep-proofs:perturbed"]),  # another system
        _set("jobs.0.flavor", "h300"),  # no list rate
    ],
)  # fmt: skip
def test_each_refusal_is_config(tree: Path, edit: Callable[[dict[str, Any]], None]) -> None:
    doc = complete()
    edit(doc)
    found = problems(tree, doc)
    assert found
    with pytest.raises(IProofsError) as e:
        require(found, "the job")
    assert e.value.kind is ErrorKind.CONFIG


def test_no_limit_for_a_call_is_config(tree: Path) -> None:
    doc = complete()
    doc["time_limits_s"]["prover-h200-hosted"]["prove"] = None
    (tree / "systems/fake/plan.yaml").write_text(json.dumps(doc))
    plan = load_plan(tree, "fake", REGISTRY)
    assert call_limit(plan, "prover-h200-hosted", "verify") == 30
    for profile, call in (("prover-h200-hosted", "prove"), ("ci-cpu", "info")):
        with pytest.raises(IProofsError) as e:
            call_limit(plan, profile, call)
        assert e.value.kind is ErrorKind.CONFIG


def test_a_limit_below_three_times_the_slowest_stored_call_is_refused(tree: Path) -> None:
    """A stored prove of 30 s on the profile: 60 s is below 3 x 30 s, 90 s is not."""
    run = tree / "results/v1.0/fake/r-1"
    run.mkdir(parents=True)
    events = [{"event": "prove.start", "mono_ns": 5 * 10**9},
              {"event": "prove.end", "mono_ns": 35 * 10**9}]  # fmt: skip
    (run / "run.json").write_text(json.dumps({"system": "fake", "profile": "prover-h200-hosted",
                                              "run_id": "r-1", "events": events}))  # fmt: skip
    slowest = measured_calls(tree)["fake"]["prover-h200-hosted"]["prove"]
    assert (slowest.seconds, slowest.run) == (30.0, "r-1")
    doc = complete()
    (tree / "systems/fake/plan.yaml").write_text(json.dumps(doc))
    (found,) = plan_problems(load_plan(tree, "fake", REGISTRY), tree, REGISTRY)
    assert "time_limits_s.prover-h200-hosted.prove is 60 s" in found
    doc["time_limits_s"]["prover-h200-hosted"]["prove"] = 90
    (tree / "systems/fake/plan.yaml").write_text(json.dumps(doc))
    assert plan_problems(load_plan(tree, "fake", REGISTRY), tree, REGISTRY) == []


def test_a_plan_names_the_fixed_phases_where_figures_1_and_7_read_them(tree: Path) -> None:
    """§4.3, §10: system.yaml names start and end as the fixed work of the prover's start, so
    figure 1 (less it) and figure 7 (plus it) each name the prove phases they are read from."""
    yaml = tree / "systems/fake/system.yaml"
    yaml.write_text(yaml.read_text() + 'fixed_phases: ["start", "end"]\n')
    events = "run.json#/events, prove.start to the last proof.released"
    entry = {"command": "prove", "evidence": {"test": "test_board.py::test_it"}}
    doc = complete()
    keys = json.loads((tree / "schema/plan/1.schema.json").read_text())["properties"]["figures"]
    doc["figures"] = {
        **{k: {"missing": "not in this test"} for k in keys["properties"]},
        "1": {**entry, "field": events},
        "7": {**entry, "field": "run.json#/adapter_phases/prove/start"},
    }
    (tree / "systems/fake/plan.yaml").write_text(json.dumps(doc))
    found = plan_problems(load_plan(tree, "fake", REGISTRY), tree, REGISTRY)
    assert [f.split(":")[0] for f in found] == ["figures.1", "figures.7"]
    for key in ("1", "7"):
        doc["figures"][key]["field"] = f"{events}; run.json#/adapter_phases/prove/start, end"
    (tree / "systems/fake/plan.yaml").write_text(json.dumps(doc))
    assert plan_problems(load_plan(tree, "fake", REGISTRY), tree, REGISTRY) == []


def test_cost_hand_case(tree: Path) -> None:
    """7,200 s on the h200 flavor at 5.00 USD an hour (docs/runbooks/hf-jobs.md):
    2 h x 5.00 = 10.00 USD."""
    (tree / "systems/fake/plan.yaml").write_text(json.dumps(complete()))
    (cost,) = plan_cost(load_plan(tree, "fake", REGISTRY), tree)
    assert (cost.flavor, cost.usd_per_hour, cost.reason) == ("h200", 5.0, None)
    assert cost.usd == pytest.approx(10.0)


def test_a_run_with_no_prove_limit_stops_before_any_container(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan = load_plan_file(ROOT, "harness/tests/fixtures/plans/fake-no-prove.yaml", REGISTRY)
    monkeypatch.setattr("iproofs.runner.load_plan", lambda root, system, registry: plan)
    started: list[str] = []

    class Counting(InProcessRunner):
        def run(self, *args: Any, **kwargs: Any) -> Any:
            started.append(str(args[1] if len(args) > 1 else kwargs))
            return super().run(*args, **kwargs)

    env = {"IPROOFS_FAKE_UPSTREAM": "64168df9fd0706dfd955b6795fa6f535872dff78"}
    runner = Runner(Counting(ROOT / "systems/fake/entrypoint", REGISTRY, env=env), root=ROOT,
                    registry=REGISTRY, image="local/in-process@sha256:" + "0" * 64)  # fmt: skip
    run_dir = runner.run(
        JobSpec("fake", "fake-tiny-ci", 1, "ci-cpu", 1, False, str(tmp_path), "v0.1")
    )
    failure = json.loads((run_dir / "run.json").read_text())["failure"]
    assert (failure["kind"], failure["step"]) == ("config", "resolved")
    assert "names no limit for prove on ci-cpu" in failure["message"]
    assert started == []


def campaign(step: str = "fake-tiny-ci:level=L1:perturbed") -> dict[str, Any]:
    """complete(), its counted job a campaign on the 8-GPU prover profile (§10.5)."""
    doc = complete()
    doc["time_limits_s"]["prover-h200x8-hosted"] = doc["time_limits_s"].pop("prover-h200-hosted")
    doc["jobs"][0] |= {"mode": "campaign", "args": ["fake", step], "flavor": "h200x8",
                       "profile": "prover-h200x8-hosted"}  # fmt: skip
    return doc


def test_a_counted_campaign_keeps_its_proofs_and_needs_w_prime(tree: Path) -> None:
    """A campaign keeps every session's proofs (no keep-proofs field); it still commits W' for
    P1 (perturbed) and names a limit for each call it makes, perturb included."""
    assert problems(tree, campaign()) == []
    found = problems(tree, campaign("fake-tiny-ci:level=L1"))
    assert found
    assert all("perturbed" in f for f in found), found
    doc = campaign()
    doc["time_limits_s"]["prover-h200x8-hosted"]["perturb"] = None
    assert problems(tree, doc)


def test_a_lean_build_job_makes_no_adapter_call(tree: Path) -> None:
    doc = complete()
    doc["jobs"].append(doc["jobs"][0] | {"id": "lean", "mode": "lean-build", "args": ["fake"],
                                         "counted": False, "flavor": "cpu-performance",
                                         "profile": "verifier-cpu-hosted"})  # fmt: skip
    doc["time_limits_s"] = {"prover-h200-hosted": doc["time_limits_s"]["prover-h200-hosted"]}
    assert problems(tree, doc, "lean") == []


def w_prime_plan() -> dict[str, Any]:
    """campaign() without W' in its job, and a W' job on another h200x8 naming it."""
    doc = campaign("fake-tiny-ci:level=L1")
    step = "fake-tiny-ci:level=L1:campaign=session"
    doc["jobs"].append(doc["jobs"][0] | {"id": "w-prime", "mode": "w-prime", "counted": False,
                                         "args": ["fake", step]})  # fmt: skip
    return doc


def test_a_counted_campaign_commits_w_prime_in_a_w_prime_job_of_its_plan(tree: Path) -> None:
    """§10.5: W' set up on another machine of the profile, in a job that names the campaign,
    is the campaign's W'; the W' job names a limit for every call it makes."""
    doc = w_prime_plan()
    assert problems(tree, doc) == []
    assert problems(tree, doc, "w-prime") == []
    doc["time_limits_s"]["prover-h200x8-hosted"]["perturb"] = None
    assert problems(tree, doc, "w-prime")
    for step in ("fake-tiny-ci:level=L1:campaign=nothing", "fake-tiny-ci:level=L1",
                 "other:level=L1:campaign=session"):  # fmt: skip
        doc = w_prime_plan()
        doc["jobs"][1]["args"] = ["fake", step]
        assert problems(tree, doc, "w-prime"), step
        if "campaign=session" not in step:
            assert any("perturbed" in f for f in problems(tree, doc)), step


@pytest.mark.parametrize(("timeout", "ok"), [(7200, True), (10800, True), (10801, False),
                                             (7199, False), (21600, False)])  # fmt: skip
def test_a_stop_factor_holds_every_timeout_to_its_estimate(
    tree: Path, timeout: int, ok: bool
) -> None:
    """The plan's stop factor 1.5 and an estimate of 7,200 s: a timeout from 7,200 to 10,800 s
    passes, 3 x the estimate does not; a job that saves no partial result is held the same."""
    doc = complete()
    doc["campaign"]["stop_factor"] = 1.5
    doc["jobs"][0] |= {"timeout_s": timeout}
    assert (problems(tree, doc) == []) is ok
    doc["jobs"][0] |= {"saves_partial": False}
    assert (problems(tree, doc) == []) is ok


def test_a_base_job_starts_from_the_prover_base(tree: Path) -> None:
    """A lean-build or upstream-toy job runs no adapter call: its image is system.yaml's base,
    which exists before an adapter image is built over it."""
    base = IMAGE.replace("a" * 64, "c" * 64)
    system = (tree / "systems/fake/system.yaml").read_text()
    repo, digest = base.split("@")
    (tree / "systems/fake/system.yaml").write_text(
        system + f'base: {{repository: "{repo}", digest: "{digest}"}}\n')  # fmt: skip
    doc = complete()
    for mode in ("lean-build", "upstream-toy"):
        doc["jobs"].append(doc["jobs"][0] | {"id": mode, "mode": mode, "args": ["fake"],
                                             "counted": False, "image": base})  # fmt: skip
        assert problems(tree, doc, mode) == []
        doc["jobs"][-1]["image"] = IMAGE
        assert any("base" in f for f in problems(tree, doc, mode))
