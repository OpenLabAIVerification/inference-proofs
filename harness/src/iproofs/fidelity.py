"""The FIDELITY check of a rung (STANDARD.md §7.1 to §7.3), the steps of §8.4 and matched
leading tokens (§7.2, a detail), CPU only.

`iproofs fidelity run` stores the reference's and the controls' greedy replies and llama.cpp's
KL logs under `results/<release>/fidelity/<rung>/` (systems/ref-fidelity); `iproofs top-token run`
stores the reference's top tokens on those replies and the rows' under `top-token/<rung>/`
(§7.4, `iproofs.top_token`). `rung_bar` reads those records and `row_fidelity` scores a row's
counted sessions against them, every time, in memory: nothing derived from them is stored, so a
change of the counted sessions changes the state with no record rewritten (§12).

- §7.2: a reply's matched leading tokens, the number of leading tokens equal to the reference
  reply (0 to 512): a detail (§4.8).
- §7.3: "A scores above B" is a paired one-sided sign-flip test on the per-prompt score
  differences A - B, statistic the mean difference, p < alpha. The p-value convention:
  p = #{sign vectors s : sum(s_i d_i) >= sum(d_i)} / #{sign vectors counted}, ties counted as
  at least as extreme. With n <= `exact_up_to` every one of the 2^n sign vectors is counted
  (the count is computed by a subset-sum recursion, which gives the same integer as listing
  them); the observed vector is one of them, so p >= 2^-n. Above, `resamples` sign vectors are
  drawn and p = (1 + hits) / (1 + resamples), the observed vector counted once, so p is never
  0. A draw makes one `random.Random(seed).random()` call per difference, in prompt order;
  r < 0.5 flips that difference's sign. Only `.random()` is called, as in `corpus_window_v1`,
  whose sequence CPython guarantees for a given seed. The seed of a pair is `pair_seed`.
  The mean and the sum order sign vectors the same way (n is fixed), so the test counts on
  integer sums and no float rounding decides a tie: a reply's top-token agreement is an exact
  fraction, and the differences are scaled to integers by one positive factor
  (`integer_diffs`), which changes no sign vector's place.
- §7.3: the bar is the damaged control with the highest top-token agreement (§7.4, pooled) on
  the rung; a tie goes to the control listed first in the level file. No damaged control ran:
  no bar, `not resolved`; a damaged control that ran and is not scored at the rung's reference
  identity, or no scores stored: no bar, `not run`. A row is `held` when its per-reply
  agreement scores above the bar's, paired by prompt, `failed` when the bar's scores above the
  row's, else `undecided`, `not resolved`; a row whose replies are not all scored is
  `undecided`, `not run`, with the cause. A row's replies are those its counted sessions'
  verifiers accepted (§5.1): a prompt whose reply was not accepted is left out of every test,
  the bar's and the thresholds' replies to it with it.
- §8.4: the scores are §7.3's, each reply's own top-token agreement, an exact fraction.
  T_green is the midpoint of the reference rerun's and Q8_0's mean score over the n prompts,
  T_upper of Q8_0's and Q4_K_M's: T = (S_a + S_b) / (2n), S the two controls' score sums. A
  row is shown above T when the paired test on the per-prompt differences
  d_i = 2 s_i - (a_i + b_i) gives p < alpha, a_i and b_i the two controls' scores on prompt i:
  the row's score against the two controls' midpoint on the same prompt, doubled, then scaled
  to integers by `integer_diffs` (exact count, no float rounding). The mean of d is
  2 (mean(s) - T), so the statistic is the row's distance to T; pairing by prompt removes the
  prompt-to-prompt spread the row and the controls share. Seeds:
  `pair_seed(randomness, system, "T_green" or "T_upper")`. T and the means print in percent.
- §4.8: each control's KL figure is a `quantity/1` value in nats per token, measured by
  llama.cpp (`Mean    KLD:` of `llama-perplexity --kl-divergence`), never gating.
"""

import dataclasses
import hashlib
import json
import math
import random
import re
from bisect import bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from iproofs.errors import ErrorKind, IProofsError
from iproofs.level import beacon_file, constants_match
from iproofs.quantity import Unit
from iproofs.top_token import (
    NO_ROW,
    Replies,
    ReplyScore,
    RungScores,
    fresh_percent,
    reply_agreement,
    rung_scores,
    top_token_dir,
)

KL_UNIT = Unit.NAT_PER_TOKEN.value  # §4.8: mean KL divergence per token, in nats
KL_NOTE = "measured by llama.cpp on the control's own file over the rung's KL windows"
NOT_RESOLVED = "not resolved"
NOT_RUN = "not run"
NO_SCORES = "not scored: no top-token scores stored for the rung"
RUN_RECORD = "fidelity-run.json"
# The constants a fidelity record used and must share with the level to count (§3.1)
FIDELITY_CONSTANTS = ("request", "prompts", "fidelity")
# llama.cpp tools/perplexity/perplexity.cpp L1926 at cd959bae: `Mean    KLD: %10.6lf ± %10.6lf`
_KLD = re.compile(r"^Mean\s+KLD:\s+([-+0-9.eE]+|nan|inf)\s+±", re.M)

State = Literal["held", "failed", "undecided"]


def matched_prefix(reply: Sequence[int], reference: Sequence[int]) -> int:
    """§7.2: the number of leading tokens of `reply` equal to `reference`, a detail (§4.8)."""
    n = 0
    for a, b in zip(reply, reference, strict=False):
        if a != b:
            break
        n += 1
    return n


def _exact_count(diffs: Sequence[int]) -> int:
    """The number of sign vectors s in {-1, +1}^n with sum(s_i d_i) >= sum(d_i). With a_i = |d_i|
    and A = sum a_i, each vector gives A - 2 S, S the sum of a_i over the positions whose signed
    term is negative; each vector is one subset of positions, so the count is the number of
    subsets with S <= (A - observed) / 2 (a zero difference has two vectors, both counted)."""
    limit = -sum(d for d in diffs if d < 0)
    if limit == 0:  # already at the maximum: only zero differences may flip
        return 1 << sum(d == 0 for d in diffs)
    if not any(d > 0 for d in diffs):  # already at the minimum: every vector counts
        return 1 << len(diffs)
    # Flipping a subset of the observed signs subtracts twice its sum. Count pairs of
    # half-subsets whose sums add to at most zero, including distinct subsets tied at zero.
    if len(diffs) <= 20 and limit > len(diffs):  # at most 1,024 sums per half

        def sums(values: Sequence[int]) -> list[int]:
            found = [0]
            for value in values:
                found += [s + value for s in found]
            return found

        mid = len(diffs) // 2
        right = sorted(sums(diffs[mid:]))
        return sum(bisect_right(right, -s) for s in sums(diffs[:mid]))

    # For a rule requesting larger exact samples, bound storage by the score range.
    counts = [0] * (limit + 1)
    counts[0] = 1
    for a in map(abs, diffs):
        for s in range(limit, a - 1, -1):
            counts[s] += counts[s - a]
    return sum(counts)


def sign_flip_p(diffs: Sequence[int], *, exact_up_to: int, resamples: int, seed: int) -> float:
    """§7.3: the one-sided p-value of a mean difference above 0 (module docstring for the
    convention). `diffs` are integer score differences, one per prompt. No difference: 1.0."""
    n = len(diffs)
    if n == 0:
        return 1.0
    if n <= exact_up_to:
        return _exact_count(diffs) / (1 << n)
    if resamples < 1:
        raise ValueError("a Monte Carlo test needs at least one resample")
    return _resampled_p(tuple(diffs), resamples, seed)


@lru_cache(maxsize=256)
def _resampled_p(diffs: tuple[int, ...], resamples: int, seed: int) -> float:
    """Scoring and checking the same complete inputs share one deterministic draw sequence."""
    if max(diffs) <= 0:
        # The observed sum is the minimum, so all draws (including ties) count.
        return 1.0
    observed = sum(diffs)
    rand = random.Random(seed).random
    hits = 0
    for _ in range(resamples):
        t = 0
        for d in diffs:
            t += -d if rand() < 0.5 else d
        if t >= observed:
            hits += 1
    return (1 + hits) / (1 + resamples)


def pair_seed(randomness_hex: str, a_id: str, b_id: str) -> int:
    """§7.3: the seed of the test "a scores above b": the first 8 bytes, big-endian, of
    sha256(randomness || 0x00 || utf8(a) || 0x00 || utf8(b)), randomness the beacon round's 32
    bytes."""
    if not re.fullmatch(r"[0-9a-f]{64}", randomness_hex):
        raise ValueError("the beacon randomness is 32 bytes, 64 lowercase hex digits")
    data = bytes.fromhex(randomness_hex) + b"\x00" + a_id.encode() + b"\x00" + b_id.encode()
    return int.from_bytes(hashlib.sha256(data).digest()[:8], "big")


@dataclass(frozen=True, slots=True)
class SignFlipRule:
    """The level's `fidelity` constants and the beacon randomness that seeds the tests."""

    alpha: float
    exact_up_to: int
    resamples: int
    randomness_hex: str


@dataclass(frozen=True, slots=True)
class PairTest:
    """One test "a beats b" on paired scores."""

    a: str
    b: str
    n: int
    p: float
    method: Literal["exact", "monte-carlo"]
    seed: int | None  # None for an exact count, which draws nothing

    def beats(self, alpha: float) -> bool:
        return self.p < alpha

    def record(self) -> dict[str, object]:
        return {
            "a": self.a,
            "b": self.b,
            "n": self.n,
            "p": self.p,
            "method": self.method,
            "seed": None if self.seed is None else f"0x{self.seed:016x}",
        }


def integer_diffs(a_scores: Sequence[Fraction], b_scores: Sequence[Fraction]) -> list[int]:
    """§7.3: the paired differences a_i - b_i, exact, times the least common denominator over
    the greatest common divisor: integers in the same ratios, so every sign vector keeps its
    place and the test its p."""
    diffs = [a - b for a, b in zip(a_scores, b_scores, strict=True)]
    scale = math.lcm(*(d.denominator for d in diffs))
    ints = [int(d * scale) for d in diffs]
    common = math.gcd(*ints)
    return [d // common for d in ints] if common > 1 else ints


def beats(
    a_id: str,
    a_scores: Sequence[Fraction],
    b_id: str,
    b_scores: Sequence[Fraction],
    rule: SignFlipRule,
) -> PairTest:
    """§7.3: the paired test of A over B on the same prompts, in the same order, each score a
    reply's own top-token agreement."""
    if len(a_scores) != len(b_scores):
        raise ValueError(f"{a_id} has {len(a_scores)} scores, {b_id} {len(b_scores)}")
    diffs = integer_diffs(a_scores, b_scores)
    exact = len(diffs) <= rule.exact_up_to
    seed = None if exact else pair_seed(rule.randomness_hex, a_id, b_id)
    p = sign_flip_p(diffs, exact_up_to=rule.exact_up_to, resamples=rule.resamples, seed=seed or 0)
    return PairTest(a_id, b_id, len(diffs), p, "exact" if exact else "monte-carlo", seed)


def mean(scores: Sequence[int]) -> float | None:
    return sum(scores) / len(scores) if scores else None


def mean_percent(scores: Sequence[Fraction]) -> float | None:
    """§8.4: the mean of per-reply agreements, in percent."""
    return float(sum(scores, Fraction(0)) / len(scores) * 100) if scores else None


@dataclass(frozen=True, slots=True)
class ControlResult:
    """One control of §7.1 as run: its matched leading tokens against the reference (§7.2, a
    detail), its replies' top-token agreement (§7.3, §8.4's scale) or why it has none, or why
    it has no replies."""

    id: str
    kind: Literal["honest", "damaged"]
    recipe: str
    status: Literal["ok", "failed"]
    scores: tuple[int, ...] = ()
    cause: str | None = None
    kl: Mapping[str, object] | None = None
    agreement: tuple[Fraction, ...] = ()
    agreement_cause: str | None = None

    @property
    def mean_prefix(self) -> float | None:
        return mean(self.scores) if self.status == "ok" else None

    @property
    def mean_agreement(self) -> float | None:
        return mean_percent(self.agreement)

    def record(self) -> dict[str, object]:
        return {
            "id": self.id,
            "kind": self.kind,
            "recipe": self.recipe,
            "status": self.status,
            "cause": self.cause,
            "scores": list(self.scores),
            "mean_prefix": self.mean_prefix,
            "mean_agreement": self.mean_agreement,
            "kl": dict(self.kl) if self.kl else None,
        }


@dataclass(frozen=True, slots=True)
class Bar:
    """§7.3: the damaged control with the highest top-token agreement on the rung, with its
    replies' scores in prompt order."""

    control: str
    scores: tuple[ReplyScore, ...]

    @property
    def percent(self) -> float:
        return fresh_percent(self.scores)

    def record(self) -> dict[str, object]:
        return {"control": self.control, "percent": self.percent}


@dataclass(frozen=True, slots=True)
class NoBar:
    """§7.3: why a rung has no bar, and the FIDELITY cause it gives every row."""

    cause: str
    why: str


def pooled(scores: Sequence[ReplyScore]) -> Fraction:
    """§7.4: matches at fresh positions over fresh positions, pooled, exact."""
    return Fraction(sum(s.fresh_matches for s in scores), sum(s.fresh for s in scores))


def choose_bar(
    damaged: Sequence[tuple[str, Sequence[Sequence[int]]]], scored: RungScores | None
) -> Bar | NoBar:
    """§7.3: the bar from the damaged controls that ran, (id, replies) in level-file order, and
    the rung's stored scores; or why there is none."""
    if not damaged:
        return NoBar(NOT_RESOLVED, "no damaged control ran on the rung")
    if scored is None:
        return NoBar(NOT_RUN, "no top-token scores stored for the rung")
    bars = []
    for ident, replies in damaged:
        found = scored.figure(ident, replies)
        if found.cause is not None:
            return NoBar(NOT_RUN, f"{ident} is {found.cause}")
        bars.append(Bar(ident, found.scores))
    # max returns the first of equal values: a tie goes to the control listed first
    return max(bars, key=lambda b: pooled(b.scores))


@dataclass(frozen=True, slots=True)
class Threshold:
    """One step threshold (§8.4): the two controls it is the midpoint of, their top-token
    agreement sums a_i + b_i on each of the `n` prompts, in prompt order, or the cause it has
    none."""

    name: str  # T_green or T_upper
    controls: tuple[str, ...]
    n: int
    sums: tuple[Fraction, ...] | None
    cause: str | None

    @property
    def value(self) -> float | None:
        """T in percent: (S_a + S_b) / (2n)."""
        return None if self.sums is None else float(sum(self.sums, Fraction(0)) / (2 * self.n)
                                                    * 100)  # fmt: skip

    def record(self) -> dict[str, object]:
        return {"controls": list(self.controls), "value": self.value, "cause": self.cause}


def _honest(
    controls: Sequence[tuple[Mapping[str, object], ControlResult]],
    recipe: str,
    type_: str | None,
) -> ControlResult | None:
    """The first honest control of the level file with this recipe (and quantization type)."""
    for spec, result in controls:
        if spec.get("kind") == "honest" and spec.get("recipe") == recipe and (
                type_ is None or spec.get("type") == type_):  # fmt: skip
            return result
    return None


def _threshold(name: str, named: Sequence[tuple[ControlResult | None, str]], n: int) -> Threshold:
    ids = tuple(c.id for c, _ in named if c is not None)
    cause = None
    for found, label in named:  # the first control, in order, that cannot give a mean
        if found is None:
            cause = f"no {label} control on this rung"
        elif found.status != "ok":
            cause = f"{found.id} failed"
        elif found.agreement_cause is not None:
            cause = f"{found.id} is {found.agreement_cause}"
        elif len(found.agreement) != n:
            cause = f"{found.id} has {len(found.agreement)} scores for {n} prompts"
        if cause:
            break
    if cause is not None:
        return Threshold(name, ids, n, None, cause)
    a, b = (c.agreement for c, _ in named if c is not None)
    return Threshold(name, ids, n, tuple(x + y for x, y in zip(a, b, strict=True)), None)


def thresholds(
    controls: Sequence[tuple[Mapping[str, object], ControlResult]], n: int
) -> dict[str, Threshold]:
    """T_green and T_upper from the level file's honest controls (`controls` pairs each spec
    with its result): rerun = recipe rerun, Q8_0 and Q4_K_M = recipe quantize of that type."""
    rerun = _honest(controls, "rerun", None)
    q8 = _honest(controls, "quantize", "Q8_0")
    q4 = _honest(controls, "quantize", "Q4_K_M")
    return {
        "green": _threshold("T_green", ((rerun, "rerun"), (q8, "Q8_0")), n),
        "upper": _threshold("T_upper", ((q8, "Q8_0"), (q4, "Q4_K_M")), n),
    }


def step_diffs(scores: Sequence[Fraction], sums: Sequence[Fraction]) -> list[int]:
    """§8.4: the paired differences d_i = 2 s_i - (a_i + b_i) of the row's score on prompt i
    against the midpoint of the two controls' scores on that prompt, doubled, as integers in the
    same ratios (`integer_diffs`)."""
    if len(scores) != len(sums):
        raise ValueError(f"{len(scores)} scores for {len(sums)} control sums")
    return integer_diffs([2 * s for s in scores], sums)


@dataclass(frozen=True, slots=True)
class StepTest:
    """The §7.3 paired test "the row is shown above the threshold" on d_i = 2 s_i - (a_i + b_i)."""

    threshold: str
    value: float
    n: int
    p: float
    method: Literal["exact", "monte-carlo"]
    seed: int | None

    def record(self) -> dict[str, object]:
        return {
            "threshold": self.threshold,
            "value": self.value,
            "n": self.n,
            "p": self.p,
            "method": self.method,
            "seed": None if self.seed is None else f"0x{self.seed:016x}",
        }


def step_tests(
    system: str,
    scores: Sequence[Fraction],
    steps: Mapping[str, Threshold],
    rule: SignFlipRule,
    kept: Sequence[int] | None = None,
) -> dict[str, StepTest | None]:
    """The row's test over each threshold on its replies' top-token agreement in prompt order;
    None where the threshold has no value. `kept` names the prompts the scores are on, in
    order, where the row has no reply on some (§5.1); the controls' sums are paired on those."""
    out: dict[str, StepTest | None] = {}
    for key, t in steps.items():
        n = len(scores)
        value = t.value
        if t.sums is None or value is None or (kept is None and n != t.n):
            out[key] = None
            continue
        sums = t.sums if kept is None else [t.sums[i] for i in kept]
        diffs = step_diffs(scores, sums)
        exact = n <= rule.exact_up_to
        seed = None if exact else pair_seed(rule.randomness_hex, system, t.name)
        p = sign_flip_p(diffs, exact_up_to=rule.exact_up_to, resamples=rule.resamples,
                        seed=seed or 0)  # fmt: skip
        out[key] = StepTest(t.name, value, n, p, "exact" if exact else "monte-carlo", seed)
    return out


@dataclass(frozen=True, slots=True)
class RowResult:
    """A row's FIDELITY state (§7.3) with its cause and why, its matched leading tokens (§7.2, a
    detail), its replies' top-token agreement, its two tests against the bar and its tests over
    §8.4's thresholds."""

    system: str
    state: State
    cause: str | None
    note: str | None = None
    scores: tuple[int, ...] = ()
    p_above_bar: float | None = None
    p_below_bar: float | None = None
    tests: tuple[PairTest, ...] = field(default=())
    agreement: tuple[Fraction, ...] = ()
    step_tests: Mapping[str, StepTest | None] | None = None  # None: the row is not scored

    @property
    def mean_prefix(self) -> float | None:
        return mean(self.scores)

    @property
    def mean_agreement(self) -> float | None:
        return mean_percent(self.agreement)

    def record(self) -> dict[str, object]:
        return {
            "scores": list(self.scores),
            "mean_prefix": self.mean_prefix,
            "mean_agreement": self.mean_agreement,
            "p_above_bar": self.p_above_bar,
            "p_below_bar": self.p_below_bar,
            "state": self.state,
            "cause": self.cause,
            "note": self.note,
            "tests": [t.record() for t in self.tests],
            "step_tests": None if self.step_tests is None else {
                k: None if t is None else t.record() for k, t in self.step_tests.items()},
        }  # fmt: skip


def against_bar(
    system: str,
    mine: Sequence[Fraction],
    bar: Bar,
    rule: SignFlipRule,
    kept: Sequence[int] | None = None,
) -> tuple[State, PairTest, PairTest]:
    """§7.3: the row's state from its replies' top-token agreement against the bar's, paired by
    prompt: held when the row scores above the bar, failed when the bar scores above the row,
    else undecided; and the two tests. `kept` names the prompts the row's scores are on, in
    order, where it has no reply on some (§5.1)."""
    scores = bar.scores if kept is None else [bar.scores[i] for i in kept]
    theirs = [reply_agreement(s) for s in scores]
    above = beats(system, mine, bar.control, theirs, rule)
    below = beats(bar.control, theirs, system, mine, rule)
    state: State = "undecided"
    if above.beats(rule.alpha):
        state = "held"
    elif below.beats(rule.alpha):
        state = "failed"
    return state, above, below


def score_control(
    spec: Mapping[str, object],
    replies: Sequence[Sequence[int]] | None,
    reference: Sequence[Sequence[int]],
    *,
    cause: str | None = None,
    kl: Mapping[str, object] | None = None,
) -> ControlResult:
    """A control of the level file (`id`, `kind`, `recipe`) with its replies, or failed with
    `cause` when it has none or not one per prompt."""
    kind = str(spec["kind"])
    if kind not in ("honest", "damaged"):
        raise ValueError(f"control {spec['id']}: kind {kind!r}")
    ident, recipe = str(spec["id"]), str(spec["recipe"])
    honest_or_damaged: Literal["honest", "damaged"] = "honest" if kind == "honest" else "damaged"
    if replies is None or len(replies) != len(reference):
        why = cause or (
            "no replies" if replies is None else f"{len(replies)} replies for {len(reference)}"
        )
        return ControlResult(ident, honest_or_damaged, recipe, "failed", cause=why, kl=kl)
    scores = tuple(matched_prefix(r, ref) for r, ref in zip(replies, reference, strict=True))
    return ControlResult(ident, honest_or_damaged, recipe, "ok", scores, kl=kl)


def parse_kl(log_text: str) -> float | None:
    """The mean KL divergence llama-perplexity printed, or None when the log has none."""
    found = _KLD.findall(log_text)
    if not found:
        return None
    try:
        value = float(found[-1])
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def kl_quantity(value: float, source_ref: str) -> dict[str, object]:
    """§4.8: a KL figure as a labelled quantity (AGENTS.md rule 2). llama.cpp measured it in
    the reference image (`source.kind` adapter, the log as its reference); it has no timing
    scope."""
    return {
        "value": value,
        "unit": KL_UNIT,
        "scope": None,
        "grade": "measured",
        "source": {"kind": "adapter", "ref": source_ref},
        "null_reason": None,
        "note": KL_NOTE,
    }


def session_replies(run: Mapping[str, object]) -> list[list[int] | None] | None:
    """§5.1, §7.2: a counted session's accepted replies by request index, from its `run.json`
    with the verdicts that count (`RunView.verified_run`): the claimed outputs of the proofs
    of each request, joined in record order (§6.1 REPLY); None at a request with a proof not
    accepted, which counts in no figure. None when a proof names no request or no claimed
    reply, when the requests do not run from 0, or when no request is accepted: such a session
    is not complete (§5.1)."""
    proofs = run.get("proofs")
    if not isinstance(proofs, list) or not proofs:
        return None
    by_request: dict[int, list[int]] = {}
    refused: set[int] = set()
    for proof in proofs:
        if not isinstance(proof, Mapping):
            return None
        index, claimed = proof.get("request_index"), proof.get("claimed_output")
        if not isinstance(index, int) or not isinstance(claimed, list):
            return None
        by_request.setdefault(index, []).extend(int(t) for t in claimed)
        if proof.get("verdict") != "accept":
            refused.add(index)
    if set(by_request) != set(range(len(by_request))) or not set(by_request) - refused:
        return None
    return [None if i in refused else by_request[i] for i in range(len(by_request))]


def row_replies(
    sessions: Mapping[int, Sequence[Sequence[int] | None]], slots: int, per_session: int
) -> list[list[int] | None] | None:
    """The row's replies in prompt order: slot k answers prompts [(k-1) N, k N) (§2), None at a
    prompt whose reply was not accepted (§5.1). None unless every slot has a session of exactly
    N requests."""
    out: list[list[int] | None] = []
    for k in range(1, slots + 1):
        replies = sessions.get(k)
        if replies is None or len(replies) != per_session:
            return None
        out += [None if r is None else list(r) for r in replies]
    return out


# ---------------------------------------------------------------- the rung, in memory

# A control of the level file with its stored replies, or the cause it has none, and its KL
StoredControl = tuple[
    Mapping[str, object], Sequence[Sequence[int]] | None, str | None, Mapping[str, object] | None
]


def with_agreement(
    control: ControlResult, replies: Sequence[Sequence[int]] | None, scored: RungScores | None
) -> ControlResult:
    """A control that ran, with its replies' top-token agreement from the rung's stored scores
    (§7.3), or why it has none."""
    if control.status != "ok" or replies is None:
        return control
    if scored is None:
        return dataclasses.replace(control, agreement_cause=NO_SCORES)
    found = scored.figure(control.id, replies)
    if found.cause is not None:
        return dataclasses.replace(control, agreement_cause=found.cause)
    return dataclasses.replace(control, agreement=tuple(reply_agreement(s) for s in found.scores))


@dataclass(frozen=True, slots=True)
class RungFidelity:
    """A rung's controls with their matched leading tokens (§7.2) and top-token agreement, the
    bar of §7.3, the two step thresholds of §8.4 and the stored top-token scores every row is
    scored by (None when none are stored)."""

    rule: SignFlipRule
    reference: tuple[tuple[int, ...], ...]
    controls: tuple[tuple[Mapping[str, object], ControlResult], ...]
    bar: Bar | NoBar
    steps: Mapping[str, Threshold]
    engine: Mapping[str, object]
    scored: RungScores | None

    @classmethod
    def score(
        cls,
        rule: SignFlipRule,
        reference: Sequence[Sequence[int]],
        controls: Sequence[StoredControl],
        engine: Mapping[str, object],
        scored: RungScores | None,
    ) -> "RungFidelity":
        """`controls` in level-file order; `scored` the rung's stored top-token scores."""
        results = [(spec, with_agreement(score_control(spec, replies, reference, cause=cause,
                                                       kl=kl), replies, scored))
                   for spec, replies, cause, kl in controls]  # fmt: skip
        damaged = [(c.id, replies) for (_, replies, _, _), (_, c) in zip(controls, results,
                   strict=True) if c.kind == "damaged" and c.status == "ok"
                   and replies is not None]  # fmt: skip
        return cls(rule, tuple(tuple(r) for r in reference), tuple(results),
                   choose_bar(damaged, scored), thresholds(results, len(reference)),
                   dict(engine), scored)  # fmt: skip

    def row(
        self,
        system: str,
        replies: Replies | None,
        missing_cause: str = NOT_RUN,
        start: int | None = None,
    ) -> RowResult:
        """The row's state from its replies in prompt order (None without its counted sessions:
        `undecided` with `missing_cause`; None at a prompt whose reply was not accepted, left
        out of every figure and test, §5.1), its matched leading tokens, its replies' top-token
        agreement and its test over each step threshold; `start` the start token its prompts
        were proved after (§3.2, §7.4)."""
        if replies is None:
            return RowResult(system, "undecided", missing_cause, NO_ROW)
        if len(replies) != len(self.reference):
            raise ValueError(f"{system}: {len(replies)} replies for {len(self.reference)} prompts")
        kept = [i for i, r in enumerate(replies) if r is not None]
        scores = tuple(matched_prefix(r, ref) for r, ref in zip(replies, self.reference,
                                                                 strict=True)
                       if r is not None)  # fmt: skip
        found = RowResult(system, "undecided", NOT_RESOLVED, None, scores)
        figure = None if self.scored is None else self.scored.figure(system, replies, start)
        if figure is not None and figure.cause is None:
            mine = tuple(reply_agreement(s) for s in figure.scores)
            tests = step_tests(system, mine, self.steps, self.rule, kept)
            found = dataclasses.replace(found, agreement=mine, step_tests=tests)
        if isinstance(self.bar, NoBar):
            return dataclasses.replace(found, cause=self.bar.cause, note=self.bar.why)
        if figure is None or figure.cause is not None:
            why = NO_SCORES if figure is None else figure.cause
            return dataclasses.replace(found, cause=NOT_RUN, note=f"the row is {why}")
        state, above, below = against_bar(system, found.agreement, self.bar, self.rule, kept)
        return dataclasses.replace(
            found, state=state, cause=None if state != "undecided" else NOT_RESOLVED,
            p_above_bar=above.p, p_below_bar=below.p, tests=(above, below))  # fmt: skip

    def document(self, rows: Sequence[RowResult]) -> dict[str, object]:
        """The rung's result as the Fidelity petal reads it (`iproofs.glyph.faithful_model`):
        the test, the steps, the controls, the bar and each row."""
        return {
            "n": len(self.reference),
            "engine": dict(self.engine),
            "test": {
                "test": "paired-sign-flip",
                "alpha": self.rule.alpha,
                "exact_up_to": self.rule.exact_up_to,
                "resamples": self.rule.resamples,
            },
            "steps": {"green": self.steps["green"].record(), "upper": self.steps["upper"].record()},
            "controls": [c.record() for _, c in self.controls],
            "bar": self.bar.record() if isinstance(self.bar, Bar) else None,
            "rows": {r.system: r.record() for r in sorted(rows, key=lambda r: r.system)},
        }


def build_fidelity(
    rule: SignFlipRule,
    reference: Sequence[Sequence[int]],
    controls: Sequence[StoredControl],
    rows: Mapping[str, Replies | None],
    *,
    engine: Mapping[str, object],
    scored: RungScores | None,
    missing_cause: Mapping[str, str] | None = None,
) -> dict[str, object]:
    """§7.2, §7.3 and §8.4 for one rung: `controls` are (level-file spec, replies or None, cause
    or None, KL quantity or None) in level-file order; `rows` the rows' replies in prompt order
    (None for a row without its counted sessions); `scored` the rung's stored top-token scores.
    Returns `RungFidelity.document`."""
    rung = RungFidelity.score(rule, reference, controls, engine, scored)
    return rung.document([rung.row(system, replies, (missing_cause or {}).get(system, NOT_RUN))
                          for system, replies in rows.items()])  # fmt: skip


# ---------------------------------------------------------------- the rung, from its records


def fidelity_dir(results: Path, release: str, rung: str) -> Path:
    """Where `iproofs fidelity run` stores a rung's records."""
    return results / release / "fidelity" / rung


def read_replies(path: Path) -> list[list[int]]:
    """A JSON-lines file of token-id lists, one per line."""
    if not path.is_file():
        raise IProofsError(ErrorKind.CONFIG, f"no {path}")
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    if not all(isinstance(r, list) and all(isinstance(t, int) for t in r) for r in rows):
        raise IProofsError(ErrorKind.CONFIG, f"{path}: not one token-id list per line")
    return rows


def _at(node: object, name: str) -> Any:
    """A field of the level model or of its tree read from `levels/<id>.yaml`."""
    return node.get(name) if isinstance(node, Mapping) else getattr(node, name, None)


def stored_kl(base: Path, ref: str, ident: str) -> dict[str, object] | None:
    """§4.8: the KL figure of `kl/<ident>.log`, or None when llama-perplexity printed none."""
    log = base / "kl" / f"{ident}.log"
    value = parse_kl(log.read_text()) if log.is_file() else None
    return kl_quantity(value, f"{ref}/kl/{ident}.log#Mean KLD") if value is not None else None


def stored_controls(
    base: Path, controls: Sequence[object], ref: str, not_run: Mapping[str, object]
) -> list[StoredControl]:
    """Each control of the level file (`controls`, model or tree) with its stored replies, or
    the cause it has none. A control a part ran (§7.1, `status-<part>.json`) takes the part's
    outcome; `not_run` is the main run record's list of the controls it left out, with why."""
    status_path = base / "status.json"
    status = json.loads(status_path.read_text()) if status_path.is_file() else {}
    by_id: dict[str, dict[str, object]] = dict(status.get("controls", {}))
    skipped = {str(k): str(v) for k, v in not_run.items()}
    for part in sorted(base.glob("status-*.json")):
        for cid, st in json.loads(part.read_text()).get("controls", {}).items():
            if cid in skipped or cid not in by_id:
                by_id[cid] = st
                skipped.pop(cid, None)
    out: list[StoredControl] = []
    for c in controls:
        ident = str(_at(c, "id"))
        spec: dict[str, object] = {
            "id": ident,
            "kind": _at(c, "kind"),
            "recipe": _at(c, "recipe"),
            "type": _at(c, "type"),
        }  # the steps name Q8_0, Q4_K_M by type
        st = by_id.get(ident)
        replies_file = base / "replies" / f"{ident}.jsonl"
        if st is not None and st.get("status") == "ok" and replies_file.is_file():
            out.append((spec, read_replies(replies_file), None, stored_kl(base, ref, ident)))
            continue
        cause = skipped.get(ident) or (str(st.get("cause")) if st else None)
        out.append((spec, None, cause or "not run: the image recorded no outcome for it", None))
    return out


def control_sets(
    root: Path, release: str, rung: str, controls: Sequence[object]
) -> tuple[dict[str, list[list[int]]], dict[str, str]] | None:
    """From the rung's stored fidelity run (§7.1): `reference`, the reference's own replies, and
    each control of the level file (`controls`) with stored replies, in prompt order; and each
    control without replies, with why. None when no fidelity run is stored."""
    base = fidelity_dir(root / "results", release, rung)
    if not (base / RUN_RECORD).is_file():
        return None
    record = json.loads((base / RUN_RECORD).read_text())
    not_run = record.get("not_run") if isinstance(record.get("not_run"), Mapping) else {}
    found = {"reference": read_replies(base / "reference.jsonl")}
    causes: dict[str, str] = {}
    ref = f"results/{release}/fidelity/{rung}"
    for spec, replies, cause, _ in stored_controls(base, controls, ref, not_run):
        if replies is None:
            causes[str(spec["id"])] = str(cause)
        else:
            found[str(spec["id"])] = [list(r) for r in replies]
    return found, causes


@dataclass(frozen=True, slots=True)
class StoredFidelity:
    """A rung's fidelity as its stored records give it: `fidelity` is None, with `cause`, when
    they give none. `evidence` names the records read (the fidelity run's, then the top-token
    runs'), `runs` each fidelity run record's part and engine (§7.1: the reference engine's
    batching is printed with the rung)."""

    fidelity: RungFidelity | None
    cause: str | None
    evidence: tuple[str, ...]
    runs: tuple[Mapping[str, object], ...]
    slots: int
    per_session: int


def _randomness(root: Path, level_id: str) -> str:
    """The beacon round's randomness, which seeds every Monte Carlo test (§7.3)."""
    path = beacon_file(root, level_id)
    found = json.loads(path.read_text()).get("randomness") if path.is_file() else None
    if not isinstance(found, str):
        raise IProofsError(ErrorKind.CONFIG, f"no beacon randomness in {path}: it seeds the "
                           "fidelity tests (STANDARD.md §7.3)")  # fmt: skip
    return found


def level_rule(root: Path, level: object) -> SignFlipRule:
    """§7.3: the level's test constants and the beacon randomness that seeds them."""
    fid = _at(level, "fidelity")
    return SignFlipRule(
        float(_at(fid, "alpha")),
        int(_at(fid, "exact_up_to")),
        int(_at(fid, "resamples")),
        _randomness(root, str(_at(level, "id"))),
    )


def rung_bar(root: Path, release: str, level: object, rung_id: str) -> StoredFidelity:
    """The rung's controls, bar and steps from `results/<release>/fidelity/<rung>/`: the run
    records (`fidelity-run.json`, then each part's), the reference replies, each control's
    replies and KL log; and the top-token scores under `top-token/<rung>/` at the identity of the
    newest run on the same prompts (§7.4). A record counts while the constants it used are the
    level's (§3.1); a part made from other prompts than the main record stops the reading."""
    rung = next((r for r in _at(level, "rungs") or () if _at(r, "id") == rung_id), None)
    if rung is None:
        raise IProofsError(ErrorKind.CONFIG, f"level {_at(level, 'id')} has no rung {rung_id!r}")
    slots = int(_at(_at(level, "sessions"), "slots"))
    per_session = int(_at(rung, "requests_per_session"))
    base = fidelity_dir(root / "results", release, rung_id)
    ref = f"results/{release}/fidelity/{rung_id}"

    def none(cause: str, evidence: Sequence[str] = ()) -> StoredFidelity:
        return StoredFidelity(None, cause, tuple(evidence), (), slots, per_session)

    paths = [base / RUN_RECORD, *sorted(base.glob("fidelity-run-*.json"))]
    if not paths[0].is_file():
        return none("no fidelity run stored for the rung")
    records = [json.loads(p.read_text()) for p in paths]
    evidence = [f"{ref}/{p.name}" for p in paths]
    for path, record in zip(paths, records, strict=True):
        other = constants_match(root, level, rung_id, record.get("level"), FIDELITY_CONSTANTS)
        if other:
            return none(f"{path.name} used other level constants ({', '.join(other)})", evidence)
        if record.get("prompts_digest") != records[0].get("prompts_digest"):
            raise IProofsError(ErrorKind.INTEGRITY, f"{path}: other prompts than {RUN_RECORD}")
    runs = tuple({"record": f"{ref}/{p.name}", "part": r.get("part"),
                  "engine": _at(r.get("engine"), "tool"), "slots": r.get("slots")}
                 for p, r in zip(paths, records, strict=True))  # fmt: skip
    if not (base / "reference.jsonl").is_file():
        return none("the fidelity run stored no reference replies", evidence)
    reference = read_replies(base / "reference.jsonl")
    if len(reference) != slots * per_session:
        raise IProofsError(ErrorKind.INTEGRITY, f"{ref}/reference.jsonl: {len(reference)} "
                           f"replies for {slots * per_session} prompts")  # fmt: skip
    rule = level_rule(root, level)
    not_run = records[0].get("not_run")
    controls = stored_controls(base, _at(rung, "controls") or (), ref,
                               not_run if isinstance(not_run, Mapping) else {})  # fmt: skip
    engine = records[0].get("engine") or {}
    pin = {k: engine.get(k) for k in ("tool", "repo", "commit", "image")}
    output = int(_at(_at(level, "request"), "output_tokens"))
    scores = rung_scores(top_token_dir(root / "results", release, rung_id), output,
                         str(records[0].get("prompts_digest")))  # fmt: skip
    scored = RungFidelity.score(rule, reference, controls, pin, scores)
    tops = () if scores is None else tuple(f"results/{release}/top-token/{rung_id}/{name}"
                                           for name in scores.records)  # fmt: skip
    return StoredFidelity(scored, None, (*evidence, f"{ref}/reference.jsonl", *tops), runs,
                          slots, per_session)  # fmt: skip


def row_fidelity(
    stored: StoredFidelity,
    system: str,
    counted: Mapping[int, Mapping[str, object]],
    start: int | None = None,
) -> RowResult:
    """§6.1 FIDELITY, §7.3: the row's result from the accepted replies of its counted sessions
    (`counted`: slot to its `run.json` with the verdicts that count; `start` the start token
    their prompts were proved after, §3.2), `not run` without a fidelity result for the rung or
    without a counted session of N requests in every slot."""
    if stored.fidelity is None:
        return RowResult(system, "undecided", NOT_RUN)
    by_slot = {}
    for slot, run in counted.items():
        found = session_replies(run)
        if found is not None:
            by_slot[slot] = found
    replies = row_replies(by_slot, stored.slots, stored.per_session)
    return stored.fidelity.row(system, replies, start=start)
