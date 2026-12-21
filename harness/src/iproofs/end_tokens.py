"""The reply as a system writes it (STANDARD.md §3.1 End token), pure and CPU only.

A system whose documented reply writer ends a reply at one of the model's end tokens, with no
documented call that continues past it, declares them in `system.yaml` (`end_tokens`: the ids
and the upstream line at the pin that names them). It is proved on the replies it writes: each
holds 1 to the request's reply tokens and no declared end token before its last
(`reply_problem`, INV-REQ-2): a shorter one ends at a declared end token, or where the writer cut
it short of a control token it does not keep, and that one stays as written for the system's own
verifier to judge (§5.1, §6.4). Every other system's
replies hold exactly the request's reply tokens (`ignore_eos`).

- The manifest records the ids and their source with the link at the pin (`manifest_block`); a
  row's ids are read from its counted sessions' manifests (`row_ends`), never from `system.yaml`
  as it stands later, by the checks (§6.1 REPLY), the board and the top-token scoring (§7.4).
- Gate G2 END-TOKENS (`end_tokens_problems`): each id is a number of the quote, and the system
  has an upstream pin the link is built from.
"""

import re
from collections.abc import Collection, Iterable, Mapping, Sequence

from iproofs.errors import ErrorKind, IProofsError
from iproofs.model import EndTokens, System

MANIFEST_KEY = "end_tokens"  # the manifest's key


def end_ids(tokens: EndTokens | None) -> frozenset[int] | None:
    """The declared ids, None for a system that declares none."""
    return None if tokens is None else frozenset(tokens.ids)


def reply_problem(reply: Sequence[int], tokens: int, ends: Collection[int] | None) -> str | None:
    """INV-REQ-2 (§2 Request, §3.1) for one request's claimed reply: None when it has the shape
    the rule allows, else why. Without `ends`, exactly `tokens` ids; with them, 1 to `tokens`
    ids and no declared end token before the last (a reply cut short of a control token is the
    verifier's to judge, not this check's)."""
    n = len(reply)
    if ends is None:
        return None if n == tokens else f"{n} reply tokens"
    if not 1 <= n <= tokens:
        return f"{n} reply tokens, outside 1 to {tokens}"
    early = next((i for i, t in enumerate(reply[:-1]) if t in ends), None)
    if early is not None:
        return f"declared end token {reply[early]} at position {early} of {n}"
    return None


def end_tokens_problems(system: System) -> list[str]:
    """Gate G2 END-TOKENS: what the schema cannot check of `end_tokens`."""
    tokens = system.end_tokens
    if tokens is None:
        return []
    problems = []
    if system.upstream is None:
        problems.append("end_tokens needs upstream: its source is a line at upstream.commit")
    numbers = re.findall(r"\d+", tokens.source.quote)
    problems += [f"end_tokens id {i} is not a number of its quote {tokens.source.quote!r}"
                 for i in tokens.ids if str(i) not in numbers]  # fmt: skip
    return problems


def manifest_block(system: System) -> dict[str, object] | None:
    """manifest `end_tokens`: the ids and their source with the link at the pin; None for a
    system that declares none."""
    tokens = system.end_tokens
    if tokens is None:
        return None
    assert system.upstream is not None  # END-TOKENS
    source, pin = tokens.source, system.upstream
    url = f"https://github.com/{pin.repo}/blob/{pin.commit}/{source.file}#L{source.line}"
    return {"ids": sorted(tokens.ids),
            "source": {"file": source.file, "line": source.line, "quote": source.quote,
                       "url": url}}  # fmt: skip


def recorded_ends(manifest: Mapping[str, object]) -> frozenset[int] | None:
    """The end tokens a stored run declared (manifest `end_tokens`), None for a run without."""
    block = manifest.get(MANIFEST_KEY)
    if block is None:
        return None
    ids = block.get("ids") if isinstance(block, Mapping) else None
    if (
        not isinstance(ids, list)
        or not ids
        or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids)
    ):
        raise IProofsError(ErrorKind.INTEGRITY, f"manifest {MANIFEST_KEY} names no end tokens")
    return frozenset(ids)


def row_ends(manifests: Iterable[Mapping[str, object]]) -> frozenset[int] | None:
    """§3.1: the end tokens of a row's replies, from its counted sessions' manifests; sessions
    that declared different ones, or some none, stop the reading."""
    found = {recorded_ends(m) for m in manifests}
    if len(found) > 1:
        named = sorted("none" if f is None else str(sorted(f)) for f in found)
        raise IProofsError(ErrorKind.INTEGRITY, f"the row's counted sessions declared "
                           f"different end tokens: {', '.join(named)}")  # fmt: skip
    return next(iter(found), None)
