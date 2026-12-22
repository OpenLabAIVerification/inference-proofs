"""Top-token agreement (STANDARD.md §7.4), pure and CPU only.

The reference engine of §7.1 receives a prompt followed by a proved reply as token ids and
gives its top token (logit argmax, ties to the lowest id) at each reply position; position t
conditions on the prompt and the first t tokens of that reply. `iproofs top-token` stores the
tops under `results/<release>/top-token/<rung>/`; this module reads them.

- A position p of a reply (from 0) is a loop position when its NGRAM tokens ending at p already
  occurred, as an n-gram, ending at an earlier position of the reply; the others are fresh, the
  first NGRAM - 1 always (`loop_positions`). A reply's score (`ReplyScore`) counts its matches
  (positions where the reference's top token is the reply's own token there) and its positions,
  at fresh positions and at all. The figure is the matches at fresh positions over the fresh
  positions, pooled over the set's replies, as a percentage, with a 95 % bootstrap interval over
  the replies (`percent_interval`); the loop share and the agreement over all positions are its
  details (§4.8).
- A reply that ended at an end token its system declares (§3.1, `iproofs.end_tokens`) has
  fewer positions than the request; it is scored over the positions it has, so its own
  agreement is a fraction of its own fresh positions. A stored score holds one top token per
  position of the reply it keys on.
- A row's set holds the replies its counted sessions' verifiers accepted (§5.1): a prompt whose
  reply was not accepted has none (`None` in prompt order), is never sent and never scored, and
  the row's figure is over its accepted replies.
- A row whose system proves its prompts after a documented start token (§3.2,
  `iproofs.proved_prompt`) is scored on the prompt as it proved it: the reference receives the
  start token, the prompt, then the reply, and the key holds the token too.
- A score keys on the reference identity, the prompt and the reply ids (`score_key`). The
  identity is the engine, its commit, the build (the digest of the image that holds the engine
  build), the dtype, the digest of the release files and of the mask-buffer copy (§7.1); its
  digest is that of its canonical JSON. A prompt is named by its index in the rung's prompt set,
  bound by the set's digest, so a reader with the set's digest and no prompt recomputes every
  key. Identical replies to one prompt share a key: they are scored once.
- `scores-<name>.jsonl` holds one line per scored key, `{"key", "top"}`; `run-<name>.json`
  (schema `top-token-run/1`) the run that wrote it. A key stored twice with other tops stops
  the reader.
- The release files are the release's own, never what a downloader keeps beside them
  (`release_files`: `.cache/`, whose files hold the time of the download). A run made before that
  rule digested both, so two downloads of one release gave it two identities: `same_reference`
  compares runs on the release's own files, and a set reads the newest run that scored it whole.
- `rung_scores` reads a rung's stored scores at the identity of its newest run on the rung's
  prompts (one identity per rung); `rung_block` is what the board prints of a rung (§4.2 #16):
  each row's figure, and each control's and the reference's own as the rung's scale. The
  FIDELITY check (§7.3, `iproofs.fidelity`) tests each reply's own agreement
  (`reply_agreement`) from the same scores.
"""

import hashlib
import json
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from iproofs.errors import ErrorKind, IProofsError
from iproofs.provenance import listing_digest
from iproofs.serialize import dumps

DIR = "top-token"
RUN_SCHEMA = "top-token-run/1"
LABEL = "the original model's choice at each fresh proved token"  # §7.4
NGRAM = 4  # §7.4: the tokens ending at a position that make it a loop position when seen before
NO_ROW = "no counted session in every slot"
# A set's replies in prompt order; a row's is None at a prompt whose reply its verifier did not
# accept (§5.1), a control's never
Replies = Sequence[Sequence[int] | None]
INTERVAL_RESAMPLES = 10_000  # §7.4: bootstrap resamples of the replies
INTERVAL_TAIL = 250  # resamples left out below and above: 2.5 % of 10,000 on each side


def top_token_dir(results: Path, release: str, rung: str) -> Path:
    """Where `iproofs top-token` stores a rung's scores, beside `fidelity/`."""
    return results / release / DIR / rung


def identity_digest(identity: Mapping[str, object]) -> str:
    """§7.4: the digest of a reference identity, over its canonical JSON."""
    return "sha256:" + hashlib.sha256(dumps(identity)).hexdigest()


def release_files(files: Mapping[str, str]) -> dict[str, str]:
    """§7.4: the release's own files among those listed in its folder: not the ones the
    downloader writes there (`.cache/`), which change with each download."""
    return {name: digest for name, digest in files.items() if not name.startswith(".cache/")}


def release_digest(files: Mapping[str, str]) -> str:
    """§7.4: the digest of a release's own files, from each one's sha256."""
    return listing_digest({k: v.removeprefix("sha256:") for k, v in release_files(files).items()})


def same_reference(run: Mapping[str, object]) -> dict[str, object]:
    """The identity a run scored at with its release named by the release's own files, where the
    run lists them: equal for two runs of one reference (§7.4)."""
    identity, reference = run.get("identity"), run.get("reference")
    found = dict(identity) if isinstance(identity, Mapping) else {}
    files = reference.get("files") if isinstance(reference, Mapping) else None
    return {**found, "release": release_digest(files)} if isinstance(files, Mapping) else found


def score_key(
    identity: str, prompts_digest: str, index: int, reply: Sequence[int], start: int | None = None
) -> str:
    """§7.4: the key of one score, sha256 over the identity digest, the prompt set's digest,
    the prompt's index in that set and the reply ids, joined by zero bytes; with a start token
    (§3.2: the prompt was proved after it), one more part `start:<id>`."""
    parts = [identity.encode(), prompts_digest.encode(), str(index).encode(),
             json.dumps(list(reply), separators=(",", ":")).encode()]  # fmt: skip
    if start is not None:
        parts.append(f"start:{start}".encode())
    return "sha256:" + hashlib.sha256(b"\x00".join(parts)).hexdigest()


def loop_positions(reply: Sequence[int]) -> list[bool]:
    """§7.4: for each position p of the reply (from 0), whether it is a loop position: the NGRAM
    tokens ending at p already occurred, as an n-gram, ending at an earlier position. The first
    NGRAM - 1 positions are never loop positions."""
    seen: set[tuple[int, ...]] = set()
    found = []
    for p in range(len(reply)):
        gram = tuple(reply[p - NGRAM + 1 : p + 1]) if p >= NGRAM - 1 else None
        found.append(gram in seen)
        if gram is not None:
            seen.add(gram)
    return found


@dataclass(frozen=True, slots=True)
class ReplyScore:
    """§7.4 for one reply: its matches and positions, at fresh positions and at all."""

    fresh_matches: int
    fresh: int
    matches: int
    positions: int


def score(top: Sequence[int], reply: Sequence[int]) -> ReplyScore:
    """§7.4: the positions where the reference's top token is the reply's own token, at fresh
    positions and at all."""
    if len(top) != len(reply):
        raise ValueError(f"{len(top)} top tokens for a reply of {len(reply)}")
    hits = [a == b for a, b in zip(top, reply, strict=True)]
    fresh = [not loop for loop in loop_positions(reply)]
    return ReplyScore(sum(h and f for h, f in zip(hits, fresh, strict=True)), sum(fresh),
                      sum(hits), len(reply))  # fmt: skip


def reply_agreement(s: ReplyScore) -> Fraction:
    """§7.3: one reply's own agreement, its matches at fresh positions over its fresh positions,
    exact (the first 3 positions are always fresh, so a reply has at least one)."""
    return Fraction(s.fresh_matches, s.fresh)


def interval_seed(ident: str) -> int:
    """§7.4: the seed of a figure's bootstrap interval, from its id alone."""
    data = b"fidelity-interval\x00" + ident.encode()
    return int.from_bytes(hashlib.sha256(data).digest()[:8], "big")


def fresh_percent(scores: Sequence[ReplyScore]) -> float:
    """§7.4: the matches at fresh positions over the fresh positions, pooled over the replies,
    as a percentage."""
    fresh = sum(s.fresh for s in scores)
    if fresh < 1:
        raise ValueError(f"{fresh} fresh positions")
    return sum(s.fresh_matches for s in scores) / fresh * 100


def percent_interval(ident: str, scores: Sequence[ReplyScore]) -> list[float] | None:
    """§7.4: the 95 % bootstrap interval of the pooled percentage, [low, high]: 10,000
    resamples of the n replies with replacement by `random.Random(seed).choices`, the 251st to
    the 9,750th sorted resample percentage. None with fewer than two replies."""
    n = len(scores)
    if n < 2:
        return None
    draw = random.Random(interval_seed(ident)).choices
    found = sorted(fresh_percent(draw(scores, k=n)) for _ in range(INTERVAL_RESAMPLES))
    return [found[INTERVAL_TAIL], found[INTERVAL_RESAMPLES - INTERVAL_TAIL - 1]]


# ---------------------------------------------------------------- stored scores


def read_scores(folder: Path, positions: int) -> dict[str, tuple[int, ...]]:
    """Every stored score of the folder, by key, from each `scores-*.jsonl`. A line that is not
    a key with 1 to `positions` token ids (§3.1: a reply that ended early has fewer), or a key
    stored twice with other tops, stops the reading: the record is not what the run wrote."""
    found: dict[str, tuple[int, ...]] = {}
    for path in sorted(folder.glob("scores-*.jsonl")):
        for n, line in enumerate(path.read_text().splitlines(), start=1):
            key, top = parse_line(line, positions)
            if key is None or top is None:
                raise IProofsError(ErrorKind.INTEGRITY, f"{path}:{n}: not a key with 1 to "
                                   f"{positions} top tokens")  # fmt: skip
            if found.get(key, top) != top:
                raise IProofsError(ErrorKind.INTEGRITY, f"{path}:{n}: {key} is stored with "
                                   "other top tokens")  # fmt: skip
            found[key] = top
    return found


def parse_line(line: str, positions: int) -> tuple[str | None, tuple[int, ...] | None]:
    """One scores line as (key, tops), or (None, None) when it is not one: a key and 1 to
    `positions` top tokens, one per position of the reply it keys on (§3.1, §7.4)."""
    try:
        doc = json.loads(line)
    except ValueError:
        return None, None
    key = doc.get("key") if isinstance(doc, dict) else None
    top = doc.get("top") if isinstance(doc, dict) else None
    if not isinstance(key, str) or not key.startswith("sha256:"):
        return None, None
    if not isinstance(top, list) or not 1 <= len(top) <= positions:
        return None, None
    if not all(isinstance(t, int) and not isinstance(t, bool) and t >= 0 for t in top):
        return None, None
    return key, tuple(top)


def runs(folder: Path) -> list[tuple[str, dict[str, object]]]:
    """The folder's run records (`run-*.json`) by name, oldest first by their start."""
    found = [(p.name, json.loads(p.read_text())) for p in sorted(folder.glob("run-*.json"))]
    return sorted(found, key=lambda r: (str(r[1].get("started")), r[0]))


# ---------------------------------------------------------------- figures


@dataclass(frozen=True, slots=True)
class SetFigure:
    """§7.4 for one set of replies (a row or a control): each reply's score; or, with `cause`,
    why it has none."""

    ident: str
    scores: tuple[ReplyScore, ...] = ()
    cause: str | None = None

    def record(self) -> dict[str, object]:
        """The set's figure, its interval and n, its pooled counts, and its details (§4.8): the
        loop share and the agreement over all positions, both in percent."""
        if self.cause is not None:
            return {"cause": self.cause}
        s = self.scores
        positions = sum(x.positions for x in s)
        return {
            "n": len(s),
            "percent": fresh_percent(s),
            "percent_interval": percent_interval(self.ident, s),
            "fresh_matches": sum(x.fresh_matches for x in s),
            "fresh_positions": sum(x.fresh for x in s),
            "loop_percent": (positions - sum(x.fresh for x in s)) / positions * 100,
            "all_percent": sum(x.matches for x in s) / positions * 100,
        }


def set_figure(
    ident: str,
    replies: Replies,
    scores: Mapping[str, Sequence[int]],
    identity: str,
    prompts_digest: str,
    start: int | None = None,
) -> SetFigure:
    """§7.4 for the replies of one set in prompt order, from the stored scores of `identity`;
    `start` the start token the set's prompts were proved after (§3.2). A prompt with no reply
    (None: not accepted, §5.1) is left out. A reply with no stored score leaves the set without
    a figure, with the cause."""
    found: list[ReplyScore] = []
    present = [(i, reply) for i, reply in enumerate(replies) if reply is not None]
    if not present:
        return SetFigure(ident, cause="no accepted reply")
    for i, reply in present:
        top = scores.get(score_key(identity, prompts_digest, i, reply, start))
        if top is not None:
            found.append(score(top, reply))
    if len(found) != len(present):
        return SetFigure(ident, cause=f"not scored at reference {identity[:19]}: "
                         f"{len(found)} of {len(present)} replies")  # fmt: skip
    return SetFigure(ident, tuple(found))


@dataclass(frozen=True, slots=True)
class RungScores:
    """A rung's stored scores at the identity of its newest run made on the rung's prompts (one
    identity per rung, §7.4), and the run records read."""

    records: tuple[str, ...]
    identity: Mapping[str, object]
    identity_digest: str
    prompts_digest: str
    positions: int
    scores: Mapping[str, Sequence[int]]
    # the digests other runs of the same reference keyed their scores on, newest first
    also: tuple[str, ...] = ()

    def figure(self, ident: str, replies: Replies, start: int | None = None) -> SetFigure:
        """§7.4 for one set of replies in prompt order, at the rung's identity; `start` the
        start token its prompts were proved after (§3.2). One run scores a whole set: the newest
        of the rung's reference that did."""
        found = [set_figure(ident, replies, self.scores, digest, self.prompts_digest, start)
                 for digest in (self.identity_digest, *self.also)]  # fmt: skip
        return next((f for f in found if f.cause is None), found[0])


def rung_scores(folder: Path, positions: int, prompts_digest: str) -> RungScores | None:
    """The rung's stored scores under `folder` at the identity of its newest run on these
    prompts; None when no such run is stored."""
    stored = [r for r in runs(folder) if r[1].get("prompts_digest") == prompts_digest]
    if not stored:
        return None
    newest = stored[-1][1]
    identity = newest["identity"]
    return RungScores(
        tuple(name for name, _ in stored),
        identity if isinstance(identity, Mapping) else {},
        str(newest["identity_digest"]),
        prompts_digest,
        positions,
        read_scores(folder, positions),
        tuple(dict.fromkeys(str(r["identity_digest"]) for _, r in reversed(stored[:-1])
                            if r["identity_digest"] != newest["identity_digest"]
                            and same_reference(r) == same_reference(newest))),
    )  # fmt: skip


def rung_block(
    scored: RungScores,
    sets: Mapping[str, Replies],
    causes: Mapping[str, str],
    kinds: Mapping[str, str],
    starts: Mapping[str, int] | None = None,
) -> dict[str, object]:
    """§4.2 #16 of a rung as the board prints it, from its stored scores: each row's figure, and
    each control's (`kinds`: id to honest or damaged, in level-file order) and the reference's
    own as the rung's scale, a figure or why it has none. `sets` holds the replies, `causes` why a
    set has none, `starts` the start token of each row that proved its prompts after one (§3.2)."""

    def figure(i: str) -> dict[str, object]:
        if i in causes:
            return {"cause": causes[i]}
        return scored.figure(i, sets[i], (starts or {}).get(i)).record()

    rows = sorted(i for i in (*sets, *causes) if i != "reference" and i not in kinds)
    return {
        "records": list(scored.records),
        "identity": dict(scored.identity),
        "identity_digest": scored.identity_digest,
        "positions": scored.positions,
        "ngram": NGRAM,
        "label": LABEL,
        "reference": figure("reference") if "reference" in sets else None,
        "controls": [{"id": i, "kind": k, **figure(i)} for i, k in kinds.items()],
        "rows": {system: figure(system) for system in rows},
    }
