"""The fake's reply mutation for control C1 (STANDARD.md §6.2), apart from the entrypoint so its
digest, which C1 keys on (§11.1), changes only when it changes. Standard library only.

The fake proof holds no reply, so the reply it states is taken to be body.bin: one bit of byte
`position mod 32` is flipped. It decides nothing."""

import shutil
from pathlib import Path


def mutate(src: Path, dst: Path, position: int, token: int) -> dict[str, list[str]]:
    """`src`'s proof copied to `dst` with reply position `position` changed; `token` is unused
    (the fake proof states no token). Returns the parts and fields changed."""
    del token
    shutil.copytree(src, dst)
    body = bytearray((dst / "body.bin").read_bytes())
    body[position % len(body)] ^= 1
    (dst / "body.bin").write_bytes(bytes(body))
    return {"parts": ["body.bin"], "fields": [f"reply[{position}]"]}
