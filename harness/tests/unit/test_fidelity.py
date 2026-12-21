"""STANDARD.md §7.2, §7.3 and §8.4: matched leading tokens, the sign-flip test, the bar on
top-token agreement, the row states, and the thresholds and step tests on top-token agreement,
from hand-built replies and scores and from the stored fidelity runs."""

import dataclasses
import hashlib
import itertools
import json
from fractions import Fraction
from pathlib import Path
from typing import Literal

import pytest

from fixtures.tops import IDENTITY, Tops
from iproofs.fidelity import (
    NOT_RESOLVED,
    NOT_RUN,
    Bar,
    ControlResult,
    NoBar,
    RungFidelity,
    SignFlipRule,
    StoredControl,
    Threshold,
    beats,
    build_fidelity,
    choose_bar,
    integer_diffs,
    kl_quantity,
    matched_prefix,
    pair_seed,
    parse_kl,
    read_replies,
    row_replies,
    rung_bar,
    session_replies,
    sign_flip_p,
    step_tests,
    stored_controls,
    thresholds,
)
from iproofs.level import load_level
from iproofs.top_token import rung_scores

ROOT = Path(__file__).resolve().parents[3]
RANDOMNESS = "ab" * 32
RULE = SignFlipRule(alpha=0.05, exact_up_to=20, resamples=2000, randomness_hex=RANDOMNESS)
N = 15
REFERENCE = [[1000 * i + j for j in range(512)] for i in range(N)]


def replies(prefixes: list[int]) -> list[list[int]]:
    """Replies whose matched prefix against REFERENCE is each of `prefixes`."""
    return [ref[:k] + [-1 - t for t in ref[k:]] for ref, k in zip(REFERENCE, prefixes, strict=True)]


def test_matched_prefix() -> None:
    assert matched_prefix([1, 2, 3, 4], [1, 2, 9, 4]) == 2
    assert matched_prefix([7, 2], [1, 2]) == 0
    assert matched_prefix(list(range(512)), list(range(512))) == 512
    assert matched_prefix([1, 2], [1, 2, 3]) == 2
    assert [
        matched_prefix(r, ref)
        for r, ref in zip(replies([0, 5, 512] + [9] * 12), REFERENCE, strict=True)
    ][:3] == [0, 5, 512]


def test_exact_p_hand_counted() -> None:
    """diffs (3, 1, -2, 0), observed sum 2. The 8 sums of +-3 +-1 +-2 are 6, 2, 4, 0, 0, -4,
    -2, -6; three are >= 2 (ties count), and the zero doubles every vector: 6 of 16."""
    assert sign_flip_p([3, 1, -2, 0], exact_up_to=20, resamples=1, seed=0) == 6 / 16
    assert sign_flip_p([5, 5, 5, 5], exact_up_to=20, resamples=1, seed=0) == 1 / 16
    assert sign_flip_p([0, 0, 0], exact_up_to=20, resamples=1, seed=0) == 1.0
    # no positive difference: the observed sum -3 is the minimum, all 8 vectors count
    assert sign_flip_p([-1, -2, 0], exact_up_to=20, resamples=1, seed=0) == 1.0
    assert sign_flip_p([], exact_up_to=20, resamples=1, seed=0) == 1.0


def test_exact_p_n15_against_brute_force() -> None:
    diffs = [12, -3, 0, 7, 7, -15, 2, 0, 31, -1, 4, -9, 6, 0, 3]
    observed = sum(diffs)
    hits = sum(
        1
        for signs in itertools.product((1, -1), repeat=len(diffs))
        if sum(s * d for s, d in zip(signs, diffs, strict=True)) >= observed
    )
    assert sign_flip_p(diffs, exact_up_to=20, resamples=1, seed=0) == hits / 2**15


def test_monte_carlo_is_deterministic_and_counts_the_observed_vector() -> None:
    diffs = [12, -3, 0, 7, 7, -15, 2, 0, 31]
    one = sign_flip_p(diffs, exact_up_to=4, resamples=2000, seed=pair_seed(RANDOMNESS, "a", "b"))
    two = sign_flip_p(diffs, exact_up_to=4, resamples=2000, seed=pair_seed(RANDOMNESS, "a", "b"))
    assert one == two
    exact = sign_flip_p(diffs, exact_up_to=20, resamples=1, seed=0)
    assert abs(one - exact) < 0.05  # 2,000 draws: a few standard errors of 0.011
    # every draw is at least as extreme as all-zero differences: (1 + R) / (1 + R)
    assert sign_flip_p([0] * 30, exact_up_to=4, resamples=50, seed=1) == 1.0
    # all positive and large: only the all-plus vector reaches the sum, (1 + 0) / (1 + R)
    assert sign_flip_p([100] * 30, exact_up_to=4, resamples=50, seed=1) == 1 / 51


def test_pair_seed_rule() -> None:
    data = bytes.fromhex(RANDOMNESS) + b"\x00q8_0\x00q2_k"
    assert pair_seed(RANDOMNESS, "q8_0", "q2_k") == int.from_bytes(
        hashlib.sha256(data).digest()[:8], "big"
    )
    assert pair_seed(RANDOMNESS, "q8_0", "q2_k") != pair_seed(RANDOMNESS, "q2_k", "q8_0")
    with pytest.raises(ValueError, match="64 lowercase hex"):
        pair_seed("AB" * 32, "a", "b")


def test_integer_diffs_hand_computed() -> None:
    """(1/2 - 1/3, 2/3 - 1/3) = (1/6, 1/3): times 6, (1, 2). (3/4 - 1/4, 1/4 - 3/4) = (1/2,
    -1/2): times 2, (1, -1). (2/3, 4/3) - 0: times 3, (2, 4), over their divisor 2, (1, 2)."""
    f = Fraction
    assert integer_diffs([f(1, 2), f(2, 3)], [f(1, 3), f(1, 3)]) == [1, 2]
    assert integer_diffs([f(3, 4), f(1, 4)], [f(1, 4), f(3, 4)]) == [1, -1]
    assert integer_diffs([f(2, 3), f(4, 3)], [f(0), f(0)]) == [1, 2]


def test_beats_on_fractions_hand_counted() -> None:
    """Agreements a = (1/2, 1/4, 1) and b = (1/4, 1/2, 1/2): differences (1/4, -1/4, 1/2),
    integers (1, -1, 2), observed 2. The sums of +-1 +-1 +-2 are 4, 2, 0, -2, 2, 0, -2, -4; three
    reach 2: p = 3 / 8, the p of the same test on the exact fractions."""
    f = Fraction
    found = beats("a", [f(1, 2), f(1, 4), f(1)], "b", [f(1, 4), f(1, 2), f(1, 2)], RULE)
    assert (found.n, found.p, found.method, found.seed) == (3, 3 / 8, "exact", None)


def damaged_specs(tops: Tops, agree: dict[str, list[int] | None]) -> list[StoredControl]:
    recipes = {"q3_k_s": "quantize", "q2_k": "quantize", "smaller-model": "other_model",
               "drop-every-4th-block": "drop_blocks"}  # fmt: skip
    return [({"id": i, "kind": "damaged", "recipe": recipes[i]},
             None if k is None else tops.add(k), None if k else "llama-server exited 1", None)
            for i, k in agree.items()]  # fmt: skip


def test_bar_is_the_damaged_control_with_the_highest_agreement() -> None:
    """§7.3: pooled agreement q3_k_s 300/512, q2_k 100/512, smaller-model 350/512; the control
    that did not run takes no part. No honest control is read."""
    tops = Tops()
    damaged = damaged_specs(tops, {"q3_k_s": [300] * N, "q2_k": [100] * N,
                                   "smaller-model": [350] * N,
                                   "drop-every-4th-block": None})  # fmt: skip
    ran = [(str(spec["id"]), r) for spec, r, _, _ in damaged if r is not None]
    bar = choose_bar(ran, tops.rung())
    assert isinstance(bar, Bar)
    assert (bar.control, bar.percent) == ("smaller-model", 350 / 512 * 100)


def test_bar_tie_goes_to_the_first_listed() -> None:
    """Equal pooled agreement, 60 * 15 of 512 * 15, though q2_k's replies differ: q3_k_s."""
    tops = Tops()
    ran = [("q3_k_s", tops.add([60] * N)), ("q2_k", tops.add([30, 90] * 7 + [60]))]
    bar = choose_bar(ran, tops.rung())
    assert isinstance(bar, Bar)
    assert bar.control == "q3_k_s"


def test_no_bar_without_a_damaged_control_or_its_scores() -> None:
    tops = Tops()
    assert choose_bar([], tops.rung()) == NoBar(NOT_RESOLVED, "no damaged control ran on the rung")
    ran = [("q3_k_s", tops.add([60] * N))]
    assert choose_bar(ran, None) == NoBar(NOT_RUN, "no top-token scores stored for the rung")
    unscored = [*ran, ("q2_k", replies([0] * N))]
    assert choose_bar(unscored, tops.rung()) == NoBar(
        NOT_RUN, f"q2_k is not scored at reference {IDENTITY[:19]}: 0 of 15 replies")  # fmt: skip


def rung(tops: Tops, bar: list[int]) -> RungFidelity:
    controls: list[StoredControl] = [
        ({"id": "q3_k_s", "kind": "damaged", "recipe": "quantize"}, tops.add(bar), None, None)
    ]
    return RungFidelity.score(RULE, REFERENCE, controls, {}, tops.rung())


def test_row_states() -> None:
    """§7.3, n = 15, exact: the row above the bar on every prompt (p = 1 / 2^15) holds, below it
    on every prompt fails, equal to it on every prompt (all differences zero, p = 1) is not
    resolved; a row without its sessions, or with replies not scored, is not run."""
    tops = Tops()
    fid = rung(tops, [100, 90, 110] * 5)
    held = fid.row("flashprove", tops.add([512] * N))
    assert (held.state, held.cause, held.p_above_bar) == ("held", None, 1 / 2**15)
    failed = fid.row("flashprove", tops.add([3] * N))
    assert (failed.state, failed.cause, failed.p_below_bar) == ("failed", None, 1 / 2**15)
    level = fid.row("flashprove", tops.add([100, 90, 110] * 5))
    assert (level.state, level.cause, level.p_above_bar) == ("undecided", NOT_RESOLVED, 1.0)
    missing = fid.row("flashprove", None)
    assert (missing.state, missing.cause) == ("undecided", NOT_RUN)
    unscored = fid.row("flashprove", replies([512] * N))
    assert (unscored.state, unscored.cause, unscored.note) == (
        "undecided", NOT_RUN, f"the row is not scored at reference {IDENTITY[:19]}: 0 of 15 "
        "replies")  # fmt: skip
    assert unscored.mean_prefix == 512  # the detail stands without the scores


def test_row_is_paired_by_prompt() -> None:
    """The bar's agreement is 100/512 on prompts 0 to 7 and 400/512 on 8 to 14; the row's
    400/512 on 0 to 6, 100/512 on 7 to 13, 512/512 on 14. Pooled, the row is above the bar
    (5,612 against 4,000 of 7,680), but paired, the differences are 300 on 0 to 6, 0 on 7,
    -300 on 8 to 13 and 112 on 14, in units of 1/512: over their divisor 4, 75 (7 times), 0, -75
    (6 times), 28, observed 103. With k of the thirteen 75s plus, a sign vector gives
    75 (2k - 13) +- 28: it reaches 103 with the 28 plus when k >= 7 (2^12 = 4,096 vectors), with
    the 28 minus when k >= 8 (4,096 - C(13, 7) = 2,380), and the zero doubles each:
    p = 12,952 / 2^15."""
    tops = Tops()
    fid = rung(tops, [100] * 8 + [400] * 7)
    row = fid.row("sash", tops.add([400] * 7 + [100] * 7 + [512]))
    assert row.p_above_bar == 12952 / 2**15
    assert row.state == "undecided"


def test_parse_kl_reads_llama_perplexity_mean() -> None:
    log = "Mean    KLD:   0.031273 ±   0.000238\nMaximum KLD:  12.3\n"
    assert parse_kl(log) == 0.031273
    assert parse_kl("perplexity: no KL here") is None
    assert parse_kl("Mean    KLD:        nan ±        nan\n") is None


def test_step_test_scaling_hand_counted() -> None:
    """Controls agreeing at 1/2 and 1/2 on each of n = 3 prompts: sums a_i + b_i = 1,
    T = 3 / 6 = 1/2, 50 %. Agreements (1/2, 3/4, 1/4) give d = 2 s - 1 = (0, 1/2, -1/2), as
    integers (0, 1, -1), observed 0; the sums of 0 +-1 +-1 are 2, 0, 0, -2, three reach 0 and
    the zero doubles each vector: p = 6 / 8. Agreements (5/8, 3/4, 7/8) give d = (1/4, 1/2, 3/4),
    as integers (1, 2, 3): only the observed vector reaches 6, p = 1 / 8."""
    f = Fraction
    t = {"green": Threshold("T_green", ("a", "b"), 3, (f(1),) * 3, None)}
    found = step_tests("sash", [f(1, 2), f(3, 4), f(1, 4)], t, RULE)["green"]
    assert found is not None
    assert (found.value, found.p, found.method, found.seed) == (50.0, 0.75, "exact", None)
    above = step_tests("sash", [f(5, 8), f(3, 4), f(7, 8)], t, RULE)["green"]
    assert above is not None
    assert above.p == 1 / 8
    assert step_tests("sash", [f(1)] * 3, {"green": Threshold("T_green", (), 3, None, "x")},
                      RULE) == {"green": None}  # fmt: skip


def test_step_test_is_paired_by_prompt() -> None:
    """§7.3 pairs by prompt (L1.yaml `paired-sign-flip`). Controls a = b = (10, 0, 4) / 16: sums
    (20, 0, 8) / 16, T = 28 / 96. The row (11, 1, 5) / 16 is 1/16 above both controls on every
    prompt: d = 2 s - (a + b) = (2, 2, 2) / 16, only the observed vector reaches the sum,
    p = 1 / 8. The unpaired test against the fixed T (in 16ths, d = 6 s - 28 = (38, -22, 2),
    observed 18) counts the subsets of {38, 22, 2} with sum at most (62 - 18) / 2 = 22, namely
    {}, {22}, {2}: p = 3 / 8, which the paired test must not give."""
    f = Fraction
    t = {"upper": Threshold("T_upper", ("a", "b"), 3, (f(20, 16), f(0), f(8, 16)), None)}
    found = step_tests("sash", [f(11, 16), f(1, 16), f(5, 16)], t, RULE)["upper"]
    assert found is not None
    assert (found.value, found.p) == (float(Fraction(28, 96) * 100), 1 / 8)
    assert sign_flip_p([38, -22, 2], exact_up_to=20, resamples=1, seed=0) == 3 / 8


def test_step_test_monte_carlo_seed() -> None:
    """n = 25 > exact_up_to: the draws are seeded by pair_seed(randomness, system, T_...)."""
    f = Fraction
    t = {"green": Threshold("T_green", ("a", "b"), 25, (f(20, 16),) * 25, None),
         "upper": Threshold("T_upper", ("b", "c"), 25, (f(1),) * 25, None)}  # fmt: skip
    found = step_tests("flashprove", [f(10, 16)] * 25, t, RULE)
    green, upper = found["green"], found["upper"]
    assert green is not None
    assert upper is not None
    assert green.method == "monte-carlo"
    assert green.seed == pair_seed(RANDOMNESS, "flashprove", "T_green")
    assert upper.seed == pair_seed(RANDOMNESS, "flashprove", "T_upper")


def test_thresholds_name_the_level_controls() -> None:
    """The rerun by recipe, Q8_0 and Q4_K_M by recipe quantize and their type, each on its
    replies' top-token agreement: rerun 1, Q8_0 15/16, Q4_K_M 13/16 on every prompt, so
    T_green = (1 + 15/16) / 2 = 31/32, 96.875 %, and T_upper = (15/16 + 13/16) / 2 = 7/8,
    87.5 %. A failed Q8_0, or one not scored at the rung's reference, leaves both without a
    value, with why."""
    f = Fraction
    specs = [
        {"id": "q4_k_m", "kind": "honest", "recipe": "quantize", "type": "Q4_K_M"},
        {"id": "reference-2", "kind": "honest", "recipe": "rerun"},
        {"id": "q8_0", "kind": "honest", "recipe": "quantize", "type": "Q8_0"},
        {"id": "q3_k_s", "kind": "damaged", "recipe": "quantize", "type": "Q3_K_S"},
    ]
    agree = {"q4_k_m": f(13, 16), "reference-2": f(1), "q8_0": f(15, 16), "q3_k_s": f(1, 4)}

    def result(spec: dict[str, str], **kw: object) -> ControlResult:
        kind: Literal["honest", "damaged"] = "honest" if spec["kind"] == "honest" else "damaged"
        found = ControlResult(spec["id"], kind, spec["recipe"], "ok", (0,) * N,
                              agreement=(agree[spec["id"]],) * N)  # fmt: skip
        return dataclasses.replace(found, **kw)  # type: ignore[arg-type]

    pairs = [(s, result(s)) for s in specs]
    found = thresholds(pairs, N)
    assert (found["green"].controls, found["green"].value) == (("reference-2", "q8_0"), 96.875)
    assert (found["upper"].controls, found["upper"].value) == (("q8_0", "q4_k_m"), 87.5)
    pairs[2] = (specs[2], result(specs[2], status="failed", scores=(), agreement=()))
    failed = thresholds(pairs, N)
    assert (failed["green"].value, failed["green"].cause) == (None, "q8_0 failed")
    assert (failed["upper"].value, failed["upper"].cause) == (None, "q8_0 failed")
    pairs[2] = (specs[2], result(specs[2], agreement=(), agreement_cause="not scored"))
    assert thresholds(pairs, N)["green"].cause == "q8_0 is not scored"
    none = thresholds(pairs[:2], N)  # no Q8_0 named by the level
    assert none["green"].controls == ("reference-2",)
    assert none["green"].value is None


def test_document_carries_the_states() -> None:
    """Top-token scores set the bar (the damaged q2_k: 64 of 512 on every reply, 12.5 %), the
    row's state and the steps: rerun 512, Q8_0 480 and the row 500 of 512 on every reply, so
    T_green = (512 + 480) / 2 = 496 of 512, 96.875 %, and d = 2 * 500 - 992 = 8 > 0 on every
    prompt, p = 1 / 2^15; no Q4_K_M on this rung: no T_upper. Matched leading tokens stay a
    detail."""
    tops = Tops()
    specs = [
        ({"id": "reference-2", "kind": "honest", "recipe": "rerun"}, tops.add([512] * N)),
        (
            {"id": "q8_0", "kind": "honest", "recipe": "quantize", "type": "Q8_0"},
            tops.add([480] * N),
        ),
        ({"id": "q2_k", "kind": "damaged", "recipe": "quantize"}, tops.add([64] * N)),
        ({"id": "smaller-model", "kind": "damaged", "recipe": "other_model"}, None),
    ]
    doc = build_fidelity(
        RULE,
        REFERENCE,
        [(spec, r, None if r else "no replies", None) for spec, r in specs],
        {"sash": tops.add([500] * N), "flashprove": None},
        engine={"tool": "llama.cpp"},
        scored=tops.rung(),
        missing_cause={"flashprove": NOT_RUN},
    )
    assert doc["bar"] == {"control": "q2_k", "percent": 12.5}
    rows = doc["rows"]
    assert isinstance(rows, dict)
    assert (rows["sash"]["state"], rows["flashprove"]["state"]) == ("held", "undecided")
    controls = doc["controls"]
    assert isinstance(controls, list)
    assert [c["status"] for c in controls] == ["ok", "ok", "ok", "failed"]
    assert [c["mean_agreement"] for c in controls] == [100.0, 93.75, 12.5, None]
    assert doc["steps"]["green"]["value"] == 96.875  # type: ignore[index]
    assert doc["steps"]["upper"]["value"] is None  # type: ignore[index]
    tests = rows["sash"]["step_tests"]
    assert (tests["green"]["p"], tests["upper"]) == (1 / 2**15, None)
    assert rows["flashprove"]["step_tests"] is None


def test_kl_quantity_labels() -> None:
    q = kl_quantity(0.0313, "results/v1.0/fidelity/llama-3.1-8b/kl/q4_k_m.log")
    assert (q["unit"], q["scope"], q["grade"], q["source"]) == (
        "nat/token",
        None,
        "measured",
        {"kind": "adapter", "ref": "results/v1.0/fidelity/llama-3.1-8b/kl/q4_k_m.log"},
    )


def test_row_replies_join_proofs_and_order_slots() -> None:
    """§7.2: a request's proofs join in record order; slot k answers prompts [(k-1)N, kN)."""

    def run(first: int) -> dict[str, object]:
        return {"proofs": [
            {"request_index": 0, "claimed_output": [first, 1], "verdict": "accept"},
            {"request_index": 1, "claimed_output": [first, 2], "verdict": "accept"},
            {"request_index": 0, "claimed_output": [3], "verdict": "accept"},
        ]}  # fmt: skip

    assert session_replies(run(7)) == [[7, 1, 3], [7, 2]]
    sessions = {2: session_replies(run(20)), 1: session_replies(run(10))}
    assert row_replies({k: v for k, v in sessions.items() if v}, 2, 2) == [
        [10, 1, 3], [10, 2], [20, 1, 3], [20, 2],
    ]  # fmt: skip
    rejected = run(7)
    proofs = rejected["proofs"]
    assert isinstance(proofs, list)
    proofs[1]["verdict"] = "reject"  # §5.1: request 1 counts in no figure
    assert session_replies(rejected) == [[7, 1, 3], None]
    assert row_replies({1: [[1], None], 2: [[3], [4]]}, 2, 2) == [[1], None, [3], [4]]
    proofs[0]["verdict"] = "reject"  # a proof of request 0 too: no request accepted
    assert session_replies(rejected) is None
    assert row_replies({1: [[1], [2]]}, 2, 2) is None  # slot 2 has no session


def test_step_test_on_the_prompts_the_row_has() -> None:
    """§5.1, §8.4: a row with no accepted reply on prompt 1 is paired on prompts 0 and 2 only.
    The controls' sums (20, 0, 8) / 16, T = 28 / 96 over the 3 prompts; the row's (11, 5) / 16
    on prompts 0 and 2 gives d = (22 - 20, 10 - 8) / 16 = (2, 2) / 16: n = 2, p = 1 / 4, and T
    is still the rung's."""
    f = Fraction
    t = {"upper": Threshold("T_upper", ("a", "b"), 3, (f(20, 16), f(0), f(8, 16)), None)}
    found = step_tests("sash", [f(11, 16), f(5, 16)], t, RULE, kept=[0, 2])["upper"]
    assert found is not None
    assert (found.n, found.p, found.value) == (2, 1 / 4, float(Fraction(28, 96) * 100))


def test_a_controls_part_supplies_the_controls_a_vllm_run_left_out(tmp_path: Path) -> None:
    """§7.1: the quantize controls a vLLM run records as not run take the controls part's
    outcome; a control neither ran keeps the vLLM run's cause."""
    (tmp_path / "replies").mkdir()
    for ident in ("reference-2", "q8_0"):
        (tmp_path / "replies" / f"{ident}.jsonl").write_text("[1, 2]\n")
    ok = {"status": "ok", "cause": None}
    (tmp_path / "status.json").write_text(json.dumps({"controls": {"reference-2": ok}}))
    (tmp_path / "status-controls.json").write_text(json.dumps({"controls": {"q8_0": ok}}))
    not_run = {"q8_0": "run in llama.cpp by the controls part",
               "drop": "not run: the 16-bit file in llama.cpp"}  # fmt: skip
    controls = [{"id": "reference-2", "kind": "honest", "recipe": "rerun"},
                {"id": "q8_0", "kind": "honest", "recipe": "quantize"},
                {"id": "drop", "kind": "damaged", "recipe": "drop_blocks"}]  # fmt: skip
    got = {spec["id"]: (replies, cause) for spec, replies, cause, _ in
           stored_controls(tmp_path, controls, "results/x", not_run)}  # fmt: skip
    assert got["reference-2"] == ([[1, 2]], None)
    assert got["q8_0"] == ([[1, 2]], None)
    assert got["drop"] == (None, "not run: the 16-bit file in llama.cpp")


def test_the_8b_records_give_the_stored_controls() -> None:
    """The stored 8B run records, scored in memory, give the controls' matched leading tokens
    the archived fidelity.json of 2026-11-12 holds; with no top-token scores stored beside them
    the rung has no bar yet."""
    stored = rung_bar(ROOT, "v1.0", load_level(ROOT, "L1"), "llama-3.1-8b")
    assert stored.fidelity is not None
    doc = stored.fidelity.document([])
    archived = json.loads((ROOT / "results/v1.0/fidelity/llama-3.1-8b/fidelity.json").read_text())
    assert [(c["id"], c["status"], c["scores"]) for c in doc["controls"]] == [  # type: ignore[attr-defined]
        (c["id"], c["status"], c["scores"]) for c in archived["controls"]
    ]
    assert (doc["bar"], stored.fidelity.bar) == (
        None, NoBar(NOT_RUN, "no top-token scores stored for the rung"))  # fmt: skip


def test_honest_copies_reach_their_steps_on_the_8b_rung() -> None:
    """The stored 8B fidelity run and its top-token scores (preview/top-token/llama-3.1-8b,
    n = 15, exact count): the honest Q8_0 copy's own replies, scored as a row, are shown above
    T_upper, the Q8_0 and Q4_K_M midpoint (Mostly met), and the rerun's above T_green (Met):
    an honest copy reaches the step its precision is placed at."""
    base = ROOT / "results/v1.0/fidelity/llama-3.1-8b"
    level = load_level(ROOT, "L1")
    rung = next(r for r in level.rungs if r.id == "llama-3.1-8b")
    record = json.loads((base / "fidelity-run.json").read_text())
    controls = stored_controls(base, rung.controls, "x", record["not_run"] or {})
    scored = rung_scores(ROOT / "preview/top-token/llama-3.1-8b", 512, record["prompts_digest"])
    fid = RungFidelity.score(RULE, read_replies(base / "reference.jsonl"), controls, {}, scored)
    agreement = {c.id: c.agreement for _, c in fid.controls}
    q8 = step_tests("q8_0", agreement["q8_0"], fid.steps, RULE)
    rerun = step_tests("reference-2", agreement["reference-2"], fid.steps, RULE)
    assert [(t.method, t.p < RULE.alpha) for t in (q8["green"], q8["upper"]) if t] == [
        ("exact", False), ("exact", True)]  # fmt: skip
    assert rerun["green"] is not None
    assert rerun["green"].p < RULE.alpha
