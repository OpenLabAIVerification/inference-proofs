"""The cards' data (`web/app/data/`, web/README.md): the site's view reduced to what a card prints.

`summary` is `ip.json`. Every figure is a value the board stores, copied with its unit, n and
range, or null with its reason, stored and in the site's words for it; nothing is computed here
(AGENTS.md rule 3). Cost is in held GPU-seconds on every row (STANDARD.md §4.6, §12). `as_json` is
how every data file is written: one line of JSON, which the app checks against its schema when it
reads it (web/app/src/data/).
"""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from iproofs.site.criteria import state as criteria_state
from iproofs.site.criteria.cards import criteria_words
from iproofs.site.names import Names
from iproofs.site.notes import prover_file, prover_words

Json = dict[str, Any]

MACHINE = ("gpu_model", "gpus_bound", "cpu_model", "verifier_cpus", "provider")
# a card's figure -> the row figure it copies (§4.2 #1 to #5, #10, #13, #14)
FIGURES = {"total_s": "held_seconds_per_reply",
           "generation_s": "generation_seconds_per_reply",
           "proving_s": "proving_seconds_per_reply", "total_x": "total_multiple",
           "proving_x": "proving_multiple", "tokens_per_s": "proved_tokens_per_second",
           "verify_s": "verify_seconds_per_reply",
           "proof_bytes": "proof_bytes_per_reply"}  # fmt: skip
# the one-time work and its mark (§4.2 #7, #8)
ONCE = {"seconds": "one_time_seconds", "mark_replies": "one_time_mark_replies"}
# device use during prove (§4.2 #12): a card's name -> the row's device figure
DEVICE = {"gpu_util_pct": "gpu_util_mean", "gpu_memory_mib": "gpu_memory_peak",
          "cpu_s_per_reply": "cpu_seconds_per_reply", "cpus_busy": "cpus_busy_mean",
          "host_memory_gib": "host_memory_peak"}  # fmt: skip
# a row's standing (§4.1, §6.1, §9): ranked, passed but missing a figure, a check failed, or none
# failed and one is not decided
PASSED, INCOMPLETE, NOT_PASSED, NOT_PASSED_YET = (
    "Passed", "Incomplete", "Not passed", "Not passed yet")  # fmt: skip


def fig(f: Mapping[str, Any] | None, n: Names) -> Json | None:
    """A board figure as a card holds it: value, unit, n, range; or null with its reason, stored
    (`reason`, the board's null_reason) and in the site's words for it (`why`)."""
    if not f:
        return None
    stats = f.get("stats") or {}
    out = {"v": f.get("value"), "unit": f.get("unit"), "n": f.get("n"), "min": stats.get("min"),
           "max": stats.get("max")}  # fmt: skip
    if f.get("value") is None:
        out["reason"] = f["null_reason"]
        out["why"] = n.null[f["null_reason"]]
    return out


def standing(row: Mapping[str, Any]) -> str:
    """The row's standing in words: Passed with a position; Incomplete when it passed and lacks a
    required figure (§4.1); Not passed when a check failed; Not passed yet when none failed and
    one is not decided (§6.1)."""
    if row["passed"]:
        return INCOMPLETE if row["incomplete"] else PASSED
    failed = any(c["state"] == "failed" for c in row["checks"])
    return NOT_PASSED if failed else NOT_PASSED_YET


def system(row: Mapping[str, Any], rung: Mapping[str, Any], view: Mapping[str, Any],
           n: Names) -> Json:  # fmt: skip
    """One row of the board as its card: figures copied from the row, nothing computed."""
    F = row["figures"]
    about = view["systems"][row["system"]]
    precision, machine = row.get("precision") or {}, row.get("machine") or {}
    top = row["top_token"] or {}
    return {
        "id": row["system"], "name": about["name"], "rung": rung["id"], "repo": about.get("repo"),
        "commit": row["commit"], "configuration": row["configuration"],
        "passed": row["passed"], "position": row["position"], "standing": standing(row),
        # §9: the prover's other versions on the rung, a card's links to them
        "newer": row["newer"], "older": row["older"],
        # §4.1: each required figure the row lacks, by its number in §4.2, with why
        "incomplete": row["incomplete"],
        "checks": [{"id": c["id"], "name": n.check[c["id"]], "state": c["state"],
                    "cause": c.get("cause"), "note": c.get("note")} for c in row["checks"]],
        "checks_not_held": [n.check[c["id"]] for c in row["checks"] if c["state"] != "held"],
        "criteria": [{"id": p["id"], "name": n.criterion[p["id"]], "ask": n.ask[p["id"]],
                      "ink": p["state"], "step": p["step"], "grade": n.step(p["step"], p["cause"]),
                      "reason": p.get("reason")} for p in row["glyph"]],
        **{k: fig(F[name], n) for k, name in FIGURES.items()},
        # the profile the row ran on (§4.6)
        "profile": row["profile"],
        "replies_per_proof": (row.get("proving_batch") or {}).get("replies"),
        "once": {**{k: fig(F[name], n) for k, name in ONCE.items()},
                 "setups": row["one_time_setups"]},
        "device": {**{k: fig(row["device"][name], n) for k, name in DEVICE.items()},
                   "cpu_model": row["device"]["cpu_model"]},
        # §4.2 #16, and the bar of the FIDELITY check in the same unit (§7.3)
        "fidelity": {"percent": top.get("percent"), "interval": top.get("percent_interval"),
                     "n": top.get("n"),
                     "bar": ((rung.get("fidelity") or {}).get("bar") or {}).get("percent")},
        "proved_copy": {"id": precision.get("proved"), "words": precision.get("proved_words"),
                        "bits": precision.get("bits"), "scope": precision.get("bits_covers")},
        # §4.2 #19: the publisher's words on soundness at the pin, with their source
        "security": row["security"],
        "sessions": [{"slot": s["slot"], "run_id": s["run_id"], "units": s["units"],
                      "held_s_per_reply": s["held_seconds_per_reply"],
                      "generation_s_per_reply": s["generation_seconds_per_reply"],
                      "total_x": s["total_multiple"],
                      "one_time_s": s["one_time_seconds"]} for s in row["sessions"]],
        "machine": {k: machine.get(k) for k in MACHINE},
    }  # fmt: skip


def model(rung: Mapping[str, Any], view: Mapping[str, Any], n: Names) -> Json:
    """One model of the ladder: what serving a reply takes on it, and its provers' cards."""
    base = rung["baseline"] or {}
    scored = rung.get("top_token") or {}
    return {
        "id": rung["id"], "model": rung["model"], "publisher": rung["publisher"],
        "parameters_total": rung["parameters_total"],
        "parameters_active": rung["parameters_active"],
        "replies_per_session": rung["requests_per_session"],
        "serving": {"seconds": fig(base.get("seconds_per_reply"), n),
                    "tokens_per_s": fig(base.get("served_tokens_per_second"), n),
                    "profile": base.get("profile"),
                    "gpu_model": base.get("gpu_model"), "gpus": base.get("gpus"),
                    "concurrency": base.get("concurrency"), "cause": base.get("cause"),
                    "ladder": [{"concurrency": x["concurrency"],
                                "replies_per_gpu_s": x["rate"]["value"]}
                               for x in base.get("ladder") or []]},
        "fidelity_copies": [{"id": c["id"], "kind": c["kind"], "percent": c.get("percent")}
                            for c in scored.get("controls") or []],
        "systems": [system(row, rung, view, n) for row in rung["rows"]],
    }  # fmt: skip


def summary(view: Mapping[str, Any], n: Names) -> Json:
    """`ip.json`: the view reduced to what the cards print."""
    return {
        "release": view["release"], "request": view["request"], "level": view["level"]["name"],
        "check_names": dict(n.check), "criteria_names": dict(n.criterion),
        "criteria_asks": dict(n.ask), "grades": list(n.grades),
        "rungs": [model(rung, view, n) for rung in view["rungs"]],
        "not_run": [{"id": x["id"], "name": x["name"], "reason": x["reason"]}
                    for x in view["not_run"]],
    }  # fmt: skip


def as_json(value: object) -> str:
    """One line of JSON: a data file the cards load."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str) + "\n"


def provers(root: Path, view: Mapping[str, Any], n: Names) -> Json:
    """`prover.json`: each row's criteria and kept trials (`criteria.cards.criteria_words`) and its
    Cost and Fidelity notes (`notes.prover_words`), by system, in the board's order."""
    criteria_state.setup(view, n)
    words = prover_file(root)
    return {row["system"]: {**criteria_words(row), **prover_words(row, view, words, n)}
            for rung in view["rungs"] for row in rung["rows"]}  # fmt: skip
