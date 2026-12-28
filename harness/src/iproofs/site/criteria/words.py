"""The fixed words the criteria print for stored ids, and how a quote or a number is set."""

import html
import math
import re
from typing import Any

from . import state as S


def e(s: Any) -> str:
    return html.escape(str(s), quote=True)


SCHEME = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*):")


def safe_href(url: Any) -> Any:
    """A link's address from the records: an http(s) URL, a relative path or a fragment. Any
    other scheme (javascript:, data:) stops the build. Browsers drop tabs, newlines and leading
    blanks before they read the scheme, so they are dropped here too before it is read."""
    url = str(url)
    m = SCHEME.match(re.sub(r"[\x00-\x20]", "", url))
    if m and m[1].lower() not in {"http", "https"}:
        raise ValueError(f"the address {url!r} is not http(s), relative or a fragment")
    return url


def curly(text: Any) -> str:
    """Straight double quotes curly: opening at the start or after a space or bracket, closing
    elsewhere."""
    return re.sub(r'(?:^|(?<=[\s(\[{]))"', "“", text).replace('"', "”")


def quoted(text: Any) -> str:
    """A publisher's words as the card stores them: escaped, quotes curly, `code` set as code."""
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", e(curly(str(text))).replace("&quot;", '"'))


KEPT_TIME = "the trial script's wall clock"


# each petal's field term, in the title of its name's link on a system page and under its name on
# the checks page (depths 2 to 4): the plain name for the policy reader, the term for the expert
PETAL_TERM = {
    "unforgeable": "soundness",
    "weights_hidden": "zero knowledge of the weights",
    "faithful_model": "quantization error, in top-token agreement at fresh positions",
    "machine_checked": "machine-checked soundness proof",
    "no_trusted_party": "trusted setup or party",
}


# whom each petal protects (the "Protects" line on the checks page and in an opened criterion)
PETAL_PROTECTS = {
    "unforgeable": "the customer",
    "weights_hidden": "the provider",
    "faithful_model": "the customer",
    "machine_checked": "the customer",
    "no_trusted_party": "the customer",
}


# Machine-checked's scope card: what is machine-checked, for which program (printed, sets no state)
SCOPE_ROW_WORD = {
    "soundness": "Soundness",
    "zero_knowledge": "Zero knowledge",
    "completeness": "Completeness",
}


SCOPE_COL_WORD = {
    "protocol": "Protocol",
    "verifier_run": "The verifier we run",
    "prover_run": "The prover we run",
}


# "tested" is the publisher's word for its own tests ("tested, not proved"), never ours: our runs
# are
# the Completeness line above the card
SCOPE_VALUE_WORD = {
    "machine_checked": "machine-checked",
    "paper": "on paper",
    "tested": "tested by the publisher, not proved",
    "not_stated": "not stated",
    "does_not_apply": "does not apply",
}


# the scope card's bound column head, and the three lines over the card (§8.5): what the
# publisher states and what we test, for the row
SCOPE_BOUND_HEAD = "Bound, as stated"


SCOPE_CARD_HEAD = (
    "What is verified, and for which code, as the publisher states it. It sets no state."
)


SCOPE_CARD_WORD = "scope card"  # with the stated security, behind one disclosure under the line


STATED_SECURITY = "Stated security"


NOTION_HEAD = "Its notion, as the publisher names it"


# Weights hidden: what kind of value a proof leaves visible (only fitted_to_weights sets a step)
VISIBLE_TAG_WORD = {
    "statement_io": "the statement's input or output",
    "shape": "shape",
    "side_channel": "side channel",
    "fitted_to_weights": "depends on the weights",
}


# the head of the visible values not tagged fitted, after those that are: "8 others" (an untagged
# item's quote does not say it is fitted; that does not show it is not, AGENTS.md rule 9)
VISIBLE_OTHERS = "others"


# the kinds, in plain words (§8.3 facts: `side_channel`, `shape`, `statement_io`)
VISIBLE_KINDS = (
    "side channel: seen around a proof, such as time, lengths, failures or volume \u00b7 "
    "shape: the architecture and sizes \u00b7 the statement's input or output: "
    "the prompt, the reply, "
    "served or refused"
)


# Formally verified: what is verified, by `formal.reach` (§8.5); glyph.py's
# _REACH_WORDS holds the same words for the reasons
REACH_LABEL: dict[Any, str] = {
    "verifier_run": "the verifier we run",
    "protocol_and_statement": "the protocol, model included",
    "protocol": "an abstraction of the protocol (the protocol without the model, or "
    "the model without the protocol)",
    "part": "part of the protocol",
    "none": "nothing, as the publisher states",
    "not_stated": "not stated",
}


# what a grade comes from (the board's `sources`), beside the grade
CAME_FROM = {
    "test": "our test",
    "statement": "the publisher's words",
    "statement_reading": "the publisher's words and our reading",
    "build": "the publisher's words and our rebuild",
    "build_reading": "the publisher's words, our rebuild, and our reading",
}


FROM_WORD = "from"


# what full marks need, per petal, in a few words for the opened row ({green}: Fidelity's Met
# threshold)
# Fidelity on a rung with no fidelity record: the threshold is not set yet
NEEDS_NO_BAR = (
    "the original model's next token picked more often than a threshold that our fidelity run on "
    "this model sets (not run yet)"
)
NEEDS_TINY = {
    "unforgeable": "128 bits of security, proved, and shown to apply to our setup",
    "weights_hidden": "weights proved to stay hidden in our setup, said to stay hidden in the "
    "programs we run, and not hinted at by anything visible",
    "faithful_model": "the original model's next token picked more than {green} % of the time",
    "machine_checked": "a machine-checked proof of the verifier we run and of the code that "
    "reads its files, rebuilt by us",
    "no_trusted_party": "nobody to trust, only cryptography, in the publisher's words",
}


# what the system has ends on its first gap with what Met needs, by the item's `need`; an item left
# out shows in the figure itself
BUT = {
    "program": "but for another verifier than the one we run",
    "program_none": "but not said for which verifier",
    "unit": "but not for a whole reply",
    "granularity": "but not shown for each reply",
    "batch": "but not for each reply on its own",
    "batch_size": "but not shown for each reply",
    "adversary": "but not said to hold against any dishonest prover",
    "parameters": "but not said for the settings we run",
    "conditions": "but not shown to apply to our setup",
    "reading": "but on our reading, not all in the publisher's words",
    "zk_run": "but not in our setup",
    "zk_batch": "but not with our {n}-reply batches",
    "programs": "but not said of the programs we run",
    "visible_list": "but with no list of what stays visible",
    "fitted": "but with a visible hint of them",
    "reach_run": "but not of the verifier we run",
    "whole_method": "but not of the whole method",
    "conclusion": "but not about the model's computation",
    "axioms": "but with more than the proof assistant's standard axioms",
    "trusted_base": "but with no full list of what it relies on",
    "input_code": "but not of the code that reads its files",
    "rests_sentence": "but on our reading, not in the publisher's words",
}


# the row's one sentence: the first item missing for Met, in plain words,
# by the item's `need`; GAP_ANY words an item with no sentence of its own
GAP = {
    "none": "Nothing missing.",
    "decide": "To decide: {need}.",
    "repair": "To repair: {need}.",
    "program_proved": "The bound is proved for {stated}, not for the one we run.",
    "program_stated": "The bound is stated for {stated}, not for the one we run.",
    "program_none": "The publisher does not say which verifier the bound is for.",
    "conditions": "The bound is not shown to apply to our setup.",
    "zk_batch": "The weights are proved to stay hidden with one request per proof, not with our "
    "{n}-reply batches.",
    "zk_run": "The weights are proved to stay hidden by the method, not in the setup we run.",
    "above": "We have not shown that the proved model picks the original's next token more than "
    "{value} % of the time, as {to} requires.",
    "reach_stated": "The proof assistant checked {stated}, not the one we run.",
    "reach_none": "No proof assistant has checked the verifier we run.",
    "rests_sentence": "No single sentence from the publisher says that checking rests on "
    "cryptography alone.",
    "no_setup_secret": "The setup made a secret, in a public ceremony.",
    "hide_statement": "We read {docs} and found no claim about hiding the weights.",
    "zk_theorem": "The publisher does not prove that the weights stay hidden.",
    "named_theorem": "We found no machine-checked proof named in the {docs} we read.",
    "basis_conjectured": "The bound rests on a conjecture, not on a proof.",
    "basis": "The documentation we read does not say whether the bound is proved.",
    "exponent": "The bound is under {floor} bits.",
    "reading": "Met needs the publisher's own words {topics}, and today we rely on our reading.",
}


GAP_ANY = "Missing: {need}."


# what full marks need, per petal, in one line, one click down under "Why this grade" ({green}:
# Fidelity's Met threshold)
NEEDS_SHORT = {
    "unforgeable": "a proved bound of 128 bits on a fake reply passing the verifier we run: at "
    "most q \u00d7 2^-128 after q hashes by the attacker, plus at most 2^-100 for any part that "
    "does not grow with q",
    "weights_hidden": "a zero-knowledge theorem for the configuration and batch size we run, a "
    "publisher statement that the compiled programs keep the weights secret, and a published list "
    "of visible values with nothing that depends on the weights",
    "faithful_model": "an average shown above {green} % top-token agreement in a one-at-a-time "
    "fidelity run",
    "machine_checked": "a machine-checked theorem, rebuilt by us, proving that the verifier we "
    "run rejects fake replies",
    "no_trusted_party": "an explicit statement from the publisher that verification needs no "
    "setup secret and no trusted party",
}


# The detailed blocks of a criterion, in order: this system's own facts
PETAL_BLOCK = {
    "needs": "Met needs, in full",
    "has": "What this system has",
    "missing": "Where each item stands today",
    "records": "Our records",
    "terms": "In the field's terms",
    "limits": "Limits stated by the publisher (not graded)",
}


# who acts on an item, one click down where both act ("for the publisher")
WHO = {"publisher": "for the publisher", "us": "for us"}


# the topics our reading covers, per fact: (subject, predicate), so two that share a subject
# read "that the limit holds ... and is ..."
READING_TOPIC = {
    "adversary": ("the bound", "holds against any cheating prover"),
    "parameters": ("the bound", "applies to the settings we run"),
    "unit": ("the bound", "covers a whole reply"),
    "batch": ("the bound", "covers each reply checked individually"),
    "conditions_shown": ("its assumptions", "hold for our setup"),
    "program": ("the bound", "covers the verifier we run"),
    "basis": ("the bound", "is mathematically proved"),
    "stated": ("a proof", "hides the weights"),
    "proof": ("the theorem", "covers the configuration we run"),
    "programs": ("its compiled programs", "keep the weights secret"),
    "visible_listed": ("its list of visible values", "is complete"),
    "verifier_gets_weights": ("the verifier", "never receives the weights"),
    "reach": ("the theorem", "covers the model's computation"),
    "conclusion": ("its conclusion", "is about the model"),
    "rests_on": ("soundness", "rests solely on cryptographic assumptions"),
}


# the opened row's evidence lines, then the heads one click down
EVIDENCE = {
    "quotes": "Publisher's quotes at {pin} ({n})",
    "notes": "Our reading notes ({n})",
    "docs": "Documents checked ({n})",
    "forms": "Zero knowledge, as stated ({n})",
    "visible": "What stays visible ({n})",
    "head": "Evidence",
    "from": "From {src}",
    "points": " ({n} points)",
    "checks_short": "Our {names} check{s}: {state} ↓",
    "rebuild_short": "Our rebuild: exit code {code}",
    "fidelity_short": "Our fidelity run, {n} ↓",
    "fidelity_none": "Our fidelity run on this rung: not run yet ↓",
    "none_short": "no harness test bears on this property",
    "rebuild": "Our rebuild:",
    "outside": "Outside the grade:",
    "used": "This grade uses our reading {this}.",
    "not_used": "This grade does not rely on our reading {this}, though Met still requires "
    "explicit publisher wording there.",
}


# what each petal's tests do, under Evidence
RECORDS = {
    "unforgeable": "in our Model, Prompt, and Reply checks, we hand the verifier proofs with an "
    "altered weight, prompt token, or reply token. {state}",
    "weights_hidden": "in our Verify without weights check, we confirm every verdict ran with no "
    "model files on disk and no GPU visible. {state}",
    "machine_checked": "our Model, Prompt, and Reply checks {state}.",
    "no_trusted_party": "no harness test bears on this property.",
}


RECORD_LINK = "Record ↗"


SCOPE_LINK = "the scope table further down this page ↓"


# what the row proves, on its system page (the Fidelity block's Proved line and the Fidelity
# criterion): the weight bits (the workload record) and the number format (the properties file,
# the publisher's words), one word per recorded value
FORMAT_WORD: dict[Any, str] = {
    "integer": "integer",
    "fixed_point": "fixed-point",
    "floating_point": "floating-point",
}


PROVED_HEAD = "proved"


def sig(v: Any, d: Any = 4) -> str:
    """v at d significant digits, thousands separated."""
    if v == 0:
        return "0"
    places = d - 1 - math.floor(math.log10(abs(v)))
    if places >= 0:
        return f"{v:,.{places}f}"
    return f"{round(v, places):,.0f}"


# ------------------------------------------------------------------ the names of the records' ids
# (web/content/names.yaml, iproofs.site.names), as the criteria print them
def petal_name(pid: str) -> str:
    return S.names().criterion[pid]


def step_word(key: Any) -> str:
    """A step in words: a step id, or ("red", cause), or None for not decided."""
    if isinstance(key, tuple):
        return S.names().step(*key)
    return S.names().step(key, None)


def petal_step(p: Any) -> str:
    """A petal's stored (step, cause) in words."""
    return S.names().step(p["step"], p["cause"])


# an opened row's three lines under its question, in this order
PROTECTS_HEAD, NEEDS_HEAD, HAS_HEAD = "Protects", "Met needs", "Has"


# a stored verifier trial kept outside the counted suite (§4.8): what it
# changes, and what a trial whose every changed call was refused shows, by its change
KEPT_CHANGE = {
    "reply_token": "changing one reply token at every reply position in turn",
    "other_session_commitment": "checking against a commitment from another session "
    "using the same weights",
    "commitment_id": "checking against a commitment ID never recorded by any session",
}
KEPT_MEANS = {
    "other_session_commitment": "Rejecting a modified weights' commitment does not on "
    "its own prove that the verifier distinguishes weights, because it also rejects a "
    "separate commitment generated from the same weights."
}
