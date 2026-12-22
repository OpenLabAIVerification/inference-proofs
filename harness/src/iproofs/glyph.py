"""The glyph of a row (STANDARD.md §8): five petals, each a step on its own
question, never a total (§8.1). It never moves a position (§8.1).

Four statement petals are computed from the facts a reviewer copies into
`systems/<name>/properties.yaml` (schema `properties/2`): no state is typed (§8.1). Tests only
lower them (§8.1). `faithful_model` is measured: it reads the step tests that `iproofs fidelity
score` stores in the rung's `fidelity.json`. Each decision function follows its table line by
line (§8.2, §8.5, §8.3, §8.4, §8.6): the first matching
line wins. A statement petal that rests on our reading is printed Mostly met at most (§4.4).
Each decision also computes the petal's next step on the same path: what the row lacks
for the step above, and who acts. It sets nothing.
Every function here is pure except `load_properties`.
"""

import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from iproofs.proof_build import publisher_command
from iproofs.serialize import load_yaml

GREEN, AMBER, RED, HOLLOW = "green", "amber", "red", "hollow"
AMBER_UPPER, AMBER_LOWER = "amber_upper", "amber_lower"
STATEMENT, TEST = "statement", "test"
PETALS = ("unforgeable", "weights_hidden", "faithful_model", "machine_checked", "no_trusted_party")
STATEMENT_PETALS = ("unforgeable", "weights_hidden", "machine_checked", "no_trusted_party")
STEPS = (GREEN, AMBER_UPPER, AMBER_LOWER, RED, None)
STEP_STATE: Mapping[str | None, str] = {GREEN: GREEN, AMBER_UPPER: AMBER, AMBER_LOWER: AMBER,
                                        RED: RED, None: HOLLOW}  # fmt: skip
RED_CAUSES = ("not_stated", "stated", "check_failed")
HOLLOW_CAUSES = ("not_read", "not_decided", "proof_build_not_run")
NOT_STATED, STATED, CHECK_FAILED = RED_CAUSES
NOT_READ, NOT_DECIDED, PROOF_BUILD_NOT_RUN = HOLLOW_CAUSES
PROPERTIES_SCHEMA = "properties/2"
NO_PROPERTIES = "no properties file"
EXACT_MATCH = "exact_match"
# §8.1: the checks whose failure lowers a petal (Machine-checked only where it was green)
LOWERED_BY: Mapping[str, tuple[str, ...]] = {
    "unforgeable": ("model", "prompt", "reply"),
    "weights_hidden": ("no_weight_file",),
    "faithful_model": ("fidelity",),
    "machine_checked": ("model", "prompt", "reply"),
    "no_trusted_party": (),
}
_CHECK_NAMES = {"model": "Model", "prompt": "Prompt", "reply": "Reply",
                "no_weight_file": "Verify without weights", "fidelity": "Fidelity"}  # fmt: skip
# what a machine-checked proof reaches, as printed (§8.5 `reach`); the
# site's REACH_LABEL holds the same words
_REACH_WORDS = {"part": "part of the protocol",
                "protocol": "an abstraction of the protocol (the protocol without the model, or "
                "the model without the protocol)",
                "protocol_and_statement": "the protocol, model included",
                "verifier_run": "the verifier code this row runs",
                "none": "nothing, as the publisher states", "not_stated": "not stated"}  # fmt: skip
_REST_WORDS = {"single_party_setup": "a setup run by one party",
               "hardware_key": "a hardware maker's key",
               "trusted_key": "a trusted key"}  # fmt: skip
SCOPE_ROWS = ("soundness", "zero_knowledge", "completeness")
SCOPE_COLS = ("protocol", "verifier_run", "prover_run")
# the two cells of the scope card that ask a property of the wrong party: soundness holds against
# a cheating prover and is the verifier's; zero knowledge holds against a cheating verifier and is
# the prover's
DOES_NOT_APPLY = "does_not_apply"
SCOPE_NOT_APPLICABLE = frozenset({("soundness", "prover_run"), ("zero_knowledge", "verifier_run")})
# §8.5: the axioms a build may report for a step above amber in lesser part, by the tool's first
# word: Lean's three standard axioms (a proof with `sorry` reports `sorryAx`). For a tool not
# named here, no reported axiom may name a gap (`sorry`, `admit`, `Admitted`)
STANDARD_AXIOMS = {"Lean": frozenset({"propext", "Classical.choice", "Quot.sound"})}
_GAP_WORDS = ("sorry", "admit")
_STEP_WORDS = {GREEN: "Met", AMBER_UPPER: "Mostly met", AMBER_LOWER: "Partly met",
               RED: "Not met"}  # fmt: skip
# who acts on a need of a petal's next step
PUBLISHER, US = "publisher", "us"
READING_NEED = "a sentence of the publisher's that says it, in place of our reading"
Need = tuple[str, str]  # (what the row lacks, who acts)
# what one stated bound covers, as a reason prints it after the bound (§8.2)
_UNIT_WORDS = {"proof": "per proof", "reply": "per reply", "part": "per part of a proof",
               "round": "per round"}  # fmt: skip
_ZK_KIND_WORDS = {"statistical": "statistical", "computational": "computational",
                  "perfect": "perfect"}  # fmt: skip
_ZK_MODEL_WORDS = {"random_oracle": "random-oracle model", "standard": "standard model"}
# the facts whose quotes a board petal carries, in the properties order (§8.1)
_QUOTED = {
    "unforgeable": ("bound", ("stated", "expression", "basis", "unit", "batch", "adversary",
                              "parameters", "conditions_shown", "program")),
    "weights_hidden": ("hiding", ("stated", "verifier_gets_weights", "proof", "programs",
                                  "visible_listed", "visible_at_least")),
    "machine_checked": ("formal", ("reach", "conclusion", "tool", "toolchain", "trusted_base",
                                   "input_code_unverified")),
    "no_trusted_party": ("trust", ("rests_on", "publicly_checkable")),
}  # fmt: skip

Quote = Mapping[str, str]


@dataclass(frozen=True, slots=True)
class Petal:
    """One petal. `state` is the step's ink (STEP_STATE), never set on its own."""

    id: str
    step: str | None
    cause: str | None
    basis: str
    reason: str
    quotes: tuple[Quote, ...] = ()
    lowered_by: tuple[str, ...] = ()
    formal: Mapping[str, object] | None = None
    visible: Sequence[Mapping[str, object]] | None = None
    reading: bool = False  # a fact the decision read carries a note: the reader's reading (§4.4)
    notes: tuple[str, ...] = ()  # those notes, printed with the petal (§4.4)
    sources: tuple[Mapping[str, str], ...] = ()  # R-SILENT: the documents read, linked at the pin
    forms: Sequence[Mapping[str, object]] | None = None  # Weights hidden: the stated ZK forms
    visible_at_least: bool = False  # Weights hidden: the publisher's list is a lower bound
    next_step: Mapping[str, object] | None = None  # the step above and what it lacks
    # everything the row lacks for Met, in groups by the step each
    # group reaches, each item a key the site words, with who acts and its numbers; None takes
    # the next step's needs as one group of their own words
    to_met: tuple[Mapping[str, object], ...] | None = None
    # the facts with a note that the step or a need for Met rests on, each with its note and
    # the note's plain words where the properties file gives them (§4.4)
    read_facts: tuple[Mapping[str, object], ...] = ()
    why: Mapping[str, object] | None = None  # the page's "Why" line's inputs (§8.2, §8.3, §8.5)
    facts: Mapping[str, object] | None = None  # the facts the page words the petal from
    rebuilt: bool = False  # Formally verified: a matching proof build of ours decided the step

    @property
    def state(self) -> str:
        return STEP_STATE[self.step]

    @property
    def came_from(self) -> str | None:
        """What the step comes from, the board's `sources`: our test,
        the publisher's words, our rebuild of its theorem, our reading; None on a Not stated or
        Not decided petal."""
        if self.step is None or self.cause == NOT_STATED:
            return None
        if self.basis == TEST:
            return "test"
        head = "build" if self.rebuilt else "statement"
        return f"{head}_reading" if self.reading else head

    def met_groups(self) -> list[dict[str, object]]:
        """`to_met`, or the next step's needs as one group in their own words."""
        if self.to_met is not None:
            return [dict(g) for g in self.to_met]
        nx = self.next_step
        if nx is None:
            return []
        to = nx.get("to")
        kind = "up" if to is not None else ("decide" if self.step is None else "repair")
        needs = nx.get("needs")
        items = [_item("text", str(_m(n).get("by")), text=str(_m(n).get("text")))
                 for n in (needs if isinstance(needs, list) else ())]  # fmt: skip
        return [{"to": to, "kind": kind, "items": items}]

    def tree(self) -> dict[str, object]:
        out: dict[str, object] = {
            "id": self.id,
            "state": self.state,
            "step": self.step,
            "cause": self.cause,
            "basis": self.basis,
            "reason": self.reason,
            "quotes": [_quote(q) for q in self.quotes],
            "lowered_by": list(self.lowered_by),
            "next": None if self.next_step is None else dict(self.next_step),
            "to_met": self.met_groups(),
            "sources": self.came_from,
            "sources_count": sum(1 for f in self.read_facts if f.get("used")),
        }
        if self.read_facts:
            out["read_facts"] = [dict(f) for f in self.read_facts]
        if self.why is not None:
            out["why"] = dict(self.why)
        if self.facts is not None and self.id in FACTS_KEY:
            out[FACTS_KEY[self.id]] = dict(self.facts)
        if self.id == "machine_checked":
            out["formal"] = None if self.formal is None else dict(self.formal)
        if self.id == "weights_hidden":
            out["visible"] = None if self.visible is None else [
                {"item": str(i.get("item")), "tag": str(i.get("tag")),
                 "quotes": [_quote(q) for q in _quotes(i)]} for i in self.visible]  # fmt: skip
        if self.id == "weights_hidden" and self.forms:
            out["forms"] = [{"item": str(i.get("item")), "quotes": [_quote(q) for q in _quotes(i)]}
                            for i in self.forms]  # fmt: skip
        if self.id == "weights_hidden" and self.visible_at_least:
            out["visible_at_least"] = True
        if self.reading:
            out["reading"] = True
            out["notes"] = list(self.notes)
        if self.sources:
            out["sources_read"] = [dict(s) for s in self.sources]
        return out


@dataclass(frozen=True, slots=True)
class Coverage:
    """What the row proves, from stored records (spec §2): the system's `proofs.granularity`
    and the workload's `shape.batch_size`, None when not recorded."""

    granularity: str | None
    batch_size: int | None

    @property
    def one_reply(self) -> bool:
        """One proof covers one reply (U4); the batch size does not change replies per proof."""
        return self.granularity == "request"


# ---------------------------------------------------------------- reading the records


def load_properties(root: Path, system: str) -> dict[str, object] | None:
    path = root / "systems" / system / "properties.yaml"
    return load_yaml(path) if path.is_file() else None


def _m(x: object) -> Mapping[str, object]:
    return x if isinstance(x, Mapping) else {}


def _v(fact: object) -> object:
    return _m(fact).get("value")


def _quotes(fact: object) -> tuple[Quote, ...]:
    found = _m(fact).get("quotes")
    return tuple(q for q in found if isinstance(q, Mapping)) if isinstance(found, list) else ()


def _quote(q: Quote) -> dict[str, str]:
    return {"text": str(q["text"]), "url": str(q["url"])}


def _next(to: str | None, *needs: Need) -> dict[str, object]:
    """A petal's next step, the step it would move to (None: a hollow petal's decision or
    a failed petal's repair) and each need with who acts, in the order the rule reads them."""
    return {"to": to, "needs": [{"text": t, "by": b} for t, b in needs]}


def _plural(k: int, one: str) -> str:
    return one if k == 1 else f"{one}s"


# the key under which a petal's facts sit on the board (Formally verified's are `formal`)
FACTS_KEY = {"unforgeable": "bound", "weights_hidden": "hiding", "faithful_model": "fidelity",
             "no_trusted_party": "trust"}  # fmt: skip


def _item(need: str, by: str, **params: object) -> dict[str, object]:
    """One thing a petal lacks for Met, as a key the site words,
    who acts, and the numbers and names it is worded with."""
    return {"need": need, "by": by, **params}


def _group(to: str | None, items: Sequence[Mapping[str, object]]) -> dict[str, object]:
    """One group of `to_met`: the step its items reach together, in the order a rule reads."""
    return {"to": to, "kind": "up", "items": [dict(i) for i in items]}


def _groups(*found: tuple[str | None, Sequence[Mapping[str, object]]]) -> tuple[
        dict[str, object], ...]:  # fmt: skip
    return tuple(_group(to, items) for to, items in found if items)


def _read_facts(group: Mapping[str, object], keys: Sequence[str],
                used: Collection[str] | None = None) -> tuple[dict[str, object], ...]:  # fmt: skip
    """The facts of `keys` that carry a note, in the order given, each once: the note, its plain
    words (`plain`, where the properties file gives them) and `used`, whether the decision that
    set the step read it (§4.4; `used` None: every key was read). A fact the step did not read is
    one only Met's rule reads: Met needs the publisher's words in its place."""
    out: list[dict[str, object]] = []
    for k in dict.fromkeys(keys):
        fact = _m(group.get(k))
        if note := fact.get("note"):
            plain = fact.get("plain")
            out.append({"fact": k, "note": str(note), "plain": str(plain) if plain else None,
                        "used": used is None or k in used})  # fmt: skip
    return tuple(out)


def _ordered(order: Sequence[str], *keys: Sequence[str]) -> list[str]:
    """The union of `keys`, in `order`."""
    found = {k for ks in keys for k in ks}
    return [k for k in order if k in found] + sorted(found - set(order))


class _Facts:
    """The facts of one group as a decision reads them, in order. `noted` turns true once a fact
    read carries a `note`: the value is then the reader's reading, not the publisher's words
    (§4.4)."""

    def __init__(self, group: Mapping[str, object]) -> None:
        self.group = group
        self.noted = False
        self.read: list[str] = []  # the notes of the facts read, in order, each once
        self.keys: list[str] = []  # the facts read that carry a note, in order, each once

    def __call__(self, key: str) -> object:
        fact = _m(self.group.get(key))
        if note := fact.get("note"):
            self.noted = True
            if str(note) not in self.read:
                self.read.append(str(note))
            if key not in self.keys:
                self.keys.append(key)
        return fact.get("value")

    @property
    def notes(self) -> tuple[str, ...]:
        return tuple(self.read)


def _pin(props: Mapping[str, object]) -> str:
    return str(_m(props.get("upstream")).get("commit"))


def read(
    props: Mapping[str, object] | None, commit: str | None
) -> tuple[Mapping[str, object] | None, str | None]:
    """The file's petals, or None and why it is not read (§8.1: not read is not silent)."""
    if props is None:
        return None, NO_PROPERTIES
    schema = props.get("schema")
    if schema != PROPERTIES_SCHEMA:
        return None, f"properties file is {schema}, the glyph reads {PROPERTIES_SCHEMA}"
    pin = _pin(props)
    if commit is None:  # U7: the row's commit is not known, so the file is not shown to fit it
        return None, "the row's commit is not recorded"
    if pin != commit:
        return None, f"properties file read at {pin[:7]}, the row runs {commit[:7]}"
    return _m(props.get("petals")), None


def failed(checks: Mapping[str, str], ids: Sequence[str]) -> list[str]:
    """§8.1: the failed checks among `ids`; an undecided check lowers nothing."""
    return [c for c in ids if checks.get(c) == "failed"]


def _check_failed(
    pid: str,
    ids: Sequence[str],
    quotes: tuple[Quote, ...] = (),
    formal: Mapping[str, object] | None = None,
    visible: Sequence[Mapping[str, object]] | None = None,
    need: str | None = None,
) -> Petal:
    """§8.1: red, cause check_failed, basis test, naming the failed checks (§8.1). Its next step
    is `need`, by default the checks passing at a new pin."""
    names = ", ".join(_CHECK_NAMES[c] for c in ids)
    need = need or f"the {names} {_plural(len(ids), 'check')} passing at a new pin"
    return Petal(pid, RED, CHECK_FAILED, TEST, f"our {names} check failed", quotes, tuple(ids),
                 formal, visible, next_step=_next(None, (need, PUBLISHER)))  # fmt: skip


NOT_READ_NEED: Need = ("our reading of the publisher's documents at the row's commit", US)


def _not_read(pid: str, reason: str) -> Petal:
    return Petal(pid, None, NOT_READ, STATEMENT, reason, next_step=_next(None, NOT_READ_NEED))


def _silent(petal: Mapping[str, object], props: Mapping[str, object]) -> str:
    """R-SILENT: silence at the pin; the documents read go with the petal (`_with_sources`)."""
    return "not stated in the publisher's documents read at the pinned commit"


def _with_sources(p: Petal, props: Mapping[str, object] | None) -> Petal:
    """R-SILENT: a silent red carries the petal's `sources_read`, each linked at the pin."""
    if p.cause != NOT_STATED or props is None:
        return p
    up = _m(props.get("upstream"))
    docs = _m(_m(props.get("petals")).get(p.id)).get("sources_read")
    base = f"https://github.com/{up.get('repo')}/blob/{up.get('commit')}/"
    found = tuple({"path": str(d), "url": base + str(d)}
                  for d in (docs if isinstance(docs, list) else ()))  # fmt: skip
    return replace(p, sources=found)


def petal_quotes(pid: str, petal: Mapping[str, object]) -> tuple[Quote, ...]:
    """The quotes of the facts that decide `pid`, in the properties order, each once."""
    key, facts = _QUOTED[pid]
    group = _m(petal.get(key))
    seen: set[tuple[str, str]] = set()
    out: list[Quote] = []
    for fact in facts:
        for q in _quotes(group.get(fact)):
            k = (str(q.get("text")), str(q.get("url")))
            if k not in seen:
                seen.add(k)
                out.append(q)
    return tuple(out)


# ---------------------------------------------------------------- Unforgeable (§8.2)


def _verifiers(props: Mapping[str, object] | None) -> tuple[str | None, str | None]:
    """The verifier program the row runs and the one the publisher's bound and theorem are stated
    for, as the properties file names them, None where it names none."""
    found = _m(_m(props).get("verifiers"))
    run, stated = _v(found.get("run")), _v(found.get("stated"))
    return (str(run) if run else None), (str(stated) if stated else None)


def _bound_head(b: Mapping[str, object], stated_for: str | None) -> str:
    """The stated bound as the reason opens with it, the publisher's
    expression with what it is stated per and the verifier it is stated for."""
    expr = str(_v(b.get("expression")))
    head = f"at most {expr}" if _EXPONENT.search(expr) else expr
    per = _UNIT_WORDS.get(str(_v(b.get("unit"))))
    head += f" {per}" if per else ""
    return head + (f", stated for {stated_for}" if stated_for else "")


def _program_short(b: Mapping[str, object], run: str | None, stated_for: str | None) -> str | None:
    """U6: the program condition, None when the bound is proved or stated for the program run."""
    if _v(b.get("program")) in ("proved", "stated"):
        return None
    if run is None:
        return "not stated for the verifier program the row runs"
    if stated_for is not None:
        return f"none stated for {run}, which this row runs"
    return f"not stated for {run}, the verifier this row runs"


def _batch_short(batch: object, n: int | None) -> str | None:
    """U5, U6: whether the bound covers each member of the row's batch as the row checks it."""
    if n == 1:
        return None
    if n is None:
        return "batch size not recorded"
    if batch == "each_member":
        return None
    if batch == "together":
        return f"stated for proofs checked together, not for our separate checks of {n}-reply " \
            "batches"  # fmt: skip
    return f"no bound stated for batch members, and the row proves {n} replies a batch"


Failing = tuple[str, Need, dict[str, object]]  # (reason words, next-step need, `to_met` item)


def _failing(
    b: Mapping[str, object], coverage: Coverage, run: str | None, stated_for: str | None
) -> list[Failing]:
    """§8.2: every condition that keeps the bound from covering the run, the
     program condition first, then the basis, the adversary, the unit, the batch, the parameters
     and the conditions, each with its need for the next step and its item for Met
    , so the reason, the next step and the items cannot drift; empty when the
     bound covers it. Read for the reason only: the step is decided by `_covers`, which reads each
     fact only when the conditions before it hold (§4.4)."""
    out: list[Failing] = []
    program = _program_short(b, run, stated_for)
    if program is not None:
        verifier = f"{run}, the verifier this row runs" if run else "the verifier this row runs"
        out.append((program, (f"stated or proved for {verifier}", PUBLISHER),
                    _item("program", PUBLISHER, run=run, stated=stated_for)))  # fmt: skip
    basis = _v(b.get("basis"))
    terms = _terms(b)
    if basis == "conjectured":
        out.append(("conjectured, not proved", ("proved, not conjectured", PUBLISHER),
                    _item("basis", PUBLISHER, basis="conjectured", terms=terms)))  # fmt: skip
    elif basis != "proved":
        out.append(("not said to be proved", ("said to be proved", PUBLISHER),
                    _item("basis", PUBLISHER, basis=str(basis), terms=terms)))  # fmt: skip
    if _v(b.get("adversary")) != "any_prover":
        out.append(("not said which provers it holds against",
                    ("said to hold against any prover", PUBLISHER),
                    _item("adversary", PUBLISHER,
                          adversary=str(_v(b.get("adversary"))))))  # fmt: skip
    per_reply: Need = ("stated per reply, or per proof with one reply a proof", PUBLISHER)
    unit = _v(b.get("unit"))
    unit_item = _item("unit", PUBLISHER, unit=str(unit))
    if unit in ("part", "round"):
        out.append(("not per reply", per_reply, unit_item))
    elif unit not in ("reply", "proof"):
        out.append(("not said what it is stated per", per_reply, unit_item))
    elif unit == "proof" and not coverage.one_reply:
        out.append(("replies per proof not recorded", ("the replies per proof recorded", US),
                    _item("granularity", US)) if coverage.granularity is None
                   else ("a proof here covers more than one reply", per_reply,
                         unit_item))  # fmt: skip
    n = coverage.batch_size
    batch = _batch_short(_v(b.get("batch")), n)
    if batch is not None:
        each = f"stated for each reply of a {n}-reply batch checked alone"
        out.append((batch, ("the row's batch size recorded", US), _item("batch_size", US))
                   if n is None else
                   (batch, (each, PUBLISHER),
                    _item("batch", PUBLISHER, n=n, batch=str(_v(b.get("batch"))))))  # fmt: skip
    parameters = _v(b.get("parameters"))
    row_params: Need = ("stated for this row's parameters", PUBLISHER)
    params_item = _item("parameters", PUBLISHER, parameters=str(parameters))
    if parameters == "other":
        out.append(("stated for other parameters than the row's", row_params, params_item))
    elif parameters != "row":
        out.append(("its parameters not shown to be the row's", row_params, params_item))
    if _v(b.get("conditions_shown")) is not True:
        out.append(("its conditions not shown to hold for the row's files",
                    ("its conditions shown to hold for this row's files", PUBLISHER),
                    _item("conditions", PUBLISHER, proved=basis == "proved")))  # fmt: skip
    return out


# the facts §8.2 reads for Met, in the properties order
_UF_MET = ("basis", "unit", "batch", "adversary", "parameters", "conditions_shown", "program")


def _terms(b: Mapping[str, object]) -> list[int]:
    raw = b.get("terms")
    return [int(t) for t in raw] if isinstance(raw, list) else []


def bound_bits(b: Mapping[str, object]) -> tuple[int, int] | None:
    """§8.2: the least bits of any term, and the least of the terms that Met holds to 128: all but
    the fixed ones (no q, in a bound that has a term with q). None without terms."""
    terms = _terms(b)
    if not terms:
        return None
    raw = b.get("q_powers")
    powers = [int(p) for p in raw] if isinstance(raw, list) else [0] * len(terms)
    bits = [t // 2 if p == 2 else t for t, p in zip(terms, powers, strict=True)]
    grows = [n for n, p in zip(bits, powers, strict=True) if p]
    return min(bits), min(grows or bits)


def _uf_passing(b: Mapping[str, object], coverage: Coverage) -> list[str]:
    """The facts §8.2 reads whose value meets Met's condition and
    carries a note: Met needs the publisher's words in place of each reading (§4.4)."""
    unit, n = _v(b.get("unit")), coverage.batch_size
    ok = {"basis": _v(b.get("basis")) == "proved",
          "unit": unit == "reply" or (unit == "proof" and coverage.one_reply),
          "batch": n == 1 or _v(b.get("batch")) == "each_member",
          "adversary": _v(b.get("adversary")) == "any_prover",
          "parameters": _v(b.get("parameters")) == "row",
          "conditions_shown": _v(b.get("conditions_shown")) is True,
          "program": _v(b.get("program")) in ("proved", "stated")}  # fmt: skip
    return [k for k in _UF_MET if ok[k] and _m(b.get(k)).get("note")]


# a first term written q/2^t, where q counts what the bound is stated after (`after`)
_Q_TERM = re.compile(r"\bq\s*/\s*2\s*(?:\^|\*\*)\s*[{(]?\s*(\d+)")


def q_cross(b: Mapping[str, object]) -> list[int] | None:
    """For a first term written q/2^t, when `after` names q: the exponents of q, t - 100 and
    t - 80, at which that term reaches 2^-100 and 2^-80. Printed; the rule reads the written
    exponents and fixes no q (§8.2). None otherwise."""
    after = _v(b.get("after"))
    if not isinstance(after, str) or not re.match(r"q\b", after.strip()):
        return None
    found = _Q_TERM.search(str(_v(b.get("expression"))))
    if found is None:
        return None
    t = int(found.group(1))
    return [t - 100, t - 80]


def said(group: Mapping[str, object]) -> dict[str, object]:
    """Each fact's quotes and, where the properties file gives them, its `named` and
    `described` words, by fact: what the page prints a fact with. Sets nothing."""
    out: dict[str, object] = {}
    for k, fact in group.items():
        if not isinstance(fact, Mapping) or "value" not in fact:
            continue
        entry: dict[str, object] = {"quotes": [_quote(q) for q in _quotes(fact)]}
        entry.update({w: str(fact[w]) for w in ("named", "described", "check", "plain")
                      if fact.get(w)})  # fmt: skip
        out[str(k)] = entry
    return out


def _bound_facts(
    b: Mapping[str, object],
    coverage: Coverage,
    run: str | None,
    stated_for: str | None,
    props: Mapping[str, object],
) -> dict[str, object]:
    """Integrity's facts as the page words them; they set nothing."""
    bits = bound_bits(b)
    out: dict[str, object] = {k: _v(b.get(k)) for k in (
        "expression", "basis", "unit", "batch", "adversary", "parameters", "conditions_shown",
        "program", "after")}  # fmt: skip
    out.update(
        terms=_terms(b),
        q_cross=q_cross(b),
        strong=bits is not None and bits[0] >= 100 and bits[1] >= 128,
        # one number for the bound: a fixed term that keeps to its own limit is left out
        bits=None if bits is None else bits[1] if bits[0] >= 100 else bits[0],
        batch_size=coverage.batch_size,
        one_reply=coverage.one_reply,
        run=run,
        stated_for=stated_for,
        said=said(b),
        verifiers=said(_m(props.get("verifiers"))),
    )
    return out


def _covers(v: _Facts, coverage: Coverage) -> bool:
    """U5, U6: whether a proved bound covers the run. Each fact is read only when the conditions
    before it hold, so `v.noted` names the readings the step rests on (§4.4)."""
    if v("adversary") != "any_prover":
        return False
    unit = v("unit")
    if unit not in ("reply", "proof") or (unit == "proof" and not coverage.one_reply):
        return False
    n = coverage.batch_size
    if n != 1 and (n is None or v("batch") != "each_member"):
        return False
    if v("parameters") != "row" or v("conditions_shown") is not True:
        return False
    return v("program") in ("proved", "stated")


# what a silent bound needs for Partly met, by the publisher (§8.2)
UF_STATED_NEEDS = tuple((n, PUBLISHER) for n in (
    "a stated bound", "one that holds against any dishonest prover",
    "80 bits or more in every part",
    "a proof of it, or 100 bits or more in every part"))  # fmt: skip


def unforgeable(  # noqa: PLR0911 (one return per line of the table)
    props: Mapping[str, object] | None,
    checks: Mapping[str, str],
    commit: str | None,
    coverage: Coverage,
) -> Petal:
    pid = "unforgeable"
    petals, nr = read(props, commit)
    petal = _m(petals.get(pid)) if petals is not None else {}
    quotes = petal_quotes(pid, petal) if petals is not None else ()
    f = failed(checks, LOWERED_BY[pid])
    if f:  # §8.2
        return _check_failed(pid, f, quotes)
    if petals is None or props is None:  # §8.2
        return _not_read(pid, nr or NO_PROPERTIES)
    b = _m(petal.get("bound"))
    v = _Facts(b)
    terms = _terms(b)
    run, stated_for = _verifiers(props)
    facts = _bound_facts(b, coverage, run, stated_for, props)
    if v("stated") is not True or not terms:  # §8.2
        return Petal(pid, RED, NOT_STATED, STATEMENT, _silent(petal, props), quotes,
                     reading=v.noted, notes=v.notes,
                     next_step=_next(AMBER_LOWER, *UF_STATED_NEEDS), facts=facts)  # fmt: skip
    head = _bound_head(b, stated_for)
    passing = _uf_passing(b, coverage)  # the readings Met needs replaced by words

    # §8.2: the deciding fact first, then the stated bound, as §8.2
    def decided(step: str, cause: str | None, *why: str, to: Mapping[str, object] | None,
                to_met: tuple[dict[str, object], ...] | None = None) -> Petal:  # fmt: skip
        reason = "; ".join((*why, f"stated bound: {head}"))
        return Petal(pid, step, cause, STATEMENT, reason, quotes, reading=v.noted, notes=v.notes,
                     next_step=to, to_met=to_met, facts=facts,
                     read_facts=_read_facts(b, _ordered(_UF_MET, v.keys, passing),
                                            v.keys))  # fmt: skip

    def met_items() -> list[dict[str, object]]:
        """Met's own conditions above Mostly met: 128 bits (a fixed term has its own limit, which
        Mostly met holds), the publisher's words in place of each reading."""
        out = []
        if held < 128:
            out.append(_item("exponent", PUBLISHER, floor=128, terms=terms,
                             q=facts["q_cross"] is not None))  # fmt: skip
        if passing:
            out.append(_item("reading", PUBLISHER, facts=passing))
        return out

    least, held = bound_bits(b) or (0, 0)  # `terms` is not empty here
    # Not met to Partly met: every §8.2 line the bound meets, read from the facts
    # without marking them read (§4.4: the step's reading is the decision's)
    raw_basis = _v(b.get("basis"))
    up = [need for hit, need in (
        (_v(b.get("adversary")) == "weaker", "a bound that holds against any prover"),
        (least < 80, "every exponent 80 or more"),
        (raw_basis != "proved" and least < 100, "a proved bound, or every exponent 100 or more"),
    ) if hit]  # fmt: skip
    not_met = _next(AMBER_LOWER, *((n, PUBLISHER) for n in up))
    if v("adversary") == "weaker":  # §8.2
        return decided(RED, STATED, "stated against a weaker prover", to=not_met)
    if least < 80:  # §8.2
        return decided(RED, STATED, f"exponent {least}, under 80", to=not_met)
    basis = v("basis")
    if basis != "proved" and least < 100:  # §8.2
        said = "conjectured, not proved" if basis == "conjectured" else "not said to be proved"
        return decided(RED, STATED, f"{said}, and exponent {least}, under 100", to=not_met)
    covers = basis == "proved" and _covers(v, coverage)
    if covers and least >= 100 and held >= 128:  # §8.2
        said = ("every exponent 128 or more" if min(terms) >= 128
                else "128 bits or more, a fixed term 100 or more")  # fmt: skip
        return decided(GREEN, None, f"covers each reply as the row runs it, {said}", to=None,
                       to_met=_groups((GREEN, met_items())))  # fmt: skip
    if covers and least >= 100:  # §8.2
        needs: list[Need] = [("128 bits or more", PUBLISHER)]
        if v.noted:
            needs.append((READING_NEED, PUBLISHER))
        return decided(AMBER_UPPER, None, "covers each reply as the row runs it, with "
                       f"{held} bits, under 128", to=_next(GREEN, *needs),
                       to_met=_groups((GREEN, met_items())))  # fmt: skip
    # §8.2: the deciding fact first, every failing condition, program first,
    # then the stated bound
    failing = _failing(b, coverage, run, stated_for)
    cover = len(failing)  # the conditions of covering the run, items 1 to `cover` (the Why line)
    if least < 100:
        failing.append((f"exponent {least}, under 100", ("every exponent 100 or more", PUBLISHER),
                        _item("exponent", PUBLISHER, floor=100, terms=terms,
                              q=facts["q_cross"] is not None)))  # fmt: skip
    reason = (f"not shown to cover this row: {'; '.join(w for w, _, _ in failing)}; stated bound: "
              f"{head}")  # fmt: skip
    unit_at = next((i + 1 for i, (_, _, it) in enumerate(failing) if it["need"] == "unit"), None)
    why = {"floor": 80 if basis == "proved" else 100, "first": 1, "last": cover, "exps": terms,
           "least": least, "q": facts["q_cross"] is not None, "unit": str(_v(b.get("unit"))),
           "unit_item": unit_at}  # fmt: skip
    upward = _next(AMBER_UPPER, *(n for _, n, _ in failing))
    to_met = _groups((AMBER_UPPER, [it for _, _, it in failing]), (GREEN, met_items()))
    return replace(decided(AMBER_LOWER, None, to=upward, to_met=to_met), reason=reason, why=why)


# ---------------------------------------------------------------- Machine-checked (§8.5)


def stated_reach_step(
    formal: Mapping[str, object], v: Callable[[str], object] | None = None
) -> str:
    """The step the publisher's words reach, before a proof build or a check lowers it. `v`
    reads a fact's value (by default straight from `formal`)."""
    v = v or (lambda key: _v(formal.get(key)))
    r = v("reach")
    if r in ("part", "protocol"):
        return AMBER_LOWER
    if r == "protocol_and_statement":
        return AMBER_UPPER
    if r == "verifier_run":
        if v("trusted_base") and v("input_code_unverified") is False:
            return GREEN
        return AMBER_UPPER
    return RED  # none, not_stated, or anything the table does not name: the lower step


def standard_axioms(tool: object, reported: set[str]) -> bool:
    """§8.5: whether a build's reported axioms are only its tool's standard ones (for Lean, the
    three; for another tool, none that names a gap such as `sorry` or `admit`)."""
    standard = STANDARD_AXIOMS.get(str(tool).split(" ")[0]) if tool else None
    if standard is not None:
        return reported <= standard
    return not any(w in a.lower() for a in reported for w in _GAP_WORDS)


def ceiling(
    stated: str, conclusion: object, tool: object = None, reported: set[str] | None = None
) -> str:
    """§8.5: the most a matching proof build can give. A step above amber
    in lesser part needs a theorem whose conclusion is about a reference definition of the model
    (`conclusion` is `model`) and, once built, only its tool's standard axioms, so no `sorry`;
    otherwise the stated step stops at amber in lesser part."""
    if stated not in (GREEN, AMBER_UPPER):
        return stated
    if conclusion != "model":
        return AMBER_LOWER
    if reported is not None and not standard_axioms(tool, reported):
        return AMBER_LOWER
    return stated


def _scope_cell(card: Mapping[str, object], row: str, col: str) -> dict[str, object]:
    """One cell of the scope card: the two cells that ask a property of the wrong party print
    "does not apply" whatever the file says (SCOPE_NOT_APPLICABLE); the others as recorded."""
    if (row, col) in SCOPE_NOT_APPLICABLE:
        return {"value": DOES_NOT_APPLY, "quotes": []}
    fact = _m(_m(card.get(row)).get(col))
    return {"value": str(_v(fact)), "quotes": [_quote(q) for q in _quotes(fact)]}


def _scope_bound(card: Mapping[str, object], row: str) -> dict[str, object] | None:
    fact = _m(_m(card.get(row)).get("bound"))
    text = _v(fact)
    return None if not text else {"text": str(text), "quotes": [_quote(q) for q in _quotes(fact)]}


def _formal_tree(formal: Mapping[str, object], stated: str, top: str) -> dict[str, object]:
    card = _m(formal.get("scope_card"))
    base = _v(formal.get("trusted_base"))
    theorem, url = formal.get("theorem"), formal.get("theorem_url")
    conclusion = _v(formal.get("conclusion"))
    return {
        "stated_step": stated,
        "ceiling": top,
        "conclusion": str(conclusion) if conclusion is not None else "not_stated",
        "reach": str(_v(formal.get("reach"))),
        "tool": None if _v(formal.get("tool")) is None else str(_v(formal.get("tool"))),
        "theorem": None if theorem is None else str(theorem),
        "theorem_url": None if url is None else str(url),
        "trusted_base": [str(i) for i in base] if isinstance(base, list) else [],
        "input_code_unverified": _v(formal.get("input_code_unverified")),
        "scope_card": {row: {col: _scope_cell(card, row, col) for col in SCOPE_COLS}
                       for row in SCOPE_ROWS},
        "scope_bounds": {row: _scope_bound(card, row) for row in SCOPE_ROWS},
        # the limits the publisher states that no rule reads, each in plain words with its
        # quotes; printed, they set nothing
        "limits": [{"plain": str(i.get("plain")), "quotes": [_quote(q) for q in _quotes(i)]}
                   for i in _list(formal.get("limits"))],
        "said": said(formal),  # each fact's own quotes, printed with it; it sets nothing
    }  # fmt: skip


def _list(found: object) -> list[Mapping[str, object]]:
    return [i for i in found if isinstance(i, Mapping)] if isinstance(found, list) else []


def _axioms(found: object) -> set[str]:
    return {str(a) for a in found} if isinstance(found, list) else set()


def _toolchain(found: object) -> str:
    t = _m(found)
    return f"{t.get('name')} {t.get('version')}"


def _mc_tail(fm: Mapping[str, object], r: object, run: str | None, stated_for: str | None,
             top: str | None) -> str:  # fmt: skip
    """Machine-checked's reason after its first clause: the verifier the
    theorem is stated for against the one the row runs, the most a build can give (and, when the
    `model` conclusion that ceiling rests on carries a note, that it is our reading, §4.4), and
    that no outside reader of the tool has reviewed the statement (none is recorded at Level 1)."""
    out = []
    conclusion = _m(fm.get("conclusion"))
    if r == "verifier_run" and run:
        out.append(f"it is stated for {run}, which this row runs")
    elif stated_for and run:
        out.append(f"it is stated for {stated_for}, not for {run}, which this row runs")
    if top is not None:
        read = conclusion.get("value") == "model" and bool(conclusion.get("note"))
        out.append(f"once built: {_STEP_WORDS[top]} at most"
                   + (", on our reading that its conclusion is about the model" if read
                      else ""))  # fmt: skip
    tool = _v(fm.get("tool"))
    if fm.get("theorem") is not None and tool:
        out.append(f"statement not reviewed by an outside {str(tool).split()[0]} reader")
    return "".join(f"; {w}" for w in out)


# what a row with nothing machine-checked needs first, by the publisher (§8.5)
MC_THEOREM_NEED = ("a named machine-checked soundness theorem of part of the protocol at least, "
                   "with its tool and toolchain pinned")  # fmt: skip


def _build_tree(build: Mapping[str, object], path: str) -> dict[str, object]:
    """The stored proof build as the board carries it: where the record is, the toolchain,
    the publisher's command without our wrapper, its start, seconds, exit code and status."""
    used = _m(build.get("toolchain"))
    argv = build.get("argv")
    return {
        "record": path,
        "toolchain": {"name": str(used.get("name")), "version": str(used.get("version"))},
        "command": publisher_command([str(a) for a in argv]) if isinstance(argv, list) else [],
        "started_at": str(build.get("started_at")),
        "seconds": build.get("seconds"),
        "exit_code": build.get("exit_code"),
        "status": str(build.get("status")),
        "axioms": sorted(_axioms(build.get("axioms_reported"))),
    }


def machine_checked(  # noqa: PLR0911, PLR0912, PLR0915 (one return per line of the table)
    props: Mapping[str, object] | None,
    checks: Mapping[str, str],
    commit: str | None,
    build: Mapping[str, object] | None,
    build_path: str | None = None,
) -> Petal:
    pid = "machine_checked"
    petals, nr = read(props, commit)
    if petals is None or props is None:  # §8.5
        return _not_read(pid, nr or NO_PROPERTIES)
    petal = _m(petals.get(pid))
    fm = _m(petal.get("formal"))
    v = _Facts(fm)
    quotes = petal_quotes(pid, petal)
    stated = stated_reach_step(fm, v)
    conclusion = v("conclusion") if stated in (GREEN, AMBER_UPPER) else _v(fm.get("conclusion"))
    top = ceiling(stated, conclusion)
    formal = _formal_tree(fm, stated, top)
    if build is not None and build_path is not None:
        formal["build"] = _build_tree(build, build_path)
    r = _v(fm.get("reach"))
    run, stated_for = _verifiers(props)
    reach_run = _item("reach_run", PUBLISHER, run=run)
    rebuild = _item("rebuild", US, new=formal.get("build") is not None)
    if stated == RED:  # §8.5
        first = _next(AMBER_LOWER, (MC_THEOREM_NEED, PUBLISHER),
                      ("then our recorded build of it", US))  # fmt: skip
        ladder = _groups((AMBER_LOWER, [_item("named_theorem", PUBLISHER), rebuild]),
                         (AMBER_UPPER, [_item("whole_method", PUBLISHER)]),
                         (GREEN, [reach_run]))  # fmt: skip
        if r == "none":
            return Petal(pid, RED, STATED, STATEMENT, "nothing is machine-checked, as the "
                         "publisher states", quotes, formal=formal, reading=v.noted,
                         notes=v.notes, next_step=first, to_met=ladder)  # fmt: skip
        return Petal(pid, RED, NOT_STATED, STATEMENT, _silent(petal, props), quotes,
                     formal=formal, reading=v.noted, notes=v.notes, next_step=first,
                     to_met=ladder)  # fmt: skip
    f = failed(checks, LOWERED_BY[pid])
    if f and stated == GREEN:  # §8.5
        return _check_failed(pid, f, quotes, formal=formal)
    pin = _pin(props)
    pin7 = pin[:7]
    theorem = fm.get("theorem")
    recorded = _m(build)
    b_upstream = _m(recorded.get("upstream"))
    b_commit = str(b_upstream.get("commit"))
    b_name = _m(recorded.get("theorem")).get("name")
    at_pin = (build is not None and b_upstream.get("repo") == _m(props.get("upstream")).get("repo")
              and b_commit == pin and theorem is not None and b_name == theorem)  # fmt: skip
    pinned = _m(v("toolchain")) if at_pin else {}  # M2: the publisher's toolchain, verbatim
    used = _m(recorded.get("toolchain"))
    match = at_pin and bool(pinned) and all(
        used.get(k) == pinned.get(k) for k in ("name", "version"))  # fmt: skip
    reported = _axioms(recorded.get("axioms_reported"))
    if match:
        status, code = recorded.get("status"), recorded.get("exit_code")
        repair = _next(None, ("a build of the named theorem that succeeds and reports only the "
                              "declared axioms", PUBLISHER))  # fmt: skip
        if status == "stopped":  # §8.5: a stop reached no verdict on the theorem
            cause = _m(recorded.get("stop")).get("cause")
            return Petal(pid, None, PROOF_BUILD_NOT_RUN, STATEMENT,
                         f"the recorded proof build stopped before a verdict ({cause}, exit code "
                         f"{code})" + _mc_tail(fm, r, run, stated_for, top), quotes,
                         formal=formal, reading=v.noted, notes=v.notes,
                         next_step=_next(None, ("our build of the named theorem, run to a "
                                                "verdict", US)))  # fmt: skip
        if status != "built" or code != 0:  # §8.5
            return Petal(pid, RED, CHECK_FAILED, TEST,
                         f"the recorded proof build has status {status}, exit code {code}", quotes,
                         ("proof_build",), formal, next_step=repair)  # fmt: skip
        declared = _axioms(fm.get("axioms"))
        if reported != declared:  # §8.5
            return Petal(pid, RED, CHECK_FAILED, TEST,
                         f"the build reports axioms {', '.join(sorted(reported))}, the publisher "
                         f"declares {', '.join(sorted(declared))}", quotes, ("proof_build",),
                         formal, next_step=repair)  # fmt: skip
    reach = _REACH_WORDS.get(str(r), str(r))
    tool = _v(fm.get("tool"))
    tool_word = str(tool).split(" ")[0] if tool else None
    if not match:  # §8.5
        if at_pin and not pinned:
            reason = "the publisher pins no toolchain, so no proof build can match"
        elif at_pin:
            reason = (f"the recorded build used {_toolchain(used)}, the publisher pins "
                      f"{_toolchain(pinned)}")  # fmt: skip
        elif build is not None:
            reason = (f"the recorded proof build is of {b_name} at {b_commit[:7]}, not the row's "
                      "theorem at its commit")  # fmt: skip
        elif theorem is None:
            reason = "no theorem is named, so no proof build is recorded"
        else:
            reason = "no build of the named proof is recorded yet"
        reason += _mc_tail(fm, r, run, stated_for, top)
        # what decides it; a missing theorem or toolchain is the publisher's to name
        chain = _m(_v(fm.get("toolchain")))
        if theorem is None:
            decide: Need = ("a named theorem", PUBLISHER)
        elif not chain:
            decide = ("a pinned toolchain", PUBLISHER)
        else:
            axioms = (f"only {tool_word}'s standard axioms" if tool_word in STANDARD_AXIOMS
                      else "only the declared axioms")  # fmt: skip
            decide = (f"our recorded build of {theorem} at {pin7} with {_toolchain(chain)}, "
                      f"reporting {axioms}", US)  # fmt: skip
        return Petal(pid, None, PROOF_BUILD_NOT_RUN, STATEMENT, reason, quotes, formal=formal,
                     reading=v.noted, notes=v.notes, next_step=_next(None, decide))  # fmt: skip
    step = ceiling(stated, conclusion, tool, reported)  # §8.5
    reason = f"built at {pin7}: {reach}"  # §8.5: the scale label
    gaps: list[Need] = []
    if r == "verifier_run" and stated == AMBER_UPPER:
        unverified = v("input_code_unverified")
        but = ("no trusted base listed" if not v("trusted_base")
               else "input-reading code outside the proof" if unverified is True
               else "input-reading code not stated to be inside the proof")  # fmt: skip
        reason += f", with gaps ({but})"
        if not _v(fm.get("trusted_base")):
            gaps.append(("its trusted base listed", PUBLISHER))
        if _v(fm.get("input_code_unverified")) is not False:
            gaps.append(("no input-reading code outside the proof", PUBLISHER))
    if step != stated:  # §8.5: the conclusion or the reported axioms stop it
        reason += (", but its conclusion is not stated about a reference definition of the model"
                   if conclusion != "model" else
                   f", but the build reports axioms {', '.join(sorted(reported))}, not only its "
                   "tool's standard ones")  # fmt: skip
    reason += _mc_tail(fm, r, run, stated_for, None)
    up: dict[str, object] | None = None
    groups: list[tuple[str | None, list[dict[str, object]]]] = []
    reading = [_item("reading", PUBLISHER, facts=list(v.keys))] if v.keys else []
    why: dict[str, object] | None = None
    if step == AMBER_LOWER:  # name only what `reach` or §8.5 lacks
        lacks = [(need, key) for hit, need, key in (
            (r in ("part", "protocol"), "the whole protocol, model included", "whole_method"),
            (conclusion != "model", "its conclusion about a reference definition of the model",
             "conclusion"),
            (conclusion == "model" and not standard_axioms(tool, reported),
             "built with only its tool's standard axioms", "axioms"),
        ) if hit]  # fmt: skip
        up = _next(AMBER_UPPER, *((n, PUBLISHER) for n, _ in lacks))
        groups = [(AMBER_UPPER, [_item(k, PUBLISHER) for _, k in lacks] + [rebuild]),
                  (GREEN, [reach_run, *reading])]  # fmt: skip
    elif step == AMBER_UPPER:
        code = "the verifier code this row runs"
        code = f"{run}, {code}" if run else code
        needs = [*gaps] or [(f"a theorem covering {code}, from the bytes it reads to its verdict, "
                          "with its trusted base listed and no input-reading code outside the "
                          "proof", PUBLISHER)]  # fmt: skip
        if v.noted:
            needs.append((READING_NEED, PUBLISHER))
        up = _next(GREEN, *needs)
        if gaps:
            gap_items = [_item("trusted_base" if t == "its trusted base listed" else "input_code",
                               PUBLISHER) for t, _ in gaps]  # fmt: skip
            new = any(i["need"] == "input_code" for i in gap_items)
            groups = [(GREEN, gap_items + reading + ([rebuild] if new else []))]
        else:
            groups = [(GREEN, [reach_run, *reading, rebuild])]
        why = {"reach": str(r), "read": v.noted, "run": run, "gaps": bool(gaps)}
    return Petal(pid, step, None, STATEMENT, reason, quotes, formal=formal, reading=v.noted,
                 notes=v.notes, next_step=up, to_met=_groups(*groups), rebuilt=True, why=why,
                 read_facts=_read_facts(fm, v.keys))  # fmt: skip


# ---------------------------------------------------------------- Weights hidden (§8.3)


def _visible(hiding: Mapping[str, object]) -> list[Mapping[str, object]]:
    found = hiding.get("visible")
    return [i for i in found if isinstance(i, Mapping)] if isinstance(found, list) else []


def _forms(hiding: Mapping[str, object]) -> list[Mapping[str, object]]:
    found = hiding.get("forms")
    return [i for i in found if isinstance(i, Mapping)] if isinstance(found, list) else []


def _zk_proved(h: Mapping[str, object], proof: object, n: int | None) -> list[str]:
    """§8.3: what zero knowledge is proved for, its form and what one proof
    of it covers, in the publisher's facts (`zk_kind`, `zk_model`, `zk_unit`), then the row's
    batch when one statement covers one request. Printed; sets no step."""
    if proof != "protocol":
        return []
    form = [w for w in (_ZK_KIND_WORDS.get(str(_v(h.get("zk_kind")))),
                        _ZK_MODEL_WORDS.get(str(_v(h.get("zk_model"))))) if w]  # fmt: skip
    head = "zero knowledge proved for the protocol only"
    if form:
        head = f"zero knowledge ({', '.join(form)}) proved for the protocol only"
    unit = _v(h.get("zk_unit"))
    if unit == "request":
        head += ", one request a proof"
    out = [head]
    if unit == "request" and n is not None and n > 1:
        out.append(f"not for the row's {n}-reply batches")
    return out


def weights_hidden(  # noqa: PLR0911, PLR0912, PLR0915 (one return per line of the table)
    props: Mapping[str, object] | None,
    checks: Mapping[str, str],
    commit: str | None,
    coverage: Coverage | None = None,
) -> Petal:
    pid = "weights_hidden"
    petals, nr = read(props, commit)
    petal = _m(petals.get(pid)) if petals is not None else {}
    h = _m(petal.get("hiding"))
    v = _Facts(h)
    visible = _visible(h) if petals is not None else None
    quotes = petal_quotes(pid, petal) if petals is not None else ()
    f = failed(checks, LOWERED_BY[pid])
    if f:  # §8.3
        return _check_failed(pid, f, quotes, visible=visible,
                             need="verdicts reached with no model file and no GPU")  # fmt: skip
    if petals is None or props is None or visible is None:  # §8.3
        return _not_read(pid, nr or NO_PROPERTIES)
    forms, at_least = _forms(h), _v(h.get("visible_at_least")) is True
    n = coverage.batch_size if coverage else None
    fitted = [str(i.get("item")) for i in visible if i.get("tag") == "fitted_to_weights"]
    facts = {k: _v(h.get(k)) for k in ("stated", "verifier_gets_weights", "proof", "programs",
                                       "zk_kind", "zk_model", "zk_unit")}  # fmt: skip
    facts.update(
        said=said(h),
        listed=_v(h.get("visible_listed")) is True,
        at_least=at_least,
        visible_count=len(visible),
        fitted=fitted,
        batch_size=n,
    )
    passing = _wh_passing(h, visible, fitted)

    def decided(step: str, cause: str | None, reason: str, *needs: Need,
                to_met: tuple[dict[str, object], ...] | None = None,
                why: Mapping[str, object] | None = None) -> Petal:  # fmt: skip
        to = {RED: AMBER_LOWER, AMBER_LOWER: AMBER_UPPER, AMBER_UPPER: GREEN}.get(step)
        return Petal(pid, step, cause, STATEMENT, reason, quotes, visible=visible,
                     reading=v.noted, notes=v.notes, forms=forms, visible_at_least=at_least,
                     next_step=_next(to, *needs) if needs else None, to_met=to_met,
                     read_facts=_read_facts(h, _ordered(_WH_MET, v.keys, passing), v.keys), why=why,
                     facts=facts)  # fmt: skip

    def met_items() -> list[dict[str, object]]:
        """What Met adds to a zero-knowledge theorem, in §8.3's
        order, each the publisher's to give."""
        programs = _v(h.get("programs"))
        out = []
        if _v(h.get("proof")) != "configuration_run":
            out.append(_item("zk_run", PUBLISHER, n=n, unit=_v(h.get("zk_unit"))))
        if programs != "stated":
            out.append(_item("programs", PUBLISHER, programs=str(programs),
                             read=bool(_m(h.get("programs")).get("note"))))  # fmt: skip
        if _v(h.get("visible_listed")) is not True or not visible:
            out.append(_item("visible_list", PUBLISHER))
        if fitted:
            out.append(_item("fitted", PUBLISHER, k=len(fitted)))
        if passing:
            out.append(_item("reading", PUBLISHER, facts=passing))
        return out

    zk_theorem = [_item("zk_theorem", PUBLISHER)]

    hidden_need: Need = ("a statement that the weights stay hidden", PUBLISHER)
    if v("verifier_gets_weights") is True:  # §8.3
        return decided(RED, STATED, "the verifier receives the weights",
                       ("a verifier that is not given the weights", PUBLISHER),
                       *([hidden_need] if _v(h.get("stated")) is not True else []))  # fmt: skip
    stated = v("stated")
    if stated is False:  # §8.3
        return decided(RED, STATED, "stated not to hide the weights", hidden_need)
    if stated is not True:  # §8.3: not_stated
        return decided(RED, NOT_STATED, _silent(petal, props),
                       ("a statement that the weights stay hidden from the verifier, with a "
                        "verifier that is not given them", PUBLISHER),
                       to_met=_groups((AMBER_LOWER, [_item("hide_statement", PUBLISHER)]),
                                      (AMBER_UPPER, zk_theorem),
                                      (GREEN, met_items())))  # fmt: skip
    proof = v("proof")
    if proof not in ("protocol", "configuration_run"):  # §8.3 (none)
        return decided(AMBER_LOWER, None, "hiding is stated, with no zero-knowledge theorem",
                       ("a proved zero-knowledge theorem", PUBLISHER),
                       to_met=_groups((AMBER_UPPER, zk_theorem), (GREEN, met_items())))  # fmt: skip
    programs, listed = v("programs"), v("visible_listed") is True
    if (proof == "configuration_run" and programs == "stated" and listed and visible
            and not fitted):  # §8.3: a listed set is copied, not empty)  # fmt: skip
        return decided(GREEN, None, "zero knowledge proved for the configuration the row runs, "
                       "with no listed visible value that depends on the weights",
                       to_met=_groups((GREEN, met_items())))  # fmt: skip
    missing = _zk_proved(h, proof, n)  # §8.3
    needs: list[Need] = []
    if proof != "configuration_run":
        batches = f", its {n}-reply batches included" if n is not None and n > 1 else ""
        needs.append((f"proved for the configuration this row runs{batches}", PUBLISHER))
    if programs == "expected":
        missing.append("only expected of the programs the row runs")
    elif programs != "stated":
        missing.append("not stated for the programs the row runs")
    if programs != "stated":
        needs.append(("stated for the programs this row runs", PUBLISHER))
    if not listed:
        missing.append("no list of visible values")
    elif not visible:
        missing.append("visible values listed but none copied")
    if not listed or not visible:
        needs.append(("a published list of what stays visible", PUBLISHER))
    if fitted:  # the names are printed in the visible list below the reason
        k = len(fitted)
        missing.append(f"{k} listed value{'s' * (k != 1)} depend{'s' * (k == 1)} on the weights")
        needs.append((f"no listed visible value that depends on the weights ({k} now)", PUBLISHER))
    if v.noted:
        needs.append((READING_NEED, PUBLISHER))
    items = met_items()
    return decided(AMBER_UPPER, None, "; ".join(missing), *needs,
                   to_met=_groups((GREEN, items)), why={"n": len(items)})  # fmt: skip


# the facts §8.3 reads for Met, in the properties order
_WH_MET = ("stated", "verifier_gets_weights", "proof", "programs", "visible_listed")


def _wh_passing(h: Mapping[str, object], visible: Sequence[Mapping[str, object]],
                fitted: Sequence[str]) -> list[str]:  # fmt: skip
    """The facts §8.3 reads whose value meets Met's condition and
    carries a note."""
    ok = {"stated": _v(h.get("stated")) is True,
          "verifier_gets_weights": _v(h.get("verifier_gets_weights")) is not True,
          "proof": _v(h.get("proof")) == "configuration_run",
          "programs": _v(h.get("programs")) == "stated",
          "visible_listed": _v(h.get("visible_listed")) is True and bool(visible)
          and not fitted}  # fmt: skip
    return [k for k in _WH_MET if ok[k] and _m(h.get(k)).get("note")]


# ---------------------------------------------------------------- Trust assumptions (§8.6)


def no_trusted_party(  # noqa: PLR0911 (one return per line of the table)
    props: Mapping[str, object] | None, commit: str | None
) -> Petal:
    """§8.6; no check lowers it."""
    pid = "no_trusted_party"
    petals, nr = read(props, commit)
    if petals is None or props is None:  # §8.6
        return _not_read(pid, nr or NO_PROPERTIES)
    petal = _m(petals.get(pid))
    t = _m(petal.get("trust"))
    v = _Facts(t)
    quotes = petal_quotes(pid, petal)

    facts: dict[str, object] = {"rests_on": _v(t.get("rests_on")),
                                "publicly_checkable": _v(t.get("publicly_checkable")),
                                "clause": None, "said": said(t)}  # fmt: skip

    def decided(step: str, cause: str | None, reason: str, *needs: str,
                to_met: tuple[dict[str, object], ...] | None = None) -> Petal:  # fmt: skip
        to = {RED: AMBER_LOWER, AMBER_LOWER: AMBER_UPPER, AMBER_UPPER: GREEN}.get(step)
        up = _next(to, *((n, PUBLISHER) for n in needs)) if needs else None
        return Petal(pid, step, cause, STATEMENT, reason, quotes, reading=v.noted, notes=v.notes,
                     next_step=up, to_met=to_met, facts=facts,
                     read_facts=_read_facts(t, v.keys))  # fmt: skip

    r = v("rests_on")
    rests_noted = v.noted  # §4.4: the value of rests_on is the reader's reading
    if r not in ("transparent", "open_ceremony", "fixed_parties", *_REST_WORDS):  # §8.6
        return decided(RED, NOT_STATED, _silent(petal, props),
                       "a statement of what soundness rests on")  # fmt: skip
    if r in _REST_WORDS:  # §8.6
        return decided(RED, STATED, f"soundness rests on {_REST_WORDS[str(r)]}",
                       "no setup run by one party, no hardware or trusted key")  # fmt: skip
    # Partly met to Mostly met: each §8.6 line the row meets, read without marking (§4.4)
    up = [need for hit, need in (
        (r == "fixed_parties",
         "an open setup ceremony with a public transcript, or no setup secret"),
        (_v(t.get("publicly_checkable")) is False, "proof files anyone can check"),
    ) if hit]  # fmt: skip
    if r == "fixed_parties":  # §8.6
        return decided(AMBER_LOWER, None, "soundness rests on one honest party among a fixed set",
                       *up)  # fmt: skip
    if v("publicly_checkable") is False:  # §8.6
        return decided(AMBER_LOWER, None, "proofs are not publicly checkable", *up)
    if r == "open_ceremony":  # §8.6
        facts["clause"] = "ceremony"  # Mostly met's second case
        return decided(AMBER_UPPER, None, "soundness rests on an open setup ceremony whose "
                       "secret stays unknown if one participant was honest",
                       "no setup that produced a secret, as the publisher states",
                       to_met=_groups((GREEN, [_item("no_setup_secret", PUBLISHER)])))  # fmt: skip
    if rests_noted:  # §8.6, §4.4: no quote says it in words, so Mostly met at most
        facts["clause"] = "reading"  # Mostly met's first case
        return decided(AMBER_UPPER, None, "cryptography only, as we read the publisher: no setup "
                       "produced a secret; no quoted sentence says so in words, so Mostly met at "
                       "most", "a sentence of the publisher's, at the pinned commit, that "
                       "soundness rests on cryptography alone and no setup produced a "
                       "secret",
                       to_met=_groups((GREEN, [_item("rests_sentence", PUBLISHER)])))  # fmt: skip
    return decided(GREEN, None, "stated to rest on cryptographic assumptions alone, with no "
                   "setup that produced a secret", to_met=())  # §8.6  # fmt: skip


def statement_petals(
    props: Mapping[str, object] | None,
    checks: Mapping[str, str],
    commit: str | None,
    coverage: Coverage,
    build: Mapping[str, object] | None,
    build_path: str | None = None,
) -> dict[str, Petal]:
    """The four statement petals, each decided on its own (§8.1), none above Mostly met when it
    rests on our reading (§4.4)."""
    found = {
        "unforgeable": unforgeable(props, checks, commit, coverage),
        "weights_hidden": weights_hidden(props, checks, commit, coverage),
        "machine_checked": machine_checked(props, checks, commit, build, build_path),
        "no_trusted_party": no_trusted_party(props, commit),
    }
    return {k: _with_sources(read_as(p), props) for k, p in found.items()}


def read_as(p: Petal) -> Petal:
    """§4.4: a statement petal whose decision read a fact with a note rests
    on our reading of the publisher's documents, not a sentence that says it: it is printed Mostly
    met at most, its reason says why, and its next step is the publisher's sentence."""
    if not p.reading or p.basis != STATEMENT or p.step != GREEN:
        return p
    facts = [str(f["fact"]) for f in p.read_facts]
    return replace(p, step=AMBER_UPPER, reason=f"{p.reason}; it rests on our reading, so Mostly "
                   "met at most", next_step=_next(GREEN, (READING_NEED, PUBLISHER)),
                   to_met=_groups((GREEN, [_item("reading", PUBLISHER, facts=facts)])))  # fmt: skip


# ---------------------------------------------------------------- Fidelity (§8.4)


def _agreement(found: object) -> float | None:
    """A row's or a control's mean top-token agreement in percent (§8.4), None when it has
    none."""
    value = _m(found).get("mean_agreement")
    return float(value) if isinstance(value, int | float) else None


_THRESHOLD_NAMES = (("green", "T_green"), ("upper", "T_upper"))
# a control as a reason names it, by its type or recipe
_CONTROL_WORDS = {"q8_0": "the 8-bit copy", "q4_k_m": "the 4-bit copy",
                  "rerun": "the original run again"}  # fmt: skip
# a halfway point's two controls by their words, where a step stores no list of its controls
_THRESHOLD_PAIRS = {"green": ("the original run again", "the 8-bit copy"),
                    "upper": ("the 8-bit copy", "the 4-bit copy")}  # fmt: skip
# the precision of the rung's fidelity reference (§7.1), as a reason names the original
_REFERENCE_WORDS = {"bf16": "16-bit", "f16": "16-bit", "f32": "32-bit"}


def percent(x: float) -> str:
    """A mean agreement or a threshold as a reason prints it, to one decimal: 85.2 %."""
    return f"{x:.1f} %"


def control_word(doc: Mapping[str, object], cid: str) -> str:
    """A control's words, by its recipe for the rerun (as `control_means` names it), whether or
    not it ran; its id where it has no words."""
    for c in doc.get("controls") or ():  # type: ignore[attr-defined]
        if str(_m(c).get("id")) == cid and _m(c).get("recipe") == "rerun":
            return _CONTROL_WORDS["rerun"]
    return _CONTROL_WORDS.get(cid, cid)


def control_means(doc: Mapping[str, object]) -> dict[str, tuple[str, float]]:
    """Each stored control with top-token scores: its words (`_CONTROL_WORDS`, by recipe for
    the rerun) and its mean agreement in percent, by id."""
    out: dict[str, tuple[str, float]] = {}
    for c in doc.get("controls") or ():  # type: ignore[attr-defined]
        found = _agreement(c)
        if found is None:
            continue
        cid = str(_m(c).get("id"))
        key = "rerun" if _m(c).get("recipe") == "rerun" else cid
        out[cid] = (_CONTROL_WORDS.get(key, cid), found)
    return out


def faithful_model(  # noqa: PLR0911 (one return per line of the table)
    fidelity_state: str,
    fidelity_cause: str | None,
    doc: Mapping[str, object] | None,
    system: str,
    policy: str | None,
    reference: str | None = None,
    weight_bits: float | None = None,
) -> Petal:
    """§8.4 (basis test throughout). `doc` is the rung's fidelity with the row in it, as
    `iproofs.fidelity` computes it from the stored records (`RungFidelity.document`): the step
    tests are read from it, never run here. `reference` is the precision of the rung's fidelity
    reference (§7.1), which the reason names; `weight_bits` the proved copy's weight bits (the
    workload record), which selects a printed sentence."""
    pid = "faithful_model"

    def petal(step: str | None, reason: str, cause: str | None = None, *needs: Need) -> Petal:
        to = {AMBER_LOWER: AMBER_UPPER, AMBER_UPPER: GREEN}.get(str(step))
        return Petal(pid, step, cause, TEST, reason,
                     next_step=_next(to, *needs) if needs else None)  # fmt: skip

    decide: Need = ("a fidelity run that decides the Fidelity check", US)
    if fidelity_state == "failed":  # a failed FIDELITY check makes the petal red (§8.1)
        return Petal(pid, RED, CHECK_FAILED, TEST,
                     "the rung's bar scores above the row's replies", lowered_by=("fidelity",),
                     next_step=_next(None, ("replies that score above the bar",
                                            PUBLISHER)))  # fmt: skip
    if doc is None:
        return petal(None, "no fidelity record stored for the rung", NOT_DECIDED, decide)
    if fidelity_state != "held":
        return petal(None, f"the Fidelity check is not decided: {fidelity_cause or 'no cause'}",
                     NOT_DECIDED, decide)  # fmt: skip
    row = _m(_m(doc.get("rows")).get(system))
    mean = _agreement(row)
    if mean is None:
        return petal(None, "no top-token scores for the row", NOT_DECIDED, decide)
    if policy != EXACT_MATCH:  # a claim policy other than exact match: Partly met
        return petal(
            AMBER_LOWER,
            f"the claim's policy is {policy}, not exact match"
            if policy is not None
            else "no claim card found, so exact match is not shown",
            None,
            ("a claim card whose policy is exact match", PUBLISHER),
        )
    steps, tests = _m(doc.get("steps")), _m(row.get("step_tests"))
    # the verdict on each halfway point first, each point with its two controls' means, in
    # top-token agreement (§7.3), then the row's own mean; p, alpha and n stay in the record
    means = control_means(doc)

    def ids(key: str) -> list[str]:
        found = _m(steps.get(key)).get("controls")
        return [str(i) for i in found] if isinstance(found, list) else []

    def between(key: str, with_means: bool = True) -> str:
        said = []
        for i in ids(key):
            m = means.get(i)
            words = m[0] if m else control_word(doc, i)
            said.append(f"{words} ({percent(m[1])})" if m and with_means else words)
        return " and ".join(said or _THRESHOLD_PAIRS[key])

    for key, _ in _THRESHOLD_NAMES:  # a threshold's control missing or failed: Partly met
        threshold = _m(steps.get(key))
        if threshold.get("value") is None:
            cause = threshold.get("cause") or "no value"
            missing = [i for i in ids(key) if i not in means] or ids(key)
            needs = ([(f"{control_word(doc, i)} run and scored", US) for i in missing]
                     or [(f"{w} run and scored", US) for w in _THRESHOLD_PAIRS[key]])  # fmt: skip
            return petal(AMBER_LOWER, f"the halfway point between {between(key, False)} has no "
                         f"value ({cause}), and the steps above need it", None, *needs)  # fmt: skip
    g, u = _m(tests.get("green")), _m(tests.get("upper"))
    alpha = float(_m(doc.get("test"))["alpha"])  # type: ignore[arg-type]
    pg, vg = float(g["p"]), float(g["value"])  # type: ignore[arg-type]
    pu, vu = float(u["p"]), float(u["value"])  # type: ignore[arg-type]
    original = f"the {_REFERENCE_WORDS[reference]} original" if reference in _REFERENCE_WORDS \
        else "the original"  # fmt: skip
    tail = (f"this row's proved tokens are {original}'s top choice at {percent(mean)} of fresh "
            "positions, on average over its replies")  # fmt: skip

    def half(key: str, value: float) -> str:
        return f"{percent(value)}, halfway between {between(key)}"

    green_shown, upper_shown = pg < alpha, pu < alpha
    facts = fidelity_facts(doc, mean, ids("upper"), ids("green"), upper_shown, green_shown,
                           policy, weight_bits)  # fmt: skip
    facts.update(alpha=alpha, method=g.get("method"))
    above = {k: _item("above", PUBLISHER, key=k, value=facts[k]["display"])  # type: ignore[index]
             for k in ("upper", "green")}  # fmt: skip

    def counted(p: Petal, *groups: tuple[str | None, list[dict[str, object]]]) -> Petal:
        return replace(p, to_met=_groups(*groups), facts=facts)

    if green_shown:  # Met
        return counted(petal(GREEN, f"shown above {half('green', vg)}; {tail}"))
    green_need: Need = (f"replies shown above {percent(vg)}, halfway between "
                        f"{between('green', False)}", PUBLISHER)  # fmt: skip
    upper_need: Need = (f"replies shown above {percent(vu)} top-token agreement on average, "
                        f"halfway between {between('upper', False)}; this row has "
                        f"{percent(mean)}", PUBLISHER)  # fmt: skip
    if upper_shown:  # Mostly met
        return counted(petal(AMBER_UPPER, f"shown above {half('upper', vu)}; not shown above "
                             f"{half('green', vg)}; {tail}", None, green_need),
                       (GREEN, [above["green"]]))  # fmt: skip
    return counted(petal(AMBER_LOWER, f"not shown above {half('upper', vu)}; {tail}", None,
                         upper_need),
                   (AMBER_UPPER, [above["upper"]]),
                   (GREEN, [above["green"]]))  # Partly met  # fmt: skip


def tenth(x: float) -> float:
    """A mean or a threshold as the page prints it, to one decimal place.
    A threshold is rounded from its unrounded value, never from two rounded means."""
    return round(x, 1)


def fidelity_facts(
    doc: Mapping[str, object],
    mean: float,
    upper_ids: Sequence[str],
    green_ids: Sequence[str],
    upper_shown: bool,
    green_shown: bool,
    policy: str | None,
    weight_bits: float | None,
) -> dict[str, object]:
    """The Fidelity petal's facts as the page words them: the row's mean top-token agreement
    over the rung's `n` replies, each control's and each threshold's, in percent, unrounded and
    to one decimal; whether each threshold is shown; the engine the original runs in; whether the
    claim's policy caps the step (§8.4); and whether the copy proved at 8 bits or more scores
    below the 8-bit copy (`below_own_width`). They set nothing."""
    steps = _m(doc.get("steps"))
    means = control_means(doc)
    controls = {cid: {"words": w, "mean": m, "display": tenth(m)} for cid, (w, m) in means.items()}

    def threshold(key: str, found: Sequence[str], shown: bool) -> dict[str, object]:
        value = float(_m(steps.get(key)).get("value"))  # type: ignore[arg-type]
        return {"value": value, "display": tenth(value), "controls": list(found), "shown": shown}

    bar = _m(doc.get("bar"))
    found = bar.get("percent")  # §7.3: the bar is set on top-token agreement, in percent
    bar_percent = tenth(float(found)) if isinstance(found, int | float) else None
    q8 = means.get("q8_0")
    rerun = next((str(_m(c).get("id")) for c in _list(doc.get("controls"))
                  if c.get("recipe") == "rerun"), None)  # fmt: skip
    below = weight_bits is not None and weight_bits >= 8 and q8 is not None and mean < q8[1]
    return {
        "n": doc.get("n"),
        "mean": mean,
        "display": tenth(mean),
        "controls": controls,
        "rerun": rerun,
        "bar": {"control": bar.get("control"), "display": bar_percent},
        "upper": threshold("upper", upper_ids, upper_shown),
        "green": threshold("green", green_ids, green_shown),
        "rerun_engine": _m(doc.get("engine")).get("tool"),
        "policy_cap": policy != EXACT_MATCH,
        "below_own_width": below,
    }


def glyph(petals: Mapping[str, Petal]) -> list[dict[str, object]]:
    """The five petals in drawing order (no field sums them, §8.1)."""
    return [petals[p].tree() for p in PETALS]


# ---------------------------------------------------------------- offline checks (§8.1)


def _all_quotes(tree: object) -> list[Quote]:
    """Every quote of a properties file, wherever it sits."""
    out: list[Quote] = []
    if isinstance(tree, Mapping):
        for k, v in tree.items():
            if k == "quotes" and isinstance(v, list):
                out += [q for q in v if isinstance(q, Mapping)]
            else:
                out += _all_quotes(v)
    elif isinstance(tree, list):
        for v in tree:
            out += _all_quotes(v)
    return out


# §8.2: the exponent t of each 2^-t, 2^(-t) and /2^t in a stated bound
_Q_POWER = re.compile(r"\bq\s*(?:(\^|\*\*)\s*2\b|(\u00b2))?", re.IGNORECASE)


def _q_power_problems(expr: str, terms: Sequence[int], raw: object) -> list[str]:
    """§8.2: the powers of q the file gives each term, against the expression's own terms."""
    written = []
    for part in expr.split("+"):
        exponent, q = _EXPONENT.search(part), _Q_POWER.search(part)
        if exponent:
            t = int(next(g for g in exponent.groups() if g))
            written.append((t, 0 if q is None else 2 if q[1] or q[2] else 1))
    if not isinstance(raw, list):
        return ["the expression has a term in q, and q_powers is missing"] * any(
            p for _, p in written
        )
    if len(raw) != len(terms):
        return [f"q_powers {raw} does not give one power for each of terms {list(terms)}"]
    given = list(zip(terms, raw, strict=True))
    return [f"the term of exponent {t} has q to the power {p}, and q_powers says otherwise"
            for t, p in written if (t, p) not in given]  # fmt: skip


_EXPONENT = re.compile(
    r"2\s*(?:\^|\*\*)\s*[{(]?\s*[-\u2212]\s*(\d+)"
    r"|/\s*2\s*(?:\^|\*\*)\s*[{(]?\s*(\d+)"
    r"|2\s*<sup>\s*[-\u2212]\s*(\d+)\s*</sup>"
)


def properties_problems(  # noqa: PLR0912, PLR0915 (one branch per offline rule of §8.1)
    doc: Mapping[str, object], system_dir: Path, system_pin: str | None
) -> list[str]:
    """What the properties/2 schema cannot check (§8.1): the pin, the directory, the quote
    urls, and that the expression, terms, trusted base and axioms are copied from the quotes."""
    problems: list[str] = []
    upstream = _m(doc.get("upstream"))
    repo, pin = str(upstream.get("repo")), str(upstream.get("commit"))
    if system_pin is not None and pin != system_pin:
        problems.append(f"read at {pin}, system.yaml pins {system_pin}")
    if doc.get("system") != system_dir.name:
        problems.append(f"system {doc.get('system')!r} is not the directory {system_dir.name!r}")
    prefix = f"https://github.com/{repo}/blob/{pin}/"
    quoted = ("petals", "number_format", "level_statement", "verifiers", "notion")
    for q in _all_quotes([doc.get(k) for k in quoted]):
        if not str(q.get("url")).startswith(prefix):
            problems.append(f"quote url {q.get('url')} is not under {prefix}")
    petals = _m(doc.get("petals"))
    bound = _m(_m(petals.get("unforgeable")).get("bound"))
    expr = _v(bound.get("expression"))
    if isinstance(expr, str):
        texts = [str(q.get("text")) for q in _quotes(bound.get("expression"))]
        if not any(expr in t for t in texts):
            problems.append(f"expression {expr!r} is in none of its quotes")
        raw = bound.get("terms")
        terms = [int(t) for t in raw] if isinstance(raw, list) else []
        exps = [int(next(g for g in m if g)) for m in _EXPONENT.findall(expr)]
        if exps and sorted(set(exps)) != sorted(set(terms)):  # §8.2: both ways
            problems.append(f"expression exponents {exps} differ from terms {terms}")
        whole = sorted({int(x) for x in re.findall(r"\d+", expr)})
        if not exps and terms and whole != sorted(set(terms)):  # no 2^-t form: both ways too
            problems.append(f"numbers {whole} in the expression differ from terms {terms}")
        problems += _q_power_problems(expr, terms, bound.get("q_powers"))
    formal = _m(_m(petals.get("machine_checked")).get("formal"))
    url = formal.get("theorem_url")
    if url is not None and not str(url).startswith(prefix):
        problems.append(f"theorem_url {url} is not under {prefix}")
    base = _v(formal.get("trusted_base"))
    base_items = [str(i) for i in base] if isinstance(base, list) else []
    texts = [str(q.get("text")) for q in _quotes(formal.get("trusted_base"))]
    for item in base_items:
        if not any(item in t for t in texts):
            problems.append(f"trusted_base item {item!r} is in none of its quotes")
    axioms = formal.get("axioms")
    for a in axioms if isinstance(axioms, list) else []:
        if str(a) not in base_items:
            problems.append(f"axiom {a!r} is not in trusted_base")
    # a printed fact's words are copied from one of its quotes
    named = _m(doc.get("verifiers"))
    card = _m(formal.get("scope_card"))
    copied = [(f"verifiers.{k}", _m(named.get(k))) for k in ("run", "stated")]
    copied += [(f"scope_card.{r}.bound", _m(_m(card.get(r)).get("bound"))) for r in SCOPE_ROWS]
    copied.append(("bound.after", _m(bound.get("after"))))
    for where, fact in copied:
        words = _v(fact)
        texts = [str(q.get("text")).lower() for q in _quotes(fact)]
        if words and not any(str(words).lower() in t for t in texts):
            problems.append(f"{where} {words!r} is in none of its quotes")
    hiding = _m(_m(petals.get("weights_hidden")).get("hiding"))
    for form in _forms(hiding):
        first = _quotes(form)[:1]
        if not first or str(form.get("item")) not in str(first[0].get("text")):
            problems.append(f"form {form.get('item')!r} is not in its first quote")
    return problems
