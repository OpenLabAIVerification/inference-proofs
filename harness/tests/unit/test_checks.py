"""The six checks (STANDARD.md §6): states from synthetic stored records."""

import json
import shutil
from pathlib import Path

import pytest
import yaml

from fixtures.board import (
    BASE,
    IDENTITY,
    REJECT,
    RELEASE,
    RUNG,
    SYSTEM,
    W_PRIME,
    Tree,
    controls,
    fidelity,
    reject,
    session,
    three_sessions,
    top_token,
    trace,
)
from iproofs.checks import (
    CHECKS,
    CheckState,
    accepted_requests,
    passed,
    row_checks,
    row_sessions,
)


@pytest.fixture
def tree(tmp_path: Path) -> Tree:
    return Tree(tmp_path)


def checks(tree: Tree) -> dict[str, CheckState]:
    return row_checks(tree.root, RELEASE, tree.level, RUNG, SYSTEM)


def states(tree: Tree) -> dict[str, tuple[str, str | None]]:
    return {k: (v.state, v.cause) for k, v in checks(tree).items()}


def test_all_six_held(tree: Tree) -> None:
    three_sessions(tree)
    fidelity(tree)
    top_token(tree)
    found = checks(tree)
    assert list(found) == list(CHECKS)
    assert {k: v.state for k, v in found.items()} == dict.fromkeys(CHECKS, "held")
    assert passed(found)


# ---------------------------------------------------------------- RUN and sessions (§5.1)


def test_run_missing_slot_is_not_run(tree: Tree) -> None:
    session(tree, 1, 1, control_doc=controls())
    session(tree, 2, 2)
    assert states(tree)["run"] == ("undecided", "not run")


def test_run_five_incomplete_runs_in_a_slot_fail(tree: Tree) -> None:
    three_sessions(tree, day=2)
    failure = {"exit_code": 1, "step": "prove", "message": "prove exited 1", "kind": "adapter",
               "last_lines": ["oom"], "at": "2026-12-01T00:00:00Z"}  # fmt: skip
    for k in range(4, 9):
        session(tree, 3, k, failure=failure)
    # slot 3 has a complete session (day 2) besides the five failures: RUN holds
    assert states(tree)["run"][0] == "held"
    tree2 = Tree(tree.root / "second")
    session(tree2, 1, 1, control_doc=controls())
    session(tree2, 2, 2)
    for k in range(4, 9):
        session(tree2, 3, k, failure=failure)
    assert states(tree2)["run"] == ("failed", None)
    sessions = row_sessions(tree2.root, RELEASE, tree2.level, RUNG, SYSTEM)
    assert [s.incomplete_tree()["exit_code"] for s in sessions.incomplete] == [1] * 5


def test_run_refusal_record_fails_the_slot_at_once(tree: Tree) -> None:
    """§5.1: one incomplete run with a refusal record makes RUN failed; a record naming a run
    that is not an incomplete run of its slot is refused."""
    failure = {"exit_code": 1, "step": "prove", "message": "prove exited 1", "kind": "adapter",
               "last_lines": ["AssertionError: no fit"], "at": "2026-12-01T00:00:00Z"}  # fmt: skip
    session(tree, 1, 1, failure=failure)
    assert states(tree)["run"] == ("undecided", "not run")
    run_id = row_sessions(tree.root, RELEASE, tree.level, RUNG, SYSTEM).incomplete[0].run_id
    folder = tree.root / "results" / RELEASE / SYSTEM / "refusals"
    folder.mkdir(parents=True)
    at_pin = {"commit": "a" * 40}  # the sessions' upstream commit
    (folder / "slot-1.json").write_text(json.dumps({"run_id": run_id, "upstream": at_pin}))
    found = checks(tree)["run"]
    assert (found.state, found.cause) == ("failed", None)
    assert found.evidence[0] == f"results/{RELEASE}/{SYSTEM}/refusals/slot-1.json"
    (folder / "slot-1.json").write_text(json.dumps({"run_id": "another-run", "upstream": at_pin}))
    with pytest.raises(Exception, match="no incomplete run of slot 1"):
        checks(tree)


def test_a_refusal_at_another_upstream_commit_decides_nothing(tree: Tree) -> None:
    """§5.1: a refusal record made at another upstream commit (SASH's at
    eb95bfa, whose run was never imported) is a record of that pin; the row at its own commit
    is decided by its own sessions."""
    three_sessions(tree)
    fidelity(tree)
    folder = tree.root / "results" / RELEASE / SYSTEM / "refusals"
    folder.mkdir(parents=True)
    record = {"run_id": "2026-11-11-sash-not-imported", "upstream": {"commit": "e" * 40}}
    (folder / "slot-1.json").write_text(json.dumps(record))
    assert states(tree)["run"] == ("held", None)
    (folder / "slot-1.json").write_text(json.dumps({"run_id": "x"}))
    with pytest.raises(Exception, match="names no upstream commit"):
        checks(tree)


def test_run_weakening_flag_fails(tree: Tree) -> None:
    three_sessions(tree, argv=["--unsound-skip-argmax"])
    fidelity(tree)
    assert states(tree)["run"] == ("failed", None)


def test_first_complete_session_by_start_time_counts(tree: Tree) -> None:
    """Slot 1 has an incomplete run, then two complete ones: the earlier complete one counts."""
    three_sessions(tree, day=3)
    session(tree, 1, 7, day=1, n=5, claimed=512, failure={"exit_code": 2, "message": "cap"})
    session(tree, 1, 8, day=2)
    sessions = row_sessions(tree.root, RELEASE, tree.level, RUNG, SYSTEM)
    assert sessions.counted[1].run_id.endswith("hosted-8")
    assert [s.run_id[-1] for s in sessions.incomplete] == ["7"]
    assert sessions.incomplete[0].incomplete_tree()["cause"] == "cap"


def test_other_prompt_constants_are_not_a_session(tree: Tree) -> None:
    """§3.1: a session counts while the request and prompt constants it used are the level's,
    whatever the bytes of the level file it names."""
    block = tree.level_block()
    constants = dict(block["constants"])  # type: ignore[call-overload]
    other = {**block, "constants": {**constants, "prompts": "sha256:" + "00" * 32}}
    paths = three_sessions(tree, level=other)
    assert not row_sessions(tree.root, RELEASE, tree.level, RUNG, SYSTEM).all
    for path in paths:  # the same constants under another file's digest still count
        manifest = json.loads((path / "manifest.json").read_text())
        manifest["level"] = {**block, "digest": "sha256:" + "11" * 32}
        (path / "manifest.json").write_text(json.dumps(manifest))
    assert len(row_sessions(tree.root, RELEASE, tree.level, RUNG, SYSTEM).counted) == 3


def test_missing_request_makes_a_session_incomplete(tree: Tree) -> None:
    three_sessions(tree, groups=((100, 1), (110, 1), (120, 1), (130, 1)))
    sessions = row_sessions(tree.root, RELEASE, tree.level, RUNG, SYSTEM)
    assert not sessions.counted
    assert sessions.incomplete[0].cause == "4 of 5 requests have proofs with a verdict"


def test_a_reply_not_accepted_leaves_its_session_complete(tree: Tree) -> None:
    """§5.1: a session whose verifier rejected one of its 5 replies is complete and counts in
    its slot; its accepted requests are the other 4. REPLY's coverage reads accepted proofs only
    (§6.1), so the rejected reply, cut to 100 tokens, fails nothing."""

    paths = three_sessions(tree)
    run = json.loads((paths[2] / "run.json").read_text())
    run["proofs"][4]["claimed_output"] = [7] * 100
    (paths[2] / "run.json").write_text(json.dumps(run))
    reject(paths[2], "req-4")
    sessions = row_sessions(tree.root, RELEASE, tree.level, RUNG, SYSTEM)
    assert (sorted(sessions.counted), sessions.incomplete) == ([1, 2, 3], [])
    assert accepted_requests(sessions.counted[3].run, 5) == [0, 1, 2, 3]
    assert states(tree)["run"] == ("held", None)
    assert states(tree)["reply"] == ("held", None)


@pytest.mark.parametrize(("verdicts", "cause"), [
    # every reply rejected: no accepted reply, so no figure could be computed
    (("reject",) * 5, "none of the 5 requests has accepted proofs"),
    # a proof the verify gave no verdict on
    (("accept",) * 4 + ("no_verdict",), "4 of 5 requests have proofs with a verdict"),
])  # fmt: skip
def test_a_session_with_no_accepted_reply_or_a_proof_without_verdict_is_incomplete(
    tree: Tree, verdicts: tuple[str, ...], cause: str
) -> None:
    """§5.1: a session is complete only when every request's proof has a verdict and at least
    one reply was accepted."""
    path = session(tree, 1, 1, control_doc=controls())
    for i, verdict in enumerate(verdicts):
        if verdict != "accept":
            reject(path, f"req-{i}", verdict=verdict)
    sessions = row_sessions(tree.root, RELEASE, tree.level, RUNG, SYSTEM)
    assert not sessions.counted
    assert sessions.incomplete[0].cause == cause


# ---------------------------------------------------------------- MODEL, PROMPT, REPLY


def test_void_trials_are_rerun_not_counted(tree: Tree) -> None:
    """C3 with one void and three refusals holds; with one void and two refusals it is not
    resolved (3 counted trials are needed, §6.2)."""
    three_sessions(tree, control_doc=controls(c3=("void", REJECT, REJECT, REJECT)))
    assert states(tree)["model"] == ("held", None)
    other = Tree(tree.root / "second")
    three_sessions(other, control_doc=controls(c3=("void", REJECT, REJECT)))
    assert states(other)["model"] == ("undecided", "not resolved")


def test_accepted_trial_needs_a_reproduction(tree: Tree) -> None:
    """§6.5: P1 accepted is `not reproduced` until results/<release>/<system>/reproductions/
    model.json exists, then `failed`."""
    three_sessions(tree, control_doc=controls(p1=(REJECT, "accepted", REJECT)))
    assert states(tree)["model"] == ("undecided", "not reproduced")
    record = tree.root / "results" / RELEASE / SYSTEM / "reproductions" / "model.json"
    record.parent.mkdir(parents=True)
    record.write_text(
        json.dumps({"accepted": True, "rung": RUNG, "upstream": {"commit": "a" * 40}})
    )
    found = checks(tree)["model"]
    assert (found.state, found.cause) == ("failed", None)
    assert f"results/{RELEASE}/{SYSTEM}/reproductions/model.json" in found.evidence


def test_unchanged_commitment_leaves_model_not_run(tree: Tree) -> None:
    """§6.2: W' committed to the honest commitment, so MODEL tested nothing."""
    three_sessions(tree, control_doc=controls(perturbed="honest", p1=("accepted",) * 3))
    assert states(tree)["model"] == ("undecided", "not run")


def test_prompt_control_absent_is_not_run(tree: Tree) -> None:
    three_sessions(tree, control_doc=controls(omit=("C2",)))
    assert states(tree)["prompt"] == ("undecided", "not run")


def test_reply_interior_position_must_be_the_seeded_one(tree: Tree) -> None:
    """§6.2: an interior trial at another index does not count."""
    three_sessions(tree, control_doc=controls(interior_index=5))
    assert states(tree)["reply"] == ("undecided", "not run")


def test_reply_last_position_accepted_is_not_reproduced(tree: Tree) -> None:
    three_sessions(tree, control_doc=controls(last=(REJECT, REJECT, "accepted")))
    assert states(tree)["reply"] == ("undecided", "not reproduced")


def test_reply_short_coverage_fails(tree: Tree) -> None:
    """§6.1 REPLY: a request whose proofs claim 511 of 512 reply tokens."""
    three_sessions(tree, claimed=511)
    assert states(tree)["reply"] == ("failed", None)


# ---------------------------------------------------------------- NO WEIGHT FILE (§6.4)


def test_trace_naming_a_model_file_fails(tree: Tree) -> None:
    three_sessions(tree, traces=trace(opened=["/models/model.gguf"]))
    assert states(tree)["no_weight_file"] == ("failed", None)


@pytest.mark.parametrize(
    ("doc", "cause"),
    [(trace(tool=None), "not run"), (trace(gpu=True), "not resolved"),
     (trace(present=True), "not resolved")],
    ids=["tool", "gpu", "files"],
)  # fmt: skip
def test_trace_conditions_unmet(tree: Tree, doc: dict[str, object], cause: str) -> None:
    """§6.4: no trace tool is `not run`; a traced verify with a GPU or a model file in reach ran
    and decided nothing, `not resolved`."""
    three_sessions(tree, traces=doc)
    assert states(tree)["no_weight_file"] == ("undecided", cause)


def test_missing_trace_is_not_run(tree: Tree) -> None:
    paths = three_sessions(tree)
    (paths[1] / "reverify" / "verify-trace" / "req-3.json").unlink()
    assert states(tree)["no_weight_file"] == ("undecided", "not run")


# ---------------------------------------------------------------- FIDELITY and §6.1


def scores_again(tree: Tree, row: int) -> None:
    shutil.rmtree(tree.root / "results" / RELEASE / "top-token")
    top_token(tree, row=row)


def test_fidelity_from_the_rung_records(tree: Tree) -> None:
    """§7.3: the counted sessions' replies' top-token agreement against the bar's, Q3_K_S, the
    first damaged control of the level file at the highest agreement (every damaged control
    50 %): the row at 75 % on every prompt holds (p = 2^-15), at 25 % fails, at 50 % is level
    with it. No top-token scores: not run; no damaged control ran: no bar."""
    three_sessions(tree)
    assert states(tree)["fidelity"] == ("undecided", "not run")
    fidelity(tree)
    assert states(tree)["fidelity"] == ("undecided", "not run")
    assert checks(tree)["fidelity"].note == "no top-token scores stored for the rung"
    top_token(tree)
    assert states(tree)["fidelity"] == ("held", None)
    scores_again(tree, row=1)
    assert states(tree)["fidelity"] == ("failed", None)
    scores_again(tree, row=2)
    assert states(tree)["fidelity"] == ("undecided", "not resolved")
    damaged = ("q3_k_s", "q2_k", "drop-every-4th-block", "smaller-model")
    fidelity(tree, prefix=dict.fromkeys(damaged))
    assert states(tree)["fidelity"] == ("undecided", "not resolved")
    assert checks(tree)["fidelity"].note == "no damaged control ran on the rung"


def test_fidelity_needs_every_reply_scored(tree: Tree) -> None:
    """§7.3: a row whose replies are not all scored is not run, with why."""
    three_sessions(tree)
    fidelity(tree)
    top_token(tree, prompts=14)
    found = checks(tree)["fidelity"]
    assert (found.state, found.cause) == ("undecided", "not run")
    assert found.note is not None
    assert found.note.startswith("the row is not scored at reference sha256:")
    assert found.note.endswith(": 14 of 15 replies")


def test_fidelity_needs_a_session_in_every_slot(tree: Tree) -> None:
    paths = three_sessions(tree)
    fidelity(tree)
    shutil.rmtree(paths[2])
    assert states(tree)["fidelity"] == ("undecided", "not run")


def test_system_limit_from_the_level_file(tree: Tree) -> None:
    """§6.1: a limit recorded under systems.<id>.limits.<check> makes the check undecided,
    `system limit`, with the publisher's sentence; the row cannot pass."""
    three_sessions(tree)
    fidelity(tree)
    systems = tree.level["systems"]
    assert isinstance(systems, dict)
    systems[SYSTEM]["limits"] = {"prompt": {"words": "the verifier takes no prompt",
                                            "source": "https://example.org/x"}}  # fmt: skip
    found = checks(tree)
    assert (found["prompt"].state, found["prompt"].cause) == ("undecided", "system limit")
    assert found["prompt"].note == "the verifier takes no prompt"
    assert not passed(found)


def test_error_trials_do_not_count(tree: Tree) -> None:
    """§6.2: an `error` trial decided nothing, like a void one."""
    three_sessions(tree, control_doc=controls(c2=("error", REJECT, REJECT)))
    assert states(tree)["prompt"] == ("undecided", "not resolved")


def test_c1_trial_without_a_position_counts_nowhere(tree: Tree) -> None:
    doc = controls()
    for c in doc["controls"]:  # type: ignore[attr-defined]
        if c["id"] == "C1":
            for t in c["trials"]:
                t["detail"].pop("position")
    three_sessions(tree, control_doc=doc)
    assert states(tree)["reply"] == ("undecided", "not run")


def test_failed_open_of_a_model_file_is_not_an_open(tree: Tree) -> None:
    """A model file whose open failed (`ok` false: removed before verify) read nothing."""
    three_sessions(tree, traces=trace(failed=["/models/model.gguf"]))
    assert states(tree)["no_weight_file"] == ("held", None)


def p1_failed(tree: Tree, line: str) -> None:
    doc = controls(p1=("prover_failed",) * 3)
    for c in doc["controls"]:  # type: ignore[attr-defined]
        if c["id"] == "P1":
            for t in c["trials"]:
                t["raw_last_line"] = line
    three_sessions(tree, control_doc=doc)


def test_p1_failed_prove_counts_only_a_declared_refusal(tree: Tree) -> None:
    """§6.2: a P1 `prover_failed` is a refusal only when its line names a stop the system's
    system.yaml lists under p1_refusals; a layout guard or a bare exit decides nothing."""
    declare(tree, 'p1_refusals: {stops: ["hc-own-node"], source: "x"}\n')
    p1_failed(tree, "adapter: prove exited 1: last line 'p258 end 1 hc-own-node'")
    assert states(tree)["model"] == ("held", None)
    lines = (
        "adapter: prove exited 1",
        "adapter: prove exited 1: last line 'p258 end 1 cp-weights-files'",
        "adapter: prove exited 1: FileNotFoundError: [Errno 2] x",
    )
    for k, line in enumerate(lines):
        other = Tree(tree.root / f"other-{k}")
        declare(other, 'p1_refusals: {stops: ["hc-own-node"], source: "x"}\n')
        p1_failed(other, line)
        model = checks(other)["model"]
        assert model.state == "undecided", line
        assert model.note == "P1: no counted trial stored", line


def test_a_traced_gpu_in_the_reverify_leaves_verify_without_weights_open(tree: Tree) -> None:
    """§6.4: each verdict meets the check through the trace of the re-verify that reached it."""
    three_sessions(tree, traces=trace(gpu=True))
    assert states(tree)["no_weight_file"] == ("undecided", "not resolved")


def edit_reverify(run_dir: Path, edit: str) -> None:
    path = run_dir / "reverify" / "reverify.json"
    doc = json.loads(path.read_text())
    if edit == "bytes":
        doc["proofs"][0]["proof_digest"] = "sha256:" + "0" * 64
    else:
        doc["identity"]["verifier"] = "ghcr.io/other/prover@sha256:" + "0" * 64
    path.write_text(json.dumps(doc))


def test_a_session_has_the_verdicts_of_its_reverify_only(tree: Tree) -> None:
    """§5.1, §6.4: a counted session never verifies in its job, so with no re-verify stored it
    is not complete, whatever its run.json says; a re-verify counts for the proof bytes the
    manifest records, under the verifier build of the session's base (§11.2)."""
    runs = [session(tree, 1, k, day=k) for k in (1, 2, 3, 4)]
    shutil.rmtree(runs[0] / "reverify")
    edit_reverify(runs[1], "bytes")
    edit_reverify(runs[2], "base")
    rows = row_sessions(tree.root, RELEASE, tree.level, RUNG, SYSTEM)
    assert [s.cause for s in rows.incomplete] == [
        "not verified on verifier-cpu-hosted yet",
        "4 of 5 requests have proofs with a verdict",
        "not verified on verifier-cpu-hosted yet",
    ]
    assert rows.counted[1].path.endswith(runs[3].name)


# ---------------------------------------------------------------- eligibility and identity (§5.1)


def local_base(m: dict[str, object]) -> None:
    m["identity"] = {**m["identity"], "base": "local/prover@sha256:" + "ab" * 32}  # type: ignore[dict-item]


def test_an_ineligible_session_never_counts(tree: Tree) -> None:
    """A later session of slot 2 whose base is not public is kept out of the release: the first
    counts and Verify without weights stays undecided; the ineligible one is listed with its
    reason."""
    session(tree, 1, 1, control_doc=controls())
    first = session(tree, 2, 2, traces=trace(gpu=True))
    session(tree, 3, 3)
    later = session(tree, 2, 4, manifest_edit=local_base)
    fidelity(tree)
    rows = row_sessions(tree.root, RELEASE, tree.level, RUNG, SYSTEM)
    assert rows.counted[2].path.endswith(first.name)
    assert [(s.path.split("/")[-1], r) for s, r in rows.ineligible] == [
        (later.name, ("base_not_public",))
    ]
    found = states(tree)
    assert found["no_weight_file"] == ("undecided", "not resolved")
    assert not passed(checks(tree))


def test_ineligible_runs_are_no_attempts(tree: Tree) -> None:
    """Five runs of slot 3 kept out of the release neither count nor fail RUN; RUN waits for an
    eligible session. A first eligible session counts in place of an earlier ineligible one."""
    session(tree, 1, 1, control_doc=controls())
    session(tree, 2, 2)
    for k in range(4, 9):
        session(tree, 3, k, manifest_edit=local_base)
    assert states(tree)["run"] == ("undecided", "not run")
    good = session(tree, 3, 9)
    rows = row_sessions(tree.root, RELEASE, tree.level, RUNG, SYSTEM)
    assert rows.counted[3].path.endswith(good.name)
    assert states(tree)["run"] == ("held", None)


@pytest.mark.parametrize(
    ("edit", "reason"),
    [
        (lambda m: m.update(release="v0.1"), "other_release"),
        (lambda m: m["harness"].update(git_commit="abc123"), "manifest_invalid"),
        (local_base, "base_not_public"),
    ],
)
def test_each_eligibility_reason_keeps_a_session_out(tree: Tree, edit: object, reason: str) -> None:
    """Each reason code alone keeps a complete session from counting (§5.1)."""
    session(tree, 1, 1, control_doc=controls(), manifest_edit=edit)  # type: ignore[arg-type]
    rows = row_sessions(tree.root, RELEASE, tree.level, RUNG, SYSTEM)
    assert rows.counted == {}
    assert [r for _, r in rows.ineligible] == [(reason,)]


OTHER = "sha256:" + "2e" * 32
ADAPTER_EXIT = {"exit_code": 1, "step": "prove", "message": "prove exited 1", "kind": "adapter",
                "last_lines": ["cuda error"], "at": "2026-12-01T00:00:00Z"}  # fmt: skip


def test_a_session_at_another_identity_is_archived_and_no_attempt(tree: Tree) -> None:
    """§5.1, §11.1: a session at another prover identity than system.yaml names is listed apart;
    it never counts, and its failures are no attempts at the row's identity."""
    session(tree, 1, 1, control_doc=controls())
    session(tree, 2, 2)
    moved = [session(tree, 3, k, failure=ADAPTER_EXIT, identity=OTHER) for k in range(4, 9)]
    complete = session(tree, 3, 9, identity=OTHER)
    rows = row_sessions(tree.root, RELEASE, tree.level, RUNG, SYSTEM)
    assert 3 not in rows.counted
    assert rows.incomplete == []
    assert [s.run_id for s in rows.archived] == [p.name for p in (*moved, complete)]
    assert states(tree)["run"] == ("undecided", "not run")


@pytest.mark.parametrize(
    ("failure", "state"),
    [
        (ADAPTER_EXIT, ("failed", None)),
        (
            {
                **ADAPTER_EXIT,
                "kind": "resource",
                "exit_code": None,
                "message": "1 OOM kill(s) in prove",
            },
            ("failed", None),
        ),
        ({**ADAPTER_EXIT, "kind": "timeout", "exit_code": None}, ("undecided", "not run")),
        ({**ADAPTER_EXIT, "kind": "environment", "exit_code": None}, ("undecided", "not run")),
        (
            {
                **ADAPTER_EXIT,
                "last_lines": [
                    "Traceback (most recent call last):",
                    '  File "/adapter/entrypoint", line 9, in <module>',
                    "KeyError: 'x'",
                ],
            },
            ("undecided", "not run"),
        ),
    ],
)
def test_only_the_systems_own_failures_are_attempts(
    tree: Tree, failure: dict[str, object], state: tuple[str, str | None]
) -> None:
    """§5.1: five failures of the system's own code in a slot fail RUN (an adapter exit with no
    traceback of ours, an out-of-memory kill); a timeout, the host or our adapter raising
    never counts against the system."""
    session(tree, 1, 1, control_doc=controls())
    session(tree, 2, 2)
    for k in range(4, 9):
        session(tree, 3, k, failure=failure)
    assert states(tree)["run"] == state


def test_controls_of_a_later_session_at_the_identity_count(tree: Tree) -> None:
    """§11.2: the controls of a complete session at the row's identity count though the session
    does not (its slot is taken); a record made under another base's verifier counts for no
    control, one at another W' digest for neither MODEL control."""
    for slot in (1, 2, 3):
        session(tree, slot, slot)
    session(tree, 1, 4, control_doc=controls())
    assert {k: states(tree)[k] for k in ("model", "prompt", "reply")} == {
        "model": ("held", None), "prompt": ("held", None), "reply": ("held", None)}  # fmt: skip
    for made_at, expected in (
        ({"session": IDENTITY, "verifier": "ghcr.io/x/y@sha256:" + "ee" * 32, "w_prime": W_PRIME},
         {"model": ("undecided", "not run"), "prompt": ("undecided", "not run")}),
        ({"session": IDENTITY, "verifier": BASE, "w_prime": "sha256:" + "ee" * 32},
         {"model": ("undecided", "not run"), "prompt": ("held", None)}),
        ({"session": OTHER, "verifier": BASE, "w_prime": W_PRIME},
         {"model": ("undecided", "not run"), "prompt": ("undecided", "not run")}),
    ):  # fmt: skip
        other = Tree(tree.root / f"other-{len(made_at['verifier'])}-{made_at['session'][7:9]}"
                     f"-{made_at['w_prime'][7:9]}")  # fmt: skip
        for slot in (1, 2, 3):
            session(other, slot, slot)
        session(other, 1, 4, control_doc=controls(made_at=made_at))
        found = states(other)
        assert {k: found[k] for k in expected} == expected, made_at


FAILED_ANSWER = ("adapter: prove exited 1: flashprove: cp_prove exited 0, last line "
                 "'p258 end 0'; failed [0], unanswered [] | log: p258 end 0")  # fmt: skip
DECLARES_FAILED_ANSWER = (
    "p1_refusals:\n"
    "  stops: [hc-own-node]\n"
    "  source: x\n"
    "  failed_answer:\n"
    "    match: \"cp_prove exited 0, last line 'p258 end 0'; failed "
    '\\\\[(?P<requests>\\\\d+(, \\\\d+)*)\\\\], unanswered \\\\[\\\\]"\n'
    "    source: x\n"
)


def declare(tree: Tree, text: str) -> None:
    """Add the fields of `text` to the system's system.yaml."""
    path = tree.root / "systems" / SYSTEM / "system.yaml"
    path.write_text(yaml.safe_dump({**yaml.safe_load(path.read_text()), **yaml.safe_load(text)}))


def test_p1_failed_answer_with_the_honest_twin_accepted_is_refused(tree: Tree) -> None:
    """§6.2 (owner, 2026-11-13): a prove that exits 0 and answers the request "failed", as the
    system declares, counts as refused when the same run's honest proof of it was accepted."""
    declare(tree, DECLARES_FAILED_ANSWER)
    p1_failed(tree, FAILED_ANSWER)
    assert states(tree)["model"] == ("held", None)
    # §6.2: the prover refused by making no proof, so no verifier saw one; the page says which
    p1 = next(t for t in checks(tree)["model"].trials if t["control"] == "P1")
    assert (p1["trials"], p1["refused"], p1["no_proof"]) == (3, 3, 3)


def test_p1_failed_answer_without_an_accepted_twin_decides_nothing(tree: Tree) -> None:
    declare(tree, DECLARES_FAILED_ANSWER)
    p1_failed(tree, FAILED_ANSWER.replace("failed [0]", "failed [9]"))  # request 9 never proved
    model = checks(tree)["model"]
    assert model.state == "undecided"
    assert model.note == "P1: no counted trial stored"


def test_p1_failed_answer_on_a_system_that_does_not_declare_it_decides_nothing(
    tree: Tree,
) -> None:
    declare(tree, 'p1_refusals: {stops: ["hc-own-node"], source: "x"}\n')
    p1_failed(tree, FAILED_ANSWER)
    model = checks(tree)["model"]
    assert model.state == "undecided"
    assert model.note == "P1: no counted trial stored"


def test_p1_of_a_run_that_is_no_complete_session_counts_at_the_w_prime_digest(
    tree: Tree,
) -> None:
    """§11.1, §11.2: P1 is keyed on the identity and the W' digest, so the trials of a run at
    the row's identity that is no complete session (1 of 5 requests proved) count for the row,
    with the honest twin of that run; at another W' digest they count for nothing. C1 and C2
    come from complete sessions only (§6.2)."""
    for w, model in ((W_PRIME, ("held", None)),
                     ("sha256:" + "ee" * 32, ("undecided", "not run"))):  # fmt: skip
        at = Tree(tree.root / w[7:9])
        declare(at, DECLARES_FAILED_ANSWER)
        three_sessions(at, control_doc=controls(omit=("P1",)))
        doc = controls(p1=("prover_failed",) * 3, c2=("accepted",) * 3,
                       made_at={"session": IDENTITY, "verifier": BASE, "w_prime": w})  # fmt: skip
        for c in doc["controls"]:  # type: ignore[attr-defined]
            for t in c["trials"] if c["id"] == "P1" else ():
                t["raw_last_line"] = FAILED_ANSWER
        session(at, 1, 4, groups=((100, 1),), control_doc=doc)
        assert row_sessions(at.root, RELEASE, at.level, RUNG, SYSTEM).incomplete[0].cause == (
            "1 of 5 requests have proofs with a verdict"
        )
        found = states(at)
        assert (found["model"], found["prompt"]) == (model, ("held", None)), w


def test_what_ran_counts_distinct_inputs(tree: Tree) -> None:
    """§6.2: the first and last C1 positions, C3 and P1 repeat one changed input three times;
    the seeded interior positions send three; a void trial is not counted. (The fixture's C2
    changes position 3 in every trial, so it sends one input too.)"""
    three_sessions(tree, control_doc=controls(c3=("void", REJECT, REJECT, REJECT)))
    found = checks(tree)
    ran = {(t["control"], t["position"]): (t["trials"], t["refused"], t["inputs"])
           for k in ("model", "prompt", "reply") for t in found[k].trials}  # fmt: skip
    assert {t["no_proof"] for k in ("model", "prompt", "reply") for t in found[k].trials} == {0}
    assert ran == {
        ("P1", None): (3, 3, 1), ("C3", None): (3, 3, 1), ("C2", None): (3, 3, 1),
        ("C1", "first"): (3, 3, 1), ("C1", "last"): (3, 3, 1), ("C1", "interior"): (3, 3, 3),
    }  # fmt: skip
    assert "trials" not in found["run"].tree()
