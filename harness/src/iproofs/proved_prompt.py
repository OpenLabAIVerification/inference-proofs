"""The prompt as a system proves it (STANDARD.md §3.2, §7.4), pure and CPU only.

A system whose verifier requires a documented start token declares it in `system.yaml`
(`start_token`: the id and the upstream line at the pin that fixes it). The harness then puts the
token before the level's prompt ids in every request it gives the adapter: the proved prompt,
`[start] + prompt` (`proved_prompt`). The level's prompts and every other row stay as they are.

- prove gets the proved prompts in `/io/proved-prompts.jsonl` (`PROVED_PROMPTS`);
  `/io/prompts.jsonl` keeps the level's prompt set. verify gets the proved prompt as its
  `request`; C2 changes one of the level's ids, never the start token.
- Each proof reports the prompt its statement holds (`proved_prompt`, read from upstream's own
  record of the request); `check_proved` refuses a prove whose proofs lack it or hold another.
- The manifest records the token, its source with the link at the pin and the digest of the
  proved prompts (`manifest_block`); a stored run's later calls read the token from it
  (`recorded_start`), and the reference of §7.4 receives the proved prompt of a row whose
  counted sessions recorded one (`row_start`).
- Gate G2 START-TOKEN (`start_token_problems`): the id is in the quote as a whole number, and the
  system has an upstream pin the link is built from.
"""

import re
from collections.abc import Iterable, Mapping, Sequence

from iproofs.errors import ErrorKind, IProofsError
from iproofs.model import AdapterOut, StartToken, System

PROVED_PROMPTS = "proved-prompts.jsonl"  # in the job's io directory, beside prompts.jsonl
MANIFEST_KEY = "proved_prompt"  # the manifest's key


def proved_prompt(prompt: Sequence[int], start: int | None) -> list[int]:
    """§3.2: the prompt as the system proves it: the start token, then the level's ids; the
    level's ids alone for a system without one."""
    return list(prompt) if start is None else [start, *prompt]


def proved_prompts(prompts: Sequence[Sequence[int]], start: int | None) -> list[list[int]]:
    """`proved_prompt` of each prompt, in order."""
    return [proved_prompt(p, start) for p in prompts]


def start_id(token: StartToken | None) -> int | None:
    return None if token is None else token.id


def source_url(token: StartToken, repo: str, commit: str) -> str:
    """The link to the line that fixes the token, at the system's pin."""
    return f"https://github.com/{repo}/blob/{commit}/{token.source.file}#L{token.source.line}"


def start_token_problems(system: System) -> list[str]:
    """Gate G2 START-TOKEN: what the schema cannot check of `start_token`."""
    token = system.start_token
    if token is None:
        return []
    problems = []
    if system.upstream is None:
        problems.append("start_token needs upstream: its source is a line at upstream.commit")
    if str(token.id) not in re.findall(r"\d+", token.source.quote):
        problems.append(f"start_token id {token.id} is not a number of its quote "
                        f"{token.source.quote!r}")  # fmt: skip
    return problems


def manifest_block(system: System, digest: str) -> dict[str, object] | None:
    """manifest `proved_prompt`: the token, its source with the link at the pin, and the digest
    of the proved prompts the adapter was given; None for a system without a start token."""
    token = system.start_token
    if token is None:
        return None
    assert system.upstream is not None  # START-TOKEN
    source = token.source
    return {
        "start_token": token.id,
        "source": {"file": source.file, "line": source.line, "quote": source.quote,
                   "url": source_url(token, system.upstream.repo, system.upstream.commit)},
        "prompt_set_digest": digest,
    }  # fmt: skip


def recorded_start(manifest: Mapping[str, object]) -> int | None:
    """The start token a stored run proved its prompts with (manifest `proved_prompt`), None
    for a run without one."""
    block = manifest.get(MANIFEST_KEY)
    if block is None:
        return None
    found = block.get("start_token") if isinstance(block, Mapping) else None
    if not isinstance(found, int) or isinstance(found, bool):
        raise IProofsError(ErrorKind.INTEGRITY, f"manifest {MANIFEST_KEY} names no start token")
    return found


def row_start(manifests: Iterable[Mapping[str, object]]) -> int | None:
    """§7.4: the start token of a row's proved prompts, from its counted sessions' manifests;
    sessions that proved with different tokens stop the reading."""
    found = {recorded_start(m) for m in manifests}
    if len(found) > 1:
        named = sorted(str(s) for s in found)
        raise IProofsError(ErrorKind.INTEGRITY, f"the row's counted sessions proved with "
                           f"different start tokens: {', '.join(named)}")  # fmt: skip
    return next(iter(found), None)


def check_proved(out: AdapterOut, proved: Sequence[Sequence[int]], *, required: bool) -> None:
    """§3.2: every proof's `proved_prompt` is the proved prompt of its request; with `required`
    (the system declares a start token) every proof reports one. A refusal is the adapter's."""
    for proof in out.proofs or ():
        got = proof.proved_prompt
        if got is None:
            if required:
                raise IProofsError(ErrorKind.ADAPTER, f"PROVED-PROMPT: proof {proof.proof_id} "
                                   "reports no proved_prompt; the system declares a start "
                                   "token", step="prove")  # fmt: skip
            continue
        want = proved[proof.request_index]
        if list(got) != list(want):
            first = next((i for i, (a, b) in enumerate(zip(got, want, strict=False)) if a != b),
                         min(len(got), len(want)))  # fmt: skip
            raise IProofsError(ErrorKind.ADAPTER, f"PROVED-PROMPT: proof {proof.proof_id} "
                               f"proved a prompt of {len(got)} ids that leaves request "
                               f"{proof.request_index}'s proved prompt ({len(want)} ids) at "
                               f"position {first}", step="prove")  # fmt: skip
