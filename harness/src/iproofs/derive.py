"""Derived metrics and statistics from stored raw quantities (STANDARD.md §12).

INV-ARCH-5: every function here is pure: no clock, no file writes, no network.
"""

import math
import statistics
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction

from iproofs.errors import ErrorKind, IProofsError
from iproofs.model import Shape
from iproofs.quantity import Grade, NullReason, Scope, SourceKind, Unit

QuantityTree = dict[str, object]

# Call steps whose `<step>.start` and `<step>.end` events bound a `<step>_seconds` metric.
CALL_SCOPES = {"info": Scope.SETUP, "setup": Scope.SETUP, "commit": Scope.COMMIT}


def span_seconds(start_ns: int, end_ns: int) -> float:
    """§4.2: seconds between two monotonic events."""
    return (end_ns - start_ns) / 1e9


def measured(
    value: float | None, unit: Unit, scope: Scope | None, ref: str, null_reason: NullReason | None
) -> QuantityTree:
    """A harness-measured quantity as stored in run.json (INV-QTY-4)."""
    return {
        "value": value,
        "unit": str(unit),
        "scope": None if scope is None else str(scope),
        "grade": str(Grade.MEASURED),
        "source": {"kind": str(SourceKind.HARNESS), "ref": ref},
        "null_reason": None if null_reason is None else str(null_reason),
    }


def scope_seconds(
    events: Mapping[str, int], releases: Sequence[int], *, run_json: str
) -> dict[str, QuantityTree]:
    """Seconds per timing scope from call events and proof release times (§4.2).

    `events` maps event names such as `commit.start` to monotonic ns; `releases` holds the
    release times r_1..r_k.
    """
    ref = f"{run_json}#/events"
    out: dict[str, QuantityTree] = {}
    for step, scope in CALL_SCOPES.items():
        if f"{step}.start" in events and f"{step}.end" in events:
            secs = span_seconds(events[f"{step}.start"], events[f"{step}.end"])
            out[f"{step}_seconds"] = measured(secs, Unit.S, scope, ref, None)
    if "prove.start" in events and "prove.end" in events:
        call = span_seconds(events["prove.start"], events["prove.end"])
        out["prove_call_seconds"] = measured(call, Unit.S, Scope.PROVE_SESSION, ref, None)
    if not releases or "prove.start" not in events:
        return out
    r = sorted(releases)
    r_1, r_k = r[0], r[-1]
    order = [events.get("commit.start"), events["prove.start"], r_1, r_k]
    known = [t for t in order if t is not None]
    if known != sorted(known):  # INV-SCOPE-4
        raise IProofsError(
            ErrorKind.INTERNAL,
            f"INV-SCOPE-4 violated: commit start, prove start, r_1, r_k = {order}",
        )
    session = span_seconds(events["prove.start"], r_k)
    out["prove_session_seconds"] = measured(session, Unit.S, Scope.PROVE_SESSION, ref, None)
    return out


# ---------------------------------------------------------------- repetition-level formulas

RATE_SCOPES = (Scope.PROVE_SESSION,)
_SECONDS = {Scope.PROVE_SESSION: "prove_session_seconds"}

Input = tuple[str, Mapping[str, object] | None]  # (JSON pointer, quantity or None if absent)


class _Null(Exception):
    """A formula input is null, missing or a zero denominator: the result is null."""

    def __init__(self, reason: NullReason) -> None:
        self.reason = reason


def _value(q: Mapping[str, object] | None) -> float:
    if q is None:
        raise _Null(NullReason.MISSING_INPUT)
    if q["value"] is None:
        raise _Null(NullReason(str(q["null_reason"])))
    v = q["value"]
    assert isinstance(v, int | float)
    return float(v)


def nonzero(x: float) -> float:
    """A zero denominator gives a null result, never NaN or infinity (TC-NULL-DIV)."""
    if x == 0:
        raise _Null(NullReason.NOT_APPLICABLE)
    return x


def derived(
    formula: str,
    version: str,
    unit: Unit,
    scope: Scope | None,
    inputs: Sequence[Input],
    compute: Callable[[list[float]], float],
) -> QuantityTree:
    """Evaluate `compute` on the input values in order; null with a reason when it cannot."""
    present = [q for _, q in inputs if q is not None]
    for q in present:
        source = q["source"]
        assert isinstance(source, Mapping)
        if source["kind"] == SourceKind.ADAPTER:  # INV-GRADE-2
            raise IProofsError(
                ErrorKind.INTERNAL, f"{formula}: adapter-reported input cannot feed a formula"
            )
    try:
        value: float | None = compute([_value(q) for _, q in inputs])
        reason: NullReason | None = None
    except _Null as null:
        value, reason = None, null.reason
    out: QuantityTree = {
        "value": value,
        "unit": str(unit),
        "scope": None if scope is None else str(scope),
        "grade": str(Grade.DERIVED),
        "source": {
            "kind": str(SourceKind.DERIVATION),
            "ref": f"derive:{formula}@{version}",
            "inputs": [ref for ref, _ in inputs],
        },
        "null_reason": None if reason is None else str(reason),
    }
    flags: dict[str, bool] = {}
    for q in present:  # INV-QTY-9: quality flags are the OR of the inputs
        quality = q.get("quality")
        if isinstance(quality, Mapping):
            for flag, on in quality.items():
                flags[str(flag)] = flags.get(str(flag), False) or bool(on)
    if flags:
        out["quality"] = flags
    return out


def _ratio(x: list[float], gpus: int) -> float:
    return nonzero(x[0]) / nonzero(x[1])


def _over(x: list[float], gpus: int) -> float:
    return x[0] / nonzero(x[1])


def _amortised(h: int) -> Callable[[list[float], int], float]:
    def f(x: list[float], gpus: int) -> float:
        return x[0] / nonzero(nonzero(x[1]) / nonzero(x[2]) * h)

    return f


def _cost(x: list[float], gpus: int) -> float:
    """D-COST-1K-S, recomputed on stored records only (a run no longer prices itself, §4.6):
    inputs (D-SPT-S, price, gpu_count); a run stored before run.json carried
    `inputs.gpu_count` names two inputs, and its GPU count is the profile's (`gpus`)."""
    return x[0] * 1000 * (x[2] if len(x) > 2 else gpus) * x[1] / 3600


# Formula id -> evaluation over input values in `source.inputs` order (§12 catalogue).
COMPUTE: dict[str, Callable[[list[float], int], float]] = {
    "D-RATE-S": _ratio,
    "D-SPT-S": _ratio,
    "D-COST-1K-S": _cost,
    "D-GSPT-S": lambda x, gpus: x[0] * nonzero(x[1]),
    "D-APT-S": lambda x, gpus: x[0] * x[1],
    "D-SPAB-S": lambda x, gpus: x[0] / nonzero(x[1] * x[2]),
    "D-BPAB": lambda x, gpus: x[0] / nonzero(x[1] * x[2]),
    "D-VSPAB": lambda x, gpus: x[0] / nonzero(x[1] * x[2]),
    "D-COMMIT-AMORT-H1": _amortised(1),
    "D-COMMIT-AMORT-H1000": _amortised(1000),
    "D-BPT": _over,
    "D-VSPT": _over,
    "D-VSPT-1T": _over,
    "D-TPP": _ratio,
    # §6.1: a per-token figure times the tokens one request covers
    "D-TPR": _ratio,
    "D-GSPR-S": lambda x, gpus: x[0] * x[1] * x[2] / nonzero(x[3]),
    "D-COST-REQ-S": lambda x, gpus: x[0] / 1000 * x[1] / nonzero(x[2]),  # stored records only
    "D-BPR": _over,
    "D-VSPR": _over,
}


def derive_repetition(  # noqa: PLR0913 (one keyword per formula input outside run.json)
    metrics: Mapping[str, QuantityTree],
    *,
    run_json: str,
    harness_version: str,
    gpus: int,
    active_parameters: Input,
    weight_bits: Input,
    first_proof_tokens: Input,
    reference: bool = False,
    gpu_count: Input | None = None,
) -> dict[str, QuantityTree]:
    """Every repetition-level formula of §12 over one repetition's recorded metrics.

    `active_parameters`, `weight_bits` and `first_proof_tokens` are (pointer, quantity) pairs
    from run.json `inputs` (the workload record's
    `model.parameters` and `precision.weight_bits` as copied at run time, §4.2 #20) and
    run.json `proofs[0]`; a quantity of None is a missing input. `gpu_count` is run.json
    `inputs.gpu_count`, the profile's GPU count (INV-DERIVE-8), input of D-GSPT-S; without it
    (a CPU-only test profile) there is no D-GSPT-S. Each formula is evaluated left to right as
    listed in FORMULAS (INV-DERIVE-5).
    `reference` is true for a `kind: reference` system (§4.5), whose D-TPP and D-SPAB-S are null
    (INV-DERIVE-6, INV-DERIVE-7).
    """
    out: dict[str, QuantityTree] = {}

    def metric(name: str) -> Input:
        return (f"{run_json}#/metrics/{name}", metrics.get(name) or out.get(name))

    def put(name: str, formula: str, unit: Unit, scope: Scope | None, inputs: list[Input]) -> None:
        compute = COMPUTE[formula]
        out[name] = derived(
            formula, harness_version, unit, scope, inputs, lambda x: compute(x, gpus)
        )

    # §6.1: every request of a workload covers the same number of tokens, so a
    # per-request figure is the per-token one times tokens covered over requests
    covered, requests = metric("tokens_covered_total"), metric("requests_count")
    for scope in RATE_SCOPES:
        sec = metric(_SECONDS[scope])
        tok = metric("tokens_covered_total")
        put(f"rate_{scope}", "D-RATE-S", Unit.TOKEN_PER_S, scope, [tok, sec])
        put(f"seconds_per_token_{scope}", "D-SPT-S", Unit.S_PER_TOKEN, scope, [sec, tok])
        if gpu_count is not None:  # a CPU-only test profile has no GPU count (INV-DERIVE-8)
            put(
                f"gpu_seconds_per_token_{scope}",
                "D-GSPT-S",
                Unit.GPU_S_PER_TOKEN,
                scope,
                [metric(f"seconds_per_token_{scope}"), gpu_count],
            )
        if gpu_count is not None:  # as D-GSPT-S: no GPU count, no GPU-seconds
            put(
                f"gpu_seconds_per_request_{scope}",
                "D-GSPR-S",
                Unit.GPU_S_PER_REQUEST,
                scope,
                [metric(f"seconds_per_token_{scope}"), gpu_count, covered, requests],
            )
        put(
            f"active_param_tokens_per_second_{scope}",
            "D-APT-S",
            Unit.PARAM_TOKEN_PER_S,
            scope,
            [metric(f"rate_{scope}"), active_parameters],
        )
        put(
            f"seconds_per_active_weight_bit_token_{scope}",
            "D-SPAB-S",
            Unit.S_PER_BIT_TOKEN,
            scope,
            [metric(f"seconds_per_token_{scope}"), active_parameters, weight_bits],
        )
    commit = [metric("commit_seconds"), metric("tokens_covered_total"), metric("requests_count")]
    for h in (1, 1000):
        put(
            f"commit_seconds_per_token_h{h}",
            f"D-COMMIT-AMORT-H{h}",
            Unit.S_PER_TOKEN,
            Scope.COMMIT,
            commit,
        )
    total = metric("tokens_covered_total")
    put(
        "proof_bytes_per_token",
        "D-BPT",
        Unit.B_PER_TOKEN,
        None,
        [metric("proof_bytes_total"), total],
    )
    put(
        "verify_seconds_per_token",
        "D-VSPT",
        Unit.S_PER_TOKEN,
        Scope.VERIFY,
        [metric("verify_seconds_total"), total],
    )
    put(
        "verify_single_thread_seconds_per_token",
        "D-VSPT-1T",
        Unit.S_PER_TOKEN,
        Scope.VERIFY_SINGLE_THREAD,
        [metric("verify_single_thread_seconds"), first_proof_tokens],
    )
    put("tokens_covered_per_proof", "D-TPP", Unit.TOKEN, None, [total, metric("proofs_count")])
    put("tokens_covered_per_request", "D-TPR", Unit.TOKEN_PER_REQUEST, None, [total, requests])
    put(
        "proof_bytes_per_request",
        "D-BPR",
        Unit.B_PER_REQUEST,
        None,
        [metric("proof_bytes_total"), requests],
    )
    put(
        "verify_seconds_per_request",
        "D-VSPR",
        Unit.S_PER_REQUEST,
        Scope.VERIFY,
        [metric("verify_seconds_total"), requests],
    )
    # proof size and check time on the D-SPAB-S basis: per token covered, per bit of active
    # weights (D-BPT and D-VSPT divide by tokens covered, as D-SPT-S does)
    put(
        "proof_bytes_per_active_weight_bit_token",
        "D-BPAB",
        Unit.B_PER_BIT_TOKEN,
        None,
        [metric("proof_bytes_per_token"), active_parameters, weight_bits],
    )
    put(
        "verify_seconds_per_active_weight_bit_token",
        "D-VSPAB",
        Unit.S_PER_BIT_TOKEN,
        Scope.VERIFY,
        [metric("verify_seconds_per_token"), active_parameters, weight_bits],
    )
    if reference:  # INV-DERIVE-6, INV-DERIVE-7: a reference row proves nothing (§4.5)
        for name, q in out.items():
            if formula_of(q)[0] in PROVER_ONLY:
                out[name] = _nulled(q, NullReason.NOT_APPLICABLE)
    return out


# Formulas that describe proving: null with `not_applicable` on a `kind: reference` row.
PROVER_ONLY = frozenset({"D-TPP", "D-SPAB-S", "D-BPAB", "D-VSPAB"})

# ---------------------------------------------------------------- configuration statistics

# Formula registry: every id a derived quantity may name in `source.ref` (INV-QTY-6).
FORMULAS = {
    "D-RATE-S": "T(S) / sec(S)",
    "D-SPT-S": "sec(S) / T(S)",
    "D-COST-1K-S": "D-SPT-S * 1000 * gpus * price / 3600 (gpus: inputs.gpu_count)",
    "D-GSPT-S": "D-SPT-S * gpus (gpus: inputs.gpu_count, the profile's gpu.count)",
    "D-COMMIT-AMORT-H1": "commit_seconds / (tokens_covered_total / requests_count * 1)",
    "D-COMMIT-AMORT-H1000": "commit_seconds / (tokens_covered_total / requests_count * 1000)",
    "D-APT-S": "D-RATE-S * active_parameters_per_token",
    "D-SPAB-S": "D-SPT-S / (active_parameters_per_token * weight_bits)",
    "D-BPT": "proof_bytes_total / tokens_covered_total",
    "D-BPAB": "D-BPT / (active_parameters_per_token * weight_bits)",
    "D-VSPAB": "D-VSPT / (active_parameters_per_token * weight_bits)",
    "D-VSPT": "verify_seconds_total / tokens_covered_total",
    "D-VSPT-1T": "first-proof single-thread verify seconds / first-proof tokens",
    "D-TPP": "tokens_covered_total / proofs_count",
    "D-TPR": "tokens_covered_total / requests_count",
    "D-GSPR-S": "D-SPT-S * gpus * tokens_covered_total / requests_count (gpus: inputs.gpu_count)",
    "D-COST-REQ-S": "D-COST-1K-S / 1000 * tokens_covered_total / requests_count",
    "D-BPR": "proof_bytes_total / requests_count",
    "D-VSPR": "verify_seconds_total / requests_count",
    "D-STAT": "over successful repetitions in repetition order: statistics.mean, "
    "statistics.stdev (n - 1, null when n < 2), min, max, statistics.median",
    # Level 1 boards (§4): the figures of §4.2 by number
    "D-L1-FURTHER": "§4.2 #1: sum over counted sessions of (r_N - prove.start) * held units / "
    "sum of their accepted replies (§5.1; pooled); range over each session's own value",
    "D-L1-FURTHER-FIXED-ADAPTER": "§4.2 #1, §4.3: sum over counted sessions of ((r_N - "
    "prove.start) - the adapter-reported fixed phases of the prover's start "
    "(adapter_phases.prove.<fixed_phases>, source adapter)) * held units / sum of their "
    "accepted replies (§5.1; pooled); a session's fixed part is taken only when its whole "
    "prove phases sum to its harness-timed prove call within 1 % and every named phase is "
    "reported, else 0; range over each session's own value",
    "D-L1-FURTHER-GENERATION": "§4.2 #2: sum over counted sessions of the generation phase's "
    "held seconds (between the §4.3 marks) / sum of their accepted replies (§5.1)",
    "D-L1-FURTHER-GENERATION-ADAPTER": "§4.2 #2: sum over counted sessions of the "
    "adapter-reported generation phase (adapter_phases.prove.<generation_phase>, source "
    "adapter) * held units / sum of their accepted replies (§5.1); only when each session's "
    "reported prove phases sum to its harness-timed prove call within 1 % (§4.3)",
    "D-L1-FURTHER-PROVING": "§4.2 #3: c (D-L1-FURTHER or D-L1-FURTHER-FIXED-ADAPTER) - "
    "D-L1-FURTHER-GENERATION, pooled the same way",
    "D-L1-FURTHER-PROVING-ADAPTER": "§4.2 #3: c (D-L1-FURTHER or D-L1-FURTHER-FIXED-ADAPTER) - "
    "D-L1-FURTHER-GENERATION-ADAPTER, pooled the same way",
    "D-L1-MULTIPLE": "§4.2 #4: c (D-L1-FURTHER or D-L1-FURTHER-FIXED-ADAPTER) / the baseline's "
    "held GPU-seconds per reply",
    "D-L1-PROVING-MULTIPLE": "§4.2 #5: D-L1-FURTHER-PROVING / the baseline's held GPU-seconds "
    "per reply",
    "D-L1-ONE-TIME-SECONDS": "§4.2 #7: mean over counted sessions of ((prove.start - "
    "commit.start) + the restore's seconds) * held units + the stored setup's held seconds",
    "D-L1-ONE-TIME-SECONDS-FIXED-ADAPTER": "§4.2 #7, §4.3: D-L1-ONE-TIME-SECONDS + the mean "
    "over counted sessions of the adapter-reported fixed phases of the prover's start "
    "(adapter_phases.prove.<fixed_phases>, source adapter) * held units, each taken under the "
    "rule of D-L1-FURTHER-FIXED-ADAPTER",
    "D-L1-ONE-TIME-MARK": "§4.2 #8: ceil((1 - one_time_share) / one_time_share * "
    "F (D-L1-ONE-TIME-SECONDS or its FIXED-ADAPTER form) / c (D-L1-FURTHER or "
    "D-L1-FURTHER-FIXED-ADAPTER)), the fewest replies at which the one-time work is "
    "at most one_time_share of the total",
    "D-L1-BASELINE-RATE": "§4.5: r_c = timed replies / (timed span * gpus) at concurrency c",
    "D-L1-BASELINE": "§4.5: 1 / r_c at full load, the lowest c with r_c >= (1 - plateau) * max r",
    "D-L1-FURTHER-TOKENS": "§4.2 #10: the request's output_tokens / c (D-L1-FURTHER or "
    "D-L1-FURTHER-FIXED-ADAPTER); range "
    "output_tokens / the largest and / the smallest session value",
    "D-L1-SERVED-RATE": "§4.2 #11: the request's output_tokens / the serving baseline's "
    "held seconds per reply at full load (§4.5)",
    "D-L1-ENDED-EARLY": "§3.1, §4.8: over the counted sessions' accepted replies (§5.1), those "
    "whose claimed reply holds fewer than the request's output_tokens (it ended at a declared "
    "end token, or the writer cut it); range over each session's own count",
    "D-L1-TOKENS-PROVED": "§3.1, §4.8: over the counted sessions, the sum of the claimed reply "
    "tokens of every accepted reply (§5.1); range over each session's own sum",
    "D-L1-CPU-PER-REPLY": "§4.2 #12: mean over counted sessions of prove_cpu_seconds / its "
    "accepted replies (§5.1)",
    "D-L1-CPUS-BUSY": "§4.2 #12: mean over counted sessions of prove_cpu_seconds / "
    "prove_call_seconds",
    "D-L1-HOST-MEMORY": "§4.2 #12: mean over counted sessions of prove_host_memory_peak_anon "
    "/ 2^30",
    "D-L1-VERIFY-PER-REPLY": "§4.2 #13: mean over counted sessions of the re-verify's summed "
    "seconds over every proof that gave a verdict, accepted or not, / the requests they cover, "
    "from re-verifies on a separate host with no GPU",
}


def statistic(inputs: Sequence[Input], failed: Sequence[str], version: str) -> QuantityTree:
    """D-STAT over one metric's per-repetition values, ordered by repetition (INV-DERIVE-1).

    `inputs` holds one (pointer, quantity) per successful repetition and `failed` one pointer
    per failed repetition (its run.json failure record). Null values are left out of n. With
    no value at all the result is null: `step_failed` when every repetition failed
    (INV-QTY-8), otherwise the inputs' own null reason as a plain quantity.
    """
    present = [q for _, q in inputs if q is not None]
    units = {str(q["unit"]) for q in present}
    scopes = {q["scope"] for q in present}
    if len(units) > 1 or len(scopes) > 1:
        raise IProofsError(
            ErrorKind.INTERNAL, f"D-STAT over mixed units {units} or scopes {scopes}"
        )
    unit = Unit(units.pop()) if units else Unit.COUNT
    scope_value = scopes.pop() if scopes else None
    scope = None if scope_value is None else Scope(str(scope_value))
    values = [float(v) for q in present if isinstance(v := q["value"], int | float)]
    if not values and present:  # every input is null: derived() returns their null reason
        return derived("D-STAT", version, unit, scope, inputs, lambda _: 0.0)
    n = len(values)
    if n == 0:
        if not failed:
            raise IProofsError(ErrorKind.INTERNAL, "D-STAT over no repetition at all")
        out = derived("D-STAT", version, unit, scope, [(r, None) for r in failed], lambda _: 0.0)
        out["null_reason"] = str(NullReason.STEP_FAILED)
        out["stats"] = {
            "n": 0,
            "n_failed": len(failed),
            "mean": None,
            "stdev": None,
            "min": None,
            "max": None,
            "median": None,
        }
        return out
    mean = statistics.mean(values)
    stats = {
        "n": n,
        "n_failed": len(failed),
        "mean": mean,
        "stdev": statistics.stdev(values) if n >= 2 else None,
        "min": min(values),
        "max": max(values),
        "median": statistics.median(values),
    }
    valued = [(ref, q) for ref, q in inputs if q is not None and q["value"] is not None]
    out = derived("D-STAT", version, unit, scope, valued, lambda _: mean)
    out["stats"] = stats
    return out


# ---------------------------------------------------------------- tokens covered


def tokens_per_proof(
    kind: str,
    shape: Shape,
    declared: int | None,
    proof_id: str,
    start: int = 0,
    output: int | None = None,
) -> tuple[int, int]:
    """(prompt, output) positions one proof binds (§6.1, INV-TOK-1).

    `kind` is `system.yaml` `proofs.tokens_covered`; `declared` is the adapter's per-proof
    count from out.json, if it sent one. `start`: the positions of a start token the system is
    proved on before the level's ids (§3.2: 1 for FlashProve 2's `fastest`, whose proof holds
    513 + 512 positions), counted with the prompt. `output`: the proof's claimed reply tokens
    where the system declares end tokens (§3.1), so a reply that ended early binds its own; the
    shape's output tokens otherwise. A count that disagrees with the harness count, or that the
    shape cannot hold, is an `adapter` error at step `prove` (INV-ADAPTER-7).
    """
    prompt_tokens = shape.prompt_tokens + start
    if kind == "window":
        counted = (prompt_tokens, 0)
    elif kind == "prompt_plus_output":
        counted = (prompt_tokens, shape.output_tokens if output is None else output)
    elif kind == "declared_per_proof":
        limit = prompt_tokens + shape.output_tokens
        if declared is None or not 1 <= declared <= limit:
            raise IProofsError(
                ErrorKind.ADAPTER,
                f"proof {proof_id}: declared tokens_covered {declared} outside 1..{limit}",
                step="prove",
            )
        prompt = min(declared, prompt_tokens)
        return prompt, declared - prompt
    else:
        raise IProofsError(ErrorKind.CONFIG, f"unknown proofs.tokens_covered {kind!r}")
    if declared is not None and declared != sum(counted):
        raise IProofsError(
            ErrorKind.ADAPTER,
            f"proof {proof_id}: adapter tokens_covered {declared} != harness count {sum(counted)}",
            step="prove",
        )
    return counted


def tokens_metrics(per_proof: Sequence[tuple[int, int]], run_json: str) -> dict[str, QuantityTree]:
    """tokens_covered_total, _prompt and _output over the run's proofs (§4.2)."""
    ref = f"{run_json}#/proofs"
    values = {
        "tokens_covered_total": sum(p + o for p, o in per_proof),
        "tokens_covered_prompt": sum(p for p, _ in per_proof),
        "tokens_covered_output": sum(o for _, o in per_proof),
    }
    return {name: measured(v, Unit.TOKEN, None, ref, None) for name, v in values.items()}


def honest_verdict_failure(verdicts: Mapping[str, str]) -> IProofsError | None:
    """INV-TOK-2: a repetition with any honest proof not accepted fails at `verify`."""
    bad = {pid: v for pid, v in sorted(verdicts.items()) if v != "accept"}
    if not bad:
        return None
    return IProofsError(
        ErrorKind.ADAPTER, f"INV-TOK-2: honest proofs not accepted: {bad}", step="verify"
    )


# ---------------------------------------------------------------- recompute (gate G4)


class UnknownFormula(Exception):
    """A derived quantity names a formula id that is not in the registry (DER-2)."""


def formula_of(q: Mapping[str, object]) -> tuple[str, str]:
    """(formula id, harness version) from `source.ref` = `derive:<id>@<version>`."""
    source = q["source"]
    assert isinstance(source, Mapping)
    ref = str(source["ref"])
    if not ref.startswith("derive:") or "@" not in ref:
        raise UnknownFormula(ref)
    formula, version = ref.removeprefix("derive:").split("@", 1)
    return formula, version


def recompute(
    q: Mapping[str, object], inputs: Sequence[Input], gpus: int, *, reference: bool = False
) -> QuantityTree:
    """Re-evaluate a stored derived quantity from its resolved inputs, in stored order.
    `reference` is true for a run of a `kind: reference` system (INV-DERIVE-6, INV-DERIVE-7)."""
    formula, version = formula_of(q)
    scope = None if q["scope"] is None else Scope(str(q["scope"]))
    if formula == "D-STAT":
        stats = q.get("stats")
        if isinstance(stats, Mapping) and stats["n"] == 0:
            fresh = statistic([], [ref for ref, _ in inputs], version)
        else:
            n_failed = int(stats["n_failed"]) if isinstance(stats, Mapping) else 0
            fresh = statistic(inputs, [f"failed:{i}" for i in range(n_failed)], version)
        fresh_stats = fresh.get("stats")
        if isinstance(stats, Mapping) and "median" not in stats and isinstance(fresh_stats, dict):
            fresh_stats.pop("median", None)  # a statistic stored before the median
        return fresh
    if formula not in COMPUTE:
        raise UnknownFormula(formula)
    compute = COMPUTE[formula]
    out = derived(formula, version, Unit(str(q["unit"])), scope, inputs, lambda x: compute(x, gpus))
    if reference and formula in PROVER_ONLY:  # INV-DERIVE-6, INV-DERIVE-7
        return _nulled(out, NullReason.NOT_APPLICABLE)
    return out


def _nulled(out: QuantityTree, reason: NullReason) -> QuantityTree:
    return {**out, "value": None, "null_reason": str(reason)}


# ---------------------------------------------------------------- Level 1 cost (§4)

MISSING_MARK = "missing generation mark"
MARKS_OUT_OF_ORDER = "generation marks out of order"


def generation_seconds(marks: object) -> tuple[float | None, str | None]:
    """§4.3: (seconds between the `generation.start` and `generation.end` marks, None);
    (None, None) when the run has neither mark (no phase of its own); (None, MISSING_MARK)
    when it has only one; (None, MARKS_OUT_OF_ORDER) when the end comes before the start."""
    found = {str(m.get("name")): m.get("mono_ns") for m in marks if isinstance(m, Mapping)} \
        if isinstance(marks, list) else {}  # fmt: skip
    start, end = found.get("generation.start"), found.get("generation.end")
    if start is None and end is None:
        return None, None
    if not isinstance(start, int) or not isinstance(end, int) or bool in (type(start), type(end)):
        return None, MISSING_MARK
    if end < start:
        return None, MARKS_OUT_OF_ORDER
    return (end - start) / 1e9, None


@dataclass(frozen=True)
class Pooled:
    """A cost pooled over counted sessions (§4.2 #1): the sessions' summed held seconds over
    their summed replies, with each session's own per-reply value for the range and n."""

    value: float
    low: float
    high: float
    median: float
    n: int


def pooled_per_reply(sessions: Sequence[tuple[float, int]]) -> Pooled:
    """§4.2 #1: `sessions` holds (held seconds, accepted replies) per counted session (§5.1: a
    reply the verifier did not accept is in no figure, its held time charged to the accepted
    ones). The figure sums the costs before dividing (a cost of the pool, never a mean of
    ratios); the range and the median are over each session's own held seconds over its
    replies."""
    if not sessions or any(r < 1 or s < 0 for s, r in sessions):
        raise IProofsError(ErrorKind.INTERNAL, "§4.2 pools sessions of at least one reply and "
                           "no negative held time")  # fmt: skip
    own = [s / r for s, r in sessions]
    total = sum(s for s, _ in sessions) / sum(r for _, r in sessions)
    return Pooled(total, min(own), max(own), statistics.median(own), len(sessions))


def held_seconds(prove_start_ns: int, times_ns: Sequence[int], units: int) -> float:
    """§4.2 #1: the held-hardware seconds of a session from the start of `prove` to the release
    of its last reply, `units` the GPUs it held; generation included wherever
    it happens. Not yet divided by the session's replies: `pooled_per_reply` does."""
    if not times_ns or max(times_ns) < prove_start_ns:
        raise IProofsError(ErrorKind.INTERNAL, "§4.2 over a session with no reply released "
                           "after prove started")  # fmt: skip
    return (max(times_ns) - prove_start_ns) / 1e9 * units


def fixed_seconds(phases: Mapping[str, float], names: Sequence[str], units: int) -> float:
    """§4.3: the fixed work of a prover's start in held seconds, the adapter-reported prove
    `phases` that `system.yaml` names (`fixed_phases`) summed, on `units`. The caller takes it
    only once the phases pass the 1 % rule (`phases_within`)."""
    if not names or units < 1 or any(n not in phases or phases[n] < 0 for n in names):
        raise IProofsError(ErrorKind.INTERNAL, "§4.3 sums reported fixed phases of a start, "
                           "each at least 0 s, on at least one GPU")  # fmt: skip
    return sum(phases[n] for n in names) * units


def further_seconds(held: float, fixed: float) -> float:
    """§4.2 #1: the held seconds of a session that count toward its replies, `held` (from the
    start of `prove` to the last release) less the fixed work of the prover's start, which
    moves to the one-time work (§4.3). Not yet divided by the session's replies."""
    if not 0 <= fixed <= held:
        raise IProofsError(ErrorKind.INTERNAL, "§4.3 moves at most the held seconds of a "
                           "session and never a negative time")  # fmt: skip
    return held - fixed


def one_time_seconds(
    commit_start_ns: int,
    prove_start_ns: int,
    units: int,
    restore_seconds: float = 0.0,
    fixed: float = 0.0,
) -> float:
    """§4.2 #7: the session's own part of the one-time work in held seconds: from the start of
    `commit` to the start of `prove` (the commit call and the harness taking its files), plus the
    restore of a stored setup, on `units`, plus `fixed`, the fixed work of the prover's start
    moved out of `prove` (§4.3), already in held seconds. A stored setup's own held seconds are
    added by the caller."""
    if prove_start_ns < commit_start_ns or restore_seconds < 0 or fixed < 0:
        raise IProofsError(ErrorKind.INTERNAL, "§4.2: prove started before commit")
    return ((prove_start_ns - commit_start_ns) / 1e9 + restore_seconds) * units + fixed


def one_time_mark(one_time: float, reply: float, share: float) -> int:
    """§4.2 #8: the fewest replies at which the one-time work F is at most `share` of the
    total, ceil((1 - s) / s x F / c), F and c in held GPU-seconds. Computed in rationals of the
    values as printed (their shortest decimal form), so s = 0.05 gives the factor 19 and a reader
    who recomputes the mark from the printed F and c gets the same count."""
    s = Fraction(str(share))
    if not 0 < s < 1 or one_time < 0 or reply <= 0:
        raise IProofsError(ErrorKind.INTERNAL, "§4.2's mark needs 0 < s < 1 and a positive "
                           "cost per reply")  # fmt: skip
    return math.ceil((1 - s) / s * Fraction(str(one_time)) / Fraction(str(reply)))


# §4.3: an adapter's reported split is taken only when the prove phases it reports sum to the
# harness-timed prove call within this share of the call
ADAPTER_PHASE_TOLERANCE = 0.01

# a reported phase named `<phase>__<part>` is a part of another reported phase (SASH's stored
# records report `prove__prompt`, `prove__reply`, `prove__rest`); the sum counts whole phases
PART = "__"


def whole_phases(phases: Mapping[str, float]) -> dict[str, float]:
    """§4.3: the reported phases that are not a part of another (no `__` in the name)."""
    return {k: v for k, v in phases.items() if PART not in k}


def phases_within(phases: Mapping[str, float], call_seconds: float,
                  tolerance: float = ADAPTER_PHASE_TOLERANCE) -> bool:  # fmt: skip
    """§4.3: whether an adapter's reported prove phases sum to the harness-timed prove call
    within `tolerance` of the call, the condition under which the board splits a further
    reply by them."""
    if call_seconds <= 0 or not phases:
        return False
    return abs(sum(phases.values()) - call_seconds) <= tolerance * call_seconds


def served_rate(tokens: int, seconds_per_reply: float) -> float:
    """§4.2 #10, #11: the request's reply tokens over held seconds per reply (the proved
    rate over c, the served rate over b). Served over proved is the total multiple."""
    if tokens < 1 or seconds_per_reply <= 0:
        raise IProofsError(ErrorKind.INTERNAL, "§4.2 needs a positive held time per reply and "
                           "a request with reply tokens")  # fmt: skip
    return tokens / seconds_per_reply


@dataclass(frozen=True)
class EndedEarly:
    """§3.1, §4.8 for a row whose system declares end tokens: over its counted sessions, the
    replies that ended early (shorter than the request) and the reply tokens proved, with each
    session's own (ended early, tokens proved) for the range and n."""

    replies: int
    tokens: int
    sessions: tuple[tuple[int, int], ...]


def ended_early(sessions: Sequence[Sequence[int]], tokens: int) -> EndedEarly:
    """§3.1, §4.8: `sessions` holds each counted session's reply lengths, `tokens` the
    request's reply tokens. A reply under `tokens` ended early; the tokens proved are the sum
    of the lengths."""
    if not sessions or tokens < 1 or any(not 1 <= n <= tokens for s in sessions for n in s):
        raise IProofsError(ErrorKind.INTERNAL, f"§3.1 counts sessions of replies of 1 to "
                           f"{tokens} tokens")  # fmt: skip
    own = tuple((sum(n < tokens for n in s), sum(s)) for s in sessions)
    return EndedEarly(sum(e for e, _ in own), sum(t for _, t in own), own)
