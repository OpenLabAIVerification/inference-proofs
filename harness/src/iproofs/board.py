"""The Level 1 board (STANDARD.md §4, §9): `releases/<release>/board.json`, schema `board/2`.

`build_board` reads stored records only (the release's runs, the rungs' fidelity run records,
top-token scores and stored KL values, the baseline runs, the claim cards and
`reference/<release>.yaml`) and returns a `board/2` tree; it writes nothing and reads no clock,
so the same records give the same bytes. Every row carries the twenty figures of §4.2 or lists
the ones it lacks, with the reason (§4.1). The order rule (§9) is a set of pure functions over
`RowSummary` values.
"""

import json
import statistics
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from math import fsum
from pathlib import Path
from typing import Any

from iproofs import __version__, capture, formats, versions
from iproofs.checks import (
    CHECKS,
    HELD,
    RowSessions,
    Session,
    accepted_requests,
    checks_from,
    field_of,
    int_of,
    level_id,
    rel,
    release_run_dirs,
    row_identity,
    row_sessions,
    started_at,
)
from iproofs.controls import LEVEL_SUITE
from iproofs.derive import (
    PART,
    QuantityTree,
    ended_early,
    fixed_seconds,
    further_seconds,
    generation_seconds,
    held_seconds,
    one_time_mark,
    one_time_seconds,
    phases_within,
    pooled_per_reply,
    served_rate,
    whole_phases,
)
from iproofs.end_tokens import row_ends
from iproofs.errors import ErrorKind, IProofsError
from iproofs.fidelity import (
    RUN_RECORD,
    Bar,
    NoBar,
    RowResult,
    StoredFidelity,
    control_sets,
    fidelity_dir,
    row_fidelity,
    row_replies,
    rung_bar,
    session_replies,
)
from iproofs.glyph import (
    HOLLOW,
    NOT_READ,
    Coverage,
    faithful_model,
    glyph,
    load_properties,
    statement_petals,
)
from iproofs.level import constant_digests, constants_match, level_digest, level_file
from iproofs.model import card_path
from iproofs.proof_build import load_proof_build
from iproofs.proved_prompt import row_start
from iproofs.provenance import file_digest
from iproofs.quantity import TIME_UNITS, Grade, NullReason, Scope, SourceKind, Unit
from iproofs.runview import REVERIFY_DIR, RunView
from iproofs.serialize import load_yaml
from iproofs.setups import SETUP_RECORD, SETUPS, record_problems
from iproofs.top_token import NO_ROW, Replies, rung_block, rung_scores, top_token_dir

# The constants a serving run used and must share with the level to be the baseline (§3.1)
BASELINE_CONSTANTS = ("request", "prompts", "baseline")
# §11.4: what a record made before STANDARD.md cannot give; the board adds the commit
NOT_RECORDED = "not recorded before STANDARD.md"
NOT_STATED = "not stated"  # §4.4: the publisher's silence, printed as such
MARKS, ADAPTER = "marks", "adapter"  # §4.3: where a generation part comes from
NOT_ON_VERIFIER_HOST = "not measured on verifier-cpu-hosted"  # §4.2 #13
NOT_READ_AT_PIN = "not read at the pin"  # §4.2 #20

# ---------------------------------------------------------------- order rule (§9)


@dataclass(frozen=True, slots=True)
class RowSummary:
    """What §9 reads of one row: whether it passed the six checks and carries every required
    figure, its pooled proving multiple (§4.2 #5) and each counted session's own."""

    system: str
    passed: bool
    complete: bool
    multiple: float | None = None
    sessions: tuple[float, ...] = ()
    earlier: bool = False  # §9: an earlier version of a prover on the board

    @property
    def ranked(self) -> bool:
        """§4.1, §9: a row of a prover's current version that passed the six checks with every
        figure of §4.2."""
        return (not self.earlier and self.passed and self.complete and self.multiple is not None
                and bool(self.sessions))  # fmt: skip


def placed_above(a: RowSummary, b: RowSummary, margin: float) -> bool:
    """§9: A above B when A's pooled proving multiple is at most (1 - margin) times B's and
    A's highest session proving multiple is below B's lowest."""
    if a.multiple is None or b.multiple is None or not a.sessions or not b.sessions:
        return False
    return a.multiple <= (1 - margin) * b.multiple and max(a.sessions) < min(b.sessions)


def positions(rows: Sequence[RowSummary], margin: float) -> dict[str, int]:
    """§9: each ranked row's position, 1 plus the number of ranked rows placed above it."""
    ranked = [r for r in rows if r.ranked]
    return {
        r.system: 1 + sum(placed_above(o, r, margin) for o in ranked if o is not r) for r in ranked
    }


def order(rows: Sequence[RowSummary], margin: float) -> list[tuple[RowSummary, int | None]]:
    """§9: ranked rows by position (equal positions alphabetical), then every other row
    alphabetical, the earlier versions of a prover last. Pairs (row, position or None)."""
    at = positions(rows, margin)
    ranked = sorted((r for r in rows if r.ranked), key=lambda r: (at[r.system], r.system))
    rest = sorted((r for r in rows if not r.ranked), key=lambda r: (r.earlier, r.system))
    return [(r, at.get(r.system)) for r in (*ranked, *rest)]


# ---------------------------------------------------------------- quantities


def _quantity(
    value: float | None,
    unit: Unit,
    scope: Scope | None,
    formula: str,
    inputs: Sequence[str],
    note: str | None = None,
    reason: NullReason = NullReason.MISSING_INPUT,
) -> QuantityTree:
    """A quantity the board computes from record fields that are not quantities (release times,
    events, metrics), with its inputs as pointers. A null one carries why in `note`."""
    out: QuantityTree = {
        "value": value,
        "unit": str(unit),
        "scope": None if scope is None else str(scope),
        "grade": str(Grade.DERIVED),
        "source": {
            "kind": str(SourceKind.DERIVATION),
            "ref": f"derive:{formula}@{__version__}",
            "inputs": list(inputs) or ["(no input)"],
        },
        "null_reason": None if value is not None else str(reason),
    }
    if note:
        out["note"] = note[:500]
    return out


def _stats(n: int, mean: float, low: float, high: float, median: float,
           stdev: float | None = None) -> dict[str, object]:  # fmt: skip
    return {"n": n, "n_failed": 0, "mean": mean, "stdev": stdev, "min": low, "max": high,
            "median": median}  # fmt: skip


def _mean(values: Sequence[float | None], unit: Unit, scope: Scope | None, formula: str,
          inputs: Sequence[str], cause: str) -> QuantityTree:  # fmt: skip
    """The mean over counted sessions with its range, or null with `cause` when a session has
    no value or there is no session."""
    if not values or any(v is None for v in values):
        return _quantity(None, unit, scope, formula, inputs, cause)
    xs = [float(v) for v in values if v is not None]
    out = _quantity(statistics.mean(xs), unit, scope, formula, inputs)
    out["stats"] = _stats(len(xs), statistics.mean(xs), min(xs), max(xs), statistics.median(xs),
                          statistics.stdev(xs) if len(xs) >= 2 else None)  # fmt: skip
    return out


def _pooled(pairs: Sequence[tuple[float | None, int]], unit: Unit, formula: str,
            inputs: Sequence[str], cause: str) -> QuantityTree:  # fmt: skip
    """§4.2 #1: a cost pooled over the counted sessions (summed held seconds over summed
    replies), its range and median each session's own; null with `cause` when a session lacks
    it."""
    if not pairs or any(v is None for v, _ in pairs):
        return _quantity(None, unit, Scope.PROVE_SESSION, formula, inputs, cause)
    p = pooled_per_reply([(float(v), r) for v, r in pairs if v is not None])
    out = _quantity(p.value, unit, Scope.PROVE_SESSION, formula, inputs)
    out["stats"] = _stats(p.n, p.value, p.low, p.high, p.median)
    return out


def _map(q: QuantityTree, f: Callable[[float], float], unit: Unit, formula: str,
         inputs: Sequence[str], cause: str | None,
         decreasing: bool = False) -> QuantityTree:  # fmt: skip
    """`f` of a pooled or mean figure and of its range, at the figure's own scope: a division by
    the baseline or the request's tokens over it. Null when `q` is, or with
    `cause` when the other operand is missing. `decreasing` swaps the range's ends."""
    v, scope = q.get("value"), q.get("scope")
    if not isinstance(v, int | float) or cause is not None:
        why = cause if cause is not None else str(q.get("note") or q.get("null_reason"))
        return _quantity(None, unit, None if scope is None else Scope(str(scope)), formula,
                         inputs, why)  # fmt: skip
    out = _quantity(f(float(v)), unit, None if scope is None else Scope(str(scope)), formula,
                    inputs)  # fmt: skip
    stats = q.get("stats")
    if isinstance(stats, dict):
        low, high = f(float(stats["min"])), f(float(stats["max"]))
        if low != high and decreasing != (low > high):
            raise IProofsError(ErrorKind.INTERNAL, f"{formula}: the range runs the wrong way")
        out["stats"] = _stats(int(stats["n"]), f(float(v)), min(low, high), max(low, high),
                              f(float(stats["median"])))  # fmt: skip
    return out


# ---------------------------------------------------------------- sessions' figures (§4.2, §4.3)


def bound_gpus(run: RunView) -> int | None:
    """The GPUs the session bound: `machine.gpu.bound_indices`, a single `bound_index`, else
    run.json `inputs.gpu_count`."""
    gpu = run.get("manifest", "machine", "gpu")
    if isinstance(gpu, dict):
        indices = gpu.get("bound_indices")
        if isinstance(indices, list) and indices:
            return len(indices)
        if isinstance(gpu.get("bound_index"), int):
            return 1
    count = run.get("run", "inputs", "gpu_count", "value")
    return count if isinstance(count, int) and count > 0 else None


def reply_times(run: RunView) -> list[int]:
    """Each request's reply release: the last release among its proofs (a request proved in
    several proofs releases its reply with its last one)."""
    by_request: dict[object, int] = {}
    proofs = run.run.get("proofs")
    for i, p in enumerate(proofs if isinstance(proofs, list) else []):
        t = p.get("release_mono_ns") if isinstance(p, dict) else None
        if isinstance(t, int):
            key = p.get("request_index", f"proof-{i}")
            by_request[key] = max(t, by_request.get(key, t))
    return sorted(by_request.values())


def _event(run: RunView, name: str) -> int | None:
    events = run.run.get("events")
    for e in events if isinstance(events, list) else []:
        if isinstance(e, dict) and e.get("event") == name and isinstance(e.get("mono_ns"), int):
            return int(e["mono_ns"])
    return None


def _profile(run: RunView) -> str | None:
    found = run.get("manifest", "profile", "prover")
    return found if isinstance(found, str) and found else None


@dataclass(frozen=True, slots=True)
class Setup:
    """A stored setup a session reused (§4.2 #7): its record, the profile it held and its own
    held seconds, and what the session's restore of it took."""

    id: str
    record: str
    profile: str
    seconds: float
    restore_seconds: float


def _setup_of(run: RunView, root: Path) -> Setup | str | None:
    """The setup a session reused (run.json `setup`), its record read from
    `<results>/<release>/<system>/_setups/<setup id>/setup.json` beside the session and checked
    against the digest the session recorded; None when the session reused none, or why the
    record cannot give its figures. A record whose digest is not the one the session names
    stops the board."""
    ref = run.run.get("setup")
    if not isinstance(ref, dict):
        return None
    sid = str(ref.get("setup_id"))
    path = run.path.parent / SETUPS / sid / SETUP_RECORD
    if not path.is_file():
        return f"the setup record {sid} is not stored"
    got = file_digest(path)
    if got != ref.get("record_digest"):
        raise IProofsError(ErrorKind.INTEGRITY, f"{path}: digest {got}; the session "
                           f"{run.run_id} names {ref.get('record_digest')}")  # fmt: skip
    doc = json.loads(path.read_text())
    problems = record_problems(doc)
    if problems:
        raise IProofsError(ErrorKind.INTEGRITY, f"{path}: {problems[0]}")
    spent = (doc.get("gpu_seconds") or {}).get("value")
    profile = (doc.get("profile") or {}).get("prover")
    restore = (ref.get("restore_seconds") or {}).get("value")
    if not isinstance(spent, int | float) or not isinstance(profile, str):
        return f"the setup record {sid} holds no held seconds or no profile"
    if not isinstance(restore, int | float):
        return f"the session {run.run_id} records no restore time of its setup"
    return Setup(sid, rel(root, path), profile, float(spent), float(restore))


def _prove_phases(run: RunView) -> tuple[dict[str, float], dict[str, object] | None,
                                         str | None]:  # fmt: skip
    """§4.3: the prove phases the adapter reports, with the check of their whole phases against
    the harness-timed prove call: (phases, check, None) when they sum to it within 1 %, else
    (phases, check or None, why)."""
    found = run.get("run", "adapter_phases", "prove")
    phases = {str(k): float(v["value"]) for k, v in found.items()
              if isinstance(v, dict) and isinstance(v.get("value"), int | float)} \
        if isinstance(found, dict) else {}  # fmt: skip
    call = run.get("run", "metrics", "prove_call_seconds", "value")
    if not isinstance(call, int | float):
        return phases, None, "no harness-timed prove call"
    whole = whole_phases(phases)
    within = phases_within(whole, float(call))
    check: dict[str, object] = {"run_id": run.run_id, "phases_seconds": sum(whole.values()),
                                "prove_call_seconds": float(call), "within": within}  # fmt: skip
    if not within:
        return phases, check, (f"the adapter's prove phases sum to {sum(whole.values()):.1f} s, "
                               f"the prove call took {float(call):.1f} s")  # fmt: skip
    return phases, check, None


def _adapter_split(run: RunView, phase: str) -> tuple[float | None, str | None,
                                                      dict[str, object] | None]:  # fmt: skip
    """§4.3: the seconds the adapter reports for its generation phase `phase` of `prove`, once
    the whole prove phases it reports sum to the harness-timed prove call within 1 %:
    (seconds, None, check); else (None, why, check or None)."""
    phases, check, why = _prove_phases(run)
    if phase not in phases:
        return None, f"the adapter reports no {phase} phase of prove", None
    if why is not None:
        return None, why, check
    return phases[phase], None, check


def _adapter_fixed(run: RunView, names: Sequence[str], units: int, held: float,
                   generation: float | None, phase: str | None
                   ) -> tuple[float, str | None, dict[str, object] | None]:  # fmt: skip
    """§4.3: the fixed work of the prover's start in held seconds, the prove phases `names`
    (`system.yaml` `fixed_phases`) summed on `units`, once the adapter's whole prove phases sum
    to the harness-timed prove call within 1 % and every name is reported: (seconds, None,
    check). Else (0, why, check or None): the session's c is charged whole."""
    phases, check, why = _prove_phases(run)
    missing = [n for n in names if n not in phases]
    if missing:
        return 0.0, f"the adapter reports no {missing[0]} phase of prove", None
    if why is not None:
        return 0.0, why, check
    shared = [n for n in names if n == phase or PART in n]
    if shared:
        return 0.0, f"the fixed phase {shared[0]} is the generation or a part of a phase", check
    fixed = fixed_seconds(phases, names, units)
    if fixed + (generation or 0.0) > held:
        return 0.0, (f"the start's fixed work ({fixed:.1f} GPU-s) and the generation exceed the "
                     f"held {held:.1f} GPU-s"), check  # fmt: skip
    return fixed, None, check


def _not_accepted(s: Session, accepted: Sequence[int]) -> list[dict[str, object]]:
    """§5.1: each proof of a request of the session whose reply was not accepted (an index not
    in `accepted`), in record order, with its verdict and the verifier's exit code and last line
    as the re-verify stored them (`<re-verify>/verifier/<proof id>.json`; null where none is
    stored)."""
    verdicts = s.run.verdicts()
    folder = f"{s.run.reverify_dir or REVERIFY_DIR}/verifier"
    out: list[dict[str, object]] = []
    for p in s.run.run.get("proofs") or ():  # type: ignore[attr-defined]
        index = p.get("request_index") if isinstance(p, dict) else None
        if not isinstance(index, int) or index in accepted:
            continue
        pid = str(p.get("proof_id"))
        path = s.run.path / folder / f"{pid}.json"
        doc = json.loads(path.read_text()) if path.is_file() else {}
        code, last = doc.get("raw_exit_code"), doc.get("raw_last_line")
        record = f"{s.path}/{folder}/{pid}.json" if path.is_file() else None
        out.append({"slot": s.slot, "run_id": s.run_id, "request_index": index, "proof_id": pid,
                    "verdict": verdicts.get(pid),
                    "exit_code": code if isinstance(code, int) else None,
                    "last_line": last[:500] if isinstance(last, str) else None,
                    "record": record})  # fmt: skip
    return out


@dataclass(frozen=True, slots=True)
class SessionFigures:
    """§4.2 for one counted session of N = `asked` requests, of which `replies` were accepted
    (§5.1: every per-reply figure divides by them), on `units` bound GPUs. Held seconds are
    summed over the GPUs. A None says the record cannot give the figure; the matching cause
    says why."""

    session: Session
    units: int | None
    replies: int  # the accepted replies, the divisor of every per-reply figure (§5.1)
    asked: int  # N, the session's requests
    held: float | None  # from the start of prove to the last reply, fixed work included
    generation: float | None  # #2
    split: str | None  # MARKS or ADAPTER
    cause: str | None  # why `held` or `generation` is None
    check: dict[str, object] | None  # the adapter phases' sum against the prove call
    one_time: float | None  # #7: the session's own part, held seconds, fixed work included
    setup: Setup | None
    one_time_cause: str | None
    # §4.3: the fixed work of the prover's start moved from c to F, held seconds (0 when the
    # system names no fixed phase or the record cannot give it), with the check of the
    # adapter's phases and why it was not moved where `system.yaml` names fixed phases
    fixed: float = 0.0
    fixed_check: dict[str, object] | None = None
    fixed_cause: str | None = None
    # §5.1: each proof of a request not accepted, with its verdict, exit code and last line
    not_accepted: tuple[dict[str, object], ...] = ()

    @property
    def further(self) -> float | None:
        """#1 before the division by N: the held seconds less the start's fixed work."""
        return None if self.held is None else further_seconds(self.held, self.fixed)

    @property
    def per_reply(self) -> float | None:
        further = self.further
        return None if further is None else further / self.replies

    @property
    def proving(self) -> float | None:
        """#3 before the division by N: c's held seconds less the generation."""
        further = self.further
        return None if further is None or self.generation is None \
            else further - self.generation  # fmt: skip

    @property
    def one_time_seconds(self) -> float | None:
        if self.one_time is None:
            return None
        return self.one_time + (self.setup.seconds if self.setup else 0.0)


def session_figures(s: Session, n: int, *, units: int | None, phase: str | None, root: Path,
                    fixed_names: Sequence[str] | None = None) -> SessionFigures:  # fmt: skip
    """§4.2 #1, #2 and #7 for one session of the rung's N = `n` requests, each per-reply figure
    over its accepted replies (§5.1); `phase` is the prove phase `system.yaml` names as the
    generation (§4.3), None where the adapter marks it; `fixed_names` the prove phases it
    names as the fixed work of the prover's start (§4.3), None where it names none."""
    accepted = accepted_requests(s.run, n)
    times = reply_times(s.run)
    prove, commit = _event(s.run, "prove.start"), _event(s.run, "commit.start")
    held: float | None = None
    generation: float | None = None
    split = cause = None
    check: dict[str, object] | None = None
    marks, missing = generation_seconds(s.run.run.get("marks"))
    if units is None:
        cause = "no bound GPU recorded"
    elif prove is None or not times or max(times) < prove:
        cause = "no prove start or no reply released after it"
    else:
        held = held_seconds(prove, times, units)
        if missing is not None:
            cause = missing
        elif marks is not None:
            generation, split = marks * units, MARKS
        elif phase is not None:
            seconds, cause, check = _adapter_split(s.run, phase)
            if seconds is not None:
                generation, split = seconds * units, ADAPTER
        else:
            cause = "no generation marks and no generation_phase in system.yaml"
    fixed = 0.0
    fixed_check: dict[str, object] | None = None
    fixed_cause: str | None = None
    if fixed_names and held is not None and units is not None:
        fixed, fixed_cause, fixed_check = _adapter_fixed(s.run, fixed_names, units, held,
                                                         generation, phase)  # fmt: skip
    setup = _setup_of(s.run, root)
    own: float | None = None
    one_cause: str | None = None
    if isinstance(setup, str):
        one_cause, setup = setup, None
    if units is None or prove is None or commit is None:
        one_cause = one_cause or "no commit or prove start recorded"
    elif one_cause is None:
        own = one_time_seconds(commit, prove, units, setup.restore_seconds if setup else 0.0,
                               fixed)  # fmt: skip
    return SessionFigures(s, units, len(accepted), n, held, generation, split, cause, check, own,
                          setup, one_cause, fixed, fixed_check, fixed_cause,
                          tuple(_not_accepted(s, accepted)))  # fmt: skip


# ---------------------------------------------------------------- level inputs


def _load_level(root: Path, level: object) -> object:
    if not isinstance(level, str):
        return level
    from iproofs.level import load_level  # noqa: PLC0415

    return load_level(root, level)


# ---------------------------------------------------------------- baseline (§4.5)


def _baseline_ok(root: Path, run: RunView, serving: str) -> bool:
    """A serving run fit to be a rung's baseline (§4.5): not a control, the serving weights
    pinned by `workloads/serving/<serving>.yaml`, by digest, and served at the release's own
    dtype (`SERVE_DTYPES` of its precision) where the run records the dtype the engine
    resolved."""
    from iproofs.baseline import served_dtype  # noqa: PLC0415
    from iproofs.validate.precision import SERVE_DTYPES  # noqa: PLC0415

    path = root / "workloads" / "serving" / f"{serving}.yaml"
    record = load_yaml(path) if path.is_file() else {}
    model, precision = record.get("model"), record.get("precision")
    want = model.get("digest") if isinstance(model, dict) else None
    name = precision.get("name") if isinstance(precision, dict) else None
    served = served_dtype(run.path)
    return (
        run.run.get("control") is False
        and isinstance(want, str)
        and run.get("manifest", "serving_model", "digest") == want
        and (served is None or served == SERVE_DTYPES.get(str(name)))
    )


@dataclass(frozen=True, slots=True)
class Baseline:
    """§4.5 as the rows read it: held GPU-seconds per reply, None with `cause`."""

    seconds: float | None
    cause: str | None


def _baseline(
    root: Path, runs: Sequence[RunView], level: object, rung: object, index: str,
    tokens: int,
) -> tuple[dict[str, object], Baseline, list[RunView]]:  # fmt: skip
    """The rung's baseline block (§4.2 #9, #11), what the rows read of it, and the runs read.
    The first run by start time of the rung's serving record under the level's constants that
    has a full load is used."""
    from iproofs.baseline import full_load  # noqa: PLC0415

    serving = str(field_of(rung, "serving"))
    mine = [r for r in runs
            if r.get("manifest", "serving_model", "id") == serving
            and not constants_match(root, level, str(field_of(rung, "id")),
                                    r.get("manifest", "level"), BASELINE_CONSTANTS)
            and _baseline_ok(root, r, serving)]  # fmt: skip
    mine.sort(key=lambda r: (started_at(r), r.run_id))
    ref = f"{index}/baseline/seconds_per_reply"
    tokens_ref = f"levels/{level_id(level)}.yaml#/request/output_tokens"
    cause = "no baseline run stored"
    found = None
    for r in mine:
        result = full_load(r.path, level)  # type: ignore[arg-type]
        if isinstance(result, str):
            cause = result
            continue
        found = (r, result)
        break
    if found is None:
        null = _quantity(None, Unit.GPU_S_PER_REQUEST, Scope.SERVE_FULL_LOAD, "D-L1-BASELINE",
                         [f"levels/{level_id(level)}.yaml#/rungs"], cause)  # fmt: skip
        block: dict[str, object] = {
            "serving": serving, "run_id": None, "profile": None, "gpus": None,
            "concurrency": None, "gpu_model": None, "ladder": [], "cause": cause,
            "seconds_per_reply": null,
            "served_tokens_per_second": _map(null, float, Unit.TOKEN_PER_GPU_S,
                                             "D-L1-SERVED-RATE", [ref, tokens_ref], cause),
        }  # fmt: skip
        return block, Baseline(None, cause), mine
    run, load = found
    q = dict(load.gpu_seconds_per_reply)
    b = q.get("value")
    model = run.get("manifest", "machine", "gpu", "model")
    timed = int_of(field_of(level, "baseline"), "timed_batches", 0)
    note = (f"one serving run at full load: {timed:,} timed batches of {load.concurrency:,} "
            f"replies on {load.gpus:,} GPU(s); one rate over the batches' span, "
            "no range")  # fmt: skip
    served = _map(q, lambda v: served_rate(tokens, v), Unit.TOKEN_PER_GPU_S,
                  "D-L1-SERVED-RATE", [ref, tokens_ref],
                  None if tokens else "no request tokens")  # fmt: skip
    if served.get("value") is not None:
        served["note"] = note
    block = {
        "serving": serving, "run_id": run.run_id, "profile": load.profile, "gpus": load.gpus,
        "concurrency": load.concurrency,
        "gpu_model": str(model) if isinstance(model, str) and model else None,
        "ladder": [{"concurrency": c, "replies_per_gpu_second": dict(r)} for c, r in load.ladder],
        "cause": None, "seconds_per_reply": q, "served_tokens_per_second": served,
    }  # fmt: skip
    seconds = float(b) if isinstance(b, int | float) and b > 0 else None
    return block, Baseline(seconds, None if seconds else str(q.get("note"))), mine


# ---------------------------------------------------------------- fidelity


def _fidelity(stored: StoredFidelity) -> dict[str, object]:
    """The rung's fidelity block (§7.1 to §7.3, §4.8): each run record of the rung with its
    engine and batching, the controls with their matched leading tokens and KL (details), the
    bar with its top-token agreement, or why there is none."""
    rung = stored.fidelity
    runs = [{"record": r["record"], "part": r["part"], "engine": r["engine"],
             "slots": r["slots"]} for r in stored.runs]  # fmt: skip
    if rung is None:
        return {"runs": runs, "bar": None, "controls": [], "cause": stored.cause}
    controls = [{"id": c.id, "kind": c.kind, "status": c.status, "mean_prefix": c.mean_prefix,
                 "kl": dict(c.kl) if c.kl else None} for _, c in rung.controls]  # fmt: skip
    bar = rung.bar
    return {
        "runs": runs,
        "bar": bar.record() if isinstance(bar, Bar) else None,
        "controls": controls,
        "cause": bar.why if isinstance(bar, NoBar) else None,
    }


def _row_starts(rows: Sequence["_Row"]) -> dict[str, int]:
    """§3.2, §7.4: the start token each row's counted sessions proved their prompts after, for
    the rows that have one."""
    found = {r.system: row_start(s.run.manifest for s in r.sessions.counted.values())
             for r in rows}  # fmt: skip
    return {system: start for system, start in found.items() if start is not None}


def _proved_replies(sessions: RowSessions, level: object,
                    n: int) -> list[list[int] | None] | None:  # fmt: skip
    """A row's accepted replies in prompt order, from its counted sessions, None at a prompt
    whose reply was not accepted (§5.1); None unless each of the level's slots has a counted
    session of n requests."""
    by_slot = {}
    for slot, session in sessions.counted.items():
        found = session_replies(session.run.verified_run())
        if found is not None:
            by_slot[slot] = found
    return row_replies(by_slot, int_of(field_of(level, "sessions"), "slots", 0), n)


def _top_token_block(
    root: Path,
    release: str,
    level: object,
    rung: object,
    proved: Mapping[str, list[list[int] | None] | None],
    starts: Mapping[str, int] | None = None,
) -> dict[str, object] | None:
    """§4.2 #16, §7.4: the rung's top-token block from the stored scores under
    `results/<release>/top-token/<rung>/`, each figure recomputed from the stored top tokens and
    the replies of its set: each row's (`proved`, its accepted replies over its counted
    sessions, §5.1, §7.2, after the start token `starts` names for it, §3.2), and the
    reference's own and each control's (§7.1) as the rung's scale; None when no run on the
    rung's prompts is stored. No check reads it."""
    rung_id = str(field_of(rung, "id"))
    controls: Sequence[object] = field_of(rung, "controls") or ()  # type: ignore[assignment]
    stored = control_sets(root, release, rung_id, controls)
    folder = top_token_dir(root / "results", release, rung_id)
    if stored is None or not folder.is_dir():
        return None
    controls_found, causes = stored
    sets: dict[str, Replies] = dict(controls_found)
    for system, replies in proved.items():
        if replies is None:
            causes[system] = NO_ROW
        else:
            sets[system] = replies
    record = json.loads((fidelity_dir(root / "results", release, rung_id) / RUN_RECORD).read_text())
    kinds = {str(field_of(c, "id")): str(field_of(c, "kind")) for c in controls}
    scored = rung_scores(folder, int_of(field_of(level, "request"), "output_tokens", 0),
                         str(record.get("prompts_digest")))  # fmt: skip
    if scored is None:
        return None
    try:
        block = rung_block(scored, sets, causes, kinds, starts)
    except ValueError as e:
        raise IProofsError(ErrorKind.INTEGRITY, f"{rel(root, folder)}: {e}") from e
    return {"path": rel(root, folder), **block}


def _stored_kl(root: Path, release: str, rung: str, system: str,
               commit: object) -> dict[str, object] | None:  # fmt: skip
    """§4.8, §7.5: the row's KL as the system's own code gave it on the reference reply, stored
    before §7.4 was adopted (`results/<release>/teacher-forced/<rung>/teacher-forced[-k].json`,
    the highest k in force), its value recomputed from the stored per-prompt values it names;
    None where none is stored at the row's upstream commit, which the pass's run names. No job
    makes a new one."""
    folder = root / "results" / release / "teacher-forced" / rung
    numbered = {int(p.stem.rpartition("-")[2]): p for p in folder.glob("teacher-forced-*.json")
                if p.stem.rpartition("-")[2].isdigit()}  # fmt: skip
    path = numbered[max(numbered)] if numbered else folder / "teacher-forced.json"
    if not path.is_file():
        return None
    doc = json.loads(path.read_text())
    filed = versions.current(root, system)
    row = (doc.get("rows") or {}).get(filed) or {}
    kl = row.get("kl")
    if not isinstance(kl, Mapping):
        return None
    if _key(root / str(row.get("run")), "engine", "commit") != commit:
        return None  # made at another version's pin
    named = (doc.get("kl") or {}).get("values")
    values = json.loads((root / str(named)).read_text()) if named else {}
    per_prompt = (((values.get("engines") or {}).get(filed)) or {}).get("per_prompt") or []
    found = [float(v) for v in per_prompt if v is not None]
    if not found or kl["value"] != fsum(found) / len(found) or kl["n"] != len(found):
        raise IProofsError(ErrorKind.INTEGRITY, f"{rel(root, path)}: the KL of {system} is not "
                           f"the mean of the per-prompt values {named} stores")  # fmt: skip
    return {**{k: kl[k] for k in ("value", "unit", "n", "positions", "reference_rest_mass",
                                  "note")}, "source": kl["source"]["ref"]}  # fmt: skip


def _row_fidelity(found: RowResult) -> dict[str, object] | None:
    """§7.3: the row's two tests against the bar on its replies' top-token agreement, and the
    replies paired; None without a bar or without every reply scored."""
    if not found.tests:
        return None
    return {"n": found.tests[0].n, "p_above_bar": found.p_above_bar,
            "p_below_bar": found.p_below_bar}  # fmt: skip


def _matched_leading_tokens(found: RowResult) -> dict[str, object] | None:
    """§4.8, §7.2: the row's matched leading tokens, mean over its replies, a detail; None
    without a reply of a counted session in every slot."""
    if not found.scores:
        return None
    return {"n": len(found.scores), "mean_prefix": found.mean_prefix}


def _top_token(block: Mapping[str, object] | None, system: str,
               replies: int) -> tuple[dict[str, object] | None, str | None]:  # fmt: skip
    """§4.2 #16 from the rung's top-token block: the share of the row's fresh proved tokens
    that are the reference's top token after the prompt and the proved tokens before (§7.4), its
    interval and n, its pooled counts, and its details (§4.8: the loop share, the agreement over
    all positions); printed once the row has its `replies` (its counted sessions' accepted
    replies, §5.1) scored. Else (None, why)."""
    rows = block.get("rows") if block else None
    found = rows.get(system) if isinstance(rows, Mapping) else None
    if not isinstance(found, Mapping) or found.get("percent") is None:
        cause = found.get("cause") if isinstance(found, Mapping) else None
        return None, f"{_MISSING['top_token']}{f': {cause}' if cause else ''}"
    if found.get("n") != replies:
        return None, f"{found.get('n')} of the row's {replies} proved replies scored"
    return dict(found), None


# ---------------------------------------------------------------- statements (§4.4)


def _card(root: Path, system: str, configuration: object) -> Mapping[str, Any] | None:
    if not isinstance(configuration, str):
        return None
    path = card_path(root, system, configuration)
    found = load_yaml(path) if path is not None else None
    return found if isinstance(found, Mapping) else None


def _at_pin(card: Mapping[str, Any] | None, commit: object) -> Mapping[str, Any] | None:
    """The claim card when it was read at the row's upstream commit (§4.4)."""
    upstream = card.get("upstream") if card else None
    return card if isinstance(upstream, Mapping) and upstream.get("commit") == commit else None


def _security(card: Mapping[str, Any] | None) -> dict[str, object] | None:
    """§4.2 #19: the publisher's words on soundness at the pin, the claim card's
    `security.level` ("not stated" where the publisher is silent) and its source; None without
    a card read at the pin."""
    if card is None:
        return None
    source = (card.get("sources") or {}).get("security.level")
    return {
        "words": str(card["security"]["level"]),
        "source": source if isinstance(source, str) else None,
        "read_as": _read_as(card["security"]),
    }


def _read_as(stated: Mapping[str, Any]) -> dict[str, object] | None:
    """AGENTS.md rule 9, §4.4: what a claim card's value rests on when it is our reading of the
    publisher's words, with the quotes, printed with it; None where a sentence says it."""
    found = stated.get("read_as")
    if not isinstance(found, Mapping):
        return None
    return {"what": str(found["what"]),
            "quotes": [{"text": str(q["text"]), "source": str(q["source"])}
                       for q in found["quotes"]]}  # fmt: skip


def _precision(card: Mapping[str, Any] | None, root: Path,
               workload: str) -> dict[str, object] | str | None:  # fmt: skip
    """§4.2 #20: the proved precision the claim card states at the pin ("not stated" where the
    card records the publisher's silence), else the bits computed where the workload's format
    fixes them, else None (not read at the pin)."""
    stated = card.get("precision") if card else None
    if stated == NOT_STATED:
        return NOT_STATED
    if isinstance(stated, Mapping):
        computed = stated.get("computed")
        if isinstance(computed, Mapping):
            # the format the publisher states fixes the bits a weight takes (iproofs.formats)
            return {"scope": stated["scope"], "basis": "computed", "source": stated["source"],
                    "bits": formats.computed_bits(str(computed["format"]),
                                                  dict(computed["shape"])),
                    "read_as": _read_as(stated)}  # fmt: skip
        return {"scope": stated["scope"], "basis": "stated", "bits": stated["bits"],
                "source": stated["source"], "read_as": _read_as(stated)}  # fmt: skip
    bits = _key(root / "workloads" / f"{workload}.yaml", "precision", "weight_bits")
    if isinstance(bits, Mapping) and bits.get("basis") == "computed":
        # bits computed from weight files cover the weights only
        return {"scope": "part", "basis": "computed", "bits": bits.get("bits"),
                "source": f"workloads/{workload}.yaml#/precision/weight_bits",
                "read_as": None}  # fmt: skip
    return None


# ---------------------------------------------------------------- the required figures (§4.1)

# §4.2 by number (#15 moved to the details, §4.8): the row's keys that hold the figure
# ("baseline." keys are the rung's)
REQUIRED: tuple[tuple[int, str, tuple[str, ...]], ...] = (
    (1, "cost of a further reply", ("held_seconds_per_reply",)),
    (2, "generation part", ("generation_seconds_per_reply",)),
    (3, "proving part", ("proving_seconds_per_reply",)),
    (4, "total multiple", ("total_multiple",)),
    (5, "proving multiple", ("proving_multiple",)),
    (6, "proving batch", ("proving_batch",)),
    (7, "one-time work", ("one_time_seconds",)),
    (8, "one-time mark", ("one_time_mark_replies",)),
    (9, "baseline", ("baseline.seconds_per_reply",)),
    (10, "proved rate", ("proved_tokens_per_second",)),
    (11, "served rate", ("baseline.served_tokens_per_second",)),
    (12, "device use", ("device.gpu_util_mean", "device.gpu_memory_peak",
                        "device.cpu_seconds_per_reply", "device.cpus_busy_mean",
                        "device.host_memory_peak", "device.cpu_model")),
    (13, "verify time per reply", ("verify_seconds_per_reply",)),
    (14, "proof size per reply", ("proof_bytes_per_reply",)),
    (16, "top-token agreement", ("top_token",)),
    (17, "the six checks", ("checks",)),
    (18, "the five criteria", ("glyph",)),
    (19, "stated security level", ("security",)),
    (20, "proved precision", ("proved_precision",)),
)  # fmt: skip
# why a figure that is not a quantity is missing
_MISSING = {
    "proving_batch": "the workload states no shape.batch_size",
    "device.cpu_model": "the manifest records no CPU model",
    "top_token": "no top-token agreement scored for this row",
    "checks": "no check state",
    "security": "no claim card read at the pin",
    "proved_precision": NOT_READ_AT_PIN,
}


def _missing(key: str, value: object) -> str | None:
    """Why the figure at `key` is missing, None when it is present (§4.1)."""
    if key == "glyph":
        hollow = [p["id"] for p in value or () if isinstance(p, Mapping)  # type: ignore[attr-defined]
                  and p.get("state") == HOLLOW and p.get("cause") == NOT_READ]  # fmt: skip
        return f"{', '.join(hollow)} not read at the pin" if hollow else None
    if key == "proving_batch":
        return None if isinstance(value, Mapping) and value.get("replies") else _MISSING[key]
    if key in _MISSING:
        return None if value else _MISSING[key]
    if not isinstance(value, Mapping):
        return "not computed"
    if value.get("value") is not None or value.get("null_reason") == NullReason.NOT_APPLICABLE:
        return None
    return str(value.get("note") or value.get("null_reason"))


def incomplete(
    row: Mapping[str, object],
    baseline: Mapping[str, object],
    causes: Mapping[str, str] | None = None,
) -> list[dict[str, object]]:
    """§4.1: each figure of §4.2 the row lacks, with the reason of its first missing part;
    `causes` holds the reason of a figure that is not a quantity where the board knows a more
    precise one (§4.2 #16)."""
    out: list[dict[str, object]] = []
    for figure, name, keys in REQUIRED:
        for key in keys:
            head, _, tail = key.partition(".")
            node: object = baseline if head == "baseline" else row.get(head)
            value = node.get(tail) if tail and isinstance(node, Mapping) else node
            why = _missing(key, value)
            if why is not None and causes and key in causes:
                why = causes[key]
            if why is not None:
                out.append({"figure": figure, "name": name, "reason": why})
                break
    return out


# ---------------------------------------------------------------- one row


@dataclass
class _Row:
    system: str
    workload: str
    configuration: str | None
    commit: str | None
    sessions: RowSessions
    profile: str | None
    phase: str | None  # system.yaml `generation_phase` (§4.3)
    fixed_names: tuple[str, ...] | None  # system.yaml `fixed_phases` (§4.3)
    plan_line: bool  # the plan names the upstream line the generation phase is read from
    figures: list[SessionFigures]
    checks: dict[str, dict[str, object]]
    passed: bool
    petals: list[dict[str, object]]
    card: Mapping[str, Any] | None
    fidelity: RowResult
    earlier: bool = False  # an earlier version of a prover on the board (§9)


def _metric(f: SessionFigures, name: str) -> float | None:
    q = f.session.run.get("run", "metrics", name, "value")
    return float(q) if isinstance(q, int | float) and not isinstance(q, bool) else None


class _RowTree:
    """The row's §4.2 figures as `board/2` holds them, each null with its cause where the
    records cannot give it."""

    def __init__(self, row: _Row, index: str, baseline: Baseline, *, tokens: int,
                 tokens_ref: str, share: float, standard: str,
                 verifier_cpus: int | None) -> None:  # fmt: skip
        self.row, self.index, self.baseline = row, index, baseline
        self.tokens, self.tokens_ref, self.share = tokens, tokens_ref, share
        self.verifier_cpus = verifier_cpus  # §4.6: the CPUs of verifier-cpu-hosted
        # §11.4: (figures, note, run id) of each figure captured by an older method
        self.captured: list[capture.Found] = []
        self.not_recorded = f"{NOT_RECORDED} {standard}"

    def _at(self, name: str) -> str:
        return f"{self.index}/{name}"

    def _runs(self, pointer: str) -> list[str]:
        return [f"{f.session.path}/{pointer}" for f in self.row.figures]

    def _over_baseline(self, q: QuantityTree, name: str, formula: str) -> QuantityTree:
        """A held-GPU-seconds figure over the baseline's (§4.2 #4, #5)."""
        b = self.baseline.seconds
        cause = None if b else (self.baseline.cause or "no baseline")
        base = f"{self.index.rsplit('/rows/', 1)[0]}/baseline/seconds_per_reply"
        return _map(q, lambda v: v / (b or 1.0), Unit.RATIO, formula, [self._at(name), base],
                    cause)  # fmt: skip

    def costs(self) -> dict[str, object]:
        """§4.2 #1 to #5, #10."""
        figs = self.row.figures
        causes = sorted({f"slot {f.session.slot}: {f.cause}" for f in figs if f.cause})
        why = "; ".join(causes) or "no counted session"
        times = [*self._runs("run.json#/events"), *self._runs("run.json#/proofs")]
        moved = self._moved()
        held = _pooled([(f.further, f.replies) for f in figs], Unit.GPU_S_PER_REQUEST,
                       "D-L1-FURTHER-FIXED-ADAPTER" if moved else "D-L1-FURTHER",
                       [*times, *self._fixed_refs()], why)  # fmt: skip
        splits = {f.split for f in figs}
        source = splits.pop() if len(splits) == 1 and None not in splits else None
        formula = "D-L1-FURTHER-GENERATION-ADAPTER" if source == ADAPTER \
            else "D-L1-FURTHER-GENERATION"  # fmt: skip
        parts = self._runs("run.json#/marks" if source == MARKS else "run.json#/adapter_phases")
        mixed = None if source or not figs or causes else "sessions split their generation apart"
        generation = _pooled([(f.generation if source else None, f.replies) for f in figs],
                             Unit.GPU_S_PER_REQUEST, formula, [*times, *parts],
                             mixed or why)  # fmt: skip
        proving = _pooled([(f.proving if source else None, f.replies) for f in figs],
                          Unit.GPU_S_PER_REQUEST, formula.replace("GENERATION", "PROVING"),
                          [*times, *parts, *self._fixed_refs()], mixed or why)  # fmt: skip
        if source == ADAPTER and self.row.phase is not None:
            self.captured += capture.split([f.session.run for f in figs], self.row.phase,
                                           self.row.plan_line)  # fmt: skip
        out: dict[str, object] = {
            "held_seconds_per_reply": held,
            "generation_seconds_per_reply": generation,
            "split": {"source": source,
                      "phase": self.row.phase if source == ADAPTER else None,
                      "sessions": [f.check for f in figs if f.check is not None],
                      "cause": None if source else mixed or why},
            "fixed": self._fixed(moved),
            "proving_seconds_per_reply": proving,
            "total_multiple": self._over_baseline(held, "held_seconds_per_reply",
                                                  "D-L1-MULTIPLE"),
            "proving_multiple": self._over_baseline(proving, "proving_seconds_per_reply",
                                                    "D-L1-PROVING-MULTIPLE"),
            "proved_tokens_per_second": _map(
                held, lambda v: served_rate(self.tokens, v), Unit.TOKEN_PER_GPU_S,
                "D-L1-FURTHER-TOKENS", [self._at("held_seconds_per_reply"), self.tokens_ref],
                None if self.tokens else "no request tokens", decreasing=True),
        }  # fmt: skip
        return out

    def _moved(self) -> bool:
        """§4.3: whether any counted session moved fixed work of its start from c to F."""
        return any(f.fixed > 0 for f in self.row.figures)

    def _fixed_refs(self) -> list[str]:
        """The records a moved fixed part is read from: the adapter's prove phases and the
        harness-timed prove call they are checked against."""
        if not self._moved():
            return []
        return [*self._runs("run.json#/adapter_phases"),
                *self._runs("run.json#/metrics/prove_call_seconds")]  # fmt: skip

    def _fixed(self, moved: bool) -> dict[str, object]:
        """§4.3: the fixed work of the prover's start the adapter reports: the phases
        `system.yaml` names, each session's check of the adapter's phases against its prove
        call, and the sessions whose c is charged whole, with why."""
        figs, names = self.row.figures, self.row.fixed_names
        causes = [f"slot {f.session.slot}: {f.fixed_cause}" for f in figs if f.fixed_cause]
        return {"source": ADAPTER if moved else None,
                "phases": list(names) if names else None,
                "sessions": [f.fixed_check for f in figs if f.fixed_check is not None],
                "cause": "; ".join(sorted(causes)) or None}  # fmt: skip

    def one_time(self, cost: QuantityTree) -> dict[str, object]:
        """§4.2 #7, #8."""
        figs = self.row.figures
        causes = sorted({f"slot {f.session.slot}: {f.one_time_cause}" for f in figs
                         if f.one_time_cause})  # fmt: skip
        why = "; ".join(causes) or "no counted session"
        events = self._runs("run.json#/events")
        setups = {f.setup.id: f.setup for f in figs if f.setup is not None}
        refs = [*events, *(s.record for s in setups.values()), *self._fixed_refs()]
        seconds = _mean([f.one_time_seconds for f in figs], Unit.GPU_S, Scope.COMMIT,
                        "D-L1-ONE-TIME-SECONDS-FIXED-ADAPTER" if self._moved()
                        else "D-L1-ONE-TIME-SECONDS", refs, why)  # fmt: skip
        f, c = seconds.get("value"), cost.get("value")
        mark_cause = None if isinstance(f, int | float) and isinstance(c, int | float) \
            and c > 0 else "no one-time work or no cost per reply"  # fmt: skip
        mark = _quantity(
            None if mark_cause else one_time_mark(float(f), float(c), self.share),  # type: ignore[arg-type]
            Unit.COUNT, None, "D-L1-ONE-TIME-MARK",
            [self._at("one_time_seconds"), self._at("held_seconds_per_reply")],
            mark_cause)  # fmt: skip
        return {
            "one_time_seconds": seconds,
            "one_time_setups": [
                {"id": s.id, "record": s.record, "profile": s.profile, "seconds": s.seconds}
                for s in sorted(setups.values(), key=lambda s: s.id)],
            "one_time_mark_replies": mark,
        }  # fmt: skip

    def _metric_mean(self, values: Sequence[float | None], unit: Unit, formula: str,
                     pointer: str) -> QuantityTree:  # fmt: skip
        figs = self.row.figures
        legacy = [f for f, v in zip(figs, values, strict=True)
                  if v is None and capture.legacy(f.session.run)]  # fmt: skip
        why = self.not_recorded if legacy else "not recorded"
        # a time unit carries its scope (the prove call); the others are samples over it
        scope = Scope.PROVE_SESSION if unit in TIME_UNITS else None
        return _mean(values, unit, scope, formula, self._runs(pointer), why)

    def device(self) -> dict[str, object]:
        """§4.2 #12, during `prove`."""
        figs = self.row.figures
        call = [_metric(f, "prove_call_seconds") for f in figs]
        cpu = [_metric(f, "prove_cpu_seconds") for f in figs]
        host = [_metric(f, "prove_host_memory_peak_anon") for f in figs]
        models = {str(m) for f in figs
                  if isinstance(m := f.session.run.get("manifest", "machine", "cpu", "model"),
                                str)}  # fmt: skip
        out: dict[str, object] = {}
        for key, metric, unit in (
            ("gpu_util_mean", "prove_gpu_util_mean", Unit.PERCENT),
            ("gpu_memory_peak", "prove_gpu_memory_peak", Unit.MIB),
        ):
            out[key] = self._metric_mean([_metric(f, metric) for f in figs], unit, "D-STAT",
                                         f"run.json#/metrics/{metric}")  # fmt: skip
        out["cpu_seconds_per_reply"] = self._metric_mean(
            [None if c is None else c / f.replies for c, f in zip(cpu, figs, strict=True)],  # §5.1
            Unit.CPU_S_PER_REQUEST,
            "D-L1-CPU-PER-REPLY",
            "run.json#/metrics/prove_cpu_seconds",
        )
        out["cpus_busy_mean"] = self._metric_mean(
            [None if c is None or not t else c / t for c, t in zip(cpu, call, strict=True)],
            Unit.COUNT,
            "D-L1-CPUS-BUSY",
            "run.json#/metrics/prove_cpu_seconds",
        )
        out["host_memory_peak"] = self._metric_mean(
            [None if h is None else h / 2**30 for h in host],
            Unit.GIB,
            "D-L1-HOST-MEMORY",
            "run.json#/metrics/prove_host_memory_peak_anon",
        )
        out["cpu_model"] = ", ".join(sorted(models)) if figs and models else None
        self.captured += capture.device([f.session.run for f in figs])
        return out  # fmt: skip

    def verify(self) -> QuantityTree:
        """§4.2 #13: verify seconds per reply from each session's re-verify, when it ran hosted,
        with no GPU, on a host apart from the prover's (verifier-cpu-hosted, §4.6, §6.4)."""
        values: list[float | None] = []
        causes: list[str] = []
        for f in self.row.figures:
            value, cause, note = _verify_seconds(f.session, self.verifier_cpus)
            cause = self.not_recorded if cause == NOT_RECORDED else cause
            values.append(value)
            if cause:
                causes.append(f"slot {f.session.slot}: {cause}")
            if note:
                self.captured.append(((13,), note, f.session.run_id))
        return _mean(values, Unit.S_PER_REQUEST, Scope.VERIFY, "D-L1-VERIFY-PER-REPLY",
                     [f"{f.session.path}/{f.session.run.reverify_record}"
                      for f in self.row.figures],
                     "; ".join(causes) or "no counted session")  # fmt: skip

    def replies(self) -> dict[str, object]:
        """§5.1: the replies the counted sessions were asked for and those the verify of §6.4
        accepted, pooled and per session, and each proof of a reply not accepted with the
        verifier's exit code and last line. A reply not accepted counts in no figure."""
        figs = self.row.figures
        return {"asked": sum(f.asked for f in figs), "accepted": sum(f.replies for f in figs),
                "sessions": [{"slot": f.session.slot, "run_id": f.session.run_id,
                              "asked": f.asked, "accepted": f.replies} for f in figs],
                "not_accepted": [dict(x) for f in figs for x in f.not_accepted]}  # fmt: skip

    def sessions(self) -> list[dict[str, object]]:
        """Each counted session's own figures, per reply and once."""
        b = self.baseline.seconds
        out: list[dict[str, object]] = []
        for f in self.row.figures:
            spent = f.per_reply
            # §4.2 #3, #5: the session's proving part, c's held seconds less its generation
            proving = None if f.proving is None else f.proving / f.replies
            out.append({
                "slot": f.session.slot, "run_id": f.session.run_id, "units": f.units,
                "held_seconds_per_reply": f.per_reply,
                "generation_seconds_per_reply": None if f.generation is None
                else f.generation / f.replies,
                "total_multiple": None if spent is None or not b else spent / b,
                "proving_multiple": None if proving is None or not b else proving / b,
                "one_time_seconds": f.one_time_seconds,
                # §4.3: the fixed work of its prover's start moved from c to F, held GPU-s
                "fixed_seconds": f.fixed,
                "cause": f.cause,
            })  # fmt: skip
        return out


def _verify_seconds(s: Session, cpus: int | None) -> tuple[float | None, str | None, str | None]:
    """§4.2 #13 for one session: its re-verify's summed seconds over the requests its proofs
    cover, on verifier-cpu-hosted (hosted, no GPU, a host apart, the profile's `cpus`), as
    (seconds, None, note); or (None, why, None). A record made before STANDARD.md (§11.4) keeps
    a re-verify bound to fewer CPUs, and with no re-verify gives the verdicts of its own job;
    each with the note naming the difference."""
    doc = s.run.reverify
    legacy = capture.legacy(s.run)
    if doc is None:
        return _own_job_seconds(s) if legacy else (None, NOT_ON_VERIFIER_HOST, None)
    machine = (doc.get("host") or {}).get("machine") or {}  # type: ignore[attr-defined]
    if doc.get("run_id") != s.run_id:
        return None, "the re-verify names another run", None
    if ((machine.get("container") or {}).get("execution") != "hosted" or machine.get("gpu")
            or machine.get("verifier_host") != "separate"):  # fmt: skip
        return None, NOT_ON_VERIFIER_HOST, None
    bound = capture.bound_verifier(machine)
    short = (capture.FEW_VERIFIER_CPUS.format(n=bound, m=cpus)
             if bound is not None and cpus is not None and bound < cpus else None)  # fmt: skip
    if short and not legacy:
        return None, short, None
    timed = {str(p.get("proof_id")): p.get("seconds") for p in s.run.reverified()}
    proofs = [p for p in s.run.run.get("proofs") or () if isinstance(p, dict)]  # type: ignore[attr-defined]
    seconds = [timed.get(str(p.get("proof_id"))) for p in proofs]
    if not proofs or any(not isinstance(x, int | float) for x in seconds):
        return None, f"the re-verify times {sum(isinstance(x, int | float) for x in seconds)} " \
            f"of the session's {len(proofs)} proofs", None  # fmt: skip
    requests = {p.get("request_index") for p in proofs}
    return sum(float(x) for x in seconds if isinstance(x, int | float)) / len(requests), None, \
        short  # fmt: skip


def _own_job_seconds(s: Session) -> tuple[float | None, str | None, str | None]:
    """§11.4: the verify seconds per request of the verdicts a session made before STANDARD.md
    reached in its own job (`run.json#/metrics/verify_seconds_total` over `requests_count`),
    with the note naming its host and bound CPUs; or why it recorded none."""
    total = s.run.get("run", "metrics", "verify_seconds_total", "value")
    count = s.run.get("run", "metrics", "requests_count", "value")
    if not isinstance(total, int | float) or not isinstance(count, int) or count < 1:
        return None, NOT_RECORDED, None
    machine = s.run.manifest.get("machine")
    bound = capture.bound_verifier(machine if isinstance(machine, Mapping) else {})
    return float(total) / count, None, capture.OWN_JOB_VERIFY.format(n=bound)


def _row_tree(  # noqa: PLR0913 (the row's context, all keyword-only)
    row: _Row,
    *,
    index: str,
    position: int | None,
    baseline: Baseline,
    baseline_block: Mapping[str, object],
    scored: Mapping[str, object] | None,
    kl: Mapping[str, object] | None,
    tokens: int,
    tokens_ref: str,
    share: float,
    standard: str,
    root: Path,
    verifier_cpus: int | None,
) -> dict[str, object]:
    t = _RowTree(row, index, baseline, tokens=tokens, tokens_ref=tokens_ref, share=share,
                 standard=standard, verifier_cpus=verifier_cpus)  # fmt: skip
    costs = t.costs()
    cost = costs["held_seconds_per_reply"]
    assert isinstance(cost, dict)
    card = _at_pin(row.card, row.commit)
    batch = _batch_size(root, row.workload)
    top_token, top_token_cause = _top_token(scored, row.system,
                                            sum(f.replies for f in row.figures))  # fmt: skip
    tree: dict[str, object] = {
        "system": row.system,
        "earlier_version_of": versions.current(root, row.system) if row.earlier else None,
        "workload": row.workload,
        "configuration": row.configuration,
        "commit": row.commit,
        "identity": row_identity(root, row.system),
        "profile": row.profile,
        "checks": row.checks,
        "passed": row.passed,
        "position": position,
        "incomplete": [],
        "glyph": row.petals,
        **costs,
        "proving_batch": {"replies": batch,
                          "source": f"workloads/{row.workload}.yaml#/shape/batch_size"},
        **t.one_time(cost),
        "device": t.device(),
        "verify_seconds_per_reply": t.verify(),
        "proof_bytes_per_reply": _mean(
            [_metric(f, "proof_bytes_per_request") for f in row.figures], Unit.B_PER_REQUEST,
            None, "D-BPR", t._runs("run.json#/metrics/proof_bytes_per_request"), "not recorded"),
        "verifier_inputs": _verifier_inputs(row.figures),
        "fidelity": _row_fidelity(row.fidelity),
        "top_token": top_token,
        "security": _security(card),
        "proved_precision": _precision(card, root, row.workload),
        "sessions": t.sessions(),
        "replies": t.replies(),
        "incomplete_sessions": [
            *(s.incomplete_tree() for s in row.sessions.incomplete),
            *({"run_id": s.run_id, "slot": s.slot, "exit_code": None, "step": None,
               "cause": "kept out of the release: " + ", ".join(reasons), "last_line": None}
              for s, reasons in row.sessions.ineligible)],
        "archived_sessions": [{"run_id": s.run_id, "slot": s.slot}
                              for s in row.sessions.archived],
        "details": {"kl": kl, "matched_leading_tokens": _matched_leading_tokens(row.fidelity),
                    **({"ended_early": e} if (e := _ended_early(row, tokens, tokens_ref))
                       else {})},  # §3.1: only a row whose system declares end tokens
    }  # fmt: skip
    t.captured += capture.checks([s.run for s in row.sessions.counted_in_order()],
                                 [s.run for s in row.sessions.all], LEVEL_SUITE)  # fmt: skip
    tree["capture"] = [n.tree() for n in capture.notes(t.captured)]
    tree["incomplete"] = incomplete(
        tree, baseline_block, None if top_token_cause is None else {"top_token": top_token_cause}
    )
    return tree


def _ended_early(row: _Row, tokens: int, tokens_ref: str) -> dict[str, object] | None:
    """§3.1, §4.8: for a row whose counted sessions declared end tokens, the replies that ended
    early and the reply tokens proved over its counted sessions' accepted replies (§5.1), each
    with n and the range of the sessions' own values; None for any other row (a detail prints
    only where it applies)."""
    counted = row.sessions.counted_in_order()
    ends = row_ends(s.run.manifest for s in counted)
    if ends is None:
        return None
    refs = [f"{s.path}/run.json#/proofs" for s in counted]
    replies = [session_replies(s.run.verified_run()) for s in counted]
    found = None if not replies or None in replies or not tokens else \
        ended_early([[len(r) for r in rs if r is not None] for rs in replies if rs is not None],
                    tokens)  # fmt: skip
    why = "a counted session's replies are not in its record"

    def quantity(i: int, total: int | None, unit: Unit, formula: str) -> QuantityTree:
        q = _quantity(total, unit, None, formula, [*refs, tokens_ref], None if found else why)
        if found is not None:
            own = [float(x[i]) for x in found.sessions]
            q["stats"] = _stats(len(own), statistics.mean(own), min(own), max(own),
                                statistics.median(own))  # fmt: skip
        return q

    return {"end_tokens": sorted(ends),
            "replies": quantity(0, None if found is None else found.replies, Unit.COUNT,
                                "D-L1-ENDED-EARLY"),
            "tokens_proved": quantity(1, None if found is None else found.tokens, Unit.TOKEN,
                                      "D-L1-TOKENS-PROVED")}  # fmt: skip


def _verifier_inputs(figures: Sequence[SessionFigures]) -> list[dict[str, object]]:
    """§4.2 #14: the verifier inputs given once per model or commitment, outside the proof size:
    each file the counted sessions' commitments name (`manifest.json#/commitment/verifier_files`),
    in first-seen order, with its bytes in each session that has it."""
    out: dict[str, list[int]] = {}
    for f in figures:
        files = f.session.run.get("manifest", "commitment", "verifier_files")
        for v in files if isinstance(files, list) else ():
            if isinstance(v, dict) and isinstance(v.get("bytes"), int):
                out.setdefault(str(v.get("name")), []).append(int(v["bytes"]))
    return [{"name": name, "bytes": sizes} for name, sizes in out.items()]


def _summary(row: _Row, tree: Mapping[str, object]) -> RowSummary:
    pooled = tree.get("proving_multiple")
    value = pooled.get("value") if isinstance(pooled, Mapping) else None
    own = [s.get("proving_multiple") for s in tree.get("sessions") or ()]  # type: ignore[attr-defined]
    return RowSummary(row.system, row.passed, not tree.get("incomplete"),
                      float(value) if isinstance(value, int | float) else None,
                      tuple(float(v) for v in own if isinstance(v, int | float))
                      if own and all(isinstance(v, int | float) for v in own) else (),
                      row.earlier)  # fmt: skip


# ---------------------------------------------------------------- the board


def _system_yaml(root: Path, system: str, *keys: str) -> object:
    return _key(root / "systems" / system / "system.yaml", *keys)


def _rows(root: Path, release: str, level: object, rung: object, n: int,
          stored: StoredFidelity) -> list[_Row]:  # fmt: skip
    """The rung's rows: each system run on it, its sessions, checks, petals and the figures of
    its counted sessions."""
    rung_id = str(field_of(rung, "id"))
    rows = []
    for system, workload in sorted(_workloads(rung).items()):
        sessions = row_sessions(root, release, level, rung_id, system)
        kept_out = [s for s, _ in sessions.ineligible]
        if not sessions.all and not sessions.archived and not kept_out:
            continue  # not run: no row
        states = checks_from(root, release, level, rung_id, system, sessions)
        counted = sessions.counted_in_order()
        first = (counted or sessions.all or sessions.archived or kept_out)[0]
        commit = first.run.get("manifest", "system", "upstream", "commit")
        commit = commit if isinstance(commit, str) and len(commit) == 40 else None
        configuration = first.run.get("manifest", "claim", "configuration")
        configuration = None if configuration is None else str(configuration)
        coverage = Coverage(_granularity(root, system), _batch_size(root, workload))
        props = load_properties(root, system)
        build_at, build = load_proof_build(root, release, system)
        petals = statement_petals(
            props, {k: v.state for k, v in states.items()}, commit, coverage, build, build_at,
        )  # fmt: skip
        fid = states["fidelity"]
        scored = row_fidelity(
            stored, system, {k: s.run.verified_run() for k, s in sessions.counted.items()},
            row_start(s.run.manifest for s in sessions.counted.values()),
        )  # fmt: skip
        doc = None if stored.fidelity is None else stored.fidelity.document([scored])
        petals["faithful_model"] = faithful_model(
            fid.state, fid.cause, doc, system, _policy(root, system, configuration),
            str(field_of(field_of(rung, "reference"), "dtype")), _weight_bits(root, workload),
        )  # fmt: skip
        profile = _profile(first.run)
        named = _system_yaml(root, system, "generation_phase")
        phase = named if isinstance(named, str) else None
        listed = _system_yaml(root, system, "fixed_phases")
        fixed_names = tuple(str(x) for x in listed) if isinstance(listed, list) and listed \
            else None  # fmt: skip
        line = _key(root / "systems" / system / "plan.yaml", "generation", "upstream_line")
        figures = [session_figures(s, n, units=bound_gpus(s.run), phase=phase, root=root,
                                   fixed_names=fixed_names) for s in counted]  # fmt: skip
        rows.append(_Row(system, workload, configuration, commit, sessions, profile, phase,
                         fixed_names, bool(line), figures,
                         {name: states[name].tree() for name in CHECKS},
                         all(states[name].state == HELD for name in CHECKS), glyph(petals),
                         _card(root, system, configuration), scored,
                         versions.is_earlier(root, system)))  # fmt: skip
    return rows


def build_board(root: Path, release: str, level: object, *, standard: str) -> dict[str, object]:
    """§4, §9: the `board/2` tree of `release` under `level` (a level model, its tree, or its
    id); `standard` is the commit of STANDARD.md in force."""
    level = _load_level(root, level)
    margin = field_of(field_of(level, "order"), "margin")
    share = field_of(level, "one_time_share")
    if not isinstance(margin, int | float) or not isinstance(share, int | float):
        raise IProofsError(ErrorKind.CONFIG, f"level {level_id(level)} has no order.margin or "
                           "one_time_share")  # fmt: skip
    reference = root / "reference" / f"{release}.yaml"
    verifier_cpus = capture.verifier_cpus(load_yaml(reference) if reference.is_file() else {})
    runs = [RunView.read(p) for p in release_run_dirs(root, release)]
    tokens = int_of(field_of(level, "request"), "output_tokens", 0)
    tokens_ref = f"levels/{level_id(level)}.yaml#/request/output_tokens"
    dates: set[str] = set()
    rungs_out = []
    rung_list: Sequence[object] = field_of(level, "rungs") or ()  # type: ignore[assignment]
    for ri, rung in enumerate(rung_list):
        rung_id = str(field_of(rung, "id"))
        n = int_of(rung, "requests_per_session", 0)
        base = f"releases/{release}/board.json#/rungs/{ri}"
        baseline_block, baseline, read = _baseline(root, runs, level, rung, base, tokens)
        dates |= {r.run_id[:10] for r in read}
        stored = rung_bar(root, release, level, rung_id)
        rows = _rows(root, release, level, rung, n, stored)
        for r in rows:
            s = r.sessions
            dates |= {x.run_id[:10] for x in (*s.all, *s.archived, *(x for x, _ in s.ineligible))}
        scored = _top_token_block(
            root,
            release,
            level,
            rung,
            {r.system: _proved_replies(r.sessions, level, n) for r in rows},
            _row_starts(rows),
        )
        kls = {r.system: _stored_kl(root, release, rung_id, r.system, r.commit) for r in rows}

        def tree(row: _Row, j: int, position: int | None) -> dict[str, object]:
            return _row_tree(row, index=f"{base}/rows/{j}", position=position,  # noqa: B023
                             baseline=baseline, baseline_block=baseline_block,  # noqa: B023
                             scored=scored,  # noqa: B023
                             kl=kls[row.system],  # noqa: B023
                             tokens=tokens,
                             tokens_ref=tokens_ref, share=float(share), standard=standard,
                             root=root, verifier_cpus=verifier_cpus)  # fmt: skip

        drafts = {r.system: tree(r, j, None) for j, r in enumerate(rows)}
        ordered = order([_summary(r, drafts[r.system]) for r in rows], float(margin))
        by_system = {r.system: r for r in rows}
        rung_out: dict[str, object] = {
            "id": rung_id,
            "model": str(field_of(rung, "model")),
            "publisher": str(field_of(rung, "publisher")),
            "parameters_total": int_of(rung, "parameters_total", 0),
            "parameters_active": int_of(rung, "parameters_active", 0),
            "requests_per_session": n,
            "constants": constant_digests(root, level, rung_id),
            "systems_run": len(rows),
            "baseline": baseline_block,
            "fidelity": _fidelity(stored),
            "rows": [tree(by_system[s.system], j, p) for j, (s, p) in enumerate(ordered)],
        }
        if scored is not None:  # printed figures only; absent while not scored
            rung_out["top_token"] = scored
        rungs_out.append(rung_out)
    request = field_of(level, "request")
    return {
        "schema": "board/2",
        "release": release,
        "date": max(dates) if dates else None,
        "standard": standard,
        "level": {"id": level_id(level),
                  "digest": level_digest(level_file(root, level_id(level)))},
        "request": {
            "prompt_tokens": int_of(request, "prompt_tokens", 0),
            "output_tokens": int_of(request, "output_tokens", 0),
            "decoding": str(field_of(request, "decoding")),
        },
        "rungs": rungs_out,
    }  # fmt: skip


def _key(path: Path, *keys: str) -> object:
    """`keys` in the YAML file at `path`, None when the file or a key is missing."""
    found: object = load_yaml(path) if path.is_file() else None
    for k in keys:
        found = found.get(k) if isinstance(found, Mapping) else None
    return found


def _granularity(root: Path, system: str) -> str | None:
    """How much one proof covers (`proofs.granularity` of system.yaml), the glyph's Coverage."""
    found = _system_yaml(root, system, "proofs", "granularity")
    return found if isinstance(found, str) else None


def _weight_bits(root: Path, workload: str) -> float | None:
    """The proved copy's weight bits (`precision.weight_bits.bits` of the workload): a printed
    sentence of the Fidelity petal reads it, no step does."""
    found = _key(root / "workloads" / f"{workload}.yaml", "precision", "weight_bits", "bits")
    return float(found) if isinstance(found, int | float) and not isinstance(found, bool) else None


def _batch_size(root: Path, workload: str) -> int | None:
    """The replies of one batch (`shape.batch_size` of the workload): §4.2 #6 and the glyph's
    Coverage."""
    found = _key(root / "workloads" / f"{workload}.yaml", "shape", "batch_size")
    return found if isinstance(found, int) and not isinstance(found, bool) else None


def _policy(root: Path, system: str, configuration: object) -> str | None:
    """The claim card's `coverage.policy.kind` for the row's configuration."""
    if not isinstance(configuration, str):
        return None
    card = card_path(root, system, configuration)
    found = None if card is None else _key(card, "coverage", "policy", "kind")
    return found if isinstance(found, str) else None


def _workloads(rung: object) -> dict[str, str]:
    found = field_of(rung, "workloads")
    return {str(k): str(v) for k, v in found.items()} if isinstance(found, Mapping) else {}


def board_path(root: Path, release: str) -> Path:
    return root / "releases" / release / "board.json"
