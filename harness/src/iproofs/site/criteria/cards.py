"""Build the criteria fields of prover.json from each board row. Only rich-text fields pass
through the cards' markup filter; grades, steps and labels come directly from the record."""

import html
import math
import re
from collections.abc import Mapping
from html.parser import HTMLParser
from typing import Any

from . import petal
from .words import (
    EVIDENCE,
    HAS_HEAD,
    KEPT_CHANGE,
    KEPT_MEANS,
    NEEDS_HEAD,
    PETAL_PROTECTS,
    PROTECTS_HEAD,
    e,
    petal_step,
)

VOID = {"br", "img", "input", "hr", "meta", "link", "wbr", "col"}


KEEP = {
    "p",
    "ul",
    "ol",
    "li",
    "dl",
    "dt",
    "dd",
    "div",
    "span",
    "a",
    "code",
    "sup",
    "sub",
    "table",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
    "h3",
    "h4",
    "h5",
    "details",
    "summary",
    "figure",
    "figcaption",
    "b",
    "i",
    "em",
    "strong",
    "br",
}


DROPPED = ("svg", "button", "caption", "script", "style")


def to(href: str) -> str:
    """A link of the site as the attributes the cards resolve."""
    if href.startswith("http"):
        return f' href="{html.escape(href, quote=True)}" target="_blank" rel="noopener noreferrer"'
    m = re.match(r"^/([a-z-]*)#(.+)$", href)
    if m:
        return f' data-to="{html.escape((m[1] or "model") + "#" + m[2], quote=True)}"'
    if href.startswith("#"):
        return f' data-to="page{html.escape(href, quote=True)}"'
    if href.startswith("/"):
        return f' data-to="{html.escape(href[1:] + "#", quote=True)}"'
    return ""


class _Markup(HTMLParser):
    """Emit the tags and attributes the cards support, omitting hidden subtrees."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.stack: list[tuple[str, bool]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = dict(attrs)
        classes = (attr.get("class") or "").split()
        visible = (
            (not self.stack or self.stack[-1][1]) and tag not in DROPPED and "sr" not in classes
        )
        if tag not in VOID:
            self.stack.append((tag, visible))
        if not visible or tag not in KEEP:
            return
        if tag == "br":
            self.out.append("<br>")
            return
        kept = f' data-c="{html.escape(" ".join(classes), quote=True)}"' if classes else ""
        if tag == "a":
            kept += to(attr.get("href") or "")
        for key in ("colspan", "data-l", "data-h"):
            if value := attr.get(key):
                kept += f' {key}="{html.escape(value, quote=True)}"'
        self.out.append(f"<{tag}{kept}>")

    def handle_endtag(self, tag: str) -> None:
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                for opened, visible in reversed(self.stack[i:]):
                    if visible and opened in KEEP:
                        self.out.append(f"</{opened}>")
                del self.stack[i:]
                return

    def handle_data(self, data: str) -> None:
        if not self.stack or self.stack[-1][1]:
            self.out.append(html.escape(data, quote=False))


def clean(markup: str) -> str:
    parser = _Markup()
    parser.feed(f"<section>{markup}</section>")
    parser.close()
    return re.sub(r"[ \t\r\n]+", " ", "".join(parser.out)).strip()


def sig(x: float, n: int) -> str:
    """x to n significant figures with thousands separators, as the cards print a figure."""
    if not x:
        return f"{0:.{n - 1}f}"
    places = n - 1 - math.floor(math.log10(abs(x)))
    return f"{round(x, places):,.{max(places, 0)}f}"


def sup(expression: str) -> str:
    """A bound as the page builder prints it: 2^-101 as 2<sup>\u2212101</sup>."""
    return re.sub(
        r"\^(-?)(\d+)",
        lambda m: f"<sup>{'\u2212' if m[1] else ''}{m[2]}</sup>",
        html.escape(expression, quote=False),
    )


def slots(text: str, g: Mapping[str, Any], batch: int | None) -> str:
    """A sentence with the figures of its record `g` (a criterion of the view) replaced by slots."""
    facts = g.get("facts") or {}
    exponent = next(
        (i for step in g.get("to_met") or () for i in step["items"] if i.get("need") == "exponent"),
        None,
    )
    if batch is not None:
        text = text.replace(f"{batch}-reply", "{batch}-reply")
    text = re.sub(r"\((\d+) today\)", "({fitted} today)", text)
    if exponent:
        text = text.replace(f"2<sup>\u2212{exponent['floor']}</sup>", "2<sup>\u2212{floor}</sup>")
        text = text.replace(f"{exponent['floor']} bits", "{floor} bits")
    if facts.get("expression"):
        text = text.replace(sup(facts["expression"]), "{bound}")
    if exponent and len(exponent.get("terms") or ()) == 1:
        text = text.replace(f"2<sup>\u2212{exponent['terms'][0]}</sup>", "2<sup>\u2212{term}</sup>")
        text = text.replace(f"{exponent['terms'][0]} bits", "{term} bits")
    text = re.sub(r"We read (\d+) documents", "We read {docs} documents", text)
    text = re.sub(r"the (\d+) documents we read", "the {docs} documents we read", text)
    for key, digits in (("upper", (3, 4)), ("green", (4, 3))):
        if isinstance(facts.get(key), dict) and facts[key].get("value") is not None:
            for n in digits:
                text = text.replace(sig(facts[key]["value"], n) + " ", f"{{{key}}} ")
    if isinstance(facts.get("mean"), int | float):
        text = text.replace(sig(facts["mean"], 4) + " ", "{mean} ")
    return text


def kept(row: Any) -> Any:
    """The words of each trial kept outside the counted suite, by trial id."""
    out = {}
    for t in row.get("trials_kept") or ():
        changes = t.get("changes") or ()
        what = "; ".join(KEPT_CHANGE.get(k, k) for k in changes)
        note = next((KEPT_MEANS[k] for k in changes if k in KEPT_MEANS), None)
        if what:
            out[t["id"]] = {"what": what[:1].upper() + what[1:], **({"note": note} if note else {})}
    return out


def _criterion(
    g: Mapping[str, Any], row: Mapping[str, Any], petals: Mapping[str, Any]
) -> dict[str, Any]:
    def rich(markup: str) -> str:
        return clean(petal.sup(petal.nobreak(markup, row)))

    def phrase(text: str) -> str:
        return slots(rich(e(text)), g, (row.get("proving_batch") or {}).get("replies"))

    labels = (
        (PROTECTS_HEAD, PETAL_PROTECTS[g["id"]]),
        (NEEDS_HEAD, petal.needs_tiny(g)),
        (HAS_HEAD, petal.has_tiny(g, row, petals, petal.has_fidelity_chart(g))),
    )
    return {
        "id": g["id"],
        "for_step": g["step"],
        "for_grade": petal_step(g),
        "sentence": phrase(petal.gap_sentence(g, row, petals)),
        "kv": [{"k": k, "v": phrase(v)} for k, v in labels if v],
        "steps": [[phrase(item) for item in col] for col in petal.step_items(g, row)],
        "extra": "",
        "evidence": rich(petal.evidence_short(g, row, petals)),
        "evidence_label": EVIDENCE["head"],
        "why": rich(petal.in_full(g, row, petals)),
    }


def criteria_words(row: Mapping[str, Any]) -> dict[str, Any]:
    petals = {g["id"]: g for g in row["glyph"]}
    rows = [_criterion(g, row, petals) for g in row["glyph"]]
    scope = petal.scope_details(row)
    foot = {"summary": scope[0], "html": clean(scope[1])} if scope else None
    return {"criteria": {"rows": rows, "foot": foot}, "checks": {"kept": kept(row)}}
