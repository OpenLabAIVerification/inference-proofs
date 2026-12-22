"""STANDARD.md §8: what a petal lacks for Met (`to_met`), the facts its reading rests on,
the Why line's inputs and the Fidelity petal's printed numbers, computed on hand-built inputs
and on the stored v1.0 board. Each case asserts keys, counts and numbers, never wording; none
reads or sets a step."""

import json
from pathlib import Path

import pytest

from fixtures.board import PIN, build, fact, properties2
from iproofs.glyph import Coverage, Petal, machine_checked, q_cross, statement_petals, unforgeable

ROOT = Path(__file__).resolve().parents[3]
HELD = dict.fromkeys(("run", "model", "prompt", "reply", "no_weight_file", "fidelity"), "held")
ONE = Coverage("request", 1)
BOARD = json.loads((ROOT / "releases" / "v1.0" / "board.json").read_text())
ROWS = {row["system"]: row for rung in BOARD["rungs"] for row in rung["rows"]}


def petal(system: str, pid: str) -> dict[str, object]:
    return next(p for p in ROWS[system]["glyph"] if p["id"] == pid)


def needs(groups: object) -> list[list[tuple[str, str]]]:
    assert isinstance(groups, list)
    return [[(str(i["need"]), str(i["by"])) for i in g["items"]] for g in groups]


def uf(coverage: Coverage = ONE, **bound: object) -> Petal:
    return unforgeable(properties2(bound=bound), HELD, PIN, coverage)


@pytest.mark.parametrize(
    ("expression", "after", "found"),
    [
        ("q/2^124 + 2^-101", "q hash queries", [24, 44]),
        ("q / 2^(130) + 2^-128", "q queries", [30, 50]),
        ("q/2^124 + 2^-101", None, None),  # `after` names no q
        ("q/2^124 + 2^-101", "rounds", None),
        ("2^-128", "q hash queries", None),  # no term written q/2^t
    ],
)
def test_q_cross(expression: str, after: str | None, found: list[int] | None) -> None:
    bound: dict[str, object] = {"expression": {"value": expression}}
    if after is not None:
        bound["after"] = {"value": after}
    assert q_cross(bound) == found


def test_uf9_to_met_follows_the_failing_conditions() -> None:
    """§8.2: one item per failing condition, program first, in the reason's order, then Met's
    own: 128 bits and the words in place of each reading. The Why line's items
    are the cover conditions, its floor 80 on a proved bound and 100 otherwise."""
    read = fact("any_prover", commit=PIN) | {"note": "read"}
    p = uf(Coverage("request", 24), batch="together", conditions_shown=False,
           program="not_stated", terms=[124, 101], adversary=read)  # fmt: skip
    assert p.step == "amber_lower"
    tree = p.tree()
    assert needs(tree["to_met"]) == [
        [("program", "publisher"), ("batch", "publisher"), ("conditions", "publisher")],
        [("exponent", "publisher"), ("reading", "publisher")],
    ]
    assert tree["to_met"][1]["items"][1]["facts"] == ["adversary"]  # type: ignore[index]
    assert tree["why"] == {"floor": 80, "first": 1, "last": 3, "exps": [124, 101], "least": 101,
                           "q": False, "unit": "reply", "unit_item": None}  # fmt: skip
    assert [f["fact"] for f in tree["read_facts"]] == ["adversary"]  # type: ignore[attr-defined]
    assert tree["read_facts"][0]["used"] is True  # type: ignore[index]
    conjectured = uf(basis="conjectured", unit="part", terms=[100]).tree()
    assert conjectured["why"]["floor"] == 100  # type: ignore[index]
    assert conjectured["why"]["unit_item"] == 2  # type: ignore[index]
    assert needs(conjectured["to_met"])[0] == [("basis", "publisher"), ("unit", "publisher")]


@pytest.mark.parametrize(
    ("terms", "q_powers", "step", "bits"),
    [
        ([128, 119], [1, 0], "green", 128),  # q/2^128 has 128 bits, and the fixed term has over 100
        ([128, 119], None, "amber_upper", 119),  # stated without q: no term is fixed
        ([119], [0], "amber_upper", 119),
        ([124, 101], [1, 0], "amber_upper", 124),  # the term in q is under 128
        ([128, 99], [1, 0], "amber_lower", 99),  # the fixed term is under 100
        ([128, 256], [1, 2], "green", 128),  # q^2/2^256 has 256 / 2 = 128 bits
        ([128, 247], [1, 2], "amber_upper", 123),  # 247 / 2 = 123
        ([128, 190], [1, 2], "amber_lower", 95),  # 190 / 2 = 95
    ],
)
def test_bits_of_a_bound(
    terms: list[int], q_powers: list[int] | None, step: str, bits: int
) -> None:
    """§8.2: a term's bits by its power of q, a fixed term held to 100 and the rest to 128."""
    given: dict[str, object] = {"terms": terms}
    if q_powers is not None:
        given["q_powers"] = q_powers
    p = unforgeable(properties2(bound=given), HELD, PIN, ONE)
    assert p.step == step
    assert p.facts is not None
    assert p.facts["strong"] is (step == "green")
    assert p.facts["bits"] == bits


def test_under_100_is_its_own_item_outside_the_why_range() -> None:
    tree = uf(terms=[124, 90], conditions_shown=False).tree()
    assert needs(tree["to_met"])[0] == [("conditions", "publisher"), ("exponent", "publisher")]
    assert tree["why"]["last"] == 1  # type: ignore[index]


def test_met_has_nothing_to_meet() -> None:
    p = uf(terms=[128, 130])
    assert p.step == "green"
    assert p.tree()["to_met"] == []


def test_a_reading_capped_at_mostly_met_needs_only_the_words() -> None:
    """§4.4: a green capped by a reading lists one item, the publisher's words in place of the
    readings, each fact named."""
    props = properties2(trust={"rests_on": fact("transparent", commit=PIN) | {"note": "read"}})
    p = statement_petals(props, HELD, PIN, ONE, None)["no_trusted_party"]
    assert p.step == "amber_upper"
    assert needs(p.tree()["to_met"]) == [[("rests_sentence", "publisher")]]
    assert p.tree()["trust"]["clause"] == "reading"  # type: ignore[index]


def test_a_noted_formal_fact_adds_only_the_words() -> None:
    """§8.5: a verifier proof with one gap, its reach on our reading, lists the gap once, then the
    publisher's words and our rebuild."""
    reach = fact("verifier_run", commit=PIN) | {"note": "read"}
    props = properties2(formal={"reach": reach, "input_code_unverified": True})
    p = machine_checked(props, HELD, PIN, build())
    assert p.step == "amber_upper"
    assert needs(p.tree()["to_met"]) == [
        [("input_code", "publisher"), ("reading", "publisher"), ("rebuild", "us")]
    ]


def test_a_check_failed_petal_lists_its_repair() -> None:
    p = unforgeable(properties2(), {**HELD, "model": "failed"}, PIN, ONE)
    groups = p.met_groups()
    assert [(g["to"], g["kind"]) for g in groups] == [(None, "repair")]


# ---------------------------------------------------------------- the stored v1.0 board


def test_sources_count_is_the_facts_read() -> None:
    """`sources_count` counts the noted facts the step read (`used`), not those only Met's rule
    reads; each of those is named by the `reading` item to Met."""
    for row in ROWS.values():
        for p in row["glyph"]:
            facts: list[dict[str, object]] = p.get("read_facts", [])
            assert p["sources_count"] == sum(1 for f in facts if f["used"]), p["id"]
            unused = [f["fact"] for f in facts if not f["used"]]
            if unused:
                reading = [i for g in p["to_met"] for i in g["items"] if i["need"] == "reading"]
                assert reading, p["id"]
                assert set(unused) <= set(reading[0]["facts"]), p["id"]
    fp = petal("flashprove", "unforgeable")
    read: list[dict[str, object]] = fp["read_facts"]  # type: ignore[assignment]
    assert [(f["fact"], f["used"]) for f in read] == [("adversary", True), ("parameters", False)]
    assert petal("sash", "unforgeable")["sources_count"] == 0


def test_a_fact_only_met_reads_is_not_used() -> None:
    """§8.2 stops at the first failing condition: a noted fact past it is only Met's."""
    read = fact("any_prover", commit=PIN) | {"note": "read"}
    row = fact("row", commit=PIN) | {"note": "read"}
    tree = uf(Coverage("request", 24), batch="together", conditions_shown=False,
              program="not_stated", terms=[124, 101], adversary=read,
              parameters=row).tree()  # fmt: skip
    assert [(f["fact"], f["used"]) for f in tree["read_facts"]] == [  # type: ignore[attr-defined]
        ("adversary", True),
        ("parameters", False),
    ]
    assert tree["sources_count"] == 1


def test_v10_to_met_counts_and_actors() -> None:
    """The number of items to Met on each petal of both v1.0 rows, and who acts on each."""
    by = {(s, p["id"]): [b for g in needs(p["to_met"]) for _, b in g]
          for s, row in ROWS.items() for p in row["glyph"]}  # fmt: skip
    pub, us = "publisher", "us"
    assert by[("flashprove", "unforgeable")] == [pub] * 5
    assert by[("flashprove", "weights_hidden")] == [pub] * 3
    assert by[("flashprove", "faithful_model")] == [pub, pub, us]
    assert by[("flashprove", "machine_checked")] == [pub, pub, us]
    assert by[("flashprove", "no_trusted_party")] == [pub]
    assert by[("sash", "unforgeable")] == [pub] * 7
    assert by[("sash", "weights_hidden")] == [pub] * 5
    assert by[("sash", "faithful_model")] == [pub, pub]
    assert by[("sash", "machine_checked")] == [pub, us, pub, pub]
    assert by[("sash", "no_trusted_party")] == [pub]


def test_v10_why_item_range_is_the_cover_items() -> None:
    for system, last, floor in (("flashprove", 3, 80), ("sash", 5, 100)):
        p = petal(system, "unforgeable")
        first = p["to_met"][0]["items"]  # type: ignore[index]
        cover = [i for i, it in enumerate(first, 1) if it["need"] != "exponent"]
        assert p["why"]["first"] == cover[0]  # type: ignore[index]
        assert p["why"]["last"] == cover[-1] == last  # type: ignore[index]
        assert (p["why"]["floor"] == 80) == (p["bound"]["basis"] == "proved")  # type: ignore[index]
        assert p["why"]["floor"] == floor  # type: ignore[index]
    assert petal("flashprove", "unforgeable")["bound"]["q_cross"] == [24, 44]  # type: ignore[index]
    assert petal("sash", "unforgeable")["bound"]["q_cross"] is None  # type: ignore[index]


def test_v10_thresholds_round_from_unrounded_means() -> None:
    """Each threshold to one decimal is the halfway point of its two unrounded means, and the
    halfway point of the two printed means is within 0.05 of the printed threshold."""
    seen = []
    for row in ROWS.values():
        f = petal(row["system"], "faithful_model")["fidelity"]
        for key in ("upper", "green"):
            t = f[key]  # type: ignore[index]
            a, b = (f["controls"][c] for c in t["controls"])  # type: ignore[index]
            assert round(t["value"], 1) == round((a["mean"] + b["mean"]) / 2, 1)
            assert t["display"] == round(t["value"], 1)
            assert abs((a["display"] + b["display"]) / 2 - t["display"]) <= 0.05 + 1e-9
            seen.append(t["display"])
    assert seen == [48.0, 283.0, 55.7, 309.0]


def test_v10_below_own_width_and_trust_clause() -> None:
    assert petal("sash", "faithful_model")["fidelity"]["below_own_width"] is True  # type: ignore[index]
    assert petal("flashprove", "faithful_model")["fidelity"]["below_own_width"] is False  # type: ignore[index]
    for system in ROWS:
        assert petal(system, "no_trusted_party")["trust"]["clause"] == "reading"  # type: ignore[index]
        assert petal(system, "faithful_model")["fidelity"]["policy_cap"] is False  # type: ignore[index]
