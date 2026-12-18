"""The proved prompt (STANDARD.md §3.2): a documented start token before the level's prompt ids,
built and recorded by the harness, given to the adapter, and checked against what each proof
reports."""

import dataclasses
import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from iproofs.adapter import InProcessRunner, StepResult
from iproofs.errors import ErrorKind, IProofsError
from iproofs.model import (
    AdapterOut,
    ProofEntry,
    StartToken,
    StartTokenSource,
    System,
    UpstreamSpec,
    load,
)
from iproofs.proved_prompt import (
    check_proved,
    manifest_block,
    proved_prompt,
    recorded_start,
    row_start,
    start_token_problems,
)
from iproofs.runner import Job, JobSpec, Runner, controls_for_run, draw_seed
from iproofs.schema import SchemaRegistry

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")
FAKE = ROOT / "systems/fake"
ENV = {"IPROOFS_FAKE_UPSTREAM": "64168df9fd0706dfd955b6795fa6f535872dff78"}
START = 200000
PIN = "c0b901329435f3060a9b98720529ef1d5575ae69"
TOKEN = StartToken(id=START, source=StartTokenSource(
    file="examples/fastest.constraints", line=3, quote="start_token = 200000"))  # fmt: skip


def system(token: StartToken | None = TOKEN, *, upstream: bool = True) -> System:
    pinned = UpstreamSpec(repo="anthropics/FlashProve", url="https://github.com/anthropics/"
                          "FlashProve", commit=PIN) if upstream else None  # fmt: skip
    return System(schema="system/1", name="flashprove", kind="prover", contract="adapter/1",
                  workloads=("l1-maverick-p512-o512-b120",), deterministic_proofs=False,
                  incremental_proofs=True, forbidden_flags=(), upstream=pinned,
                  start_token=token)  # fmt: skip


def proofs(*prompts: list[int] | None) -> AdapterOut:
    entries = tuple(ProofEntry(proof_id=f"req-{i}", request_index=i, parts=("p",),
                               claimed_output=(1,),
                               proved_prompt=None if p is None else tuple(p))
                    for i, p in enumerate(prompts))  # fmt: skip
    return AdapterOut(schema="adapter-out/1", contract="adapter/1", subcommand="prove",
                      phases=(), warnings=(), proofs=entries)  # fmt: skip


# ---------------------------------------------------------------- pure


def test_proved_prompt_puts_the_start_token_first() -> None:
    assert proved_prompt([7, 8, 9], START) == [200000, 7, 8, 9]
    assert proved_prompt([7, 8, 9], None) == [7, 8, 9]


def test_the_system_example_loads_with_its_start_token() -> None:
    found = load(ROOT / "schema/system/examples/valid/start-token.yaml", REGISTRY)
    assert isinstance(found, System)
    assert found.start_token == TOKEN
    assert start_token_problems(found) == []


@pytest.mark.parametrize(
    ("quote", "upstream", "count"),
    [
        ("start_token = 200000", True, 0),
        ("start_token = 2000001", True, 1),  # 200000 is no whole number of the quote
        ("start_token", True, 1),
        ("start_token = 200000", False, 1),  # no pin to build the link from
        ("start_token = 7", False, 2),
    ],
)
def test_start_token_gate(quote: str, upstream: bool, count: int) -> None:
    token = dataclasses.replace(TOKEN, source=dataclasses.replace(TOKEN.source, quote=quote))
    assert len(start_token_problems(system(token, upstream=upstream))) == count


def test_manifest_block_links_the_line_at_the_pin() -> None:
    block = manifest_block(system(), "sha256:" + "c" * 64)
    assert block == {
        "start_token": 200000,
        "source": {
            "file": "examples/fastest.constraints",
            "line": 3,
            "quote": "start_token = 200000",
            "url": f"https://github.com/anthropics/FlashProve/blob/{PIN}/examples/"
            "fastest.constraints#L3",
        },
        "prompt_set_digest": "sha256:" + "c" * 64,
    }
    assert manifest_block(system(None), "") is None


def test_row_start_reads_the_counted_sessions() -> None:
    block = {"proved_prompt": {"start_token": START}}
    assert recorded_start({}) is None
    assert row_start([block, block]) == START
    assert row_start([{}, {}]) is None
    with pytest.raises(IProofsError) as e:
        row_start([block, {"proved_prompt": {"start_token": 1}}])
    assert e.value.kind is ErrorKind.INTEGRITY


def test_check_proved_takes_the_proved_prompts() -> None:
    proved = [[START, 5, 6], [START, 7, 8]]
    check_proved(proofs([START, 5, 6], [START, 7, 8]), proved, required=True)
    check_proved(proofs(None, None), [[5, 6], [7, 8]], required=False)
    check_proved(proofs([5, 6], None), [[5, 6], [7, 8]], required=False)


@pytest.mark.parametrize(
    ("reported", "required"),
    [
        ((None, [START, 7, 8]), True),  # a proof that does not say what it proved
        (([5, 6], [START, 7, 8]), True),  # the level's ids without the start token
        (([START, 5, 6], [START, 7, 9]), True),  # one id off
        (([START, 7, 8], [START, 5, 6]), True),  # another request's prompt
        (([START, 5, 6], None), False),  # a system with no start token proved one
    ],
)
def test_check_proved_refuses(reported: tuple[list[int] | None, ...], required: bool) -> None:
    proved = [[START, 5, 6], [START, 7, 8]] if required else [[5, 6], [7, 8]]
    with pytest.raises(IProofsError) as e:
        check_proved(proofs(*reported), proved, required=required)
    assert (e.value.kind, e.value.step) == (ErrorKind.ADAPTER, "prove")


# ---------------------------------------------------------------- a session of the fake


Reported = Callable[[list[int]], list[int] | None]


class Reporting:
    """The fake adapter, reporting for each proof the prompt `reported` makes of the one it
    was given; every job.json kept by subcommand."""

    def __init__(self, reported: Reported) -> None:
        self.inner = InProcessRunner(FAKE / "entrypoint", REGISTRY, env=ENV)
        self.reported = reported
        self.jobs: list[dict[str, Any]] = []

    def run(self, image: str, sub: str, io: Path, **kw: Any) -> StepResult:
        self.jobs.append(json.loads((io / "job.json").read_text()) if sub != "info" else {})
        result = self.inner.run(image, sub, io, **kw)
        if sub != "prove" or result.out is None:
            return result
        job = self.jobs[-1]
        path = io / job["prompts_file"].removeprefix("/io/")
        given = [json.loads(line) for line in path.read_text().splitlines()]
        entries = []
        for p in result.out.proofs or ():
            said = self.reported(given[p.request_index])
            entries.append(dataclasses.replace(
                p, proved_prompt=None if said is None else tuple(said)))  # fmt: skip
        return dataclasses.replace(
            result, out=dataclasses.replace(result.out, proofs=tuple(entries))
        )


def session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reported: Reported) -> tuple[
        Path, Reporting]:  # fmt: skip
    """One fake session whose system declares the start token."""
    resolve = Runner._resolve_inputs

    def with_start(self: Runner, job: Job, *args: Any, **kw: Any) -> None:
        resolve(self, job, *args, **kw)
        assert job.system is not None
        job.system = dataclasses.replace(job.system, start_token=TOKEN)

    monkeypatch.setattr(Runner, "_resolve_inputs", with_start)
    containers = Reporting(reported)
    spec = JobSpec("fake", "fake-tiny-ci", 1, "ci-cpu", 1, False, str(tmp_path), "v0.1")
    image = "local/in-process@sha256:" + "0" * 64
    runner = Runner(containers, root=ROOT, registry=REGISTRY, image=image, keep_io=True)  # type: ignore[arg-type]
    return runner.run(spec), containers


def test_a_session_proves_and_verifies_the_proved_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_dir, containers = session(tmp_path, monkeypatch, lambda given: given)
    doc = json.loads((run_dir / "run.json").read_text())
    assert doc["status"] == "completed", doc["failure"]["message"]
    level = [json.loads(line) for line in (run_dir / "io/prompts.jsonl").read_text().splitlines()]
    proved = run_dir / "io/proved-prompts.jsonl"
    assert [json.loads(line) for line in proved.read_text().splitlines()] == [
        [START, *p] for p in level
    ]
    prove = next(j for j in containers.jobs if j.get("subcommand") == "prove")
    assert prove["prompts_file"] == "/io/proved-prompts.jsonl"
    verifies = [j for j in containers.jobs if j.get("subcommand") == "verify"]
    assert len(verifies) == len(level)
    assert sorted(j["request"] for j in verifies) == sorted([START, *p] for p in level)
    # the fake's proof is keyed by the request it proved, so its verify accepts only the same
    assert {p["verdict"] for p in doc["proofs"]} == {"accept"}
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert REGISTRY.errors("manifest/1", manifest) == []
    assert manifest["proved_prompt"]["start_token"] == START
    assert manifest["proved_prompt"]["prompt_set_digest"] == "sha256:" + hashlib.sha256(
        proved.read_bytes()).hexdigest()  # fmt: skip
    assert manifest["workload"]["prompt_set_digest"] == "sha256:" + hashlib.sha256(
        (run_dir / "io/prompts.jsonl").read_bytes()).hexdigest()  # fmt: skip


@pytest.mark.parametrize(
    "reported",
    [
        lambda given: None,  # a proof that does not say what it proved
        lambda given: given[1:],  # the level's ids, without the start token
    ],
)
def test_a_session_refuses_another_proved_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reported: Reported
) -> None:
    run_dir, _ = session(tmp_path, monkeypatch, reported)
    failure = json.loads((run_dir / "run.json").read_text())["failure"]
    assert (failure["kind"], failure["step"]) == ("adapter", "prove")
    assert failure["message"].startswith("PROVED-PROMPT:")


def test_a_system_without_a_start_token_is_unchanged(tmp_path: Path) -> None:
    containers = Reporting(lambda given: None)
    spec = JobSpec("fake", "fake-tiny-ci", 1, "ci-cpu", 1, False, str(tmp_path), "v0.1")
    image = "local/in-process@sha256:" + "0" * 64
    runner = Runner(containers, root=ROOT, registry=REGISTRY, image=image, keep_io=True)  # type: ignore[arg-type]
    run_dir = runner.run(spec)
    assert json.loads((run_dir / "run.json").read_text())["status"] == "completed"
    assert not (run_dir / "io/proved-prompts.jsonl").exists()
    prove = next(j for j in containers.jobs if j.get("subcommand") == "prove")
    assert prove["prompts_file"] == "/io/prompts.jsonl"
    assert "proved_prompt" not in json.loads((run_dir / "manifest.json").read_text())


def test_c2_on_a_kept_run_keeps_the_recorded_start_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stored run's later calls take the start token from its manifest, not from the
    system.yaml in force (here none): C2's request is the proved prompt with one level id
    changed, its honest twin the proved prompt itself."""
    run_dir, _ = session(tmp_path, monkeypatch, lambda given: given)
    monkeypatch.undo()
    proved = [json.loads(line) for line in
              (run_dir / "io/proved-prompts.jsonl").read_text().splitlines()]  # fmt: skip
    draw_seed(REGISTRY, run_dir, control_seed="0x0123456789abcdef")
    containers = Reporting(lambda given: given)
    image = "local/in-process@sha256:" + "0" * 64
    runner = Runner(containers, root=ROOT, registry=REGISTRY, image=image)  # type: ignore[arg-type]
    part = json.loads(controls_for_run(runner, run_dir, only=["C2"]).read_text())
    requests = [j["request"] for j in containers.jobs if j.get("subcommand") == "verify"]
    assert requests
    assert all(r[0] == START and len(r) == len(proved[0]) for r in requests)
    changed = [r for r in requests if r not in proved]
    assert changed  # the trials; the others are their honest twins
    for r in changed:  # one level id changed, never the start token
        near = min(proved, key=lambda p: sum(a != b for a, b in zip(p, r, strict=True)))
        moved = [i for i, (a, b) in enumerate(zip(near, r, strict=True)) if a != b]
        assert len(moved) == 1
        assert moved[0] >= 1
    trials = next(c for c in part["controls"] if c["id"] == "C2")["trials"]
    assert {t["outcome"] for t in trials} == {"rejected"}  # not void: each twin was accepted


def test_the_gate_reads_each_system_yaml(tmp_path: Path) -> None:
    from iproofs.validate.tree import g2_start_token  # noqa: PLC0415

    example = (ROOT / "schema/system/examples/valid/start-token.yaml").read_text()
    for name, text in (("good", example), ("bad", example.replace("= 200000", "= 2000001"))):
        (tmp_path / "systems" / name).mkdir(parents=True)
        (tmp_path / "systems" / name / "system.yaml").write_text(text)
    files = ["systems/good/system.yaml", "systems/bad/system.yaml"]
    found = g2_start_token(tmp_path, files, registry=REGISTRY)
    assert [(f.path, f.rule) for f in found] == [("systems/bad/system.yaml", "START-TOKEN")]
