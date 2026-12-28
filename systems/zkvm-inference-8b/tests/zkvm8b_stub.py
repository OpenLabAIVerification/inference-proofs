#!/usr/bin/env python3
"""A stand-in for zkvm-inference's programs (build B) on Llama 3.1 8B Instruct, for CPU tests only.

The adapter runs `zkvm8b_stub.py <argv...>` when IPROOFS_ZKVM_EXEC names this file. It answers the
argv and the environment the adapter gives, as upstream would in shape, not in substance:

- `python3 -m intgpt2.llama3.convert --model INDEX --config CONFIG --calibration TOKENS --n-ctx N
  --out OUT --report REPORT` reads the shards the index names, the config and the calibration file,
  and writes an "integer file": a header with the semantics `intllama3-v1`, the config's number of
  blocks and N, then, for every matrix of the index in the order of the names, the int8 codes of
  upstream's quantise_rows over its rows as stored (one scale a row, the largest magnitude over 127,
  rint with ties to even, clipped to -127..127: convert/intgpt2/convert.py L27-L32);
- `tensor model-root` and `tensor card-session` read the model's description from the file that
  DESCRIPTION names, or GPT-2 124M's when DESCRIPTION is not set (crates/tensor-host/src/model.rs,
  `description`), and refuse weights of another semantics than the description's. The stub holds
  no description: a file whose `model` line names one of PINNED stands for that description and has
  its SHA-256, any other file its own;
- `tensor model-root W` prints the line `RESULT model_root R=.. sha256=.. ...
  description_sha256=.. sizes=..`, `R` being a stand-in (the SHA-256 of "stub-root" and the file),
  and saves W.r beside the file, with the file's SHA-256 and the description's;
- `tensor model-request W TOKENS ID P N` writes a request file whose reply of N tokens is a function
  of the prompt and the weights (EOS at reply position 100, and the reply goes on);
- `tensor card-session W 28 OUTDIR cuda REQUEST...` refuses the settings CARD_TREES, CARD_WITNESS
  and CARD_MEMORY as upstream refuses them (crates/tensor-host/src/card.rs), and a request whose
  commitment is not the file's SHA-256 or whose semantics are not the file's (model.rs,
  `checked_request`), and prints the lines of card.rs's `session_cmd`: `card_session_setup` once
  (`R_from=saved` when W.r is there, `made` when not; a W.r of another file or description stops
  it), then for request K `card_prove` and `card_claim` after OUTDIR/K.proof and K.claim,
  `card_sp1_prove` after OUTDIR/K.sp1 (the "proof": JSON of R, the semantics, the prompt, the reply
  and the description's SHA-256), and `card_session_request index=K`, each file written under a
  temporary name and renamed; `card_session` at the end. With CARD_SP1=overlap (`overlap_on`),
  request K's SP1 proof is made on a thread beside request K + 1's tensor proof, so K + 1's lines
  come before K's `card_sp1_prove`, and K's `seconds` is the time since the line before it;
  without it, one request after another. Like SP1, the session first writes its executor into
  TMPDIR;
- `tensor-v4` is `tensor` (the x86-64-v4 build of the same source);
- `tensor-model-verify --proof P --request Q --root R [--description D]` refuses with the words of
  upstream's verifier (crates/tensor-model-verifier/src/lib.rs, `Refusal`), in its order: file,
  claim-root, claim-semantics, claim-prompt, claim-reply, description; else VERIFIED. It expects the
  description D names, or GPT-2 124M's without D, and exits 2 when an argument is unknown or missing
  or a file cannot be read.

Nothing here is a captured upstream output: the lines follow the format strings of upstream's
source at the pin, with fewer fields and the stub's own values. IPROOFS_ZKVM_STUB_FAIL=prove makes
the session's first SP1 proof fail (exit 1); =prove-1 its second, after request 0's lines;
=public-values makes request 0's `card_sp1_prove` line say `no` (and exit 1, as upstream does).
IPROOFS_ZKVM_STUB_SECONDS=S makes each tensor proof and each SP1 proof take S seconds. Any other
program exits 99.
"""

import hashlib
import json
import os
import re
import struct
import sys
import threading
import time
from pathlib import Path
from typing import Any

EOS = 128009  # the copy's eos_token_id (upstream's research/runs/M44-instruct-8b.md L38 at the pin)
VOCAB = 128256
MAGIC = b"INTLLAMA3-STUB"
# the SHA-256 of two of upstream's descriptions, as the adapters pin them (each image's build checks
# its file): a description whose `model` line names one has its SHA-256 here
PINNED = {
    "gpt2-124m": "0f71adab7929bf10a3f51a5effdf0f4f54e27629003f5946b3007a0203a0e426",
    "llama-3.1-8b-instruct": "afb0b9454c7316e460bcf6fd5a70f5602abb7badd4462a9380f00100feda986d",
}
GPT2 = ("gpt2-124m", "intgpt2-v1")  # the description `tensor` reads when DESCRIPTION is not set
USAGE = "usage: tensor-model-verify --proof FILE --request FILE --root HEX [--description FILE]"


class Refused(Exception):
    """What upstream's program would print before it exits 1."""


def arg(argv: list[str], name: str) -> str:
    return argv[argv.index(name) + 1]


def sha(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def root(path: str | Path) -> str:
    return hashlib.sha256(b"stub-root" + Path(path).read_bytes()).hexdigest()


def say(line: str) -> None:
    print(line, flush=True)


def whole(path: Path, text: str) -> None:
    """A file written under a temporary name and renamed, as upstream writes the session's files."""
    Path(f"{path}.tmp").write_text(text)
    os.rename(f"{path}.tmp", path)


def words(text: str) -> dict[str, str]:
    """The `word value` lines of a description or a request file; `#` lines are comments."""
    out = {}
    for line in text.splitlines():
        if line.strip() and not line.startswith("#"):
            word, _, rest = line.partition(" ")
            out[word] = rest.strip()
    return out


def digest_of(data: bytes) -> str:
    """A description's SHA-256: PINNED's for a stand-in of one of those, else the file's own."""
    return PINNED.get(words(data.decode()).get("model", ""), hashlib.sha256(data).hexdigest())


def description() -> tuple[str, str]:
    """(SHA-256, semantics) of the description DESCRIPTION names, or GPT-2 124M's."""
    path = os.environ.get("DESCRIPTION")
    if path is None:
        return PINNED[GPT2[0]], GPT2[1]
    try:
        data = Path(path).read_bytes()
    except OSError as e:
        raise Refused(f"{path}: {e.strerror}") from e
    return digest_of(data), words(data.decode()).get("semantics", "")


def header_of(weights: str | Path) -> dict[str, str]:
    """The fields of an integer file's first line, `INTLLAMA3-STUB key=value...`."""
    first = Path(weights).read_bytes().split(b"\n", 1)[0].decode(errors="replace").split()
    if first[:1] != [MAGIC.decode()]:
        raise Refused(f"{weights}: not an integer weights file")
    return dict(field.split("=", 1) for field in first[1:])


def described(weights: str) -> str:
    """The description's SHA-256, once the weights are of its semantics (upstream's `sizes_of`)."""
    digest, semantics = description()
    found = header_of(weights).get("semantics")
    if found != semantics:
        raise Refused(f"{weights}: weights of the semantics {found}, not the description's "
                      f"{semantics}")  # fmt: skip
    return digest


# ------------------------------------------------------------------ the converter


def tensor(path: Path, name: str) -> tuple[str, list[int], bytes]:
    """(dtype, shape, data) of one tensor of a safetensors file."""
    if not path.is_file():
        raise Refused(f"{path}: No such file or directory")
    with path.open("rb") as f:
        size = int.from_bytes(f.read(8), "little")
        header = json.loads(f.read(size))
        if name not in header:
            raise Refused(f"{name}: not in {path.name}")
        start, end = header[name]["data_offsets"]
        f.seek(8 + size + start)
        return str(header[name]["dtype"]), list(header[name]["shape"]), f.read(end - start)


def bf16(bits: int) -> float:
    return float(struct.unpack("<f", struct.pack("<I", bits << 16))[0])


def convert(argv: list[str]) -> int:
    index, config = Path(arg(argv, "--model")), Path(arg(argv, "--config"))
    calibration, n_ctx = Path(arg(argv, "--calibration")), int(arg(argv, "--n-ctx"))
    for path in (index, config, calibration):
        if not path.is_file():
            raise Refused(f"{path}: No such file or directory")
    blocks = int(json.loads(config.read_text())["num_hidden_layers"])
    weight_map: dict[str, str] = json.loads(index.read_text())["weight_map"]
    codes = bytearray()
    for name in sorted(weight_map):
        dtype, shape, data = tensor(index.parent / weight_map[name], name)
        if dtype == "BF16":  # widened as upstream's reader widens it (llama3/floatmodel.py)
            values = [bf16(b) for b in struct.unpack(f"<{len(data) // 2}H", data)]
        elif dtype == "F32":
            values = list(struct.unpack(f"<{len(data) // 4}f", data))
        else:
            raise Refused(f"{name}: dtype {dtype} is not read here")
        if len(shape) != 2:
            continue
        cols = shape[1]
        for i in range(shape[0]):
            row = values[i * cols : (i + 1) * cols]
            largest = max(abs(v) for v in row)
            scale = largest / 127.0 if largest > 0 else 1.0
            codes += bytes(max(-127, min(127, round(v / scale))) & 0xFF for v in row)
    out = Path(arg(argv, "--out"))
    head = f" semantics=intllama3-v1 layers={blocks} n_ctx={n_ctx}\n".encode()
    out.write_bytes(MAGIC + head + bytes(codes))
    Path(arg(argv, "--report")).write_text(json.dumps({"bytes": out.stat().st_size}))
    return 0


# ------------------------------------------------------------------ tensor


def model_root(argv: list[str]) -> int:
    weights = argv[2]
    digest = described(weights)
    saved = Path(weights + ".r")
    saved.write_text(json.dumps({"R": root(weights), "H": sha(weights),
                                 "description_sha256": digest}))  # fmt: skip
    say(f"RESULT model_root R={root(weights)} sha256={sha(weights)} "
        f"file_bytes={Path(weights).stat().st_size} log_n=20 columns=64 streamed=yes "
        f"commit_s=0.001 peak_rss_MB=1.0 save_s=0.001 saved_bytes={saved.stat().st_size} "
        f"description_sha256={digest} sizes=stub")  # fmt: skip
    return 0


def model_request(argv: list[str]) -> int:
    weights, tokens, ident, p, n = argv[2], argv[3], argv[4], int(argv[5]), int(argv[6])
    seq = None
    for text in Path(tokens).read_text().splitlines():
        line = text.strip()
        if line and not line.startswith("#") and line.startswith(ident + " "):
            seq = [int(t) for t in line[len(ident) + 1 :].split(" ")]
            break
    if seq is None:
        raise Refused(f"{tokens}: no sequence {ident}")
    if p == 0 or n == 0 or len(seq) < p:
        raise Refused(f"the sequence has {len(seq)} tokens; asked for a prompt of {p} and a reply "
                      f"of {n}")  # fmt: skip
    prompt = seq[:p]
    salt = int(sha(weights)[:6], 16)
    reply = [EOS if k == 100 else (sum(prompt) * 31 + k * 7 + salt) % 128000 for k in range(n)]
    say("# A request: made by the stub of tensor model-request")
    say(f"commitment {sha(weights)}\nsemantics {header_of(weights)['semantics']}")
    say("prompt " + " ".join(map(str, prompt)))
    say("reply " + " ".join(map(str, reply)))
    return 0


def read_request(path: str) -> dict[str, list[str]]:
    return {word: rest.split() for word, rest in words(Path(path).read_text()).items()}


def settings(blocks: int) -> tuple[str, str]:
    """(CARD_SP1's order, CARD_MEMORY's setting), refused as upstream refuses them (card.rs,
    trees_of, blocks_of, memory_of, memory_fits); CARD_SP1=after is upstream's, not the stub's."""
    trees = os.environ.get("CARD_TREES", "cpu")
    if trees not in ("card", "cpu"):
        raise Refused(f"CARD_TREES={trees}: card or cpu")
    witness = os.environ.get("CARD_WITNESS", "cpu")
    if witness not in ("card", "cpu"):
        raise Refused(f"CARD_WITNESS={witness}: card or cpu")
    memory = os.environ.get("CARD_MEMORY", "off")
    if memory not in ("off", "all"):
        if not re.fullmatch(r"[1-9][0-9]*", memory):
            raise Refused(f"CARD_MEMORY={memory}: off, all or a number of blocks from 1")
        if witness != "card":
            raise Refused(f"CARD_MEMORY={memory} needs CARD_WITNESS=card: the card makes the "
                          "blocks again")  # fmt: skip
        if int(memory) >= blocks:
            raise Refused(f"CARD_MEMORY={memory}: below the model's {blocks} blocks; all holds "
                          "every block")  # fmt: skip
    order = os.environ.get("CARD_SP1", "beside")
    if order not in ("beside", "overlap"):
        raise Refused(f"CARD_SP1={order}: beside or overlap (stub)")
    return order, memory


def card_session(argv: list[str]) -> int:  # noqa: PLR0912, PLR0915 (one session, as upstream's)
    start = time.monotonic()
    weights, piece, outdir, backend, *requests = argv[2:]
    if not requests:
        raise Refused("card-session: no request")
    order, memory = settings(int(header_of(weights)["layers"]))
    digest = described(weights)
    tmp = Path(os.environ.get("TMPDIR", "/nonexistent"))
    if not tmp.is_dir():  # SP1 writes its native executor here, then runs it
        print(f"stub: TMPDIR {tmp} is not a folder", file=sys.stderr)
        return 96
    (tmp / "sp1-native-runner-bin-stub").write_bytes(b"")
    h, r, semantics = sha(weights), root(weights), header_of(weights)["semantics"]
    saved, r_from = Path(weights + ".r"), "made"
    if saved.is_file():
        tree = json.loads(saved.read_text())
        if (tree["H"], tree["description_sha256"]) != (h, digest):
            raise Refused(f"{saved}: a tree of another file or description")
        r_from = "saved"
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    work = float(os.environ.get("IPROOFS_ZKVM_STUB_SECONDS", "0"))
    fail = os.environ.get("IPROOFS_ZKVM_STUB_FAIL", "")
    say(f"RESULT card_sp1_client backend={backend} client_s=0.000")
    setup_s = time.monotonic() - start
    say(f"RESULT card_session_setup backend={backend} requests={len(requests)} piece={piece} "
        f"table=stub states_a_call=8 load_s=0.000 R_values_s=0.000 commit_R_s=0.000 client_s=0.000 "
        f"sp1_setup_s=0.000 setup_s={setup_s:.3f} R_from={r_from} R={r} card_memory={memory} "
        f"sp1={order} hash_s=0.000")  # fmt: skip

    def tensor_one(k: int) -> dict[str, Any]:
        """Request k's tensor proof and claim, and their lines (card.rs, `tensor_one`)."""
        t0, from_unix = time.monotonic(), time.time()
        q = read_request(requests[k])
        if q["commitment"] != [h]:
            raise Refused(f"tensor: request {k} ({requests[k]}): the request's commitment "
                          f"{q['commitment'][0]} is not the weights file's SHA-256 "
                          f"{h}")  # fmt: skip
        if q["semantics"] != [semantics]:
            raise Refused(f"tensor: request {k} ({requests[k]}): the request's semantics "
                          f"identifier {q['semantics'][0]} is not this build's")  # fmt: skip
        time.sleep(work)
        doc = {"root": r, "semantics": semantics, "prompt": q["prompt"], "reply": q["reply"],
               "description_sha256": digest}  # fmt: skip
        whole(out / f"{k}.proof", json.dumps({"stub-tensor-proof": doc, "piece": piece}))
        whole(out / f"{k}.claim", json.dumps(doc))
        seconds = time.monotonic() - t0
        say(f"RESULT card_prove T={len(q['prompt']) + len(q['reply'])} P={len(q['prompt'])} "
            f"R={len(q['reply'])} piece={piece} table=stub lay=card proof_s={seconds:.3f} "
            f"proof_bytes={(out / f'{k}.proof').stat().st_size} "
            f"proof_sha256={sha(out / f'{k}.proof')} "
            f"R_from={r_from} description_sha256={digest}")  # fmt: skip
        say(f"RESULT card_claim T={len(q['prompt']) + len(q['reply'])} piece={piece} "
            f"reply_equal_request=yes reply_tokens={len(q['reply'])} R={r} "
            f"claim_bytes={(out / f'{k}.claim').stat().st_size} "
            f"claim_sha256={sha(out / f'{k}.claim')}")  # fmt: skip
        return {"doc": doc, "seconds": seconds, "started": t0, "start": from_unix,
                "end": time.time()}  # fmt: skip

    def sp1_one(k: int, made: dict[str, Any], into: dict[str, Any]) -> None:
        """Request k's SP1 proof (card.rs, `sp1_one`): into `into`, an `error` when proving stops,
        else its line, which the session's own thread prints, in order."""
        t0, from_unix = time.monotonic(), time.time()
        time.sleep(work)
        if (fail, k) in (("prove", 0), ("prove-1", 1)):
            into["error"] = (f"tensor: request {k} ({requests[k]}): proving: SP1's prover stopped "
                             "(stub)")  # fmt: skip
            return
        sp1 = out / f"{k}.sp1"
        whole(sp1, json.dumps({"stub-proof": made["doc"]}))
        values = json.dumps(made["doc"]).encode()
        equal = "no" if (fail, k) == ("public-values", 0) else "yes"
        seconds = time.monotonic() - t0
        into.update(equal=equal, seconds=seconds, at=time.monotonic(), start=from_unix,
                    end=time.time(),
                    line=(f"RESULT card_sp1_prove backend={backend} kind=compressed setup_s=0.000 "
                          f"prove_s={seconds:.3f} proof_bytes={sp1.stat().st_size} "
                          f"proof_sha256={sha(sp1)} public_values_bytes={len(values)} "
                          f"public_values_equal_claim_C_description={equal} "
                          "public_values_sha256="
                          f"{hashlib.sha256(values).hexdigest()}"))  # fmt: skip

    def done(k: int, made: dict[str, Any], sp1: dict[str, Any], seconds: float) -> int | None:
        """Request k's SP1 line and its line `card_session_request`; an exit code if it stops."""
        if "error" in sp1:
            print(sp1["error"], file=sys.stderr)
            return 1
        say(sp1["line"])
        if sp1["equal"] == "no":
            print(f"tensor: request {k} ({requests[k]}): the public values are not the claim, C "
                  "and the description's SHA-256", file=sys.stderr)  # fmt: skip
            return 1
        say(f"RESULT card_session_request index={k} request={requests[k]} "
            f"tensor_s={made['seconds']:.3f} sp1_s={sp1['seconds']:.3f} seconds={seconds:.3f} "
            f"proof={out / f'{k}.proof'} claim={out / f'{k}.claim'} sp1_proof={out / f'{k}.sp1'} "
            f"tensor_from_unix={made['start']:.3f} tensor_to_unix={made['end']:.3f} "
            f"sp1_from_unix={sp1['start']:.3f} sp1_to_unix={sp1['end']:.3f}")  # fmt: skip
        return None

    if order == "beside":  # a request's two proofs in turn; `seconds` since its tensor proof began
        for k in range(len(requests)):
            made, sp1 = tensor_one(k), {}
            sp1_one(k, made, sp1)
            code = done(k, made, sp1, time.monotonic() - made["started"])
            if code is not None:
                return code
    else:  # overlap_on: request k's SP1 proof beside request k + 1's tensor proof
        last, waiting = time.monotonic(), None
        for k in range(len(requests) + 1):
            sp1: dict[str, Any] = {}
            thread = None
            if waiting is not None:
                thread = threading.Thread(target=sp1_one, args=(*waiting, sp1))
                thread.start()
            made, refused = None, None
            if k < len(requests):
                try:
                    made = tensor_one(k)
                except Refused as e:  # upstream waits for the SP1 proof beside it, then stops
                    refused = e
            if thread is not None and waiting is not None:
                thread.join()
                code = done(*waiting, sp1, sp1.get("at", last) - last)
                if code is not None:
                    return code
                last = sp1["at"]
            if refused is not None:
                raise refused
            waiting = (k, made) if made is not None else None
    say(f"RESULT card_session backend={backend} requests={len(requests)} setup_s={setup_s:.3f} "
        f"seconds={time.monotonic() - start:.3f} sp1={order}")  # fmt: skip
    return 0


# ------------------------------------------------------------------ tensor-model-verify


def cannot_start(why: str) -> int:
    print(why, file=sys.stderr)
    return 2


def refuse(word: str, why: str) -> int:
    print(f"REFUSED {word}: {why}")
    return 1


def verify(argv: list[str]) -> int:  # noqa: PLR0911, PLR0912 (a return a check, as upstream's)
    args, given = argv[1:], {}
    if len(args) % 2:
        return cannot_start(USAGE)
    for i in range(0, len(args), 2):
        name, value = args[i], args[i + 1]
        if name not in ("--proof", "--request", "--root", "--description"):
            return cannot_start(f"unknown argument {name}\n{USAGE}")
        if name in given:
            return cannot_start(f"{name} given twice\n{USAGE}")
        given[name] = value
    if not {"--proof", "--request", "--root"} <= set(given):
        return cannot_start(USAGE)
    expected = given["--root"]
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        return cannot_start("--root: not 64 hexadecimal digits")
    try:
        request = read_request(given["--request"])
        proof = Path(given["--proof"]).read_bytes()
        named = given.get("--description")
        desc = PINNED[GPT2[0]] if named is None else digest_of(Path(named).read_bytes())
    except OSError as e:
        return cannot_start(f"{Path(str(e.filename)).name}: {e.strerror} (os error {e.errno})")
    say(f"stub: expected description sha256 {desc}")
    say(f"stub: not compared: the request file names the commitment H {request['commitment'][0]}")
    try:
        claim = json.loads(proof)["stub-proof"]
    except (ValueError, KeyError, TypeError):
        return refuse("file", "not a proof file: (stub)")
    if claim["root"] != expected:
        return refuse("claim-root", "the proof is about another claim: another root R of the "
                      "weights")  # fmt: skip
    if [claim["semantics"]] != request["semantics"]:
        return refuse("claim-semantics", "the proof is about another claim: another semantics "
                      "identifier")  # fmt: skip
    for word in ("prompt", "reply"):
        found, wanted = claim[word], request[word]
        if len(found) != len(wanted):
            return refuse(f"claim-{word}", f"the proof is about another claim: a {word} of "
                          f"{len(found)} tokens, expected {len(wanted)}")  # fmt: skip
        for k, (a, b) in enumerate(zip(found, wanted, strict=True)):
            if a != b:
                return refuse(f"claim-{word}", f"the proof is about another claim: {word} token "
                              f"{k} is {a}, expected {b}")  # fmt: skip
    if claim["description_sha256"] != desc:
        return refuse("description", "the proof is about another model's description: its "
                      f"SHA-256 is {claim['description_sha256']}, expected {desc}")  # fmt: skip
    say("check: (stub)")
    say("VERIFIED")
    return 0


def main(argv: list[str]) -> int:
    commands = {"model-root": model_root, "model-request": model_request,
                "card-session": card_session}  # fmt: skip
    name = Path(argv[0]).name
    try:
        if argv[1:3] == ["-m", "intgpt2.llama3.convert"]:
            return convert(argv)
        if name in ("tensor", "tensor-v4") and len(argv) > 1 and argv[1] in commands:
            return commands[argv[1]](argv)
        if name == "tensor-model-verify":
            return verify(argv)
    except Refused as e:
        print(e, file=sys.stderr)
        return 1
    print(f"stub: no stand-in for {argv}", file=sys.stderr)
    return 99


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
