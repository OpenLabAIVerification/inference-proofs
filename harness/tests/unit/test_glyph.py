"""STANDARD.md §8: each line of the five decision tables (UF, MC, WH, FM, §8.6) on hand-built
inputs, the offline properties checks, and the board's glyph from synthetic records. Each case
asserts (step, cause, basis, lowered_by), never wording."""

import json
from pathlib import Path

import pytest
import yaml

from fixtures.board import (
    PIN,
    PINS,
    RELEASE,
    SYSTEM,
    TOOLCHAIN,
    WORKLOAD,
    Tree,
    fact,
    fidelity,
    properties2,
    quote,
    three_sessions,
    top_token,
)
from fixtures.tops import Tops
from iproofs.board import build_board
from iproofs.fidelity import SignFlipRule, StoredControl, build_fidelity
from iproofs.glyph import (
    PETALS,
    Coverage,
    Petal,
    control_means,
    faithful_model,
    load_properties,
    machine_checked,
    no_trusted_party,
    percent,
    properties_problems,
    statement_petals,
    unforgeable,
    weights_hidden,
)
from iproofs.schema import SchemaRegistry

ROOT = Path(__file__).resolve().parents[3]
HELD = dict.fromkeys(("run", "model", "prompt", "reply", "no_weight_file", "fidelity"), "held")
ONE = Coverage("request", 1)  # one reply per proof
GREEN = ("green", None, "statement", ())
NOT_READ = (None, "not_read", "statement", ())


def got(petal: Petal) -> tuple[object, ...]:
    assert petal.state == {"green": "green", "amber_upper": "amber", "amber_lower": "amber",
                           "red": "red", None: "hollow"}[petal.step]  # fmt: skip
    return petal.step, petal.cause, petal.basis, petal.lowered_by


def amber_lower(basis: str = "statement") -> tuple[object, ...]:
    return ("amber_lower", None, basis, ())


def amber_upper(basis: str = "statement") -> tuple[object, ...]:
    return ("amber_upper", None, basis, ())


def red(cause: str, basis: str = "statement", lowered: tuple[str, ...] = ()) -> tuple[object, ...]:
    return ("red", cause, basis, lowered)


def uf(coverage: Coverage = ONE, checks: dict[str, str] = HELD, **bound: object) -> Petal:
    return unforgeable(properties2(bound=bound), checks, PIN, coverage)


# ---------------------------------------------------------------- Unforgeable


def test_uf1_failed_check_is_red_even_unread() -> None:
    """§8.2: a failed Reply check with no properties file is red, check_failed."""
    failed = {**HELD, "reply": "failed", "model": "failed"}
    assert got(unforgeable(None, failed, PIN, ONE)) == red("check_failed", "test",
                                                           ("model", "reply"))  # fmt: skip
    assert got(uf(checks={**HELD, "prompt": "failed"})) == red("check_failed", "test", ("prompt",))
    assert got(uf(checks={**HELD, "reply": "undecided"})) == GREEN  # undecided lowers nothing


def test_uf2_not_read() -> None:
    assert got(unforgeable(None, HELD, PIN, ONE)) == NOT_READ
    assert got(unforgeable(properties2(commit="b" * 40), HELD, PIN, ONE)) == NOT_READ
    old = {**properties2(), "schema": "properties/1"}
    assert got(unforgeable(old, HELD, PIN, ONE)) == NOT_READ
    assert got(unforgeable(properties2(), HELD, None, ONE)) == NOT_READ  # U7: no row commit


def test_uf3_not_stated() -> None:
    assert got(uf(stated=False, expression=None, terms=[])) == red("not_stated")
    assert got(uf(terms=[])) == red("not_stated")


def test_uf4_weaker_adversary() -> None:
    assert got(uf(adversary="weaker")) == red("stated")


def test_uf5_under_80_strict() -> None:
    assert got(uf(terms=[130, 79])) == red("stated")
    assert got(uf(terms=[130, 80])) == amber_lower()  # proved, covers, 80 < 100: §8.2


def test_uf6_conjectured_under_100_strict() -> None:
    assert got(uf(basis="conjectured", terms=[99])) == red("stated")
    assert got(uf(basis="not_said", terms=[99])) == red("stated")
    assert got(uf(basis="conjectured", terms=[100])) == amber_lower()


def test_uf7_green() -> None:
    assert got(uf(terms=[128, 130])) == GREEN
    assert got(uf(unit="proof", terms=[128, 130])) == GREEN  # one reply per proof


def test_uf8_amber_upper() -> None:
    assert got(uf(terms=[124, 101])) == amber_upper()
    assert got(uf(terms=[100])) == amber_upper()  # 100 is not under 100
    assert got(uf(terms=[100, 128])) == amber_upper()


def test_uf_reason_opens_with_the_deciding_fact() -> None:
    """§8.2: a reason's first clause is what decided the step, the
    stated bound last, so a system page's default line (the first clause) is the deciding fact."""
    for petal in (uf(adversary="weaker"), uf(terms=[130, 79]), uf(basis="conjectured", terms=[99]),
                  uf(terms=[128, 130]), uf(terms=[124, 101]), uf(basis="conjectured")):  # fmt: skip
        clauses = petal.reason.split("; ")
        assert len(clauses) > 1, petal.step
        assert not clauses[0].startswith("stated bound"), petal.step
        assert clauses[-1].startswith("stated bound: "), petal.step


@pytest.mark.parametrize(
    ("coverage", "bound"),
    [
        (ONE, {"basis": "conjectured"}),
        (Coverage("request", 24), {"unit": "proof"}),  # no bound said for batch members
        (Coverage("request", 24), {"batch": "together"}),  # only for members handed in at once
        (Coverage("segment_grid", 1), {"unit": "proof"}),  # more than one reply per proof
        (Coverage(None, 1), {"unit": "proof"}),  # replies per proof not recorded
        (Coverage("request", None), {"unit": "proof"}),  # batch size not recorded
        (Coverage("request", None), {"batch": "each_member"}),
        (ONE, {"program": "not_stated"}),  # U3: not stated for the verifier program run
        (ONE, {"unit": "part"}),
        (ONE, {"conditions_shown": False}),
        (ONE, {"parameters": "not_said"}),
        (ONE, {"adversary": "not_said"}),
        (ONE, {"terms": [124, 90]}),  # proved, under 100
    ],
)
def test_uf9_amber_lower(coverage: Coverage, bound: dict[str, object]) -> None:
    assert got(unforgeable(properties2(bound=bound), HELD, PIN, coverage)) == amber_lower()


def test_uf5_covers_the_run() -> None:
    """U4, U5: one proof per request covers one reply whatever the batch size; a batch of 24
    is covered when the bound is stated for each member checked alone; a program stated or
    proved to implement the verifier the bound is about covers the run."""
    each = uf(Coverage("request", 24), unit="proof", batch="each_member", terms=[128, 130])
    assert got(each) == GREEN
    assert got(uf(Coverage("request", 24), unit="reply", batch="each_member")) == GREEN
    assert got(uf(program="proved")) == GREEN
    assert got(uf(Coverage("request", 1), batch="together")) == GREEN  # batch 1: nothing to say


def test_uf_brief_rows() -> None:
    """Brief §4: FlashProve (proved, [124, 101], per proof, bound for members handed in
    together, batch 24, conditions not shown, not claimed for cp_verify) and SASH
    (conjectured, [100], per part) are both amber in lesser part."""
    flashprove = uf(Coverage("request", 24), unit="proof", terms=[124, 101], batch="together",
                    conditions_shown=False, program="not_stated")  # fmt: skip
    sash = uf(Coverage("segment_grid", 1), basis="conjectured", unit="part", terms=[100],
              adversary="not_said", conditions_shown=False)  # fmt: skip
    assert got(flashprove) == got(sash) == amber_lower()


# ---------------------------------------------------------------- Machine-checked


def build(commit: str = PIN, theorem: str = "Fake.Verifier.sound", status: str = "built",
          axioms: tuple[str, ...] = ("classic",), exit_code: int | None = None,
          version: str = TOOLCHAIN["version"],
          repo: str = "example/fake-prover") -> dict[str, object]:  # fmt: skip
    return {"schema": "proof-build/1", "system": SYSTEM,
            "upstream": {"repo": repo, "commit": commit},
            "theorem": {"name": theorem, "url": "https://example.org/t"},
            "toolchain": {"name": TOOLCHAIN["name"], "version": version,
                          "image": "sha256:" + "5" * 64},
            "status": status,
            "exit_code": (0 if status == "built" else 1) if exit_code is None else exit_code,
            "last_lines": ["x"], "axioms_reported": list(axioms)}  # fmt: skip


def mc(build_: dict[str, object] | None = None, checks: dict[str, str] = HELD,
       **formal: object) -> Petal:  # fmt: skip
    return machine_checked(properties2(formal=formal), checks, PIN, build_)


def test_mc1_not_read() -> None:
    petal = machine_checked(None, HELD, PIN, build())
    assert got(petal) == NOT_READ
    assert petal.formal is None


def test_mc2_stated_red() -> None:
    assert got(mc(build(), reach="not_stated")) == red("not_stated")
    assert got(mc(build(), reach="none")) == red("stated")
    # a stated red keeps its own cause, even with a failed check and a failed build (O5)
    failed = mc(build(status="failed"), {**HELD, "model": "failed"}, reach="not_stated")
    assert got(failed) == red("not_stated")


def test_mc3_failed_check_lowers_green_only() -> None:
    model_failed = {**HELD, "model": "failed"}
    assert got(mc(build(), model_failed)) == red("check_failed", "test", ("model",))
    stated_upper = mc(None, model_failed, reach="protocol_and_statement")
    assert got(stated_upper) == (None, "proof_build_not_run", "statement", ())


def test_mc4_build_failed_or_axioms_differ() -> None:
    lowered = red("check_failed", "test", ("proof_build",))
    assert got(mc(build(status="failed"))) == lowered
    assert got(mc(build(axioms=("classic", "sorryAx")))) == lowered
    assert got(mc(build(axioms=()))) == lowered
    assert got(mc(build(exit_code=1))) == lowered  # M4: built with a nonzero exit is no build
    assert got(mc(build(status="crashed"))) == lowered


def test_mc4a_stopped_build_is_hollow() -> None:
    stopped = {**build(status="stopped", axioms=(), exit_code=124),
               "stop": {"cause": "timeout", "detail": "the build's own limit"}}  # fmt: skip
    petal = mc(stopped)
    assert got(petal) == (None, "proof_build_not_run", "statement", ())
    assert petal.reason == (
        "the recorded proof build stopped before a verdict (timeout, exit code 124); it is stated "
        "for fake-verify, which this row runs; once built: Met at most; statement not reviewed by "
        "an outside Coq reader"
    )
    assert needs(petal) == (None, [("our build of the named theorem, run to a verdict", "us")])


def test_formal_carries_the_stored_build_without_our_wrapper() -> None:
    path = "results/v1.0/proof-build/fake/proof-build.json"
    stored = {**build(), "argv": ["env", "X=1", "timeout", "-k", "60", "9", "make", "check"],
              "started_at": "2026-11-15T21:09:43Z", "seconds": 6388.0}  # fmt: skip
    petal = machine_checked(properties2(), HELD, PIN, stored, path)
    assert petal.formal is not None
    assert petal.formal["build"] == {
        "record": path, "toolchain": {"name": TOOLCHAIN["name"], "version": TOOLCHAIN["version"]},
        "command": ["X=1", "make", "check"], "started_at": "2026-11-15T21:09:43Z",
        "seconds": 6388.0,
        "exit_code": 0, "status": "built", "axioms": ["classic"]}  # fmt: skip
    absent = machine_checked(properties2(), HELD, PIN, None, None).formal
    assert absent is not None
    assert "build" not in absent


def test_mc5_no_matching_build_is_hollow() -> None:
    hollow = (None, "proof_build_not_run", "statement", ())
    assert got(mc(None)) == hollow
    assert got(mc(build(commit="b" * 40))) == hollow  # another commit is no record
    assert got(mc(build(theorem="Other.sound"))) == hollow
    assert got(mc(build(repo="example/other"))) == hollow
    assert got(mc(build(version="8.19.0"))) == hollow  # M2: another toolchain is no record
    assert got(mc(build(), toolchain=None)) == hollow  # no toolchain pinned: nothing matches
    assert got(machine_checked(properties2(), HELD, None, build())) == NOT_READ  # U7


@pytest.mark.parametrize(
    ("formal", "step"),
    [
        ({}, "green"),
        ({"reach": "part"}, "amber_lower"),
        ({"reach": "protocol"}, "amber_lower"),
        ({"reach": "protocol_and_statement"}, "amber_upper"),
        ({"input_code_unverified": True}, "amber_upper"),
        ({"input_code_unverified": None}, "amber_upper"),
        ({"trusted_base": [], "axioms": []}, "amber_upper"),
    ],
)
def test_mc6_stated_step_with_a_build(formal: dict[str, object], step: str) -> None:
    declared = formal.get("axioms", ["classic"])
    assert isinstance(declared, list)
    petal = machine_checked(properties2(formal=formal), HELD, PIN, build(axioms=tuple(declared)))
    assert got(petal) == (step, None, "statement", ())
    assert petal.formal is not None
    assert petal.formal["stated_step"] == step


# ---------------------------------------------------------------- Weights hidden


def wh(checks: dict[str, str] = HELD, **hiding: object) -> Petal:
    return weights_hidden(properties2(hiding=hiding), checks, PIN)


FITTED = [{"item": "Settings fitted to the weights.", "tag": "fitted_to_weights",
           "quotes": [quote("Settings fitted to the weights.")]}]  # fmt: skip


def test_wh1_failed_check() -> None:
    failed = {**HELD, "no_weight_file": "failed"}
    petal = wh(failed)
    assert got(petal) == red("check_failed", "test", ("no_weight_file",))
    assert petal.visible is not None
    unread = weights_hidden(None, failed, PIN)
    assert got(unread) == red("check_failed", "test", ("no_weight_file",))
    assert unread.visible is None


def test_wh2_not_read() -> None:
    petal = weights_hidden(None, HELD, PIN)
    assert (got(petal), petal.visible) == (NOT_READ, None)


def test_wh3_red() -> None:
    assert got(wh(verifier_gets_weights=True)) == red("stated")
    assert got(wh(stated=False)) == red("stated")
    assert got(wh(stated="not_stated")) == red("not_stated")


def test_wh4_no_theorem() -> None:
    assert got(wh(proof="none")) == amber_lower()


def test_wh5_green() -> None:
    assert got(wh()) == GREEN
    assert got(wh(visible=[])) == amber_upper()  # §8.3: a list said to be published, none copied


@pytest.mark.parametrize(
    "hiding",
    [
        {"proof": "protocol"},
        {"programs": "expected"},
        {"programs": "not_stated"},
        {"visible_listed": False},
        {"visible": FITTED},
    ],
)
def test_wh6_each_missing_condition(hiding: dict[str, object]) -> None:
    assert got(weights_hidden(properties2(hiding=hiding), HELD, PIN)) == amber_upper()


# ---------------------------------------------------------------- No third party trusted


def nt(**trust: object) -> Petal:
    return no_trusted_party(properties2(trust=trust), PIN)


def test_nt_lines() -> None:
    assert got(no_trusted_party(None, PIN)) == NOT_READ  # §8.6
    assert got(nt(rests_on="not_stated")) == red("not_stated")  # §8.6
    for r in ("single_party_setup", "hardware_key", "trusted_key"):  # §8.6
        assert got(nt(rests_on=r)) == red("stated")
    assert got(nt(rests_on="fixed_parties")) == amber_lower()  # §8.6
    assert got(nt(publicly_checkable=False)) == amber_lower()  # transparent, not checkable
    assert got(nt(rests_on="open_ceremony", publicly_checkable=False)) == amber_lower()
    assert got(nt(rests_on="open_ceremony")) == amber_upper()  # §8.6
    assert got(nt()) == GREEN  # §8.6
    assert got(nt(publicly_checkable="not_said")) == GREEN


def test_reading_flag_follows_the_notes_read() -> None:
    """§4.4: a petal whose decision read a fact with a note is marked as a reading; a note on a
    fact the decision did not read, or no note, leaves it unmarked."""
    noted = {"value": "transparent", "quotes": [quote("q")], "note": "our reading"}
    assert nt(rests_on=noted).reading is True
    assert got(nt(rests_on=noted)) == amber_upper()  # §8.6, §4.4: a reading is amber at most
    assert nt().reading is False
    assert "reading" not in nt().tree()
    assert nt(rests_on=noted).tree()["reading"] is True
    assert nt(rests_on=noted).tree()["notes"] == ["our reading"]  # §4.4: printed with the petal
    assert "notes" not in nt().tree()
    later = {"value": "row", "quotes": [quote("q")], "note": "n"}  # read after the basis fails
    assert uf(basis="conjectured", terms=[100], parameters=later).reading is False
    assert uf(parameters=later).reading is True


def test_real_properties_files() -> None:
    """Section 5 of the fixes: the stored properties files of FlashProve and SASH through the
    decision functions, held checks, no proof build, at each file's pin, with each system's
    granularity and the row's batch size (FlashProve 24; SASH None and 1)."""

    def steps(system: str, batch: int | None) -> list[tuple[object, object]]:
        props = load_properties(ROOT, system)
        assert props is not None
        pin = str(props["upstream"]["commit"])  # type: ignore[index]
        found = yaml.safe_load((ROOT / "systems" / system / "system.yaml").read_text())
        coverage = Coverage(found["proofs"]["granularity"], batch)
        petals = statement_petals(props, HELD, pin, coverage, None)
        return [
            (petals[p].step, petals[p].cause)
            for p in ("unforgeable", "weights_hidden", "machine_checked", "no_trusted_party")
        ]

    workload = yaml.safe_load((ROOT / "workloads/l1-maverick-p512-o512.yaml").read_text())
    assert steps("flashprove", workload["shape"]["batch_size"]) == [
        ("amber_lower", None), ("amber_upper", None), (None, "proof_build_not_run"),
        ("amber_upper", None)]  # fmt: skip
    for batch in (None, 1):
        assert steps("sash", batch) == [("amber_lower", None), ("red", "not_stated"),
                                        ("red", "not_stated"), ("amber_upper", None)]  # fmt: skip


def test_gl10_a_reading_is_amber_in_part_at_most() -> None:
    """§4.4: a statement petal that would be green on a fact with a note is drawn amber in part
    at most; a green on the publisher's words alone stays green; a reading below green keeps its
    step."""
    later = {"value": "row", "quotes": [quote("q")], "note": "n"}
    noted = statement_petals(properties2(bound={"parameters": later}), HELD, PIN, ONE, None)
    plain = statement_petals(properties2(), HELD, PIN, ONE, None)
    assert got(noted["unforgeable"]) == amber_upper()
    assert noted["unforgeable"].reading is True
    assert got(plain["unforgeable"]) == GREEN
    lower = statement_petals(properties2(bound={"parameters": later, "terms": [124, 90]}), HELD,
                             PIN, ONE, None)  # fmt: skip
    assert got(lower["unforgeable"]) == amber_lower()


@pytest.mark.parametrize(
    ("formal", "axioms", "step", "top"),
    [
        ({}, ("classic",), "green", "green"),  # a Coq build with its declared axiom: no gap named
        ({"conclusion": "other"}, ("classic",), "amber_lower", "amber_lower"),  # not the model
        ({"conclusion": "not_stated"}, ("classic",), "amber_lower", "amber_lower"),
        (
            {
                "axioms": ["classic", "sorryAx"],
                "trusted_base": fact(["classic", "sorryAx"], "classic, sorryAx"),
            },
            ("classic", "sorryAx"),
            "amber_lower",
            "green",
        ),  # a gap, declared
        (
            {
                "tool": "Lean 4",
                "axioms": ["propext", "Quot.sound"],
                "trusted_base": fact(["propext", "Quot.sound"], "propext, Quot.sound"),
            },
            ("propext", "Quot.sound"),
            "green",
            "green",
        ),  # Lean's standard axioms
        (
            {
                "tool": "Lean 4",
                "axioms": ["propext", "funext"],
                "trusted_base": fact(["propext", "funext"], "propext, funext"),
            },
            ("propext", "funext"),
            "amber_lower",
            "green",
        ),  # an axiom beyond Lean's three: only the build shows it
        (
            {"reach": "protocol_and_statement", "conclusion": "other"},
            ("classic",),
            "amber_lower",
            "amber_lower",
        ),
        ({"reach": "protocol"}, ("classic",), "amber_lower", "amber_lower"),  # already the floor
    ],
)
def test_mc7_ceiling(formal: dict[str, object], axioms: tuple[str, ...], step: str,
                     top: str) -> None:  # fmt: skip
    """§8.5: a step above amber in lesser part needs a conclusion about the model and, built,
    only the tool's standard axioms; the board's `ceiling` is the most a build could give, read
    from the statement alone."""
    props = properties2(formal=formal)
    assert got(machine_checked(props, HELD, PIN, build(axioms=axioms))) == (
        step, None, "statement", ())  # fmt: skip
    unbuilt = machine_checked(props, HELD, PIN, None)
    assert got(unbuilt) == (None, "proof_build_not_run", "statement", ())
    assert unbuilt.formal is not None
    assert unbuilt.formal["ceiling"] == top


def test_real_rows_ceiling_and_scope_card() -> None:
    """§8.5 on the stored files: FlashProve's named theorem is about the integer model, so a
    matching build could give amber in part at most (never green); SASH states nothing. The
    two cells that ask a property of the wrong party do not apply on either row."""
    for system, top in (("flashprove", "amber_upper"), ("sash", "red")):
        props = load_properties(ROOT, system)
        assert props is not None
        pin = str(props["upstream"]["commit"])  # type: ignore[index]
        formal = statement_petals(props, HELD, pin, ONE, None)["machine_checked"].formal
        assert formal is not None
        assert formal["ceiling"] == top
        card = formal["scope_card"]
        assert card["soundness"]["prover_run"]["value"] == "does_not_apply"  # type: ignore[index]
        assert card["zero_knowledge"]["verifier_run"]["value"] == "does_not_apply"  # type: ignore[index]


def test_a_silent_red_carries_its_documents_read() -> None:
    """§8.1: a `not_stated` red carries the petal's `sources_read`, each linked at the pin; no
    other petal carries any. SASH's Machine-checked read four files at 4f41667; its No third party
    trusted is a reading since 2026-11-15 (§4.4), not silent, so it carries none."""
    props = load_properties(ROOT, "sash")
    assert props is not None
    pin = str(props["upstream"]["commit"])  # type: ignore[index]
    petals = statement_petals(props, HELD, pin, Coverage("part", 1), None)
    assert "sources_read" not in petals["unforgeable"].tree()
    assert "sources_read" not in petals["no_trusted_party"].tree()
    got_ = petals["machine_checked"].tree()["sources_read"]
    base = f"https://github.com/sg-ai-safety-hub/zk-inference-prover/blob/{pin}/"
    docs = ("README.md", "prover/README.md", "docs/statement.md", "prover/src/util.rs")
    assert got_ == [{"path": d, "url": base + d} for d in docs]


def test_deepprove_without_a_file_is_not_read() -> None:
    """Brief §4: no properties file, every statement petal hollow, not read."""
    petals = statement_petals(None, HELD, PIN, Coverage("request", 1), None)
    assert {got(p) for p in petals.values()} == {NOT_READ}
    assert set(petals) == {"unforgeable", "weights_hidden", "machine_checked", "no_trusted_party"}


# ---------------------------------------------------------------- Faithful model

RULE = SignFlipRule(0.05, 20, 1000, "ab" * 32)
ENGINE = {"tool": "llama.cpp", "repo": "ggml-org/llama.cpp", "commit": "c" * 40, "image": None}


def reference(n: int) -> list[list[int]]:
    return [[1000 * i + j for j in range(512)] for i in range(n)]


def control(tops: Tops, cid: str, kind: str, recipe: str, kind_type: str | None,
            agree: list[int] | None, cause: str | None = None) -> StoredControl:  # fmt: skip
    """A control whose replies agree with the reference's top token at `agree[i]` of 512 fresh
    positions (`Tops`), or that failed with `cause`."""
    spec = {"id": cid, "kind": kind, "recipe": recipe, "type": kind_type}
    return spec, None if agree is None else tops.add(agree), cause, None


def fdoc(row: list[int], *, q8: str = "ok", q4: str = "ok",
         scores: tuple[int, int, int] = (6, 4, 2)) -> dict[str, object]:  # fmt: skip
    """The rung's fidelity as `iproofs.fidelity` computes it, n = 5, exact, every score a top-token
    agreement k / 512. By default rerun 6, q8_0 4, q4_k_m 2 on every prompt (`scores`), so
    T_green = (6 + 4) / 2 = 5 and T_upper = 3, in 512ths; q2_k 0 sets the bar. `q4` is ok, failed
    or none (no Q4_K_M control). The step tests' p by hand: d_i = 2 s_i - (a_i + b_i), all five
    equal; d > 0 gives p = 1/32 (only the observed sign vector reaches the sum), d <= 0 gives
    p = 1 (every vector reaches it). The check's state is given to the petal."""
    tops = Tops()
    r, a, b = scores
    n = len(row)
    specs = [
        control(tops, "reference-2", "honest", "rerun", None, [r] * n),
        control(tops, "q8_0", "honest", "quantize", "Q8_0", [a] * n if q8 == "ok" else None,
                None if q8 == "ok" else "the build failed"),
        *([control(tops, "q4_k_m", "honest", "quantize", "Q4_K_M",
                   [b] * n if q4 == "ok" else None, None if q4 == "ok" else "the build failed")]
          if q4 != "none" else []),
        control(tops, "q2_k", "damaged", "quantize", "Q2_K", [0] * n),
    ]  # fmt: skip
    return build_fidelity(RULE, reference(n), specs, {SYSTEM: tops.add(row)}, engine=ENGINE,
                          scored=tops.rung())  # fmt: skip


def fm(doc: dict[str, object] | None, state: str = "held", policy: str | None = "exact_match",
       cause: str | None = None) -> tuple[object, ...]:  # fmt: skip
    return got(faithful_model(state, cause, doc, SYSTEM, policy))


def test_fm1_failed() -> None:
    assert fm(fdoc([7] * 5), "failed") == red("check_failed", "test", ("fidelity",))


def test_fm2_not_decided() -> None:
    hollow = (None, "not_decided", "test", ())
    assert fm(None) == hollow
    assert fm(fdoc([7] * 5), "undecided", cause="not resolved") == hollow
    assert fm({**fdoc([7] * 5), "rows": {}}) == hollow


def test_fm3_policy_other_than_exact_match() -> None:
    assert fm(fdoc([7] * 5), policy="tolerance") == amber_lower("test")
    assert fm(fdoc([7] * 5), policy=None) == amber_lower("test")  # no claim card


def test_fm4_controls_missing() -> None:
    """§8.4: T_green or T_upper without a value: Partly met, even for a row far above both
    thresholds."""
    assert fm(fdoc([7] * 5, q8="failed")) == amber_lower("test")
    assert fm(fdoc([7] * 5, q4="failed")) == amber_lower("test")
    assert fm(fdoc([7] * 5, q4="none")) == amber_lower("test")


def test_fm4_a_missing_rerun_is_named_by_its_recipe() -> None:
    """A rerun that did not run is named by its recipe, never by its id, in the reason and the
    next step; a step that stores no list of controls names its fixed pair."""
    doc = fdoc([7] * 5)
    doc["controls"] = [{"id": "reference-2", "recipe": "rerun", "status": "failed", "scores": []},
                       *doc["controls"][1:]]  # type: ignore[index]  # fmt: skip
    doc["steps"]["green"] = {"controls": ["reference-2", "q8_0"], "value": None,  # type: ignore[index]
                           "cause": "reference-2 failed"}  # fmt: skip
    tree = faithful_model("held", None, doc, SYSTEM, "exact_match").tree()
    assert "reference-2" not in str(tree["reason"]).replace("(reference-2 failed)", "")
    assert "between the original run again and the 8-bit copy" in str(tree["reason"])
    need = {"text": "the original run again run and scored", "by": "us"}
    assert tree["next"] == {"to": "amber_upper", "needs": [need]}
    del doc["steps"]["green"]["controls"]  # type: ignore[index]
    tree = faithful_model("held", None, doc, SYSTEM, "exact_match").tree()
    assert "between the original run again and the 8-bit copy has no value" in str(tree["reason"])


def test_fm_steps_hand_counted() -> None:
    """§8.4, in 512ths. 7 on every prompt: d_green = 14 - 10 = 4, p = 1/32 < 0.05: Met. 5:
    d_green = 0, p = 1; d_upper = 10 - 6 = 4, p = 1/32: Mostly met. 3: d_upper = 0, p = 1: Partly
    met. With T_upper above T_green (rerun 2, q8_0 4, q4_k_m 8: T_green 3, T_upper 6), 5 is
    shown above T_green (d = 10 - 6 = 4) and not above T_upper (d = 10 - 12 < 0): Met."""
    assert fm(fdoc([7] * 5)) == ("green", None, "test", ())
    assert fm(fdoc([5] * 5)) == amber_upper("test")
    assert fm(fdoc([3] * 5)) == amber_lower("test")
    assert fm(fdoc([5] * 5, scores=(2, 4, 8))) == ("green", None, "test", ())


def test_fm_thresholds_in_percent_hand_computed() -> None:
    """T_green = (6/512 + 4/512) / 2 * 100 = 0.9765625 %, T_upper = (4/512 + 2/512) / 2 * 100
    = 0.5859375 %; the row's mean, 7/512 * 100 = 1.3671875 %."""
    doc = fdoc([7] * 5)
    assert doc["steps"]["green"]["value"] == 0.9765625  # type: ignore[index]
    assert doc["steps"]["upper"]["value"] == 0.5859375  # type: ignore[index]
    assert doc["rows"][SYSTEM]["mean_agreement"] == 1.3671875  # type: ignore[index]


def test_four_of_fifteen_far_below_is_not_green() -> None:
    """A rerun agreeing at all 512 positions on every prompt, Q8_0 at 480 and Q4_K_M at 300:
    T_green = (512 + 480) / 2 = 496, T_upper = (480 + 300) / 2 = 390, in 512ths. The row agrees at
    512 on 11 prompts and at 0 on 4 (mean 375.5). With the check held, d_green = 2 s - 992 sums
    to 11 * 32 - 4 * 992 < 0 and d_upper = 2 s - 780 to 11 * 244 - 4 * 780 < 0, so neither
    threshold is shown: not green."""
    n = 15
    tops = Tops()
    specs = [
        control(tops, "reference-2", "honest", "rerun", None, [512] * n),
        control(tops, "q8_0", "honest", "quantize", "Q8_0", [480] * n),
        control(tops, "q4_k_m", "honest", "quantize", "Q4_K_M", [300] * n),
        control(tops, "q2_k", "damaged", "quantize", "Q2_K", [10] * n),
    ]
    doc = build_fidelity(RULE, reference(n), specs, {SYSTEM: tops.add([512] * 11 + [0] * 4)},
                         engine=ENGINE, scored=tops.rung())  # fmt: skip
    row = doc["rows"][SYSTEM]  # type: ignore[index]
    assert doc["steps"]["green"]["value"] == 496 / 512 * 100  # type: ignore[index]
    assert doc["steps"]["upper"]["value"] == 390 / 512 * 100  # type: ignore[index]
    assert row["step_tests"]["green"]["p"] >= 0.5
    petal = faithful_model("held", None, json.loads(json.dumps(doc)), SYSTEM, "exact_match")
    assert got(petal) == amber_lower("test")


# ---------------------------------------------------------------- offline checks


def problems(doc: dict[str, object], pin: str | None = PIN) -> list[str]:
    return properties_problems(doc, Path("systems") / SYSTEM, pin)


def test_properties_problems() -> None:
    assert problems(properties2()) == []
    assert len(problems(properties2(), "b" * 40)) == 1  # system.yaml pins another commit
    assert len(problems(properties2(system="other"))) == 1
    doc = properties2(bound={"expression": fact("2^-130 + 2^-128", "at most 2^-131")})
    assert len(problems(doc)) == 1
    assert len(problems(properties2(bound={"terms": [130, 127]}))) == 1  # 127 not in it
    weak = {"expression": fact("2^-130 + 2^-60", "at most 2^-130 + 2^-60")}
    assert len(problems(properties2(bound={**weak, "terms": [130]}))) == 1  # §8.2: 60 left out
    assert problems(properties2(bound={**weak, "terms": [130, 60]})) == []
    assert len(problems(properties2(bound={"terms": [13, 12]}))) == 1  # substrings of 130, 128
    bits = {"expression": fact("100 conjectured bits", "at 100 conjectured bits")}
    assert problems(properties2(bound={**bits, "terms": [100]})) == []
    assert len(problems(properties2(bound={**bits, "terms": [10]}))) == 1  # not a whole number
    for form in (
        "2^\u2212130 + 2^\u221260",
        "2^{-130} + 2^{-60}",
        "2**-130 + 2**-60",
    ):  # other notations
        other_form = {"expression": fact(form, f"at most {form}")}
        assert len(problems(properties2(bound={**other_form, "terms": [130]}))) == 1
        assert problems(properties2(bound={**other_form, "terms": [130, 60]})) == []
    two = {"expression": fact("130 bits + 60 bits", "130 bits + 60 bits")}
    assert len(problems(properties2(bound={**two, "terms": [130]}))) == 1  # 60 left out
    base = {"trusted_base": fact(["Coq's kernel", "classic", "funext"], "Coq's kernel, classic")}
    assert len(problems(properties2(formal=base))) == 1
    assert len(problems(properties2(formal={"axioms": ["classic", "sorryAx"]}))) == 1
    other = properties2()
    other["petals"]["no_trusted_party"]["trust"]["rests_on"]["quotes"] = [  # type: ignore[index]
        quote("x", commit="b" * 40)
    ]
    assert len(problems(other)) == 1  # a quote url at another commit


# ---------------------------------------------------------------- the board's glyph


def test_board_glyph(tmp_path: Path) -> None:
    """The 8B row with a properties/2 file (proved [130, 128] per proof, no_trusted_party not
    stated), one reply per proof (granularity request, batch 1), an exact-match claim card, and
    the rung's fidelity records and top-token scores (FIDELITY held): every control agrees at 4
    of its 8 fresh positions, so T_green = (1/2 + 1/2) / 2 = 50 %; each of the row's replies at
    3 of 4, d_green = 3/2 - 1 = 1/2 on each prompt, p = 1 / 2^15."""
    tree = Tree(tmp_path)
    system = tmp_path / "systems" / SYSTEM
    card = {"system": SYSTEM, "configuration": "default", "card_version": 1,
            "coverage": {"policy": {"kind": "exact_match"}}}  # fmt: skip
    system.joinpath("claim.yaml").write_text(yaml.safe_dump(card))  # before the sessions name it
    three_sessions(tree)
    flags = {"forbidden_flags": ["--unsound-skip-"], "proofs": {"granularity": "request"},
             **PINS}  # fmt: skip
    system.joinpath("system.yaml").write_text(yaml.safe_dump(flags))
    workload = tmp_path / "workloads" / f"{WORKLOAD}.yaml"
    workload.parent.mkdir()
    workload.write_text(yaml.safe_dump({"shape": {"batch_size": 1}}))
    system.joinpath("properties.yaml").write_text(json.dumps(
        properties2(bound={"unit": "proof"}, trust={"rests_on": "not_stated"})))  # fmt: skip
    fidelity(tree)
    top_token(tree)
    board = build_board(tree.root, RELEASE, tree.level, standard="f" * 40)
    assert SchemaRegistry.from_tree(ROOT / "schema").errors("board/2", board) == []
    (r,) = board["rungs"][1]["rows"]  # type: ignore[index]
    assert r["incomplete_sessions"] == []
    assert [p["id"] for p in r["glyph"]] == list(PETALS)
    assert [(p["step"], p["cause"]) for p in r["glyph"]] == [
        ("green", None), ("green", None), ("green", None), (None, "proof_build_not_run"),
        ("red", "not_stated")]  # fmt: skip
    # 24 replies a batch: one bound per proof no longer covers one reply (§8.2)
    workload.write_text(yaml.safe_dump({"shape": {"batch_size": 24}}))
    (r,) = build_board(tree.root, RELEASE, tree.level, standard="f" * 40)["rungs"][1]["rows"]  # type: ignore[index]
    assert (r["glyph"][0]["step"], r["glyph"][0]["cause"]) == ("amber_lower", None)


def test_validate_runs_the_offline_checks(tmp_path: Path) -> None:
    """§8.1 in `iproofs validate`: a properties/2 file read at another commit than system.yaml
    pins is a PROPERTIES finding."""
    from iproofs.validate.tree import g2_properties  # noqa: PLC0415

    system = tmp_path / "systems" / SYSTEM
    system.mkdir(parents=True)
    system.joinpath("system.yaml").write_text(yaml.safe_dump({"upstream": {"commit": PIN}}))
    system.joinpath("properties.yaml").write_text(json.dumps(properties2()))
    files = [f"systems/{SYSTEM}/properties.yaml"]
    assert g2_properties(tmp_path, files) == []
    system.joinpath("system.yaml").write_text(yaml.safe_dump({"upstream": {"commit": "b" * 40}}))
    assert [f.rule for f in g2_properties(tmp_path, files)] == ["PROPERTIES"]


def test_fm_reason_numbers() -> None:
    """The reason's means are the stored controls' mean agreement, printed to one decimal in
    percent; a control without one is left out."""
    assert [percent(x) for x in (85.2349, 47.95, 100.0)] == ["85.2 %", "48.0 %", "100.0 %"]
    doc = {"controls": [{"id": "reference-2", "recipe": "rerun", "mean_agreement": 97.5},
                        {"id": "q8_0", "recipe": "quantize", "mean_agreement": 90.25},
                        {"id": "q2_k", "recipe": "quantize", "mean_agreement": None}]}  # fmt: skip
    assert control_means(doc) == {"reference-2": ("the original run again", 97.5),
                                   "q8_0": ("the 8-bit copy", 90.25)}  # fmt: skip


# ---------------------------------------------------------------- the next step


def needs(petal: Petal) -> tuple[object, list[tuple[str, str]]]:
    """A petal's next step as (to, [(need, by)])."""
    assert petal.next_step is not None
    found = petal.next_step["needs"]
    assert isinstance(found, list)
    return petal.next_step["to"], [(str(n["text"]), str(n["by"])) for n in found]


def test_next_is_null_at_green() -> None:
    """A petal at its top step has no next step."""
    assert uf(terms=[128, 130]).next_step is None
    assert mc(build()).next_step is None
    assert uf(terms=[128, 130]).tree()["next"] is None


def test_next_uf9_lists_exactly_the_failing_needs_in_order() -> None:
    """§8.2: FlashProve's facts (proved, [124, 101], per proof, together, batch 24,
    conditions not shown, not stated for the program run) fail the program, batch and conditions
    clauses only, in §8.2's order; each need is the publisher's. A proved [124, 90] bound that
    covers the run lacks only the exponent."""
    flashprove = uf(Coverage("request", 24), unit="proof", terms=[124, 101], batch="together",
                    conditions_shown=False, program="not_stated")  # fmt: skip
    to, got_ = needs(flashprove)
    assert to == "amber_upper"
    assert [by for _, by in got_] == ["publisher"] * 3
    assert [n.split(" ")[0:2] for n, _ in got_] == [["stated", "or"], ["stated", "for"],
                                                    ["its", "conditions"]]  # fmt: skip
    assert "24-reply batch" in got_[1][0]
    to, got_ = needs(uf(terms=[124, 90]))
    assert (to, got_) == ("amber_upper", [("every exponent 100 or more", "publisher")])


def test_next_mc5_names_the_build_that_decides_it() -> None:
    """§8.5: a hollow Machine-checked petal names the theorem, the pin, the toolchain and
    the tool to build with, by us; with no toolchain pinned, the publisher's pin is the need. The
    reason keeps the ceiling a build could give."""
    petal = mc(None, reach="protocol_and_statement")
    to, got_ = needs(petal)
    assert to is None
    assert got_ == [(f"our recorded build of Fake.Verifier.sound at {PIN[:7]} with coq 8.20.0, "
                     "reporting only the declared axioms", "us")]  # fmt: skip
    assert "once built: Mostly met at most" in petal.reason
    assert needs(mc(None, toolchain=None)) == (None, [("a pinned toolchain", "publisher")])


def test_next_a_reading_targeting_green_needs_the_publisher_sentence() -> None:
    """§4.4: a petal capped at amber_upper by a reading needs the publisher's sentence for
    green; a reading below amber_upper does not add it (its target is not green)."""
    later = {"value": "row", "quotes": [quote("q")], "note": "n"}
    capped = statement_petals(properties2(bound={"parameters": later}), HELD, PIN, ONE, None)
    to, got_ = needs(capped["unforgeable"])
    assert to == "green"
    assert got_ == [("a sentence of the publisher's that says it, in place of our reading",
                     "publisher")]  # fmt: skip
    lower = statement_petals(properties2(bound={"parameters": later, "terms": [124, 90]}), HELD,
                             PIN, ONE, None)  # fmt: skip
    to, got_ = needs(lower["unforgeable"])
    assert to == "amber_upper"
    assert all("our reading" not in n for n, _ in got_)
