#!/usr/bin/env python3
"""A stand-in for FlashProve 2's programs at c0b9013, for CPU tests only.

The adapter runs `flashprove_stub.py PYTHON [-I] SCRIPT ARGS...` when IPROOFS_FLASHPROVE_EXEC
names this file. It answers the argv the adapter builds as upstream's programs would in shape, not
in substance: the files each one leaves where the adapter reads them, and the lines it prints
that the adapter parses. U is upstream's tree at the pin.

- `run/convert.py ten CHECKPOINT OUT` writes OUT/stacks and OUT/done, and prints its last line
  `<digest>: no listed files` (U/run/convert.py L152-L163, L234-L235).
- `run/kit.py plan PK --spec fastest --length-keys all --settings DIR` needs KL and DIR a
  conversion (DIR/done) or a provider's PUBLIC/record (settings.json, which setup writes),
  prints `Planning in PK. ...` (U/run/kit.py L150) and writes PK/record.
- `run/lean.py keep PK --own [--index-records DIR]` needs KL and PK/record; `run/lean.py offer
  PK PUBLIC --keep` lays PUBLIC/lean, or with IPROOFS_FLASHPROVE_STUB_FAIL=offer prints
  `Nothing is offered: ...` and exits 2 (U/run/lean.py L944-L948).
- `run/setup.py CHECKPOINT PK SITE --converted TEN --served CHECKPOINT` refuses a call without
  --converted (`Fastest takes --converted.`, U/run/setup.py L1318), makes SITE/public (ids.json,
  kit.txz, keep/), SITE/text (tokenizer.json, chat.json) and SITE/private, prints a step line
  `== NAME: N s, X GiB` for each step and last `Clients pin: MODEL SAFEGUARD VK TEXT`
  (U/run/long/setup.py L704-L709). MODEL is a digest of the checkpoint's files, so other weights
  give another commitment. With IPROOFS_FLASHPROVE_STUB_IDS=root, ids.json names it `root`.
- `run/reply.py SITE ASKED REPLIES` refuses as upstream does (exit 3, `Refused: ...`,
  U/run/reply.py L289-L303) a line whose keys are not prompt, seed, temperature, limit and stops,
  whose prompt does not begin with the start token, whose stops are not the site's or whose limit
  the site does not hold; else writes each line with its `reply`, a function of the site's
  weights and the prompt, notes each reply in SITE/private/written and prints `Replies in
  REPLIES: N` (L327).
- `run/prove.py SITE REQUESTS OUT` refuses a reply run/reply.py did not write and an OUT that
  exists (exit 3, L58-L77), and writes OUT/verifier: keep/ (SITE/public/keep, and with
  IPROOFS_FLASHPROVE_STUB_LINKED set a linked copy's keep/STACK.link, L44-L45), proof, layout,
  room, and receipts, one line per request with its prompt, reply, seed and temperature
  (L43-L51), whose `receipt` binds the site's commitment; then `proved: OUT` (L110). With
  IPROOFS_FLASHPROVE_STUB_FAIL=receipt the last line gets none, `Line N gets no receipt, ...`,
  and it exits 2 (L49, L111).
- `run/kit.py make PK PUBLIC VK` writes VK (PUBLIC/kit.txz's bytes, the key planned from the
  same settings) and notes it made in the cache (XDG_CACHE_HOME, else HOME/.cache: U/check.py
  L68; U/run/lean.py L398-L404), and prints its digest.
- `check.py VK COMMITMENTS FOLDER --requests REQUESTS --text TEXT [--exact]` prints one last line
  that opens with a word of the road (U/client/src/road/main.rs L32) and exits with its code
  (U/check.py L27-L29): `NO VERDICT: ...` 3 when VK or TEXT is not COMMITMENTS', FOLDER lacks a
  file or the verifier's programs (lean/), or the cache has no note that VK was made here
  (U/client/src/road/main.rs L453-L468, unkept.txt "refused"); `NO: ...` 1 when the proof is of
  another model or a request has no receipt that holds; `PASSED (...)` 0 under --exact, else
  `CONSISTENT, too few to judge` 6 (one reply, U/README.md L129).
  IPROOFS_FLASHPROVE_STUB_CHECK="CODE|LINE" prints LINE and exits CODE instead, for the verdict
  of each documented code.

No line here is a captured upstream output: the probe stores those (systems/README.md §7).
Any other program exits 99.
"""

import hashlib
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

START, STOPS, MOST = 200000, [200001, 200007, 200008], 8192
KEYS = ("prompt", "reply", "seed", "temperature")
FAIL = os.environ.get("IPROOFS_FLASHPROVE_STUB_FAIL", "")


def digest(*parts: object) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def tree_digest(folder: Path) -> str:
    """The digest of a folder's files, by relative path and bytes."""
    files = sorted(p for p in folder.rglob("*") if p.is_file())
    return digest(*[[p.relative_to(folder).as_posix(), p.read_bytes().hex()] for p in files])


def option(words: list[str], name: str) -> str | None:
    return words[words.index(name) + 1] if name in words else None


def lines_of(path: Path) -> list[dict[str, Any]]:
    return [json.loads(ln) for ln in path.read_text().splitlines() if ln.strip()]


def need_kl() -> Path:
    kl = Path(os.environ.get("KL", "/nowhere"))
    if not kl.is_dir():
        sys.exit("KL names no folder.")
    return kl


def convert(words: list[str]) -> int:
    kind, checkpoint, out = words
    assert kind == "ten"
    out = Path(out)
    (out / "stacks").mkdir(parents=True, exist_ok=True)
    weights = tree_digest(Path(checkpoint))
    (out / "stacks/0").write_text(weights + "\n")
    print(f"{digest('ten', weights)}: no listed files")
    (out / "done").write_bytes(b"")
    return 0


def cache() -> Path:
    """check.py's cache (U/check.py L68)."""
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "proved-inference"


def kit(words: list[str]) -> int:
    need_kl()
    sub, pk, *rest = words
    if sub == "make":  # PK PUBLIC VK: the key of PK's plan, noted as made here (L170-L180)
        public, vk = map(Path, rest)
        if not Path(pk, "record").exists() or vk.exists():
            sys.exit(f"{pk} is no prover key, or {vk} exists.")
        vk.write_bytes((public / "kit.txz").read_bytes())
        (cache() / "lean/made").mkdir(parents=True, exist_ok=True)
        (cache() / "lean/made" / digest(vk.read_bytes().hex())).touch()
        print(digest(vk.read_bytes().hex()))
        return 0
    settings = option(rest, "--settings")
    if sub != "plan" or option(rest, "--spec") != "fastest" or settings is None:
        sys.exit("plan takes --spec, and --settings with fastest alone.")
    if not (Path(settings, "done").exists() or Path(settings, "settings.json").exists()):
        sys.exit(f"{settings} has no settings.json")
    print(f"Planning in {pk}. It says little for minutes, or with Lean for an hour or more.")
    Path(pk).mkdir(parents=True, exist_ok=True)
    Path(pk, "record").write_text(json.dumps({"spec": "fastest", "rooms": rest}) + "\n")
    return 0


def lean(words: list[str]) -> int:
    need_kl()
    sub, pk, *rest = words
    if not Path(pk, "record").exists():
        sys.exit(f"{pk} has no plan.")
    if sub == "keep":
        name = "kept-index" if "--index-records" in rest else "kept"
        Path(pk, name).write_text("kept\n")
        return 0
    if sub == "offer":
        if FAIL == "offer":
            print("Nothing is offered: the programs aren't listed", file=sys.stderr)
            return 2
        (Path(rest[0]) / "lean").mkdir(exist_ok=True)
        (Path(rest[0]) / "lean/programs.sums").write_text("stub programs\n")
        return 0
    return 99


def setup(words: list[str]) -> int:
    checkpoint, pk, site, *rest = words
    converted = option(rest, "--converted")
    if converted is None:
        sys.exit("Fastest takes --converted.")
    if option(rest, "--served") != checkpoint or not Path(pk, "kept").exists():
        sys.exit("The stub takes --served CHECKPOINT, behind lean.py keep.")
    public, text, private = Path(site, "public"), Path(site, "text"), Path(site, "private")
    for folder in (public / "keep", public / "record", text, private):
        folder.mkdir(parents=True, exist_ok=True)
    (public / "record/settings.json").write_text('{"stub": "fitted settings"}\n')
    weights = Path(converted, "stacks/0").read_text().strip()
    model, safeguard = digest("model", weights), digest("safeguard", weights)
    (private / "weights").write_text(weights + "\n")
    (private / "written").write_text("")
    (public / "kit.txz").write_bytes(b"stub verifier key " + Path(pk, "record").read_bytes())
    (public / "keep/0.jsonl").write_text(json.dumps({"commit": model}) + "\n")
    name = "root" if os.environ.get("IPROOFS_FLASHPROVE_STUB_IDS") == "root" else "weights"
    (public / "ids.json").write_text(json.dumps({name: model, "safeguard": safeguard}) + "\n")
    (text / "tokenizer.json").write_text('{"stub": true}\n')
    (text / "chat.json").write_text(json.dumps({"start": START, "stops": STOPS, "most": MOST}))
    for step in ("text", "model", "packed", "commit"):
        print(f"== {step}: 1 s, 0.1 GiB")
    vk, texts = digest(Path(public, "kit.txz").read_bytes().hex()), tree_digest(text)
    print("Clients pin:", model, safeguard, vk, texts)
    return 0


def written_key(line: dict[str, Any]) -> str:
    return digest("written", *[line[k] for k in KEYS])


def reply(words: list[str]) -> int:
    site, asked, replies = map(Path, words)
    chat = json.loads((site / "text/chat.json").read_text())
    weights = (site / "private/weights").read_text().strip()
    out = []
    for i, line in enumerate(lines_of(asked), 1):
        why = ""
        if set(line) != {"prompt", "seed", "temperature", "limit", "stops"}:
            why = f"line {i} has other keys than prompt, seed, temperature, limit and stops"
        elif line["prompt"][:1] != [chat["start"]]:
            why = f"line {i} doesn't begin with the start token"
        elif line["stops"] != chat["stops"]:
            why = f"line {i} has other stops than the site's"
        elif not 1 <= line["limit"] <= chat["most"] - len(line["prompt"]):
            why = f"line {i} asks for more tokens than the site holds"
        if why:
            sys.stderr.write(f"Refused: {why}.\n")
            return 3
        tokens = [int(digest(weights, line["prompt"], j)[:8], 16) % 199999 + 1
                  for j in range(line["limit"])]  # fmt: skip
        out.append(line | {"reply": tokens})
    replies.write_text("".join(json.dumps(r) + "\n" for r in out))
    with (site / "private/written").open("a") as f:
        f.write("".join(written_key(r) + "\n" for r in out))
    print(f"Replies in {replies}: {len(out)}")
    return 0


def receipt(model: str, line: dict[str, Any]) -> str:
    return digest("receipt", model, *[line[k] for k in KEYS])


def prove(words: list[str]) -> int:
    site, requests, out = map(Path, words)
    if not (site / "public/ids.json").exists() or out.exists():
        sys.stderr.write(f"{site} must be committed, and {out} new.\n")
        return 3
    asked, own = lines_of(requests), (site / "private/written").read_text().split()
    for i, line in enumerate(asked, 1):
        if written_key(line) not in own:
            sys.stderr.write(f"run/reply.py didn't write the reply in line {i}.\n")
            return 3
    ids = json.loads((site / "public/ids.json").read_text())
    model = ids.get("weights") or ids["root"]
    verifier = out / "verifier"
    shutil.copytree(site / "public/keep", verifier / "keep")
    if os.environ.get("IPROOFS_FLASHPROVE_STUB_LINKED"):  # a linked copy's files (L45)
        (verifier / "keep/STACK.link").write_text("stub link\n")
    (verifier / "proof").write_text(json.dumps({"model": model, "count": len(asked)}) + "\n")
    (verifier / "layout").write_text("stub layout\n")
    (verifier / "room").write_text("8k\n")
    kept = asked[:-1] if FAIL == "receipt" else asked
    lines = [{"number": i, **{k: r[k] for k in KEYS}, "score": 0, "receipt": receipt(model, r)}
             for i, r in enumerate(kept)]  # fmt: skip
    (verifier / "receipts").write_text("".join(json.dumps(r) + "\n" for r in lines))
    for i in range(len(kept), len(asked)):
        print(f"Line {i + 1} gets no receipt, since the spec lists no score that holds.")
    print("proved:", out)
    return 2 * (len(kept) < len(asked))


def refusal(folder: Path, requests: Path, model: str) -> str | None:
    """Why the batch's proof does not hold for these requests under this model, if it does not."""
    if json.loads((folder / "proof").read_text())["model"] != model:
        return "the proof isn't of the committed model"
    receipts = lines_of(folder / "receipts")
    for i, line in enumerate(lines_of(requests), 1):
        same = [r for r in receipts if [r[k] for k in KEYS] == [line[k] for k in KEYS]]
        if not same or same[0]["receipt"] != receipt(model, line):
            return f"line {i} has no receipt that holds"
    return None


def no_verdict(vk: Path, pins: dict[str, Any], folder: Path, text: Path) -> str | None:
    if pins.get("vk") != digest(vk.read_bytes().hex()) or pins.get("text") != tree_digest(text):
        return "the key or the texts aren't COMMITMENTS'"
    missing = [n for n in ("proof", "receipts", "keep", "lean") if not (folder / n).exists()]
    if missing:
        return f"FOLDER lacks {missing[0]}"
    if not (cache() / "lean/made" / digest(vk.read_bytes().hex())).exists():  # unkept.txt
        return "this verifier key isn't listed, and wasn't both made and kept by Lean here"
    return None


def check(words: list[str]) -> int:
    if (forced := os.environ.get("IPROOFS_FLASHPROVE_STUB_CHECK")) is not None:
        code, _, line = forced.partition("|")
        print("verifier: a line before the last")
        print(line)
        return int(code)
    vk, commitments, folder = map(Path, words[:3])
    requests, text = Path(str(option(words, "--requests"))), Path(str(option(words, "--text")))
    pins = json.loads(commitments.read_text())
    model = pins.get("model") or pins.get("root")
    if (unchecked := no_verdict(vk, pins, folder, text)) is not None:
        print(f"NO VERDICT: {unchecked}")
        return 3
    if (why := refusal(folder, requests, str(model))) is not None:
        print(f"NO: {why}")
        return 1
    if "--exact" in words:
        print("PASSED (stub: tokens, seed and limit as given)")
        return 0
    print("CONSISTENT, too few to judge")
    return 6


PROGRAMS = {"run/convert.py": convert, "run/kit.py": kit, "run/lean.py": lean,
            "run/setup.py": setup, "run/reply.py": reply, "run/prove.py": prove,
            "check.py": check}  # fmt: skip


def main() -> int:
    words = sys.argv[2:]
    if words[:1] == ["-I"]:
        words = words[1:]
    script, *rest = words
    for name, program in PROGRAMS.items():
        if script.endswith("/" + name):
            return program(rest)
    return 99


if __name__ == "__main__":
    sys.exit(main())
