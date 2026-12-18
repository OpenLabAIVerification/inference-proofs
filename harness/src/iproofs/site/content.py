"""The site's authored words with the level file's constants in them.

A sentence of `web/content/` names a constant as a slot (`{slots}`, `{reply_tokens}`, ...); `fill`
puts the view's value in, and a slot it does not know stops the build (a config error), so no
sentence is printed with a slot in it. The values are the view's, formatted as the site prints
them; nothing is computed here.
"""

from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Any

from iproofs.site.inputs import config, read_yaml
from iproofs.site.names import Names

CHECKS = "web/content/checks.yaml"


@cache
def checks(root: Path) -> dict[str, Any]:
    """The rules behind a row in plain sentences (`web/content/checks.yaml`), read once."""
    path = root / CHECKS
    if not path.is_file():
        raise config(f"no checks words at {CHECKS}")
    return read_yaml(path)


def request_words(view: Mapping[str, Any]) -> str:
    """The request in words: "512 prompt tokens, 512 reply tokens, greedy, every reply token
    checked"."""
    r = view["request"]
    return (f"{r['prompt_tokens']:,} prompt tokens, {r['output_tokens']:,} reply tokens, "
            f"{r['decoding']}, every reply token checked")  # fmt: skip


def reference_words(view: Mapping[str, Any], n: Names) -> str:
    """Each model's reference precision (§7.1): "16-bit for A and B, 32-bit for C"."""
    by: dict[str, list[str]] = {}
    for rung in view["rungs"]:
        by.setdefault(n.precision[rung["reference_dtype"]], []).append(rung["model"])
    return ", ".join(f"{word} for {' and '.join(models)}" for word, models in by.items())


def slots(view: Mapping[str, Any], n: Names) -> dict[str, object]:
    """The level file's constants as the site prints them, by slot."""
    r, c = view["request"], view["constants"]
    return {
        "reference": reference_words(view, n),
        "slots": c["slots"],
        "attempts": c["attempts_per_slot"],
        "reply_tokens": f"{r['output_tokens']:,}",
        "full": f"{(1 - c['plateau']) * 100:g}\u202f%",
        "top": f"{c['ladder_top']:,}",
        "margin": f"{view['order_margin'] * 100:g}\u202f%",
        "request": request_words(view).capitalize(),
        "request_words": request_words(view),
    }


def fill(text: str, view: Mapping[str, Any], n: Names) -> str:
    """`text` with the level file's constants in its slots; a slot with no value is an error."""
    try:
        return text.format_map(slots(view, n))
    except (KeyError, IndexError, ValueError) as e:
        raise config(f"a slot of {text[:60]!r} has no value: {e}") from e
