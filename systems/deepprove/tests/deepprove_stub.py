#!/usr/bin/env python3
"""A stand-in for DeepProve's two programs at the pin, for CPU tests only.

The adapter runs `deepprove_stub.py <argv...>` when IPROOFS_DEEPPROVE_EXEC names this file.
Nothing here is a captured upstream output; the layouts are the ones README.md §Proof file reads
from the source, and the messages are upstream's own strings.

- `deep-prove-worker setup` writes `<out>.pk` and `<out>.vk`, each leading with the setup
  identity (model file name and SHA-256 of model and config, capacity, seed, ceremony name and
  digest); it refuses a call without `--srs-ceremony-digest`.
- `deep-prove-worker --tensor-store temporary one-shot --params P --ignore-eos` writes one
  `llm-proof-<n>.bin`: magic, head, opaque proof bytes, IO, max_context, ignore_eos, the pk's
  setup identity, no key. It tokenizes byte by byte (ids 0 to 255 are GPT-2's single-byte
  tokens) and refuses a model whose digest is not the pk's, as upstream's check does.
- Both worker calls append to CubeCL's autotune cache where the CUDA build puts it with no
  Cargo.toml above the working directory: `target/autotune/...` under that directory.
- `deep-prove-cli verify` checks what upstream checks, in its order, and prints its strings. Its
  "proof" is a SHA-256 of the setup identity and the IO bytes, so a changed IO element fails the
  stand-in of the cryptographic check.

Knobs: IPROOFS_DEEPPROVE_STUB_DROP=1 drops the first prompt token from `tokens` (a tokenizer
that does not give the request's ids back); IPROOFS_DEEPPROVE_STUB_FIELD=<name> writes one field
other than asked (FIELDS); IPROOFS_DEEPPROVE_STUB_PANIC=1 makes verify panic (exit 101). Any
other program exits 99.
"""

import hashlib
import itertools
import os
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

MAGIC, VK_MAGIC, PK_MAGIC = b"DPLLMPF3", b"ZKMLVK04", b"ZKMLPK05"
CURVE = b"\x00"  # BN254, the byte after each magic
FILLER = bytes(range(256)) * 4  # with a 32-byte tag, stands in for zkml's Proof
FIELDS = ("max_context", "ignore_eos", "verifier", "trailing", "short", "capacity", "seed",
          "srs", "model")  # fmt: skip


class Undecodable(Exception):
    pass


def byte_ids() -> dict[int, int]:
    """byte -> GPT-2 id of its single-byte token (the bytes_to_unicode order)."""
    bs = [*range(0x21, 0x7F), *range(0xA1, 0xAD), *range(0xAE, 0x100)]
    bs += [b for b in range(256) if b not in bs]
    return {b: i for i, b in enumerate(bs)}


# ------------------------------------------------------------------ bincode, both ways


def varint(v: int) -> bytes:
    if v < 251:
        return bytes([v])
    for tag, width in ((251, 2), (252, 4), (253, 8)):
        if v < 1 << (8 * width):
            return bytes([tag]) + v.to_bytes(width, "little")
    raise ValueError(v)


def string(s: str) -> bytes:
    raw = s.encode()
    return varint(len(raw)) + raw


def element(v: int) -> bytes:
    return b"\x20" + v.to_bytes(32, "little")


def tensor(data: list[int], unpadded: int) -> bytes:
    return (varint(len(data)) + b"".join(element(v) for v in data) + varint(1) + varint(len(data))
            + varint(1) + varint(unpadded))  # fmt: skip


def split_map(m: dict[int, list[list[int]]] | None) -> bytes:
    if m is None:
        return b"\x00"
    out = b"\x01" + varint(len(m))
    for key, tensors in m.items():
        out += varint(key) + varint(len(tensors)) + b"".join(tensor(t, len(t)) for t in tensors)
    return out


def setup_id(s: dict[str, Any]) -> bytes:
    """SetupId as bincode: version, pcs, ModelId, input shapes [[1]], capacity, bit length,
    seed, and the SrsKind variant Ceremony (2)."""
    return (string(s["version"]) + string(s["pcs"]) + string(s["label"]) + b"\x01"
            + bytes.fromhex(s["digest"]) + varint(1) + varint(1) + varint(1) + b"\x01"
            + varint(s["capacity"]) + varint(16) + b"\x01" + varint(s["seed"]) + b"\x01"
            + varint(2) + string(s["srs_name"]) + string("BLAKE2b")
            + string(s["srs_digest"]))  # fmt: skip


class Reader:
    def __init__(self, buf: bytes, pos: int = 0) -> None:
        self.buf, self.pos = buf, pos

    def take(self, n: int) -> bytes:
        if self.pos + n > len(self.buf):
            raise Undecodable(f"UnexpectedEnd {{ additional: {self.pos + n - len(self.buf)} }}")
        out = self.buf[self.pos : self.pos + n]
        self.pos += n
        return out

    def varint(self) -> int:
        tag = self.take(1)[0]
        if tag < 251:
            return tag
        if tag not in (251, 252, 253):
            raise Undecodable(f"InvalidIntegerType {{ found: {tag} }}")
        return int.from_bytes(self.take({251: 2, 252: 4, 253: 8}[tag]), "little")

    def string(self) -> str:
        return self.take(self.varint()).decode()

    def tensor(self) -> list[int]:
        data = []
        for _ in range(self.varint()):
            if self.varint() != 32:
                raise Undecodable("a field element of other than 32 bytes")
            data.append(int.from_bytes(self.take(32), "little"))
        for _ in range(2):
            [self.varint() for _ in range(self.varint())]
        return data

    def tensors(self) -> list[list[int]]:
        return [self.tensor() for _ in range(self.varint())]

    def split_map(self) -> None:
        if self.take(1)[0]:
            for _ in range(self.varint()):
                self.varint()
                self.tensors()

    def setup_id(self) -> dict[str, Any]:
        s: dict[str, Any] = {"version": self.string(), "pcs": self.string(),
                             "label": self.string()}  # fmt: skip
        self.take(1)
        s["digest"] = self.take(32).hex()
        self.take(3)
        self.take(1)
        s["capacity"] = self.varint()
        self.varint()
        self.take(1)
        s["seed"] = self.varint()
        self.take(2)
        s["srs_name"], s["srs_hash"], s["srs_digest"] = self.string(), self.string(), self.string()
        return s


# ------------------------------------------------------------------ the proof file


def reply_of(prompt: list[int], n: int) -> list[int]:
    return [(sum(prompt) + 7 * j) % 250 + 1 for j in range(n)]


Splits = tuple[dict[int, list[list[int]]] | None, dict[int, list[list[int]]] | None]


@dataclass
class Fields:
    """What a one-shot run writes after IO, and IO's two split maps."""

    max_context: int
    ignore_eos: bool = True
    verifier: bytes | None = None
    trailing: bytes = b""
    splits: Splits = field(default_factory=lambda: ({}, {}))


def io_bytes(prompt: list[int], reply: list[int], splits: Splits) -> bytes:
    """IO: the sequence proved (prompt and reply, padded to a power of two) and the argmax rows,
    row i predicting token i + 1, the last row predicting what follows the reply."""
    seq = prompt + reply
    padded = seq + [0] * ((1 << (len(seq) - 1).bit_length()) - len(seq))
    out = [(3 * t) % 256 for t in prompt[1:]] + reply + [42]
    out += [0] * (len(padded) - len(out))
    return (varint(1) + tensor(padded, len(seq)) + varint(1) + tensor(out, len(seq))
            + b"".join(split_map(m) for m in splits))  # fmt: skip


def proof_file(prompt_text: str, tokens: list[int], prompt: list[int], reply: list[int],
               setup: bytes, fields: Fields) -> bytes:  # fmt: skip
    """The bytes of one proof: tokens is what upstream tokenized, prompt the sequence proved."""
    head = (MAGIC + CURVE + string("gpt2") + string(prompt_text) + varint(len(tokens))
            + b"".join(varint(t) for t in tokens) + b"\x01" + string("response"))  # fmt: skip
    io = io_bytes(prompt, reply, fields.splits)
    proof = hashlib.sha256(setup + io).digest() + FILLER
    key = b"\x00" if fields.verifier is None else b"\x01" + fields.verifier
    return (head + proof + io + varint(fields.max_context) + bytes([fields.ignore_eos]) + setup
            + key + fields.trailing)  # fmt: skip


# ------------------------------------------------------------------ the programs


def log(where: str, message: str) -> None:
    """One tracing line as upstream's compact format writes it to stdout, colours and all."""
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")
    print(f"\x1b[2m{now}Z\x1b[0m \x1b[32m INFO\x1b[0m {where}: {message}")


class Failure(Exception):
    """`main` returning an anyhow error: exit 1, `Error: ` and the message, then its causes."""

    def __init__(self, message: str, *causes: str) -> None:
        super().__init__(message)
        self.message, self.causes = message, causes

    def report(self) -> int:
        text = f"Error: {self.message}"
        if len(self.causes) == 1:
            text += f"\n\nCaused by:\n    {self.causes[0]}"
        elif self.causes:
            text += "\n\nCaused by:\n" + "\n".join(
                f"    {i}: {c}" for i, c in enumerate(self.causes))  # fmt: skip
        print(text, file=sys.stderr)
        return 1


def options(argv: list[str]) -> dict[str, str]:
    return {a: b for a, b in itertools.pairwise(argv) if a.startswith("--")}


def autotune() -> None:
    """CubeCL's persistent autotune cache, which the CUDA worker writes at its first autotuned
    op: <cwd>/target/autotune/<version>/<device>/<name>.json.log (README.md §7)."""
    log_file = Path("target/autotune/0.9.0/cuda-0/matmul.json.log")
    log_file.parent.mkdir(parents=True, exist_ok=True)
    with log_file.open("a") as f:
        f.write('{"key": "stub", "fastest_index": 0}\n')


def model_digest(model: str, config: str) -> str:
    return hashlib.sha256(Path(model).read_bytes() + Path(config).read_bytes()).hexdigest()


def setup(argv: list[str]) -> int:
    opts = options(argv)
    if "--srs-ceremony-digest" not in opts or "--srs-ceremony" not in opts:
        print("stub: setup without a ceremony and its digest", file=sys.stderr)
        return 2
    s = {"version": "stub-f79de43", "pcs": "stub::HyperKZG<Bn254>",
         "label": Path(opts["--model"]).name,
         "digest": model_digest(opts["--model"], opts["--config"]),
         "capacity": int(opts["--max-context"]), "seed": int(opts["--quantization-seed"]),
         "srs_name": Path(opts["--srs-ceremony"]).name,
         "srs_digest": opts["--srs-ceremony-digest"]}  # fmt: skip
    autotune()
    ident, out = setup_id(s), opts["--out"]
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out + ".pk").write_bytes(PK_MAGIC + CURVE + len(ident).to_bytes(8, "little") + ident
                                  + b"\x00" * 4096)  # fmt: skip
    Path(out + ".vk").write_bytes(VK_MAGIC + CURVE + ident + b"\x07" * 300)
    where = "deep_prove_worker::immediate"
    log(where, f"Generating proving parameters for a context of {s['capacity']} tokens")
    log("zkml::srs::ceremony", "Reading 1048577 powers of tau")
    log(where, f"Wrote proving key to {out}.pk and verifying key to {out}.vk")
    return 0


def one_shot(argv: list[str]) -> int:
    assert argv[:3] == ["--tensor-store", "temporary", "one-shot"], argv
    assert "--ignore-eos" in argv, argv
    opts = options(argv)
    text = next(a for a in argv if a.startswith("--prompt="))[len("--prompt=") :]
    pk = Path(opts["--params"] + ".pk").read_bytes()
    s = Reader(pk, 17).setup_id()
    log("deep_prove_worker::immediate",
        f"Reusing parameters generated for a context of {s['capacity']} tokens")  # fmt: skip
    loaded = model_digest(opts["--model"], opts["--config"])
    if loaded != s["digest"]:
        raise Failure(f"{opts['--params']}.pk", "these proving parameters cannot serve this "
                      f"run:\n  - model file: parameters were generated from {s['digest']}, this "
                      f"run loaded {loaded}")  # fmt: skip
    ids = byte_ids()
    prompt = [ids[b] for b in text.encode()]
    tokens = prompt[1:] if os.environ.get("IPROOFS_DEEPPROVE_STUB_DROP") else prompt
    knob = os.environ.get("IPROOFS_DEEPPROVE_STUB_FIELD", "")
    n = int(opts["--max-new-tokens"]) - (knob == "short")
    other = {"capacity": ("capacity", 512), "seed": ("seed", 1), "srs": ("srs_digest", "0" * 128),
             "model": ("digest", "11" * 32)}.get(knob)  # fmt: skip
    if other:
        s[other[0]] = other[1]
    fields = Fields(max_context=len(tokens) + n - 24 * (knob == "max_context"),
                    ignore_eos=knob != "ignore_eos",
                    verifier=b"\x09" * 300 if knob == "verifier" else None,
                    trailing=b"\x00" if knob == "trailing" else b"")  # fmt: skip
    autotune()
    # the lines upstream logs at the bounds of its steps (zkml/src/model/llm.rs L527, L635,
    # L832, L842); IPROOFS_DEEPPROVE_STUB_STEPS drops one or logs one twice
    steps = os.environ.get("IPROOFS_DEEPPROVE_STUB_STEPS", "")
    for where, line in (("zkml::model::llm", f"LLM: running model with initial shape: "
                         f"[{len(tokens)}]"),
                        ("zkml::model::llm", f"Running last iteration (heavy) with "
                         f"{len(tokens) + n} tokens"),
                        ("zkml::model::llm", "Proving the trace"),
                        ("zkml::model::llm", "Proof generated")):  # fmt: skip
        if not (steps == "missing" and line == "Proving the trace"):
            log(where, line)
        if steps == "twice" and line.startswith("LLM: running model"):
            log(where, line)
    data = proof_file(text, tokens, prompt, reply_of(prompt, n), setup_id(s), fields)
    Path(f"llm-proof-{os.getpid():010d}.bin").write_bytes(data)
    log("deep_prove_worker::immediate", "Successfully generated LLM proof")
    return 0


@dataclass
class Read:
    """What the stand-in verifier decodes from a proof file."""

    prompt_text: str
    tokens: list[int]
    tag: bytes
    io: bytes
    input: list[int]
    outputs: list[list[int]]
    max_context: int
    ignore_eos: bool
    setup: bytes
    srs: tuple[str, str]


def decode(path: str) -> Read:
    try:
        buf = Path(path).read_bytes()
    except OSError as e:
        raise Failure(f"failed to read proof file `{path}`",
                      "No such file or directory (os error 2)") from e  # fmt: skip
    if not path.endswith(".bin"):
        raise Failure(f"unknown proof file extension '.{path.rsplit('.', 1)[-1]}'. Supported "
                      "extensions: .postcard, .pc, .bin")  # fmt: skip
    if len(buf) <= len(MAGIC):
        raise Failure(f"reading `{path}`", "too short to be a one-shot proof file")
    if buf[: len(MAGIC)] != MAGIC:
        raise Failure(f"reading `{path}`", "not a one-shot proof file written by this version "
                      "(expected magic DPLLMPF3); regenerate it with the current "
                      "deep-prove-worker")  # fmt: skip
    r = Reader(buf, len(MAGIC) + 1)
    try:
        r.string()
        prompt_text = r.string()
        tokens = [r.varint() for _ in range(r.varint())]
        if r.take(1)[0]:
            r.string()
        tag = r.take(32)
        r.take(len(FILLER))
        io_at = r.pos
        inputs, outputs = r.tensors(), r.tensors()
        r.split_map()
        r.split_map()
        io = buf[io_at : r.pos]
        claimed_context, claimed_eos = r.varint(), bool(r.take(1)[0])
        setup_at = r.pos
        s = r.setup_id()
        setup = buf[setup_at : r.pos]
        r.take(1)
    except (Undecodable, UnicodeDecodeError) as e:
        raise Failure(f"reading `{path}`", "decoding proof", str(e)) from e
    return Read(prompt_text, tokens, tag, io, inputs[0], outputs, claimed_context, claimed_eos,
                setup, (s["srs_name"], s["srs_digest"]))  # fmt: skip


def verify(argv: list[str]) -> int:
    """deep-prove/src/verify.rs proof_file and llm_proof, then zkml's LLM verify, in order."""
    assert argv[0] == "verify", argv
    path, opts = argv[1], options(argv[2:])
    vk, where = opts["--vk"], "deep_prove::verify"
    proof = decode(path)
    log(where, f"verifying LLM proof for model gpt2 with prompt {proof.prompt_text[:20]!r}")
    key = Path(vk).read_bytes()
    if key[:8] != VK_MAGIC:
        raise Failure(f"loading `{vk}`", f"{vk} is not a verifier context file written by this "
                      "format version (expected magic ZKMLVK04)")  # fmt: skip
    if key[9 : 9 + len(proof.setup)] != proof.setup:
        raise Failure(f"`{vk}` does not belong to the setup this proof was produced under\n  "
                      "key:   SetupId { .. }\n  proof: SetupId { .. }")  # fmt: skip
    log(where, f"verifying against `{vk}`")
    log(where, f"SRS: ceremony {proof.srs[0]} (BLAKE2b {proof.srs[1]})")
    if os.environ.get("IPROOFS_DEEPPROVE_STUB_PANIC"):
        print("thread 'main' panicked at zkml/src/model/llm.rs:971:33:\nindex out of bounds: "
              "the len is 512 but the index is 512", file=sys.stderr)  # fmt: skip
        return 101
    window, eos = int(opts["--max-context"]), opts["--ignore-eos"] == "true"
    if proof.max_context != window:
        raise Failure(f"proof claims a context window of {proof.max_context}, but {window} was "
                      "required")  # fmt: skip
    if proof.ignore_eos != eos:
        raise Failure(f"proof claims EOS handling {str(proof.ignore_eos).lower()}, but "
                      f"{str(eos).lower()} was required")  # fmt: skip
    if len(proof.outputs) != 1:
        raise Failure(f"Expected 1 output tensor, found {len(proof.outputs)}")
    if hashlib.sha256(proof.setup + proof.io).digest() != proof.tag:
        raise Failure("Final numerator was non-zero for lookup table GeLUTable_12_bits")
    inp, out, n = proof.input, proof.outputs[0], len(proof.tokens)
    if inp[:n] != proof.tokens:
        raise Failure("user input not the same")
    for i in range(n - 1, window - 1):
        if inp[i + 1] != out[i]:
            raise Failure(f"next input token is not the one generated by this row pos i {i}: "
                          f"{inp} != {out}")  # fmt: skip
    log(where, "Proof verified successfully")
    return 0


def main() -> int:
    program, argv = Path(sys.argv[1]).name, sys.argv[2:]
    if program == "deep-prove-worker" and argv[:1] == ["setup"]:
        run = lambda: setup(argv[1:])  # noqa: E731
    elif program == "deep-prove-worker":
        run = lambda: one_shot(argv)  # noqa: E731
    elif program == "deep-prove-cli":
        run = lambda: verify(argv)  # noqa: E731
    else:
        print(f"stub: no stand-in for {program}", file=sys.stderr)
        return 99
    try:
        return run()
    except Failure as e:
        return e.report()


if __name__ == "__main__":
    sys.exit(main())
