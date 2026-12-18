"""A prover's Cost and Fidelity notes as the cards hold them (web/app/src/data/prover.ts: the
`cost` and `fidelity` of prover.json), on a `board/2` file (STANDARD.md §4.2).

Each note is a sentence of `web/content/prover.yaml`, printed where the row's records call for it:
what a figure means under it, the two routes of use, the adapter-reported split (§4.3), what
generates in a phase of its own with the publisher's words linked, and the Fidelity block's notes
against the proofs and for the check (§7.2, §7.4). A note that holds a figure of the record holds
a slot the cards fill from the same record ({tolerance}). No figure is printed or computed here.
"""

import html
import re
from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Any, TypeGuard

from iproofs.site.criteria.cards import to
from iproofs.site.criteria.words import safe_href
from iproofs.site.inputs import config, read_yaml
from iproofs.site.names import Names

PROVER = "web/content/prover.yaml"
Json = dict[str, Any]


@cache
def prover_file(root: Path) -> dict[str, Any]:
    """The notes' sentences (`web/content/prover.yaml`), read once."""
    path = root / PROVER
    if not path.is_file():
        raise config(f"no prover words at {PROVER}")
    return read_yaml(path)


def _has(f: Mapping[str, Any] | None) -> TypeGuard[Mapping[str, Any]]:
    return f is not None and f.get("value") is not None


def _said(text: str) -> str:
    """A note as a line of text: its spaces, a no-break one too, as one."""
    return re.sub(r"\s+", " ", text).strip()


def _rates_drawn(row: Mapping[str, Any], rung: Mapping[str, Any], gpu: str) -> bool | None:
    """§4.2 #10, #11: the two rates the multiple divides, drawn on one axis (True) when both are in
    one unit on one GPU, else as a tile (False); None where the row has no rate pair."""
    proved = row["figures"]["proved_tokens_per_second"]
    base = rung["baseline"] or {}
    served = base.get("served_tokens_per_second")
    if not (_has(proved) and _has(served)):
        return None
    proved_on = " or ".join((row.get("machine") or {}).get("gpu_model") or []) or gpu
    served_on = base.get("gpu") or gpu
    return (proved_on == served_on and proved["unit"] == served["unit"]
            and min(proved["value"], served["value"]) > 0)  # fmt: skip


def _generation(row: Mapping[str, Any], view: Mapping[str, Any]) -> str:
    """§4.3: what generates in a phase of its own, with the publisher's words linked, where the
    row holds a generation part."""
    gen = view["systems"][row["system"]].get("generation")
    if not gen or not _has(row["figures"]["generation_seconds_per_reply"]):
        return ""
    words = html.escape(gen["words"], quote=False)
    quote = html.escape(gen["quote"], quote=False)
    return f'{words} <a data-c="qt"{to(safe_href(gen["url"]))}>“{quote}”</a>'


def _cost(row: Mapping[str, Any], view: Mapping[str, Any], W: Mapping[str, Any], n: Names) -> Json:
    rung = next(r for r in view["rungs"] if r["id"] == row["rung"])
    figs = row["figures"]
    split = row["split"]
    tol = split["tolerance"]
    adapter = split["source"] == "adapter" and tol is not None
    parts = [figs["proving_seconds_per_reply"], figs["generation_seconds_per_reply"]]
    # §4.2 #7, #8 drawn (the one-time work, then a further reply): where both and the mark are
    # stored, in held GPU-seconds
    once_work, mark, total = (figs[k] for k in ("one_time_seconds", "one_time_mark_replies",
                                                "held_seconds_per_reply"))  # fmt: skip
    once = (_has(once_work) and _has(mark) and _has(total)
            and min(once_work["value"], total["value"]) > 0)  # fmt: skip
    split_words = W["adapter_split"].format(tol=f"{(tol or 0) * 100:g}\u00a0%")
    parts_note = ""
    if once and all(_has(f) and f["value"] >= 0 for f in parts) and adapter:
        parts_note = re.sub(r"within [\d.]+ %", "within {tolerance} %", _said(split_words))
    served = (rung["baseline"] or {}).get("seconds_per_reply")
    served_note = (
        n.scope.get(served.get("scope") or "", "") if once and served and _has(served) else ""
    )
    drawn = _rates_drawn(row, rung, W["serving_gpu"])
    tiles: list[Json] = []
    if drawn is False:
        tiles.append({"k": W["head"]["rate"], "note": _said(W["mean"]["rate"])})
    if not once and all(_has(f) for f in parts) and adapter:
        tiles.append({"k": W["head"]["parts"], "note": _said(split_words)})
    tiles += [
        {"k": W["head"][k], "note": _said(W["mean"][k])} for k in ("check-time", "proof-size")
    ]
    return {
        "parts_note": parts_note,
        "served_note": served_note,
        "routes": _said(W["routes"]),
        "tokens_note": _said(W["mean"]["rate"]) if drawn else "",
        "tiles": tiles,
        "summary": W["summary"],
        "generation": _generation(row, view),
    }


def _fidelity(row: Mapping[str, Any], W: Mapping[str, Any]) -> Json:
    tiles: list[Json] = []
    if row.get("fidelity") is not None:  # §7.3: the row was tested against the bar
        tiles.append({"k": W["check_head"], "notes": [_said(W["check_mean"])]})
    return {"tiles": tiles, "summary": W["summary"]}


def prover_words(row: Mapping[str, Any], view: Mapping[str, Any], words: Mapping[str, Any],
                 n: Names) -> Json:  # fmt: skip
    """A row's Cost and Fidelity notes (module docstring); `words` is prover.yaml's."""
    return {"cost": _cost(row, view, words["cost"], n),
            "fidelity": _fidelity(row, words["fidelity"])}  # fmt: skip
