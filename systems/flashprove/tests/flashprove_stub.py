#!/usr/bin/env python3
"""A stand-in for FlashProve 2's programs at c0b9013, for CPU tests only.

The adapter runs `flashprove_stub.py PYTHON [-I] SCRIPT ARGS...` when IPROOFS_FLASHPROVE_EXEC
names this file. It answers the argv the adapter builds as upstream's programs would in shape, not
in substance: the files each one leaves where the adapter reads them, and the lines it prints
that the adapter parses. U is upstream's tree at the pin.

- `run/convert.py ten CHECKPOINT OUT` writes what the adapter reads of a conversion: OUT/.own
  (16 random bytes, U/own.py L260-L263), settings.json and layer0.json with o's bits (10, two
  digit planes), layer0/o (the planes of 64 integers, U/functions/ints/convert.py L196-L204: the
  first is 0, the second has its low digit at -128, so a step toward zero moves the third), and
  OUT/done; its last line is the sum over layer*/*, embedding/*, head/* and settings.json, `HEX:
  the listed files of ten` for its own unchanged files, else (or with
  IPROOFS_FLASHPROVE_STUB_UNLISTED set) `HEX: no listed files` (L170-L182, L234-L235).
  `run/convert.py sum OUT` prints that line alone.
- `run/toy.py make OUT --fastest` writes OUT/maverick (config.json with "toy"), OUT/plan/record
  and OUT/guard/question (U/run/toy.py L5-L8).
- `fp index TEXTS... KEYS --from PUBLIC` needs KL, the texts model, constraints and par, and
  refuses a toy's texts without --toy (exit 3, U/run/index.py L123); it writes KEYS/verifier, the
  key planned from these texts with PUBLIC's records (PUBLIC/kit.txz's bytes if the texts are the
  kit's, other bytes if not), notes it made in the cache (U/run/lean.py L398-L404) and prints
  `verifier key: KEYS/verifier DIGEST (not listed)` (U/run/index.py L182-L184).
- `run/kit.py plan PK --spec fastest --length-keys all --settings DIR` needs KL and DIR a
  conversion (DIR/done) or a provider's PUBLIC/record (settings.json, which setup writes),
  prints `Planning in PK. ...` (U/run/kit.py L150) and writes PK/record.
- `run/lean.py keep PK --own [--index-records DIR]` needs KL and PK/record; `run/lean.py offer
  PK PUBLIC --keep` lays PUBLIC/lean, or with IPROOFS_FLASHPROVE_STUB_FAIL=offer prints
  `Nothing is offered: ...` and exits 2 (U/run/lean.py L944-L948).
- `run/setup.py CHECKPOINT PK SITE --converted TEN --served CHECKPOINT` refuses a call without
  --converted (`Fastest takes --converted.`, U/run/setup.py L1318), makes SITE/public (ids.json,
  kit.txz, a packed tar of the key's texts model, constraints and par, keep/), SITE/text
  (tokenizer.json, chat.json) and SITE/private, prints a step line `== NAME: N s, X GiB` for each
  step and last `Clients pin: MODEL SAFEGUARD VK TEXT` (U/run/long/setup.py L704-L709). MODEL is
  the conversion's sum, so other converted files give another commitment. With
  IPROOFS_FLASHPROVE_STUB_IDS=root, ids.json names it `root`. A toy's checkpoint (config.json
  "toy") takes --safeguards and --cards instead (U/run/toy.py L7); its site's start token is 5.
- `run/reply.py SITE ASKED REPLIES` refuses as upstream does (exit 3, `Refused: ...`,
  U/run/reply.py L289-L303) a line whose keys are not prompt, seed, temperature, limit and stops,
  whose prompt does not begin with the start token, whose stops are not the site's or whose limit
  the site does not hold; else writes each line with its `reply`, a function of the site's
  weights and the prompt, notes each reply in SITE/private/written and prints `Replies in
  REPLIES: N` (L327). With IPROOFS_FLASHPROVE_STUB_END=k the reply of line k of each ASKED ends
  early, as the writer ends one at a stop: its first END_AT tokens, then the site's first stop.
- `run/prove.py SITE REQUESTS OUT` refuses a reply run/reply.py did not write and an OUT that
  exists (exit 3, L58-L77), and writes OUT/verifier: keep/ (SITE/public/keep, and with
  IPROOFS_FLASHPROVE_STUB_LINKED set a linked copy's keep/STACK.link, L44-L45), proof, layout,
  room, and receipts, one line per request with its prompt, reply, seed and temperature
  (L43-L51), whose `receipt` binds the site's commitment; then `proved: OUT` (L110). With
  IPROOFS_FLASHPROVE_STUB_FAIL=receipt the last line gets none, `Line N gets no receipt, ...`,
  and it exits 2 (L49, L111). While it proves, it writes the prover's private logs as upstream
  lays them, SITE/private/turn.HEX/start<k>/log (U/run/prove.py L91; U/faults.py L516, L220),
  a card test's alone*/log beside them (L257), with the prover's line texts
  (U/prover/main.cpp L624-L625, L717, L739, L766; U/faults.py L154, L173) and pauses of PAUSE_S
  between them; it prints the trials' and the release's lines (U/faults.py L687; U/run/shift.py
  L302), and erases the turn folder at its exit as upstream does: each file unlinked, then
  zeroed (U/erase.py L43-L50). The proving start sends the known batch, ours and the known
  batch again (U/faults.py L584-L587). IPROOFS_FLASHPROVE_STUB_LOG=walk first runs a new copy's
  walk, two starts of two trials (L770-L787); =short leaves batch 2's line out of the proving
  start's log; =none writes no start log; =total first runs a start whose batch 1, ours, the
  prover drops (U/prover/main.cpp L575), which prints nothing on stdout (U/run/keeps.py
  L49-L74), then proves the batch in a new start of the room's total program, and OUT/verifier
  gets `total` (U/run/hall.py L167, L207-L217; U/run/prove.py L46).
- `check.py VK COMMITMENTS FOLDER --requests REQUESTS --text TEXT [--exact]` prints one last line
  that opens with a word of the road (U/client/src/road/main.rs L32) and exits with its code
  (U/check.py L27-L29): `NO VERDICT: ...` 3 when VK or TEXT is not COMMITMENTS', FOLDER lacks a
  file or the verifier's programs (lean/), or the cache has no note that VK was made here
  (U/client/src/road/main.rs L453-L468, unkept.txt "refused") or VK is a toy's and --toy is not
  given (`NO VERDICT: this key is a toy's, which takes --toy`, U/check.py L501-L502, L611-L613);
  `NO: the proof is about other commitments` 1 when the proof is of another model
  (U/client/src/road/tool.rs L137), `NO: ...` 1 when a request has no receipt that holds;
  `PASSED (...)` 0 under --exact, else
  `CONSISTENT, too few to judge` 6 (one reply, U/README.md L129).
  IPROOFS_FLASHPROVE_STUB_CHECK="CODE|LINE" prints LINE and exits CODE instead, for the verdict
  of each documented code.

No line here is a captured upstream output: the probe stores those (systems/README.md §7).
Any other program exits 99.
"""

import hashlib
import io
import json
import os
import shutil
import sys
import tarfile
import time
from pathlib import Path
from typing import Any

START, STOPS, MOST = 200000, [200001, 200007, 200008], 8192
# the toy's start token (U/run/made_up.py L130-L131); its stops and room are the stub's own
TOY_START, TOY_STOPS, TOY_MOST = 5, [7], 64
O_COUNT = 64  # integers of the stub's layer0/o
END_AT = 2  # tokens of a reply the stub ends early (IPROOFS_FLASHPROVE_STUB_END) before its stop
KEYS = ("prompt", "reply", "seed", "temperature")
FAIL = os.environ.get("IPROOFS_FLASHPROVE_STUB_FAIL", "")
PAUSE_S = 0.05  # between the prover's lines, beyond the adapter's poll of its log (POLL_S)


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


def summed(out: Path) -> str:
    """The last line of run/convert.py: one SHA-256 over its weights' and settings' files."""
    files = sorted(p for pattern in ("layer*/*", "embedding/*", "head/*", "settings.json")
                   for p in out.glob(pattern) if p.is_file() and not p.suffix)  # fmt: skip
    files += [out / "settings.json"]
    lines = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(out)}\n"
                    for p in sorted(set(files)))  # fmt: skip
    found = hashlib.sha256(lines.encode()).hexdigest()
    return f"{found}: " + ("the listed files of ten" if listed(out) else "no listed files")


def o_values(weights: str) -> list[int]:
    """The stub's conversion of layer 0's o for a checkpoint: 0 first, then 128, whose low digit
    is -128, then integers that the checkpoint's digest picks."""
    seed = int(weights[:6], 16)
    return [0, 128] + [(seed + 37 * i) % 900 - 450 for i in range(O_COUNT - 2)]


def listed(out: Path) -> bool:
    """The stub lists every conversion it wrote, unchanged, but with IPROOFS_FLASHPROVE_STUB_
    UNLISTED (U/run/convert.py L36-L41 lists upstream's own)."""
    weights = json.loads((out / "settings.json").read_text())["of"]
    same = (out / "layer0/o").read_bytes() == planes(o_values(weights))
    return same and not os.environ.get("IPROOFS_FLASHPROVE_STUB_UNLISTED")


def planes(values: list[int]) -> bytes:
    """Two digit planes as save() writes them (U/functions/ints/convert.py L196-L204)."""
    low = bytes(v & 0xFF for v in values)
    high = bytes(((v + 128) >> 8) & 0xFF for v in values)
    return low + high


def convert(words: list[str]) -> int:
    kind, *rest = words
    if kind == "sum":
        print(summed(Path(rest[0])))
        return 0
    assert kind == "ten"
    checkpoint, out = Path(rest[0]), Path(rest[1])
    out.mkdir(parents=True, exist_ok=True)
    (out / ".own").write_bytes(os.urandom(16))
    weights = tree_digest(checkpoint)
    (out / "layer0").mkdir(exist_ok=True)
    (out / "layer0/o").write_bytes(planes(o_values(weights)))
    (out / "layer0.json").write_text(json.dumps({"bits": {"o": 10, "down": 10}}))
    (out / "settings.json").write_text(json.dumps({"bits": {"o": 9}, "of": weights}))
    print("layer0")
    print(summed(out))
    (out / "done").write_bytes(b"")
    return 0


def toy(words: list[str]) -> int:
    sub, out, *rest = words
    if sub != "make" or rest != ["--fastest"]:
        return 99
    folder = Path(out)
    (folder / "maverick").mkdir(parents=True)
    (folder / "maverick/config.json").write_text('{"model_type": "llama4", "toy": true}\n')
    (folder / "plan").mkdir()
    (folder / "plan/record").write_text(json.dumps({"spec": "toy", "kl": "KL" in os.environ}))
    (folder / "guard").mkdir()
    (folder / "guard/question").write_text("Code? Yes or No.")
    return 0


def cache() -> Path:
    """check.py's cache (U/check.py L68)."""
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "proved-inference"


def kit(words: list[str]) -> int:
    need_kl()
    sub, pk, *rest = words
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


def packed_kit(texts: dict[str, bytes]) -> bytes:
    """A key packed as setup lays it in SITE/public/kit.txz: a tar.xz of its files, the same
    bytes for the same files (U/run/rooms.py L319-L325)."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:xz") as tar:
        for name, data in sorted(texts.items()):
            member = tarfile.TarInfo(name)
            member.size, member.mode = len(data), 0o644
            tar.addfile(member, io.BytesIO(data))
    return buffer.getvalue()


def key_of(settings: str, toy: bool) -> dict[str, bytes]:
    """The key's texts and its ranges' header: they follow from the spec and the public
    settings, not from the weights (U/run/README.md L140)."""
    kind = "Toy" if toy else "Fastest"
    return {"model": f"model {kind} {{ settings = {settings} }}\n".encode(),
            "constraints": f"constraints Rules for {kind} {{ start_token = 200000 }}\n".encode(),
            "par": f"protocol {kind}8K {{ keys = [to1K, to2K, to4K, to8K] }}\n".encode(),
            "ranges.thin": json.dumps({"toy": toy}, separators=(",", ":")).encode()}  # fmt: skip


def setup(words: list[str]) -> int:
    checkpoint, pk, site, *rest = words
    config = Path(checkpoint, "config.json")
    toy = config.is_file() and "toy" in json.loads(config.read_text())
    converted = option(rest, "--converted")
    if toy and (converted is not None or option(rest, "--safeguards") is None
                or "--cards" not in rest):  # fmt: skip
        sys.exit("The stub takes a toy with --safeguards OUT/guard --cards (U/run/toy.py L7).")
    if not toy and converted is None:
        sys.exit("Fastest takes --converted.")
    if not toy and (option(rest, "--served") != checkpoint or not Path(pk, "kept").exists()):
        sys.exit("The stub takes --served CHECKPOINT, behind lean.py keep.")
    public, text, private = Path(site, "public"), Path(site, "text"), Path(site, "private")
    for folder in (public / "keep", public / "record", text, private):
        folder.mkdir(parents=True, exist_ok=True)
    (public / "record/settings.json").write_text('{"stub": "fitted settings"}\n')
    if toy:
        weights, settings = tree_digest(Path(checkpoint)), "toy"
    else:
        weights = summed(Path(str(converted))).split(":")[0]
        settings = hashlib.sha256(Path(str(converted), "settings.json").read_bytes()).hexdigest()
    model, safeguard = digest("model", weights), digest("safeguard", weights)
    (private / "weights").write_text(weights + "\n")
    (private / "written").write_text("")
    (public / "kit.txz").write_bytes(packed_kit(key_of(settings, toy)))
    (public / "keep/0.jsonl").write_text(json.dumps({"commit": model}) + "\n")
    name = "root" if os.environ.get("IPROOFS_FLASHPROVE_STUB_IDS") == "root" else "weights"
    (public / "ids.json").write_text(json.dumps({name: model, "safeguard": safeguard}) + "\n")
    (text / "tokenizer.json").write_text('{"stub": true}\n')
    start, stops, most = (TOY_START, TOY_STOPS, TOY_MOST) if toy else (START, STOPS, MOST)
    (text / "chat.json").write_text(json.dumps({"start": start, "stops": stops, "most": most}))
    for step in ("text", "model", "packed", "commit"):
        print(f"== {step}: 1 s, 0.1 GiB")
    vk, texts = digest(Path(public, "kit.txz").read_bytes().hex()), tree_digest(text)
    print("Clients pin:", model, safeguard, vk, texts)
    return 0


def unpacked(packed: Path) -> dict[str, bytes]:
    """A packed key's files by name."""
    with tarfile.open(packed, "r:xz") as tar:
        readers = {m.name: tar.extractfile(m) for m in tar.getmembers()}
        return {name: r.read() for name, r in readers.items() if r is not None}


def index(words: list[str]) -> int:
    """`fp index TEXTS... KEYS --from PUBLIC` on CPUs (U/run/index.py L4-L16)."""
    need_kl()
    public = option(words, "--from")
    paths = [w for w in words if not w.startswith("--") and w != public]
    *texts, keys = map(Path, paths)
    named = {p.name: p.read_bytes() for p in texts}
    if public is None or not {"model", "constraints", "par"} <= set(named):
        sys.stderr.write("index takes MODEL CONSTRAINTS PAR KEYS; -h has the options.\n")
        return 3
    if b"model Toy" in named["model"] and "--toy" not in words:
        sys.stderr.write("These parameters are a toy's, which hides and proves nothing. "
                         "It takes --toy.\n")  # fmt: skip
        return 3
    if keys.exists() and any(keys.iterdir()):
        sys.stderr.write(f"{keys} was begun with other texts.\n")
        return 3
    kit = unpacked(Path(public, "kit.txz"))
    made = kit if all(kit.get(n) == x for n, x in named.items()) else {**kit, **named}
    keys.mkdir(parents=True, exist_ok=True)
    print(f"Deriving in {keys}/derived.")
    (keys / "verifier").write_bytes(packed_kit(made))
    vk = digest((keys / "verifier").read_bytes().hex())
    (cache() / "lean/made").mkdir(parents=True, exist_ok=True)
    (cache() / "lean/made" / vk).touch()
    print(f"commit key and prover key: {keys}/prover")
    print("verifier key:", keys / "verifier", vk, "(not listed)")
    return 0


def written_key(line: dict[str, Any]) -> str:
    return digest("written", *[line[k] for k in KEYS])


def reply(words: list[str]) -> int:
    site, asked, replies = map(Path, words)
    chat = json.loads((site / "text/chat.json").read_text())
    weights = (site / "private/weights").read_text().strip()
    end = os.environ.get("IPROOFS_FLASHPROVE_STUB_END")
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
        if end == str(i):  # the writer ends a reply at a stop (U/writer/README.md L8)
            tokens = [*tokens[:END_AT], chat["stops"][0]]
        out.append(line | {"reply": tokens})
    replies.write_text("".join(json.dumps(r) + "\n" for r in out))
    with (site / "private/written").open("a") as f:
        f.write("".join(written_key(r) + "\n" for r in out))
    print(f"Replies in {replies}: {len(out)}")
    return 0


def receipt(model: str, line: dict[str, Any]) -> str:
    return digest("receipt", model, *[line[k] for k in KEYS])


def batch_line(n: int) -> str:
    return (f"batch {n}: {1000 + n:.3f} ms, 1000 bytes (0.5 ms after the last line; the cards' "
            "threads lost their CPUs for 0.0 ms)")  # fmt: skip


def log_start(work: Path, k: int, runs: int, *, last: bool = True) -> None:
    """One start of the prover, which proves `runs` batches: its log, as the wrapper and the
    prover write it, line by line, PAUSE_S for its load and for its batch 1. `last` false leaves
    the last batch's line out."""
    (folder := work / f"start{k}").mkdir(mode=0o700)
    (folder / "log").touch(0o600)
    with (folder / "log").open("a", buffering=1) as log:
        log.write(f"began {time.time()}\n")
        time.sleep(PAUSE_S)
        log.write("loaded in 75.0 s, 12.00 GB are left\nspare CPUs: 3,7\n")
        for n in range(runs):
            if n == 1:
                log.write("all is pinned after 76.5 s\n")
                time.sleep(PAUSE_S)
            if n:
                log.write(f"wrote {folder}/{n - 1}/proof\n")
            if last or n < runs - 1:
                log.write(batch_line(n) + "\n")
        log.write(f"wrote {folder}/{runs - 1}/proof\nthe last proof took 2.5 ms more to write\n")
        log.write("stderr: not all wiped\n")
        log.write(f"\nended {time.time()} 0\n")


def erase(folder: Path) -> None:
    """U/erase.py L43-L50: each file unlinked, then its bytes overwritten with zeros, so a
    reader that holds it open reads zeros; then the folders."""
    for path in sorted(folder.rglob("*"), reverse=True):
        if path.is_dir():
            path.rmdir()
            continue
        size = path.stat().st_size
        with open(os.open(path, os.O_WRONLY), "wb") as file:
            path.unlink()
            file.write(bytes(size))
    folder.rmdir()


def prover_starts(site: Path) -> Path:
    """The starts of one call, as the log sets them out (IPROOFS_FLASHPROVE_STUB_LOG), and
    their stdout lines. Returns the turn folder."""
    kind = os.environ.get("IPROOFS_FLASHPROVE_STUB_LOG", "")
    (work := site / "private" / f"turn.{os.urandom(4).hex()}").mkdir(mode=0o700)
    (alone := work / "alone1x2y3z").mkdir(mode=0o700)  # the card test (U/faults.py L257)
    (alone / "log").write_text(f"began {time.time()}\n{batch_line(0)}\n\nended {time.time()} 0\n")
    walked = {"walk": 2, "total": 1}.get(kind, 0)
    for k in range(walked):
        log_start(work, k, 2)
        for n in range(2 if kind == "walk" else 1):  # the dropped batch prints nothing
            print(f"{work}/start{k}/{n}: a trial gave the expected proof", flush=True)
    if kind != "none":
        log_start(work, walked, 3, last=kind != "short")
    print(f"{work}/start{walked}/0: a trial gave the expected proof", flush=True)
    print(f"{work}/start{walked}/1 is released: YES: stub", flush=True)
    print(f"{work}/start{walked}/2: a trial gave the expected proof", flush=True)
    return work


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
    work = prover_starts(site)
    ids = json.loads((site / "public/ids.json").read_text())
    model = ids.get("weights") or ids["root"]
    verifier = out / "verifier"
    shutil.copytree(site / "public/keep", verifier / "keep")
    if os.environ.get("IPROOFS_FLASHPROVE_STUB_LINKED"):  # a linked copy's files (L45)
        (verifier / "keep/STACK.link").write_text("stub link\n")
    (verifier / "proof").write_text(json.dumps({"model": model, "count": len(asked)}) + "\n")
    (verifier / "layout").write_text("stub layout\n")
    (verifier / "room").write_text("8k\n")
    if os.environ.get("IPROOFS_FLASHPROVE_STUB_LOG") == "total":
        (verifier / "total").touch()
    kept = asked[:-1] if FAIL == "receipt" else asked
    lines = [{"number": i, **{k: r[k] for k in KEYS}, "score": 0, "receipt": receipt(model, r)}
             for i, r in enumerate(kept)]  # fmt: skip
    (verifier / "receipts").write_text("".join(json.dumps(r) + "\n" for r in lines))
    for i in range(len(kept), len(asked)):
        print(f"Line {i + 1} gets no receipt, since the spec lists no score that holds.")
    time.sleep(PAUSE_S)
    erase(work)
    print("proved:", out)
    return 2 * (len(kept) < len(asked))


def refusal(folder: Path, requests: Path, model: str) -> str | None:
    """Why the batch's proof does not hold for these requests under this model, if it does not."""
    if json.loads((folder / "proof").read_text())["model"] != model:
        return "the proof is about other commitments"  # U/client/src/road/tool.rs L137
    receipts = lines_of(folder / "receipts")
    for i, line in enumerate(lines_of(requests), 1):
        same = [r for r in receipts if [r[k] for k in KEYS] == [line[k] for k in KEYS]]
        if not same or same[0]["receipt"] != receipt(model, line):
            return f"line {i} has no receipt that holds"
    return None


def no_verdict(vk: Path, pins: dict[str, Any], folder: Path, text: Path,
               toy: bool) -> str | None:  # fmt: skip
    if b'"toy":true' in unpacked(vk).get("ranges.thin", b"") and not toy:  # U/check.py L501
        return "this key is a toy's, which takes --toy"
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
    if (unchecked := no_verdict(vk, pins, folder, text, "--toy" in words)) is not None:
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


def index_of_fp(words: list[str]) -> int:
    """./fp's commands that the adapter calls: index alone (U/fp L286-L289)."""
    return index(words[1:]) if words[:1] == ["index"] else 99


def build(words: list[str]) -> int:
    """`sh build.sh proved`: fv built for this host's class (U/build.sh L56-L58)."""
    return 0 if words == ["proved"] else 1


PROGRAMS = {"build.sh": build, "run/convert.py": convert, "run/kit.py": kit, "run/lean.py": lean,
            "run/setup.py": setup, "run/reply.py": reply, "run/prove.py": prove,
            "run/toy.py": toy, "fp": index_of_fp, "check.py": check}  # fmt: skip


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
