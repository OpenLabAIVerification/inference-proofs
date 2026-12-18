"""SASH's reply mutation for control C1 (STANDARD.md §6.2), apart from the entrypoint so its
digest, which C1 keys on (§11.1), changes only when it changes. Standard library only.

The proof with reply token `position` changed where boundary-grid reads it, and in the field the
proof pairs with it, byte for byte otherwise. The reply is `tok_in` of the last block's layer-0
statement; each of its ids is checked against the argmax the head proved for the position before
(`tok_out` of that block's head, or the last of the previous block's head at position 0)
(U/prover/src/boundary.rs L1148-L1156, L1562-L1601; both pinned to their proofs, compose.rs
L7845-L7857). It decides nothing."""

import json
import re
import shutil
from pathlib import Path


def edit_item(text: str, key: str, index: int, old: int, new: int) -> str:
    """`text` with element `index` of the top-level list `key` changed from old to new, every
    other byte as it was; checked by parsing both."""
    m = re.search(rf'"{re.escape(key)}"\s*:\s*\[', text)
    if m is None:
        raise SystemExit(f"sash: no list {key!r}")
    items = list(re.finditer(r"-?\d+", text[m.end() : text.index("]", m.end())]))
    if not 0 <= index < len(items) or int(items[index].group()) != old:
        raise SystemExit(f"sash: {key}[{index}] is not {old}")
    a, b = m.end() + items[index].start(), m.end() + items[index].end()
    edited = text[:a] + str(new) + text[b:]
    want = json.loads(text)
    want[key][index] = new
    if json.loads(edited) != want:
        raise SystemExit(f"sash: editing {key}[{index}] changed more than that value")
    return edited


def mutate(src: Path, out: Path, position: int, token: int) -> dict[str, list[str]]:
    """`src`'s proof copied to `out` with reply position `position` set to `token`. Returns the
    parts and fields changed."""
    blocks = sorted(int(m.group(1)) for p in src.glob("B*L0.fixed.json")
                    if (m := re.fullmatch(r"B(\d+)L0\.fixed\.json", p.name))
                    and json.loads(p.read_text()).get("tok_in"))  # fmt: skip
    if not blocks:
        raise SystemExit(f"sash: {src} has no statement with tok_in")
    b, t = blocks[-1], position
    reply = f"B{b}L0.fixed.json"
    tok_in = json.loads((src / reply).read_text())["tok_in"]
    if not 0 <= t < len(tok_in):
        raise SystemExit(f"sash: position {t} is outside the reply's {len(tok_in)} tokens")
    old = int(tok_in[t])
    head, at = (f"B{b}head.fixed.json", t - 1) if t > 0 else (f"B{b - 1}head.fixed.json", -1)
    if not (src / head).is_file():
        raise SystemExit(f"sash: {src} has no {head}, which emits reply position {t}")
    tok_out = json.loads((src / head).read_text()).get("tok_out") or []
    at = at % len(tok_out) if tok_out else 0
    if not tok_out or int(tok_out[at]) != old:
        raise SystemExit(f"sash: {head} tok_out[{at}] is not reply position {t}'s id {old}")
    out.mkdir(parents=True, exist_ok=True)
    for p in sorted(src.iterdir()):
        if p.is_file():
            shutil.copyfile(p, out / p.name)
    (out / reply).write_text(edit_item((src / reply).read_text(), "tok_in", t, old, token))
    (out / head).write_text(edit_item((src / head).read_text(), "tok_out", at, old, token))
    return {"parts": [reply, head], "fields": [f"{reply} tok_in[{t}]", f"{head} tok_out[{at}]"]}
