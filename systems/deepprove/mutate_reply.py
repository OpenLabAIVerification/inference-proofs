"""DeepProve's reply mutation for control C1 (STANDARD.md §6.2), apart from the entrypoint so its
digest, which C1 keys on (§11.1), changes only when it changes. Standard library only.

The proof with reply token `position` changed where the verifier reads it, IO input element
P + position, and in the element the verifier pairs with it, IO output element P + position - 1,
the argmax of the row before (U/zkml/src/model/llm.rs L951-L961). Every other byte is unchanged:
the head, the setup identity and the fields after IO. The entrypoint's read_proof decodes the
file (README.md §Proof file) and gives where each IO element lies. It decides nothing."""

import shutil
from pathlib import Path
from typing import Any

PROOF = "proof.bin"
# one BN254 scalar as bincode bytes: length 32, then 32 bytes little-endian (SerializableField,
# U/zkml/src/lib.rs L62, with dp-crypto's compressed serde, dp-crypto/src/lib.rs L9-L30 at 56d8fe9)
FIELD = 33


def mutate(src: Path, out: Path, buf: bytes, proof: Any, position: int,
           token: int) -> dict[str, list[str]]:  # fmt: skip
    """`src`'s proof, whose bytes are `buf` and which read_proof decoded as `proof`, copied to
    `out` with reply position `position` set to `token`. Returns the parts and fields changed."""
    p = len(proof.head.tokens)
    if not 0 <= position < proof.length - p:
        raise SystemExit(f"deepprove: position {position} is outside the reply's "
                         f"{proof.length - p} tokens")  # fmt: skip
    i = p + position
    old = proof.input.data[i]
    if proof.output.data[i - 1] != old:
        raise SystemExit(f"deepprove: output[{i - 1}] is {proof.output.data[i - 1]}, not reply "
                         f"position {position}'s id {old}")  # fmt: skip
    edited, value = bytearray(buf), token.to_bytes(32, "little")
    for offset in (proof.input.data_at + FIELD * i, proof.output.data_at + FIELD * (i - 1)):
        edited[offset + 1 : offset + FIELD] = value
    out.mkdir(parents=True, exist_ok=True)
    for f in sorted(src.iterdir()):
        if f.is_file() and f.name != PROOF:
            shutil.copyfile(f, out / f.name)
    (out / PROOF).write_bytes(bytes(edited))
    return {"parts": [PROOF], "fields": [f"{PROOF} io.input[0][{i}]",
                                         f"{PROOF} io.output[0][{i - 1}]"]}  # fmt: skip
