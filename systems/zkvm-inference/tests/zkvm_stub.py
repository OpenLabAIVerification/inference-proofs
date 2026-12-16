#!/usr/bin/env python3
"""A stand-in for zkvm-inference's programs (build B), for CPU tests only.

The adapter runs `zkvm_stub.py <argv...>` when IPROOFS_ZKVM_EXEC names this file. It answers the
argv the adapter builds, as upstream would in shape, not in substance:

- `python3 -m intgpt2.convert ...` writes an "integer file": a header and, for the tensor
  h.0.attn.c_attn.weight of the model, the int8 codes of upstream's quantise_rows over its
  transpose (one scale per row, the largest magnitude over 127, rint with ties to even);
- `tensor model-root W` prints upstream's line `RESULT model_root R=.. sha256=.. ...
  description_sha256=.. sizes=..`, `R` being a stand-in (the SHA-256 of "stub-root" and the file),
  and saves W.r beside the file; `tensor model-request W TOKENS ID P N` writes a request file whose
  reply is a function of the prompt and the weights (token 50256 at reply position 100, and the
  reply goes on);
- `tensor card-prove W REQUEST 28 PROOF CLAIM` refuses a request whose commitment is not the
  file's SHA-256, as upstream's `checked_request` does, and writes a "tensor proof" and a claim of
  `R`, the prompt and the reply; its line says `R_from=saved` when W.r is there and is W's;
- `tensor card-sp1-prove W CLAIM PROOF OUT cuda` writes a "proof": JSON of that claim; like SP1, it
  first writes its executor into TMPDIR;
- `tensor card-session W 28 OUTDIR cuda REQUEST...` does the two above for each request in turn,
  with upstream's lines (crates/tensor-host/src/card.rs, session_cmd): `card_session_setup` once
  (`R_from=saved` when W.r is there and is W's), then for request K `card_prove`, `card_claim`,
  `card_sp1_prove`, and `card_session_request index=K` after OUTDIR/K.proof, K.claim and K.sp1,
  each written under a temporary name and renamed; `card_session` at the end;
- `tensor-v4` is `tensor` (the x86-64-v4 build of the same source);
- `tensor-model-verify` answers with the words of upstream's verifier
  (crates/tensor-model-verifier/src/lib.rs, `Refusal`) on those files: VERIFIED, or REFUSED file,
  claim-root, claim-prompt, claim-reply; exit 2 when the proof file is not there.

Nothing here is a captured upstream output: tests/fixtures/verifier holds the real verifier's.
IPROOFS_ZKVM_STUB_FAIL=prove makes card-sp1-prove, and card-session at its first request's SP1
proof, exit 1; =prove-1 makes card-session exit 1 at request 1's, after request 0's lines;
=public-values makes the session's card_sp1_prove line say `no` (and exit 1, as upstream does).
IPROOFS_ZKVM_STUB_LINES=m34 makes the session print request 0's card_sp1_prove line as M34's
record has it. Any other program exits 99.
"""

import hashlib
import json
import os
import struct
import sys
from pathlib import Path

EOS = 50256
TENSOR = "h.0.attn.c_attn.weight"
DESCRIPTION = "0f71adab7929bf10a3f51a5effdf0f4f54e27629003f5946b3007a0203a0e426"


def arg(argv: list[str], name: str) -> str:
    return argv[argv.index(name) + 1]


def convert(argv: list[str]) -> int:
    model = Path(arg(argv, "--model"))
    with model.open("rb") as f:
        size = int.from_bytes(f.read(8), "little")
        header = json.loads(f.read(size))
        info = header[TENSOR]
        f.seek(8 + size + info["data_offsets"][0])
        rows_in, cols = info["shape"]
        values = struct.unpack(f"<{rows_in * cols}f", f.read(4 * rows_in * cols))
    codes = bytearray()
    for j in range(cols):  # the converter quantises the transpose: row j is column j
        row = [values[i * cols + j] for i in range(rows_in)]
        largest = max(abs(v) for v in row)
        scale = largest / 127.0 if largest > 0 else 1.0
        codes += bytes(max(-127, min(127, round(v / scale))) & 0xFF for v in row)
    out = Path(arg(argv, "--out"))
    out.write_bytes(b"INTGPT2-STUB\n" + bytes(codes))
    Path(arg(argv, "--report")).write_text(json.dumps({"bytes": out.stat().st_size}))
    return 0


def sha(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def root(path: str) -> str:
    return hashlib.sha256(b"stub-root" + Path(path).read_bytes()).hexdigest()


def model_root(argv: list[str]) -> int:
    weights = argv[2]
    Path(weights + ".r").write_text(json.dumps({"R": root(weights), "H": sha(weights)}))
    print("RESULT model_root R={} sha256={} file_bytes={} log_n=20 columns=64 streamed=yes "
          "commit_s=0.001 peak_rss_MB=1.0 save_s=0.001 saved_bytes={} description_sha256={} "
          "sizes=12,768,3072,50257".format(root(weights), sha(weights),
                                           Path(weights).stat().st_size,
                                           Path(weights + ".r").stat().st_size,
                                           DESCRIPTION))  # fmt: skip
    return 0


def model_request(argv: list[str]) -> int:
    weights, tokens, ident, p, n = argv[2], argv[3], argv[4], int(argv[5]), int(argv[6])
    line = next(x for x in Path(tokens).read_text().splitlines()
                if x.split()[:1] == [ident])  # fmt: skip
    prompt = [int(t) for t in line.split()[1 : 1 + p]]
    salt = int(sha(weights)[:6], 16)
    reply = [EOS if k == 100 else (sum(prompt) * 31 + k * 7 + salt) % 50000 for k in range(n)]
    print("# A request: made by the stub of tensor model-request")
    print(f"commitment {sha(weights)}\nsemantics intgpt2-v1")
    print("prompt " + " ".join(map(str, prompt)))
    print("reply " + " ".join(map(str, reply)))
    return 0


def read_request(path: str) -> dict[str, list[str]]:
    fields = {}
    for line in Path(path).read_text().splitlines():
        if line and not line.startswith("#"):
            word, *values = line.split()
            fields[word] = values
    return fields


def card_prove(argv: list[str]) -> int:
    weights, request, piece, proof, claim = argv[2:7]
    q = read_request(request)
    if q["commitment"] != [sha(weights)]:
        print(f"the request's commitment {q['commitment'][0]} is not the weights file's SHA-256 "
              f"{sha(weights)}", file=sys.stderr)  # fmt: skip
        return 1
    saved = Path(weights + ".r")
    r_from = "saved" if saved.is_file() and json.loads(saved.read_text())["R"] == root(weights) \
        else "made"  # fmt: skip
    doc = {"root": root(weights), "prompt": q["prompt"], "reply": q["reply"]}
    Path(claim).write_text(json.dumps(doc))
    Path(proof).write_text(json.dumps({"stub-tensor-proof": doc, "piece": piece}))
    print(f"RESULT card_prove T=1024 piece={piece} table=stub lay=card R_from={r_from} "
          f"description_sha256={DESCRIPTION}")  # fmt: skip
    return 0


def card_sp1_prove(argv: list[str]) -> int:
    weights, claim, proof, out, backend = argv[2:7]
    if os.environ.get("IPROOFS_ZKVM_STUB_FAIL") == "prove":
        print("SP1's prover stopped (stub)", file=sys.stderr)
        return 1
    tmp = Path(os.environ.get("TMPDIR", "/nonexistent"))
    if not tmp.is_dir():  # SP1 writes its native executor here, then runs it
        print(f"stub: TMPDIR {tmp} is not a folder", file=sys.stderr)
        return 96
    (tmp / "sp1-native-runner-bin-stub").write_bytes(b"")
    doc = json.loads(Path(claim).read_text())
    if json.loads(Path(proof).read_text())["stub-tensor-proof"] != doc or doc["root"] != root(
        weights
    ):
        print("stub: the tensor proof is not of this claim and these weights", file=sys.stderr)
        return 97
    Path(out).write_text(json.dumps({"stub-proof": doc}))
    print(f"RESULT card_sp1_client backend={backend} client_s=0.001")
    # upstream's line (crates/tensor-host/src/card.rs L236-L246) ends with yes or no
    print(f"RESULT card_sp1_prove backend={backend} kind=compressed setup_s=0.001 prove_s=0.001 "
          f"proof_bytes={Path(out).stat().st_size} proof_sha256={sha(out)} public_values_bytes=0 "
          "public_values_equal_claim_C_description=yes")  # fmt: skip
    return 0


def card_session(argv: list[str]) -> int:
    weights, piece, outdir, backend, *requests = argv[2:]
    fail = os.environ.get("IPROOFS_ZKVM_STUB_FAIL", "")
    tmp = Path(os.environ.get("TMPDIR", "/nonexistent"))
    if not tmp.is_dir():
        print(f"stub: TMPDIR {tmp} is not a folder", file=sys.stderr)
        return 96
    (tmp / "sp1-native-runner-bin-stub").write_bytes(b"")
    saved = Path(weights + ".r")
    r_from = "saved" if saved.is_file() and json.loads(saved.read_text())["R"] == root(weights) \
        else "made"  # fmt: skip
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    print(f"RESULT card_sp1_client backend={backend} client_s=0.001", flush=True)
    print(f"RESULT card_session_setup backend={backend} requests={len(requests)} piece={piece} "
          f"table=stub states_a_call=8 load_s=0.001 R_values_s=0.001 commit_R_s=0.001 "
          f"client_s=0.001 sp1_setup_s=0.001 setup_s=0.004 R_from={r_from} R={root(weights)}",
          flush=True)  # fmt: skip

    def whole(path: Path, text: str) -> None:
        Path(f"{path}.tmp").write_text(text)
        os.rename(f"{path}.tmp", path)

    for k, request in enumerate(requests):
        q = read_request(request)
        if q["commitment"] != [sha(weights)]:
            print(f"tensor: request {k} ({request}): the request's commitment "
                  f"{q['commitment'][0]} is not the weights file's SHA-256 {sha(weights)}",
                  file=sys.stderr)  # fmt: skip
            return 1
        doc = {"root": root(weights), "prompt": q["prompt"], "reply": q["reply"]}
        whole(out / f"{k}.proof", json.dumps({"stub-tensor-proof": doc, "piece": piece}))
        whole(out / f"{k}.claim", json.dumps(doc))
        print(f"RESULT card_prove T=1024 piece={piece} table=stub lay=card commit_R_s=0.000 "
              f"R_from={r_from} description_sha256={DESCRIPTION}", flush=True)  # fmt: skip
        print(f"RESULT card_claim T=1024 piece={piece} accepted=yes R={root(weights)}", flush=True)
        if fail == "prove" or (fail == "prove-1" and k == 1):
            print(f"tensor: request {k} ({request}): proving: SP1's prover stopped (stub)",
                  file=sys.stderr)  # fmt: skip
            return 1
        whole(out / f"{k}.sp1", json.dumps({"stub-proof": doc}))
        sp1 = out / f"{k}.sp1"
        equal = "no" if fail == "public-values" else "yes"
        line = (
            f"RESULT card_sp1_prove backend={backend} kind=compressed setup_s=0.000 "
            f"prove_s=0.001 proof_bytes={sp1.stat().st_size} proof_sha256={sha(str(sp1))} "
            f"public_values_bytes=0 public_values_equal_claim_C_description={equal}"
        )
        if os.environ.get("IPROOFS_ZKVM_STUB_LINES") == "m34" and k == 0:
            line = M34_SP1_PROVE
        print(line, flush=True)
        if equal == "no":
            print(f"tensor: request {k} ({request}): the public values are not the claim, C and "
                  "the description's SHA-256", file=sys.stderr)  # fmt: skip
            return 1
        print(f"RESULT card_session_request index={k} request={request} tensor_s=0.002 "
              f"sp1_s=0.001 seconds=0.003 proof={out / f'{k}.proof'} claim={out / f'{k}.claim'} "
              f"sp1_proof={sp1}", flush=True)  # fmt: skip
    print(f"RESULT card_session backend={backend} requests={len(requests)} setup_s=0.004 "
          f"seconds=0.010")  # fmt: skip
    return 0


# card-sp1-prove's line on one H200, as upstream recorded it in M34 (research/runs/M34-h200.md
# L204 at a9c634a)
M34_SP1_PROVE = (
    "RESULT card_sp1_prove backend=cuda kind=compressed setup_s=12.313 prove_s=27.048 "
    "proof_bytes=1276795 "
    "proof_sha256=492416aac42ec150309a2ee47306c2c95707afb6c44735305910e4758b3ca4c0 "
    "public_values_bytes=4226 public_values_equal_claim_C_description=yes"
)


def verify(argv: list[str]) -> int:
    proof, expected = Path(arg(argv, "--proof")), arg(argv, "--root")
    if not proof.is_file():
        print(f"{proof.name}: No such file or directory (os error 2)", file=sys.stderr)
        return 2
    request = read_request(arg(argv, "--request"))
    print(f"not compared: the request file names the commitment H {request['commitment'][0]} "
          "(stub)")  # fmt: skip
    try:
        claim = json.loads(proof.read_text())["stub-proof"]
    except (ValueError, KeyError):
        print("REFUSED file: not a proof file: (stub)")
        return 1
    if claim["root"] != expected:
        print("REFUSED claim-root: the proof is about another claim: another root R of the weights")
        return 1
    for word in ("prompt", "reply"):
        for k, (a, b) in enumerate(zip(claim[word], request[word], strict=False)):
            if a != b:
                print(f"REFUSED claim-{word}: the proof is about another claim: {word} token {k} "
                      f"is {a}, expected {b}")  # fmt: skip
                return 1
        if len(claim[word]) != len(request[word]):
            print(f"REFUSED claim-{word}: the proof is about another claim: another length")
            return 1
    print("check: (stub)")
    print("VERIFIED")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) >= 3 and argv[1:3] == ["-m", "intgpt2.convert"]:
        return convert(argv)
    name = Path(argv[0]).name
    commands = {"model-root": model_root, "model-request": model_request,
                "card-prove": card_prove, "card-sp1-prove": card_sp1_prove,
                "card-session": card_session}  # fmt: skip
    if name in ("tensor", "tensor-v4") and len(argv) > 1 and argv[1] in commands:
        return commands[argv[1]](argv)
    if name == "tensor-model-verify":
        return verify(argv)
    print(f"stub: no stand-in for {argv}", file=sys.stderr)
    return 99


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
