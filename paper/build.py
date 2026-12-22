#!/usr/bin/env python3
"""Write the methodology paper: its figures from the site's data, its .tex and .pdf from its .md.

    python3 paper/build.py            # needs pandoc and tectonic (TECTONIC names its path)
    python3 paper/build.py --figures  # the figures in the .md alone, no TeX

Every figure of the board stands in the .md between `<!-- board:NAME -->` and `<!-- /board -->`,
written here from web/app/data/ip.json and web/content/facts.json: none is typed. They print as a
page's do: decimals to four significant digits, the integer part whole (STANDARD.md §12).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from math import floor, log10
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
NAME = "inference-proofs-methodology"
DASHES = r"\-\-"  # two hyphens that stay two
TIMES = "\N{MULTIPLICATION SIGN}"
IP = json.loads((ROOT / "web/app/data/ip.json").read_text())
FACTS = json.loads((ROOT / "web/content/facts.json").read_text())["rows"]
# each prover once, at its current version (STANDARD.md §9)
ROWS = [(r, s) for r in IP["rungs"] for s in r["systems"] if s["newer"] is None]
SHORT = {"llama-4-maverick": "Llama 4 Maverick", "llama-3.1-8b": "Llama 3.1 8B", "gpt-2": "GPT-2"}


def sig(v: float, n: int = 4) -> str:
    if v == 0:
        return "0"
    places = max(n - 1 - floor(log10(abs(v))), 0)
    r = round(v, places)
    if r and floor(log10(abs(r))) > floor(log10(abs(v))):
        places -= 1
    return f"{r:,.{max(places, 0)}f}"


def ranged(q: dict, scale: float = 1.0) -> str:
    v = sig(q["v"] * scale)
    return v if q["min"] is None else f"{v} ({sig(q['min'] * scale)} to {sig(q['max'] * scale)})"


def table(head: list[str], widths: list[int], rows: list[list[str]]) -> str:
    """A pipe table; the dashes give pandoc the columns' relative widths."""
    lines = [head, ["-" * w for w in widths], *rows]
    return "\n".join(
        "| " + " | ".join(c.replace("|", "\\|") for c in line) + " |" for line in lines
    )


def who(r: dict, s: dict) -> list[str]:
    return [s["name"], SHORT[r["id"]]]


def headline() -> str:
    said = [
        f"{sig(s['proving_x']['v'])} times for {s['name']} on {SHORT[r['id']]}" for r, s in ROWS
    ]
    return (
        f"On the {IP['release']['id']} board, with data through {IP['release']['date']}, "
        f"{len(ROWS)} provers run on {len(IP['rungs'])} models. "
        f"Proving one reply costs, as a multiple of serving it: {', '.join(said[:-1])}, "
        f"and {said[-1]}. Figures on different models are not compared."
    )


def cost() -> str:
    rows = [
        [
            *who(r, s),
            str(s["position"] or "none"),
            f"{ranged(s['proving_x'])} {TIMES}",
            f"{ranged(s['total_x'])} {TIMES}",
        ]
        for r, s in ROWS
    ]
    head = [
        "Prover",
        "Model",
        "Position on the model",
        "Proving vs serving",
        "Generating and proving vs serving",
    ]
    return table(head, [16, 16, 11, 28, 29], rows)


def seconds() -> str:
    rows = [
        [
            s["name"],
            sig(r["serving"]["seconds"]["v"]),
            ranged(s["generation_s"]),
            ranged(s["proving_s"]),
            ranged(s["once"]["seconds"]),
            f"{s['once']['mark_replies']['v']:,}",
        ]
        for r, s in ROWS
    ]
    head = [
        "Prover",
        "Serving a reply",
        "Generating a reply",
        "Proving a reply",
        "One-time work",
        "Replies until one-time work is 5 %",
    ]
    return table(head, [15, 11, 20, 20, 21, 13], rows)


def check() -> str:
    rows = [
        [
            s["name"],
            ranged(s["proof_bytes"], 1e-6),
            ranged(s["verify_s"]),
            str(s["replies_per_proof"]),
            f"{s['sessions'][0]['units']} {TIMES} H200",
        ]
        for _, s in ROWS
    ]
    head = [
        "Prover",
        "Proof size a reply, MB",
        "Verify time a reply, s",
        "Replies per proof",
        "Held to prove",
    ]
    return table(head, [17, 28, 28, 13, 14], rows)


def fidelity() -> str:
    rows = []
    for r, s in ROWS:
        copy = {c["id"]: c["percent"] for c in r["fidelity_copies"]}
        f = s["fidelity"]
        low, high = f["interval"]
        cells = [copy["reference-2"], copy["q8_0"], copy["q4_k_m"], f["bar"]]
        rows.append(
            [
                s["name"],
                f"{f['percent']:.1f} ({low:.1f} to {high:.1f})",
                str(f["n"]),
                *(f"{x:.1f}" for x in cells),
            ]
        )
    head = [
        "Prover",
        "Token match, %",
        "Replies",
        "Original run again",
        "8-bit copy",
        "4-bit copy",
        "Pass bar",
    ]
    return table(head, [16, 24, 10, 14, 12, 12, 12], rows)


def grades() -> str:
    names = list(IP["criteria_names"].values())
    rows = [
        [s["name"], *(next(c["grade"] for c in s["criteria"] if c["name"] == n) for n in names)]
        for _, s in ROWS
    ]
    return table(["Prover", *names], [18, 14, 17, 14, 18, 19], rows)


def reasons() -> str:
    out = []
    for r, s in ROWS:
        out.append(f"**{s['name']}** on {SHORT[r['id']]}:\n")
        out += [
            f"- {c['name']}, {c['grade']}: {c['reason'].replace('--', DASHES)}."
            for c in s["criteria"]
        ]
        out.append("")
    return "\n".join(out).rstrip()


def census() -> str:
    order = [
        "another kind of check",
        "a different statement",
        "no public verifier",
        "licence",
        "no configuration at the request",
        "not yet run",
    ]
    rest = sorted(IP["not_run"], key=lambda n: (order.index(n["reason"]), n["name"].lower()))
    rows = []
    for n in rest:
        src = FACTS[n["id"]]["reason_source"]
        rows.append([f"[{n['name']}]({src['url']})", n["reason"], src["words"]])
    return table(["System", "Reason", "What its documents say, or lack"], [18, 22, 60], rows)


def pins() -> str:
    rows = [
        [*who(r, s), f"[`{s['commit'][:12]}`](https://github.com/{s['repo']}/tree/{s['commit']})"]
        for r, s in ROWS
    ]
    return table(["Prover", "Model", "Upstream commit"], [30, 30, 40], rows)


BLOCKS = {
    f.__name__: f for f in (headline, cost, seconds, check, fidelity, grades, reasons, census, pins)
}


def fill(text: str) -> str:
    seen = set()

    def one(m: re.Match[str]) -> str:
        seen.add(m[1])
        return f"<!-- board:{m[1]} -->\n\n{BLOCKS[m[1]]()}\n\n<!-- /board -->"

    text = re.sub(r"<!-- board:(\w+) -->.*?<!-- /board -->", one, text, flags=re.S)
    if seen != set(BLOCKS):
        sys.exit(f"blocks not in the paper: {sorted(set(BLOCKS) - seen)}")
    return text


def main() -> None:
    md = HERE / f"{NAME}.md"
    md.write_text(fill(md.read_text()))
    if "--figures" in sys.argv:
        return
    tex = HERE / f"{NAME}.tex"
    reader = "markdown-superscript-subscript-tex_math_dollars-raw_tex-implicit_figures"
    cmd = ["pandoc", "-f", reader, "-s", "--toc", "--toc-depth=1", "--shift-heading-level-by=-1"]
    cmd += ["-H", str(HERE / "head.tex"), "-V", "documentclass=article", "-V", "fontsize=11pt"]
    cmd += [
        "-V",
        "geometry:margin=1in",
        "-V",
        "colorlinks=true",
        "-V",
        "linkcolor=blue",
        "-V",
        "urlcolor=blue",
    ]
    subprocess.run([*cmd, str(md), "-o", str(tex)], check=True)
    subprocess.run(
        [os.environ.get("TECTONIC", "tectonic"), "--outdir", str(HERE), str(tex)], check=True
    )


if __name__ == "__main__":
    main()
