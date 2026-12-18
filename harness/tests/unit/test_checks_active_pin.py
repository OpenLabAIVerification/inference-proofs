"""STANDARD.md §5.1, §6.5 and §7.3 on records of more than one pin, rung or slot: RUN reads
refusals and counts attempts at the row's current upstream commit only, a session slot is one of
the level's, a reproduction record names its row, and a fidelity run names the level's
constants."""

import json
from pathlib import Path
from typing import Any

import pytest

from fixtures.board import (
    REJECT,
    RELEASE,
    RUNG,
    SYSTEM,
    Tree,
    controls,
    fidelity,
    session,
    three_sessions,
)
from iproofs.checks import CheckState, row_checks, row_sessions
from iproofs.errors import IProofsError

OLD, NEW = "e" * 40, "a" * 40  # NEW is the fixture manifests' upstream commit
FAILURE = {"exit_code": 1, "step": "prove", "message": "prove exited 1", "kind": "adapter",
           "last_lines": ["AssertionError: no fit"], "at": "2026-12-01T00:00:00Z"}  # fmt: skip


@pytest.fixture
def tree(tmp_path: Path) -> Tree:
    return Tree(tmp_path)


def checks(tree: Tree) -> dict[str, CheckState]:
    return row_checks(tree.root, RELEASE, tree.level, RUNG, SYSTEM)


def run_state(tree: Tree) -> tuple[str, str | None]:
    found = checks(tree)["run"]
    return found.state, found.cause


def at(commit: str) -> Any:
    def edit(m: dict[str, Any]) -> None:
        m["system"]["upstream"]["commit"] = commit

    return edit


def refusal(tree: Tree, name: str, run_id: str, commit: str, **extra: object) -> None:
    folder = tree.root / "results" / RELEASE / SYSTEM / "refusals"
    folder.mkdir(parents=True, exist_ok=True)
    doc = {"run_id": run_id, "upstream": {"commit": commit}, **extra}
    (folder / name).write_text(json.dumps(doc))


def run_id_of(path: Path) -> str:
    return path.name


# ---------------------------------------------------------------- §5.1 at the active pin


def test_an_old_pin_refusal_decides_nothing_once_the_row_moved_on(tree: Tree) -> None:
    """Slot 1 refused at the old commit; the row then runs slots 2 and 3 at the new one. The old
    run stays stored, yet its refusal is a record of that pin: RUN waits for slot 1."""
    old = session(tree, 1, 1, failure=FAILURE, manifest_edit=at(OLD))
    session(tree, 2, 2, day=2, control_doc=controls())
    session(tree, 3, 3, day=2)
    refusal(tree, "slot-1.json", run_id_of(old), OLD, slot=1)
    assert run_state(tree) == ("undecided", "not run")


def test_a_refusal_at_the_active_pin_still_fails_run(tree: Tree) -> None:
    refused = session(tree, 1, 1, failure=FAILURE)
    session(tree, 2, 2, control_doc=controls())
    refusal(tree, "slot-1.json", run_id_of(refused), NEW, slot=1)
    assert run_state(tree) == ("failed", None)


def test_attempts_at_an_old_pin_do_not_count_at_the_new_one(tree: Tree) -> None:
    """Five incomplete runs of slot 3 at the old commit, then slots 1 and 2 complete at the new
    one: slot 3 has no attempt at the new commit, so RUN is not failed."""
    for k in range(4, 9):
        session(tree, 3, k, failure=FAILURE, manifest_edit=at(OLD))
    session(tree, 1, 1, day=2, control_doc=controls())
    session(tree, 2, 2, day=2)
    assert run_state(tree) == ("undecided", "not run")
    for k in range(10, 15):
        session(tree, 3, k, day=3, failure=FAILURE)
    assert run_state(tree) == ("failed", None)


def test_a_refusal_of_another_rung_does_not_stop_this_row(tree: Tree) -> None:
    """The same system on two rungs at one commit: a refusal record for a run of the other
    rung's workload is that row's, not an error on this one."""
    three_sessions(tree)
    fidelity(tree)
    other = session(tree, 1, 9, workload="l1-other-p512-o512", failure=FAILURE)
    refusal(tree, "slot-1.json", run_id_of(other), NEW, slot=1)
    assert run_state(tree) == ("held", None)


def test_a_refusal_whose_slot_is_not_its_file_name_is_refused(tree: Tree) -> None:
    refused = session(tree, 1, 1, failure=FAILURE)
    refusal(tree, "slot-1.json", run_id_of(refused), NEW, slot=2)
    with pytest.raises(IProofsError, match="not the slot its file name gives"):
        checks(tree)


def test_a_refusal_file_name_without_a_slot_number_is_a_config_error(tree: Tree) -> None:
    refused = session(tree, 1, 1, failure=FAILURE)
    refusal(tree, "slot-one.json", run_id_of(refused), NEW)
    with pytest.raises(IProofsError, match="names no slot"):
        checks(tree)


# ---------------------------------------------------------------- §5.1: slots of the level


def test_a_slot_outside_the_level_is_never_counted(tree: Tree) -> None:
    """The level has 3 slots: a complete session naming slot 4, 0 or true counts in no slot."""
    three_sessions(tree)

    def slot(value: object) -> Any:
        def edit(m: dict[str, Any]) -> None:
            m["session"]["slot"] = value

        return edit

    for k, value in ((4, 4), (5, 0), (6, True)):
        session(tree, 1, k, day=2, manifest_edit=slot(value))
    sessions = row_sessions(tree.root, RELEASE, tree.level, RUNG, SYSTEM)
    assert sorted(sessions.counted) == [1, 2, 3]
    kept_out = [s for s, _ in sessions.ineligible]
    stray = [s for s in [*sessions.all, *kept_out] if s.run_id.endswith(("-4", "-5", "-6"))]
    assert len(stray) == 3
    assert all(s.slot is None for s in stray)


def test_two_slots_and_a_stray_one_do_not_hold_run(tree: Tree) -> None:
    session(tree, 1, 1, control_doc=controls())
    session(tree, 2, 2)

    def four(m: dict[str, Any]) -> None:
        m["session"]["slot"] = 4

    session(tree, 3, 3, manifest_edit=four)
    sessions = row_sessions(tree.root, RELEASE, tree.level, RUNG, SYSTEM)
    assert sorted(sessions.counted) == [1, 2]
    assert run_state(tree) == ("undecided", "not run")


# ---------------------------------------------------------------- §6.5: the reproduction record


def reproduction(tree: Tree, doc: object) -> None:
    record = tree.root / "results" / RELEASE / SYSTEM / "reproductions" / "model.json"
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(doc if isinstance(doc, str) else json.dumps(doc))


@pytest.mark.parametrize(
    "doc",
    [
        "not json",
        [],
        {"accepted": True},
        {"accepted": True, "rung": RUNG},
        {"accepted": True, "rung": RUNG, "upstream": {"commit": OLD}},
        {"accepted": True, "rung": "llama-4-maverick", "upstream": {"commit": NEW}},
        {"accepted": False, "rung": RUNG, "upstream": {"commit": NEW}},
    ],
)
def test_a_reproduction_of_another_row_leaves_model_not_reproduced(tree: Tree, doc: object) -> None:
    three_sessions(tree, control_doc=controls(p1=(REJECT, "accepted", REJECT)))
    reproduction(tree, doc)
    found = checks(tree)["model"]
    assert (found.state, found.cause) == ("undecided", "not reproduced")


def test_a_reproduction_of_this_row_fails_model(tree: Tree) -> None:
    three_sessions(tree, control_doc=controls(p1=(REJECT, "accepted", REJECT)))
    reproduction(tree, {"accepted": True, "rung": RUNG, "upstream": {"commit": NEW}})
    found = checks(tree)["model"]
    assert (found.state, found.cause) == ("failed", None)


# ---------------------------------------------------------------- the level constants


@pytest.mark.parametrize("level", [None, {"id": "L1"}, {"id": "L1", "digest": None}])
def test_a_fidelity_run_without_the_level_constants_decides_nothing(
    tree: Tree, level: object
) -> None:
    three_sessions(tree)
    path = fidelity(tree)
    doc = json.loads(path.read_text())
    if level is None:
        del doc["level"]
    else:
        doc["level"] = level
    path.write_text(json.dumps(doc))
    found = checks(tree)["fidelity"]
    assert (found.state, found.cause) == ("undecided", "not run")
