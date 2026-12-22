"""The order of rows (STANDARD.md §9) on hand-built rows, and the board/2 file built from
synthetic stored records (§4, §12): each figure of §4.2 on hand-computed cases, a row ranked only
with every figure, and each missing one listed with its reason."""

import json
import math
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml

from fixtures.board import (
    PIN,
    PINS,
    PROFILE,
    RELEASE,
    RUNG,
    SYSTEM,
    WORKLOAD,
    Tree,
    fidelity,
    properties2,
    reject,
    session,
    three_sessions,
    top_token,
)
from fixtures.serving_baseline import full_load_of, serving_baseline_run
from fixtures.stored import v1_identities, v1_level
from iproofs.board import (
    NOT_ON_VERIFIER_HOST,
    NOT_READ_AT_PIN,
    NOT_STATED,
    RowSummary,
    build_board,
    order,
    placed_above,
    positions,
)
from iproofs.capture import HOST_MEMORY_10HZ, SESSIONS_ON_PROVER
from iproofs.errors import IProofsError
from iproofs.identity import legacy_digest
from iproofs.provenance import file_digest
from iproofs.schema import SchemaRegistry
from iproofs.serialize import dumps
from iproofs.setups import gpu_seconds

ROOT = Path(__file__).resolve().parents[3]
MARGIN = 0.10
STANDARD = "f" * 40  # the commit of STANDARD.md a test board names


def row(system: str, multiple: float | None, sessions: tuple[float, ...] = (), *,
        passed: bool = True, complete: bool = True) -> RowSummary:  # fmt: skip
    return RowSummary(system, passed, complete, multiple, sessions)


# ---------------------------------------------------------------- the order rule (§9)


def test_margin() -> None:
    """A at 0.89 of B with disjoint session ranges is placed above; at 0.95 it is not."""
    b = row("b", 10.0, (9.8, 10.0, 10.2))
    assert placed_above(row("a", 8.9, (8.8, 8.9, 9.0)), b, MARGIN)
    assert not placed_above(row("a", 9.5, (9.4, 9.5, 9.6)), b, MARGIN)
    assert not placed_above(b, row("a", 8.9, (8.8, 8.9, 9.0)), MARGIN)


def test_margin_boundary_is_inclusive() -> None:
    """Exactly (1 - margin) times B's multiple is enough (`at most`)."""
    assert placed_above(row("a", 9.0, (8.9, 9.1)), row("b", 10.0, (9.5, 10.5)), MARGIN)


def test_spread() -> None:
    """Multiples 40 % apart but A's highest session reaches B's lowest: neither is above."""
    a, b = row("a", 6.0, (4.0, 6.0, 10.0)), row("b", 10.0, (10.0, 10.0, 10.0))
    assert not placed_above(a, b, MARGIN)
    assert not placed_above(b, a, MARGIN)


def test_ties_share_a_position_alphabetically() -> None:
    rows = [row("zeta", 9.5, (9.4, 9.6)), row("alpha", 10.0, (9.9, 10.1)),
            row("mid", 5.0, (4.9, 5.1))]  # fmt: skip
    assert [(r.system, p) for r, p in order(rows, MARGIN)] == [
        ("mid", 1), ("alpha", 2), ("zeta", 2)
    ]  # fmt: skip


def test_lone_row_holds_position_one() -> None:
    assert positions([row("only", 50.0, (49.0, 51.0))], MARGIN) == {"only": 1}


def test_ranked_rows_then_the_rest_alphabetical() -> None:
    """An incomplete row is not ranked even with the lowest multiple, nor is a failed one;
    the rows not ranked follow alphabetically."""
    rows = [
        row("x-failed", 1.0, (1.0,), passed=False),
        row("b-incomplete", 0.5, (0.5,), complete=False),
        row("a-failed", None, passed=False),
        row("ranked", 9.0, (9.0,)),
    ]
    ordered = order(rows, MARGIN)
    assert [(r.system, p, r.ranked) for r, p in ordered] == [
        ("ranked", 1, True), ("a-failed", None, False), ("b-incomplete", None, False),
        ("x-failed", None, False),
    ]  # fmt: skip


def test_an_earlier_version_takes_no_position() -> None:
    """§9: a prover holds one position, its current version's: an earlier one moves no other row
    down, whatever its multiple, and comes last."""
    rows = [RowSummary("prover-1", True, True, 2.0, (2.0,), earlier=True),
            row("prover", 1.0, (1.0,)), row("other", 9.0, (9.0,)),
            row("z-failed", None, passed=False)]  # fmt: skip
    assert [(r.system, p) for r, p in order(rows, MARGIN)] == [
        ("prover", 1), ("other", 2), ("z-failed", None), ("prover-1", None)
    ]  # fmt: skip


# ---------------------------------------------------------------- the board file


@pytest.fixture
def tree(tmp_path: Path) -> Tree:
    return Tree(tmp_path)


def baseline(tree: Tree, monkeypatch: pytest.MonkeyPatch, seconds: float = 0.5,
             profile: str = "serving-h200x1-hosted") -> None:  # fmt: skip
    """A serving run of the rung whose full load is `seconds` GPU-seconds a reply on
    `profile` (§4.5)."""
    serve = tree.run_dir("ref-serve", "2026-12-04-ref-serve-l1-l31-8b-p512-o512-serving-1")
    serving_baseline_run(tree.root, serve, "llama-3.1-8b-instruct-bf16", tree.level_block())
    import iproofs.baseline  # noqa: PLC0415

    monkeypatch.setattr(iproofs.baseline, "full_load",
                        lambda run_dir, level: full_load_of(seconds, profile))  # fmt: skip


def complete(tree: Tree, monkeypatch: pytest.MonkeyPatch, systems: tuple[str, ...] = (SYSTEM,),
             **kw: Any) -> None:  # fmt: skip
    """Every record a row needs for each figure of §4.2: sessions with a generation phase from
    40 to 90 s (`kw` replaces session fields), the rung's fidelity and top-token scorings, the
    workload's proving batch and a baseline of 0.5 GPU-seconds a reply."""
    for system in systems:
        if system != SYSTEM:
            tree.add_system(RUNG, system, f"l1-{system}")
        workload = WORKLOAD if system == SYSTEM else f"l1-{system}"
        three_sessions(tree, **{"system": system, "workload": workload,
                                "generation": (40.0, 90.0), **kw})  # fmt: skip
        tree.workload(workload)
    fidelity(tree)
    top_token(tree)
    baseline(tree, monkeypatch)


def board(tree: Tree) -> dict[str, Any]:
    out = build_board(tree.root, RELEASE, tree.level, standard=STANDARD)
    assert SchemaRegistry.from_tree(ROOT / "schema").errors("board/2", out) == []
    return out


def row_of(b: dict[str, Any], system: str = SYSTEM) -> Any:
    (found,) = [r for r in b["rungs"][1]["rows"] if r["system"] == system]
    return found


def value(q: Any) -> Any:
    return q["value"]


def figures(r: dict[str, Any]) -> list[int]:
    return [i["figure"] for i in r["incomplete"]]


def test_a_complete_passing_row_is_ranked(tree: Tree, monkeypatch: pytest.MonkeyPatch) -> None:
    """Three sessions on one H200: commit at 0 s, prove at 40 s, generation marks at 40 and
    90 s, five replies released at 100 to 140 s. #1: (140 - 40) / 5 = 20 GPU-s a reply;
    #2: 50 / 5 = 10; #3: 10. The baseline serves a reply in 0.5 GPU-s: #4 = 20 / 0.5 = 40,
    #5 = 10 / 0.5 = 20. #7: 40 GPU-s before prove; #8: ceil(19 x 40 / 20) = 38. #10: 512 / 20 = 25.6
    tokens a GPU-second, #11: 512 / 0.5 = 1,024, whose ratio is #4. #12: 200 CPU-seconds over
    5 replies is 40 a reply, over the 100 s prove call 2 busy; #13: 2 s a reply on
    verifier-cpu-hosted."""
    complete(tree, monkeypatch)
    b = board(tree)
    assert (b["schema"], b["standard"], b["level"]["id"]) == ("board/2", STANDARD, "L1")
    r = row_of(b)
    assert (r["passed"], r["incomplete"], r["position"]) == (True, [], 1)
    assert value(r["held_seconds_per_reply"]) == 20.0
    assert r["held_seconds_per_reply"]["unit"] == "gpu_s/request"
    assert r["held_seconds_per_reply"]["stats"]["n"] == 3
    assert (value(r["generation_seconds_per_reply"]), value(r["proving_seconds_per_reply"])) == (
        10.0, 10.0)  # fmt: skip
    assert r["split"]["source"] == "marks"
    assert math.isclose(value(r["total_multiple"]), 40.0)
    assert math.isclose(value(r["proving_multiple"]), 20.0)
    assert r["proving_batch"]["replies"] == 1
    assert (value(r["one_time_seconds"]), value(r["one_time_mark_replies"])) == (40.0, 38)
    rung = b["rungs"][1]
    served = value(rung["baseline"]["served_tokens_per_second"])
    proved = value(r["proved_tokens_per_second"])
    assert (served, proved) == (1024.0, 25.6)
    assert math.isclose(served / proved, value(r["total_multiple"]))
    device = r["device"]
    assert (value(device["cpu_seconds_per_reply"]), value(device["cpus_busy_mean"]),
            value(device["host_memory_peak"])) == (40.0, 2.0, 2.0)  # fmt: skip
    assert value(r["verify_seconds_per_reply"]) == 2.0
    assert value(r["proof_bytes_per_reply"]) == 1_000_000.0
    # #16: each reply is token 7 throughout, so its fresh positions are 0 to 3 (the first 3 and
    # the first 4-gram); the reference's top token is 7 at all but position 0: 3 of 4 fresh
    tt = r["top_token"]
    assert (tt["n"], tt["fresh_matches"], tt["fresh_positions"]) == (15, 45, 60)
    assert tt["percent"] == 75.0
    assert tt["loop_percent"] == pytest.approx(508 / 512 * 100)
    assert tt["all_percent"] == pytest.approx(511 / 512 * 100)
    # §7.3: every damaged control agrees at 4 of its 8 fresh positions (50 %), so the bar is
    # q3_k_s, the first listed; 3/4 against 1/2 on all 15 prompts: p = 2^-15 above, 1 below.
    # The matched leading tokens, 512 on every reply, are a detail (§4.8).
    assert rung["fidelity"]["bar"] == {"control": "q3_k_s", "percent": 50.0}
    assert r["fidelity"] == {"n": 15, "p_above_bar": 1 / 2**15, "p_below_bar": 1.0}
    assert r["details"]["matched_leading_tokens"] == {"n": 15, "mean_prefix": 512.0}
    assert r["security"]["words"] == "at most 2^-128 per reply"
    assert (r["proved_precision"]["scope"], r["proved_precision"]["bits"]) == ("all", 16)
    assert [s["total_multiple"] for s in r["sessions"]] == [pytest.approx(40.0)] * 3
    assert [s["proving_multiple"] for s in r["sessions"]] == [pytest.approx(20.0)] * 3
    assert b["date"] == "2026-12-04"


def test_a_reply_not_accepted_is_in_no_figure(tree: Tree, monkeypatch: pytest.MonkeyPatch) -> None:
    """§5.1: the sessions of the ranked row above, with slot 3's last reply (request 4, released
    at 140 s) rejected by its verifier, exit 2. Each session still holds 100 GPU-s from prove to
    its last release, generation 50: slot 3's c is 100 / 4 = 25, and pooled c = 300 / 14 =
    21.428571 GPU-s a reply, generation 150 / 14 = proving. b = 0.5: total multiple 600 / 14 =
    42.857143, proving multiple 300 / 14. #8: ceil(19 x 40 / (300 / 14)) = ceil(35.47) = 36.
    #10: 512 x 14 / 300. #12: 200 CPU-seconds over 5, 5 and 4 replies: (40 + 40 + 50) / 3.
    #13, #14 stay over all 5 proofs: 2 s and 1,000,000 B a request. #16 and the FIDELITY test
    are over the 14 accepted replies: 3 of 4 fresh positions each, p = 2^-14 above the bar."""
    complete(tree, monkeypatch)
    (path,) = (tree.root / "results" / RELEASE / SYSTEM).glob("*-hosted-3")
    reject(path, "req-4", exit_code=2, last_line="NOT PASSED (cut short)")
    r = row_of(board(tree))
    assert (r["incomplete"], r["position"]) == ([], 1)
    assert math.isclose(value(r["held_seconds_per_reply"]), 300 / 14)
    assert r["held_seconds_per_reply"]["stats"]["max"] == 25.0
    assert math.isclose(value(r["generation_seconds_per_reply"]), 150 / 14)
    assert math.isclose(value(r["proving_seconds_per_reply"]), 150 / 14)
    assert math.isclose(value(r["total_multiple"]), 600 / 14)
    assert math.isclose(value(r["proving_multiple"]), 300 / 14)
    assert value(r["one_time_mark_replies"]) == 36
    assert math.isclose(value(r["proved_tokens_per_second"]), 512 * 14 / 300)
    assert math.isclose(value(r["device"]["cpu_seconds_per_reply"]), 130 / 3)
    assert (value(r["verify_seconds_per_reply"]), value(r["proof_bytes_per_reply"])) == (
        2.0, 1_000_000.0)  # fmt: skip
    assert [s["held_seconds_per_reply"] for s in r["sessions"]] == [20.0, 20.0, 25.0]
    assert (r["top_token"]["n"], r["top_token"]["percent"]) == (14, 75.0)
    assert r["fidelity"] == {"n": 14, "p_above_bar": 1 / 2**14, "p_below_bar": 1.0}
    assert r["details"]["matched_leading_tokens"] == {"n": 14, "mean_prefix": 512.0}
    replies = r["replies"]
    assert (replies["asked"], replies["accepted"]) == (15, 14)
    assert [(x["slot"], x["asked"], x["accepted"]) for x in replies["sessions"]] == [
        (1, 5, 5), (2, 5, 5), (3, 5, 4)]  # fmt: skip
    (refused,) = replies["not_accepted"]
    assert (refused["slot"], refused["request_index"], refused["proof_id"], refused["verdict"],
            refused["exit_code"], refused["last_line"]) == (
        3, 4, "req-4", "reject", 2, "NOT PASSED (cut short)")  # fmt: skip
    assert refused["record"].endswith(f"{path.name}/reverify/verifier/req-4.json")


def no_job_verdicts(run: dict[str, Any]) -> None:
    """A counted session made under STANDARD.md: its job verifies nothing (§6.4), so its own
    proofs carry no verdict; its re-verify holds them."""
    for proof in run["proofs"]:
        proof["verdict"] = None


def test_the_fidelity_petal_reads_the_reverified_replies(
    tree: Tree, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The replies the Fidelity petal scores are those whose verdict counts (§6.4, §7.2): a
    session whose own job verified nothing is scored from its re-verify's accepts, as the
    FIDELITY check and the top-token column are."""
    complete(tree, monkeypatch, run_edit=no_job_verdicts)
    r = row_of(board(tree))
    assert r["fidelity"] == {"n": 15, "p_above_bar": 1 / 2**15, "p_below_bar": 1.0}
    (petal,) = [p for p in r["glyph"] if p["id"] == "faithful_model"]
    assert petal["reason"] != "no top-token scores for the row"
    assert petal["cause"] != "not_decided"


def test_a_row_missing_a_figure_is_not_ranked(tree: Tree, monkeypatch: pytest.MonkeyPatch) -> None:
    """§4.1: a passing row whose verifier ran on 8 of its profile's 16 CPUs lacks #13 and takes
    no position; with no top-token scoring stored it lacks #16 as well, and its FIDELITY check
    is not run (§7.3), so it does not pass."""
    complete(tree, monkeypatch, verifier_cpus=8)
    r = row_of(board(tree))
    assert (r["passed"], r["position"], figures(r)) == (True, None, [13])
    (tree.root / "results" / RELEASE / "top-token" / RUNG / "scores-llama.cpp-1.jsonl").unlink()
    r = row_of(board(tree))
    assert (r["passed"], r["position"], figures(r)) == (False, None, [13, 16])
    assert r["incomplete"][1]["reason"].startswith("no top-token agreement scored for this row")
    assert (r["checks"]["fidelity"]["state"], r["checks"]["fidelity"]["cause"]) == (
        "undecided", "not run")  # fmt: skip


def test_top_token_agreement_prints_beside_the_controls_scale(
    tree: Tree, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§7.4: each control's figure prints as the rung's scale, and no ordering of the controls
    holds back the row's #16. A control is the reference (token 7) on its first k tokens, then
    token 11: fresh at 0 to 3 and at the 4 positions where 11 enters, k to k + 3, of which only
    0 to 3 match. q2_k (k = 500): 4 of 8, 50 %; reference-2 (k = 510, the 11s end at 511): 4 of
    6, 66.7 %."""
    complete(tree, monkeypatch)
    shutil.rmtree(tree.root / "results" / RELEASE / "top-token")
    shutil.rmtree(tree.root / "results" / RELEASE / "fidelity")
    fidelity(tree, prefix={"q2_k": 500})
    top_token(tree)
    b = board(tree)
    scale = {c["id"]: c for c in b["rungs"][1]["top_token"]["controls"]}
    assert (scale["q2_k"]["fresh_matches"], scale["q2_k"]["fresh_positions"]) == (60, 120)
    assert scale["q2_k"]["percent"] == 50.0
    assert scale["reference-2"]["percent"] == pytest.approx(200 / 3)
    r = row_of(b)
    assert (r["top_token"]["percent"], r["position"]) == (75.0, 1)


def legacy(manifest: dict[str, Any]) -> None:
    """A manifest made before STANDARD.md: it names no prover identity (§11.4)."""
    del manifest["identity"]


def at_legacy_identity(tree: Tree) -> None:
    """system.yaml names the identity of the sessions made before STANDARD.md (§11.4)."""
    manifest = next((tree.root / "results" / RELEASE / SYSTEM).glob("*/manifest.json"))
    path = tree.root / "systems" / SYSTEM / "system.yaml"
    doc = yaml.safe_load(path.read_text())
    doc["identity"] = {"session": legacy_digest(json.loads(manifest.read_text()))}
    path.write_text(yaml.safe_dump(doc))


def in_job_verify(run: dict[str, Any]) -> None:
    """The verify seconds a session made before STANDARD.md timed in its own job: 12 s over
    its 5 requests."""
    source = {"kind": "harness", "ref": "run.json#/verifier"}
    for name, v, unit in (("verify_seconds_total", 12.0, "s"), ("requests_count", 5, "count")):
        run["metrics"][name] = {"value": v, "unit": unit, "scope": None, "grade": "measured",
                                "null_reason": None, "source": source}  # fmt: skip


def test_a_record_made_before_the_standard_keeps_its_figures_with_notes(
    tree: Tree, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§11.4: sessions made before STANDARD.md with no re-verify give verify time from their own
    job's verdicts (12 s / 5 = 2.4 s a reply), with a note; their host-memory peak prints with
    the 10 Hz note; the row lacks no figure."""
    complete(tree, monkeypatch, reverify=None, manifest_edit=legacy, run_edit=in_job_verify)
    at_legacy_identity(tree)
    r = row_of(board(tree))
    assert value(r["verify_seconds_per_reply"]) == pytest.approx(2.4)
    noted = {n["note"]: (n["figures"], len(n["runs"])) for n in r["capture"]}
    assert noted[HOST_MEMORY_10HZ] == ([12], 3)
    assert noted[SESSIONS_ON_PROVER] == ([17], 3)
    assert [f for f, _ in noted.values()].count([13]) == 1
    assert figures(r) == []


def test_a_verifier_on_fewer_cpus_than_its_profile(
    tree: Tree, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§4.2 #13, §4.6: a re-verify bound to 8 of verifier-cpu-hosted's 16 CPUs gives no verify
    time for a session made under STANDARD.md."""
    complete(tree, monkeypatch, verifier_cpus=8)
    r = row_of(board(tree))
    assert (value(r["verify_seconds_per_reply"]), figures(r)) == (None, [13])
    assert r["capture"] == []


def test_the_verifier_inputs_are_listed_with_their_bytes(
    tree: Tree, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§4.2 #14: the files each counted session's commitment gives the verifier, with their
    bytes per session, outside proof size."""
    complete(tree, monkeypatch)
    files = row_of(board(tree))["verifier_inputs"]
    assert files
    assert all(len(f["bytes"]) == 3 for f in files)


def stored_kl(tree: Tree, value: float, commit: str = PIN) -> None:
    """A teacher-forced record of the old definition (§7.5) whose row KL is `value`, over
    per-prompt values 0.1, 0.2 and 0.6 (a mean of 0.3) and an empty prompt, its pass run at the
    upstream `commit`."""
    folder = tree.root / "results" / RELEASE / "teacher-forced" / RUNG
    folder.mkdir(parents=True)
    ref = f"results/{RELEASE}/teacher-forced/{RUNG}/kl.json"
    (folder / "kl.json").write_text(json.dumps(
        {"engines": {SYSTEM: {"per_prompt": [0.1, 0.2, None, 0.6]}}}))  # fmt: skip
    kl = {"value": value, "unit": "nat/token", "n": 3, "positions": 1536,
          "reference_rest_mass": 0.01, "note": "computed by the system's own code",
          "source": {"kind": "adapter", "ref": f"{ref}#/engines/{SYSTEM}"}}  # fmt: skip
    run = f"results/{RELEASE}/teacher-forced/{RUNG}/run-{SYSTEM}.json"
    (tree.root / run).write_text(json.dumps({"engine": {"commit": commit}}))
    (folder / "teacher-forced.json").write_text(json.dumps(
        {"kl": {"values": ref}, "rows": {SYSTEM: {"kl": kl, "run": run}}}))  # fmt: skip


def test_the_kl_detail_is_the_mean_of_its_stored_values(
    tree: Tree, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§7.5: the stored KL prints as a detail when it is the mean of the per-prompt values it
    names, (0.1 + 0.2 + 0.6) / 3 = 0.3 over n = 3; another value stops the board."""
    complete(tree, monkeypatch)
    stored_kl(tree, math.fsum([0.1, 0.2, 0.6]) / 3)
    kl = row_of(board(tree))["details"]["kl"]
    assert (kl["value"], kl["n"]) == (pytest.approx(0.3), 3)
    shutil.rmtree(tree.root / "results" / RELEASE / "teacher-forced")
    stored_kl(tree, 0.31)
    with pytest.raises(IProofsError, match="not the mean"):
        board(tree)


def test_two_versions_of_a_prover_split_its_stored_records(
    tree: Tree, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§9: both versions' sessions are filed under the prover's name; each row counts those at its
    own identity and lists none of the other's, so 5 GPU-seconds of replies at the old pin and 20
    at the new one never mix, and a detail made at the old pin prints on the old row alone."""
    complete(tree, monkeypatch)
    old, commit = "sha256:" + "0d" * 32, "b" * 40
    name = f"{SYSTEM}-1"
    tree.add_system(RUNG, name, WORKLOAD)
    current = yaml.safe_load((tree.root / f"systems/{SYSTEM}/system.yaml").read_text())
    folder = tree.root / "systems" / name
    folder.mkdir()
    (folder / "system.yaml").write_text(yaml.safe_dump(
        {**current, "identity": {"session": old}, "earlier_version_of": SYSTEM}))  # fmt: skip

    def at_old_pin(manifest: dict[str, Any]) -> None:
        manifest["system"]["upstream"]["commit"] = commit

    for slot in (1, 2, 3):
        session(tree, slot, slot + 3, identity=old, generation=(40.0, 90.0), day=20,
                groups=((95, 5),), manifest_edit=at_old_pin)  # fmt: skip
    stored_kl(tree, math.fsum([0.1, 0.2, 0.6]) / 3, commit)
    b = board(tree)
    new, earlier = row_of(b), row_of(b, name)
    assert (new["position"], earlier["position"]) == (1, None)
    assert (new["earlier_version_of"], earlier["earlier_version_of"]) == (None, SYSTEM)
    for r in (new, earlier):
        assert (len(r["sessions"]), r["archived_sessions"]) == (3, [])
    assert not {s["run_id"] for s in new["sessions"]} & {s["run_id"] for s in earlier["sessions"]}
    # held 40 to 140 s, less 50 s of generation, over 5 replies: 10; 40 to 95 s: 1
    assert value(new["proving_seconds_per_reply"]) == pytest.approx(10)
    assert value(earlier["proving_seconds_per_reply"]) == pytest.approx(1, abs=0.01)
    assert (new["details"]["kl"], earlier["commit"]) == (None, commit)
    assert earlier["details"]["kl"]["n"] == 3


def test_verify_time_comes_only_from_a_hosted_cpu_reverify(
    tree: Tree, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§4.2 #13: a re-verify in a container on the prover's host gives no figure, nor does a
    session with no re-verify."""
    complete(tree, monkeypatch, reverify="local")
    r = row_of(board(tree))
    assert value(r["verify_seconds_per_reply"]) is None
    assert NOT_ON_VERIFIER_HOST in r["verify_seconds_per_reply"]["note"]
    assert (figures(r), r["position"]) == ([13], None)


def test_rows_are_ordered_by_their_proving_multiples(
    tree: Tree, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§9 ranks by the proving multiple, not the total. The other system's replies come at 200
    to 240 s after generation from 40 to 220 s: (240 - 40) / 5 = 40 GPU-s a reply, a total
    multiple of 80 (SASH's: 40), of which 180 / 5 = 36 generation, so a proving part of 4 GPU-s,
    a proving multiple of 0.004 / 0.0005 = 8. 8 is at most 0.9 x SASH's 20 and every session
    of the other is below SASH's, so the other holds position 1 and SASH 2."""
    complete(tree, monkeypatch, systems=(SYSTEM,))
    tree.add_system(RUNG, "other", "l1-other")
    three_sessions(tree, system="other", workload="l1-other", generation=(40.0, 220.0),
                   groups=((200, 1), (210, 1), (220, 1), (230, 1), (240, 1)))  # fmt: skip
    tree.workload("l1-other")
    fidelity(tree)
    b = board(tree)
    rows = b["rungs"][1]["rows"]
    assert [(r["system"], r["position"]) for r in rows] == [("other", 1), (SYSTEM, 2)]
    assert math.isclose(value(rows[0]["total_multiple"]), 80.0)
    assert math.isclose(value(rows[0]["proving_multiple"]), 8.0)


def test_the_generation_phase_named_in_system_yaml(
    tree: Tree, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§4.3: with no marks, the prove phase `system.yaml` names (`ids`) splits the reply when
    the adapter's prove phases (20 + 80 s) sum to the harness-timed prove call (100.5 s) within
    1 %: generation 20 / 5 = 4 GPU-s a reply, proving 16, a proving multiple of 0.016 / 0.0005
    = 32. Against a prove call of 110 s there is no split, and the row lacks #2."""
    path = tree.root / "systems" / SYSTEM / "system.yaml"
    path.write_text(yaml.safe_dump({**yaml.safe_load(path.read_text()), "generation_phase": "ids"}))
    complete(tree, monkeypatch, generation=None, run_edit=phases(20.0, 80.0, 100.5))
    r = row_of(board(tree))
    assert (r["split"]["source"], r["split"]["phase"]) == ("adapter", "ids")
    assert [s["within"] for s in r["split"]["sessions"]] == [True] * 3
    assert (value(r["generation_seconds_per_reply"]), value(r["proving_seconds_per_reply"])) == (
        4.0, 16.0)  # fmt: skip
    assert r["generation_seconds_per_reply"]["source"]["ref"].startswith(
        "derive:D-L1-FURTHER-GENERATION-ADAPTER@"
    )
    assert math.isclose(value(r["proving_multiple"]), 32.0)
    assert r["position"] == 1
    for path in tree.root.glob(f"results/{RELEASE}/{SYSTEM}/*/run.json"):
        run = json.loads(path.read_text())
        run["metrics"]["prove_call_seconds"]["value"] = 110.0
        path.write_text(json.dumps(run))
    r = row_of(board(tree))
    assert r["split"]["source"] is None
    assert "the prove call took 110.0 s" in r["split"]["cause"]
    assert value(r["total_multiple"]) == pytest.approx(40.0)  # the total stays
    assert (figures(r)[0], r["position"]) == (2, None)


def phases(ids: float, rest: float, call: float) -> Any:
    """A run.json edit: the adapter reports `ids` and `rest` seconds of prove, and the harness
    timed the prove call at `call` seconds."""

    def edit(run: dict[str, Any]) -> None:
        def q(v: float, kind: str) -> dict[str, object]:
            return {"value": v, "unit": "s", "scope": "primitive", "grade": "measured",
                    "null_reason": None, "source": {"kind": kind, "ref": "x"}}  # fmt: skip

        run["adapter_phases"] = {"prove": {"ids": q(ids, "adapter"), "prove": q(rest, "adapter")}}
        run["metrics"]["prove_call_seconds"]["value"] = call

    return edit


FP_PHASES = {"prepare": 2.0, "write": 10.0, "start": 30.0, "batch": 47.0, "end": 10.0,
             "release": 1.0}  # fmt: skip


def fp_phases(call: float = 100.0, **seconds: float | None) -> Any:
    """A run.json edit: the adapter reports FlashProve-shaped prove phases (`seconds` replaces
    some, a None drops one) and the harness timed the prove call at `call` seconds."""

    def edit(run: dict[str, Any]) -> None:
        def q(v: float) -> dict[str, object]:
            return {"value": v, "unit": "s", "scope": "primitive", "grade": "measured",
                    "null_reason": None, "source": {"kind": "adapter", "ref": "x"}}  # fmt: skip

        named = {**FP_PHASES, **seconds}
        run["adapter_phases"] = {"prove": {k: q(v) for k, v in named.items() if v is not None}}
        run["metrics"]["prove_call_seconds"]["value"] = call

    return edit


def name_fixed(tree: Tree, **keys: object) -> None:
    path = tree.root / "systems" / SYSTEM / "system.yaml"
    path.write_text(yaml.safe_dump({**yaml.safe_load(path.read_text()), **keys}))


def test_the_fixed_work_of_a_start_moves_from_c_to_f(
    tree: Tree, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§4.3: prove at 40 s, five replies, the last at 140 s, one GPU: 100 held GPU-s. The
    adapter's phases (2 + 10 + 30 + 47 + 10 + 1 = 100 s) sum to the 100 s prove call, and
    system.yaml names start (30 s) and end (10 s): 40 GPU-s move to F. c = (100 - 40) / 5 = 12;
    generation (marks at 40 and 50 s) 10 / 5 = 2; proving 10. b = 0.5: total multiple 24,
    proving multiple 20. F = 40 (commit at 0 s to prove) + 40 = 80; F + 5 x c = 140, the
    session's held seconds from commit to its last reply. Mark ceil(19 x 80 / 12) = 127.
    Proved rate 512 / 12."""
    name_fixed(tree, fixed_phases=["start", "end"])
    complete(tree, monkeypatch, generation=(40.0, 50.0), run_edit=fp_phases())
    r = row_of(board(tree))
    assert (r["incomplete"], r["position"]) == ([], 1)
    assert value(r["held_seconds_per_reply"]) == 12.0
    assert (value(r["generation_seconds_per_reply"]), value(r["proving_seconds_per_reply"])) == (
        2.0, 10.0)  # fmt: skip
    assert math.isclose(value(r["total_multiple"]), 24.0)
    assert math.isclose(value(r["proving_multiple"]), 20.0)
    assert value(r["one_time_seconds"]) == 80.0
    assert value(r["one_time_seconds"]) + 5 * value(r["held_seconds_per_reply"]) == 140.0
    assert value(r["one_time_mark_replies"]) == 127
    assert math.isclose(value(r["proved_tokens_per_second"]), 512 / 12)
    assert r["held_seconds_per_reply"]["source"]["ref"].startswith(
        "derive:D-L1-FURTHER-FIXED-ADAPTER@")  # fmt: skip
    assert r["one_time_seconds"]["source"]["ref"].startswith(
        "derive:D-L1-ONE-TIME-SECONDS-FIXED-ADAPTER@")  # fmt: skip
    fixed = r["fixed"]
    assert (fixed["source"], fixed["phases"], fixed["cause"]) == ("adapter", ["start", "end"],
                                                                   None)  # fmt: skip
    assert [s["within"] for s in fixed["sessions"]] == [True] * 3
    assert [s["fixed_seconds"] for s in r["sessions"]] == [40.0] * 3
    assert [s["proving_multiple"] for s in r["sessions"]] == [20.0] * 3


@pytest.mark.parametrize(("keys", "edit"), [
    # the phases sum to 100 s against a prove call of 110 s: no split is taken
    ({}, fp_phases(110.0)),
    # the adapter reports no end phase
    ({}, fp_phases(90.0, end=None)),
    # a fixed phase that is also the generation would be counted twice
    ({"generation_phase": "start"}, fp_phases()),
    # end runs past the last release: 340 s of fixed work against 100 held
    ({}, fp_phases(400.0, end=310.0)),
])  # fmt: skip
def test_fixed_work_the_board_cannot_take_stays_in_c(
    tree: Tree, monkeypatch: pytest.MonkeyPatch, keys: dict[str, object], edit: Any
) -> None:
    """§4.2 #1, §4.3: where a session's fixed work cannot be taken, c is charged whole,
    (140 - 40) / 5 = 20 GPU-s a reply, F stays the 40 GPU-s before prove, and the row stays
    complete and ranked, the fixed block saying why."""
    name_fixed(tree, fixed_phases=["start", "end"], **keys)
    complete(tree, monkeypatch, generation=(40.0, 50.0), run_edit=edit)
    r = row_of(board(tree))
    assert (value(r["held_seconds_per_reply"]), value(r["one_time_seconds"])) == (20.0, 40.0)
    assert r["held_seconds_per_reply"]["source"]["ref"].startswith("derive:D-L1-FURTHER@")
    assert (r["fixed"]["source"], r["incomplete"], r["position"]) == (None, [], 1)
    assert r["fixed"]["cause"] is not None
    assert [s["fixed_seconds"] for s in r["sessions"]] == [0.0] * 3


def test_one_session_charged_whole_beside_two_that_moved(
    tree: Tree, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§4.3: slots 1 and 2 move 40 GPU-s each, slot 3's phases miss its 110 s prove call. Pooled
    c = (60 + 60 + 100) / 15 = 14.666..., its range 12 to 20; F = mean(80, 80, 40) = 66.666...;
    the fixed block lists slot 3 alone in its cause."""
    name_fixed(tree, fixed_phases=["start", "end"])
    complete(tree, monkeypatch, generation=(40.0, 50.0), run_edit=fp_phases())
    for path in tree.root.glob(f"results/{RELEASE}/{SYSTEM}/*-3/run.json"):
        run = json.loads(path.read_text())
        run["metrics"]["prove_call_seconds"]["value"] = 110.0
        path.write_text(json.dumps(run))
    r = row_of(board(tree))
    c = r["held_seconds_per_reply"]
    assert math.isclose(value(c), 220 / 15)
    assert (c["stats"]["min"], c["stats"]["max"]) == (12.0, 20.0)
    assert math.isclose(value(r["one_time_seconds"]), 200 / 3)
    assert r["fixed"]["source"] == "adapter"
    assert r["fixed"]["cause"].startswith("slot 3:")
    assert [s["fixed_seconds"] for s in r["sessions"]] == [40.0, 40.0, 0.0]


def setup_record(tree: Tree, setup_id: str, seconds: float) -> str:
    """A setup record of `seconds` on one GPU of PROFILE stored beside the sessions, its
    digest returned."""
    folder = tree.root / "results" / RELEASE / SYSTEM / "_setups" / setup_id
    folder.mkdir(parents=True)
    path = folder / "setup.json"
    path.write_text(json.dumps({
        "setup_id": setup_id, "profile": {"prover": PROFILE},
        "gpu_count": {"value": 1, "unit": "count"},
        "total_seconds": {"value": seconds, "unit": "s"},
        "gpu_seconds": {"value": gpu_seconds(1, seconds), "unit": "gpu_s"}}))  # fmt: skip
    return file_digest(path)


def reused(setup_id: str, digest: str, restore: float) -> Any:
    def edit(run: dict[str, Any]) -> None:
        run["setup"] = {"setup_id": setup_id, "record_digest": digest,
                        "restore_seconds": {"value": restore, "unit": "s"}}  # fmt: skip

    return edit


SETUP = "2026-12-01-setup-sash-x-1"


def test_a_reused_setup_is_one_time_work(tree: Tree, monkeypatch: pytest.MonkeyPatch) -> None:
    """§4.2 #7: a setup of 1,000 GPU-s, restored in 5 s, then commit at 0 s and prove at 40 s:
    one-time work 1,045 GPU-s; the mark is ceil(19 x 1,045 / 20) = 993 replies."""
    digest = setup_record(tree, SETUP, 1000.0)
    complete(tree, monkeypatch, run_edit=reused(SETUP, digest, 5.0))
    r = row_of(board(tree))
    assert value(r["one_time_seconds"]) == 1045.0
    assert value(r["one_time_mark_replies"]) == 993
    (made,) = r["one_time_setups"]
    assert (made["id"], made["profile"], made["seconds"]) == (SETUP, PROFILE, 1000.0)


def test_a_setup_record_with_another_digest_stops_the_board(tree: Tree) -> None:
    setup_record(tree, SETUP, 1000.0)
    three_sessions(tree, run_edit=reused(SETUP, "sha256:" + "0" * 64, 5.0))
    with pytest.raises(IProofsError):
        build_board(tree.root, RELEASE, tree.level, standard=STANDARD)


def test_a_missing_setup_record_leaves_the_one_time_work_null(tree: Tree) -> None:
    three_sessions(tree, run_edit=reused(SETUP, "sha256:" + "0" * 64, 5.0))
    r = row_of(board(tree))
    assert (value(r["one_time_seconds"]), value(r["one_time_mark_replies"])) == (None, None)
    assert "is not stored" in r["one_time_seconds"]["note"]
    assert 7 in figures(r)


def test_the_statements_come_from_the_claim_card_at_the_pin(tree: Tree) -> None:
    """§4.2 #19, #20: a card read at another commit gives neither; a card that records the
    publisher's silence on precision prints "not stated"; with the card silent the workload's
    computed bits are used."""
    three_sessions(tree)
    tree.claim_card(SYSTEM, upstream={"repo": "example/fake-prover", "commit": "b" * 40})
    r = row_of(board(tree))
    assert (r["security"], r["proved_precision"]) == (None, None)
    reasons = {i["figure"]: i["reason"] for i in r["incomplete"]}
    assert (reasons[19], reasons[20]) == ("no claim card read at the pin", NOT_READ_AT_PIN)
    tree.claim_card(SYSTEM, upstream={"repo": "example/fake-prover", "commit": "a" * 40},
                    precision=NOT_STATED)  # fmt: skip
    r = row_of(board(tree))
    assert r["proved_precision"] == NOT_STATED
    assert 20 not in figures(r)


def test_the_fake_binding_system_lacks_its_statements_until_read(
    tree: Tree, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The binding-only gap: `systems/fake` keys an HMAC of the request and reply with the
    commitment of the weights it loads. Its row holds all six checks, but with no properties
    file read at the pin its criteria are not read (#18) and it takes no position; with the
    file it holds position 1."""
    assert not (ROOT / "systems/fake/properties.yaml").exists()
    fake = yaml.safe_load((ROOT / "systems/fake/system.yaml").read_text())
    (tree.root / "systems/fake").mkdir()
    (tree.root / "systems/fake/system.yaml").write_text(yaml.safe_dump({**fake, **PINS}))
    complete(tree, monkeypatch, systems=("fake",))
    r = row_of(board(tree), "fake")
    assert {k: v["state"] for k, v in r["checks"].items()} == dict.fromkeys(r["checks"], "held")
    assert (r["passed"], r["position"], figures(r)) == (True, None, [18])
    tree.properties("fake", properties2(system="fake"))
    r = row_of(board(tree), "fake")
    assert (r["position"], r["incomplete"]) == (1, [])


def test_an_ineligible_session_is_listed_with_its_reason(tree: Tree) -> None:
    """§5.1: a session over a base that is not public is listed with its reason and enters no
    figure: the row's sessions are the three eligible ones."""
    three_sessions(tree)

    def local(m: dict[str, Any]) -> None:
        m["identity"] = {**m["identity"], "base": "local/prover@sha256:" + "ab" * 32}

    late = session(tree, 2, 9, day=2, manifest_edit=local)
    r = row_of(board(tree))
    (listed,) = r["incomplete_sessions"]
    assert (listed["run_id"], listed["slot"]) == (late.name, 2)
    assert "base_not_public" in listed["cause"]
    assert late.name not in [s["run_id"] for s in r["sessions"]]
    assert r["held_seconds_per_reply"]["stats"]["n"] == 3


def test_board_is_deterministic(tree: Tree, monkeypatch: pytest.MonkeyPatch) -> None:
    complete(tree, monkeypatch)
    first = dumps(build_board(tree.root, RELEASE, tree.level, standard=STANDARD))
    assert dumps(build_board(tree.root, RELEASE, tree.level, standard=STANDARD)) == first


def test_stored_records_served_over_proved_is_the_total_multiple(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On the stored v1.0 records, under the level file and the identities they ran at: for
    every row, the served rate over the proved one is the row's total multiple, and each cost's
    parts add up."""
    v1_identities(monkeypatch, ROOT)
    b = build_board(ROOT, "v1.0", v1_level(ROOT), standard=STANDARD)
    assert SchemaRegistry.from_tree(ROOT / "schema").errors("board/2", b) == []
    seen = 0
    for rung in b["rungs"]:  # type: ignore[attr-defined]
        base = rung["baseline"]
        for r in rung["rows"]:
            served, proved = (value(base["served_tokens_per_second"]),
                              value(r["proved_tokens_per_second"]))  # fmt: skip
            if served is None or proved is None:
                continue
            assert math.isclose(served / proved, value(r["total_multiple"]), rel_tol=1e-9)
            parts = (
                value(r["generation_seconds_per_reply"]),
                value(r["proving_seconds_per_reply"]),
            )
            if None not in parts:
                assert math.isclose(sum(parts), value(r["held_seconds_per_reply"]), rel_tol=1e-9)
            seen += 1
    assert seen >= 1
