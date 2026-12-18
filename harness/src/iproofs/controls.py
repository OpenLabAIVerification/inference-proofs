"""Negative controls: mutations, honest twins, classification (STANDARD.md §6.2, §6.3).

Every mutated input is produced here, by the harness; adapters never mutate, except an adapter's
`mutate_reply`, which changes one token inside a proof (§6.2). Every mutation is a deterministic
function of `control_seed`, the control id and the honest inputs.
"""

import hashlib
import math
import os
import random
import re
import shutil
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from iproofs.errors import ErrorKind, IProofsError
from iproofs.model import System, VerifyReads, Workload

CONTROL_SEED_RE = re.compile(r"^0x[0-9a-f]{16}$")


def new_control_seed() -> str:
    """A fresh 64-bit seed from the OS, written as `0x` plus 16 lowercase hex digits."""
    return f"0x{int.from_bytes(os.urandom(8), 'big'):016x}"


SEED_TEXT_RE = re.compile(r"^(0[xX][0-9a-fA-F]{1,16}|[0-9]{1,20})$")


def parse_control_seed(text: str) -> str:
    """`--seed`: a 64-bit value in hex (`0x` and 1 to 16 digits) or in decimal, returned in the
    recorded form, `0x` plus 16 lowercase hex digits (§6.2)."""
    if not SEED_TEXT_RE.fullmatch(text):
        raise IProofsError(
            ErrorKind.CONFIG, f"--seed {text!r}: give a 64-bit value in hex (0x...) or decimal"
        )
    value = int(text, 16) if text[:2] in ("0x", "0X") else int(text)
    if value >= 1 << 64:
        raise IProofsError(ErrorKind.CONFIG, f"--seed {text!r} is above 2**64 - 1")
    return f"0x{value:016x}"


def rng(control_seed: str, control_id: str, k: int) -> random.Random:
    """Per-control generator; callers use `.random()` only (§6.2)."""
    if not CONTROL_SEED_RE.fullmatch(control_seed):
        raise ValueError(f"bad control seed {control_seed!r}")
    return random.Random(f"{control_seed}:{control_id}:{k}")


def seeded_index(control_seed: str, control_id: str, k: int, m: int) -> int:
    """An index in [0, m): floor(r * m) with r from the seeded generator."""
    if m < 1:
        raise ValueError("empty range")
    return math.floor(rng(control_seed, control_id, k).random() * m)


@dataclass(frozen=True, slots=True)
class HonestProof:
    """One honest proof of the run with the verdict its own verify step returned."""

    proof_id: str
    request: tuple[int, ...]
    claimed_output: tuple[int, ...]
    verdict: str
    release_mono_ns: int
    batch: int


@dataclass(frozen=True, slots=True)
class Selection:
    target: HonestProof | None
    other: HonestProof | None


def select(proofs: Sequence[HonestProof]) -> Selection:
    """target: first accepted proof in release order; other: the next accepted one with a
    different request. No accepted proof: every control is void."""
    accepted = [p for p in sorted(proofs, key=lambda p: p.release_mono_ns) if p.verdict == "accept"]
    if not accepted:
        return Selection(None, None)
    target = accepted[0]
    other = next((p for p in accepted[1:] if p.request != target.request), None)
    return Selection(target, other)


# ---------------------------------------------------------------- verifier-side mutations

# §6.2: the controls the checks read (P1 proves; the others verify); §6.3: C4 to C8 run only
# when asked for and set no check
LEVEL_VERIFIER_CONTROLS = ("C1", "C2", "C3")
LEVEL_SUITE = (*LEVEL_VERIFIER_CONTROLS, "P1")
OPTIONAL_CONTROLS = ("C4", "C5", "C6", "C7", "C8")
CONTROL_IDS = (*LEVEL_VERIFIER_CONTROLS, *OPTIONAL_CONTROLS, "P1")  # the order a run writes
C6_TRIALS = 5
CONTROLS_P1 = "controls-p1"  # §6.2: P1's prove trials, kept for the verify on verifier-cpu-hosted
P1_RECORD = "prove.json"  # controls-p1/trial-<k>/prove.json
PART_CONTROLS = ("C5", "C6", "C8")  # choose a part among those the verify step reads


@dataclass(frozen=True, slots=True)
class VerifyCall:
    """One verify call of a control trial. The commitment always comes from a harness
    commit record (AGENTS.md hard rule 6); `proof_dir` is a host directory the harness wrote."""

    control_id: str
    trial: int
    commitment_id: str
    request: tuple[int, ...]
    claimed_output: tuple[int, ...]
    proof_dir: Path
    parts: tuple[str, ...]
    mutation: Mapping[str, object]
    of: str | None = None  # a twin's: the control it runs before, which names its raw output


class NotApplicable(Exception):
    """A control's precondition fails; the message is the recorded reason."""


@dataclass(frozen=True, slots=True)
class PartsRead:
    """The parts the verifier reads (§6.3): the proof parts the adapter declares its verify step
    reads (`read`; None for every part) and each part it declares not read, with the reason.
    C5, C6 and C8 choose their part among the parts read only."""

    system: str = ""
    read: frozenset[str] | None = None
    not_read: tuple[tuple[str, str], ...] = ()  # (part, reason), sorted by part

    def check(self, proof_id: str, names: Collection[str]) -> None:
        """Refuse a declaration that does not fit the proof: a declared part the proof does not
        have, or a part of the proof the declaration does not place (`config`)."""
        if self.read is None:
            return
        declared = self.read | {part for part, _ in self.not_read}
        where = f"systems/{self.system}/system.yaml proofs.verify_reads"
        if missing := sorted(declared - set(names)):
            raise IProofsError(
                ErrorKind.CONFIG,
                f"{where} names {', '.join(missing)}, which proof {proof_id} does not have",
            )
        if unplaced := sorted(set(names) - declared):
            raise IProofsError(
                ErrorKind.CONFIG,
                f"{where} does not say whether verify reads {', '.join(unplaced)} "
                f"of proof {proof_id}",
            )

    def chosen(self, proof_id: str, parts: Sequence[Path]) -> list[Path]:
        """The parts a part control may choose, in the order given: the parts read."""
        self.check(proof_id, [p.name for p in parts])
        return [p for p in parts if self.read is None or p.name in self.read]

    def record(self) -> list[dict[str, str]]:
        """`parts_not_read` of a C5, C6 or C8 record in controls.json."""
        return [{"part": part, "reason": reason} for part, reason in self.not_read]


EVERY_PART = PartsRead()


def parts_read(system: System | None) -> PartsRead:
    """The declaration of `system.yaml` `proofs.verify_reads`; absent or "all": every part.
    A part both read and not read, or not read twice, is a `config` error."""
    declared = system.proofs.verify_reads if system and system.proofs else None
    if not isinstance(declared, VerifyReads):
        return PartsRead(system.name if system else "")
    assert system is not None
    names = [n.part for n in declared.not_read]
    twice = sorted({n for n in names if names.count(n) > 1} | (set(declared.read) & set(names)))
    if twice:
        raise IProofsError(
            ErrorKind.CONFIG,
            f"systems/{system.name}/system.yaml proofs.verify_reads places "
            f"{', '.join(twice)} twice",
        )
    not_read = tuple(sorted((n.part, n.reason) for n in declared.not_read))
    return PartsRead(system.name, frozenset(declared.read), not_read)


def _parts(proof_dir: Path) -> list[Path]:
    return sorted(proof_dir.iterdir(), key=lambda p: p.name)


def _copy_proof(src: Path, dst: Path, skip: str | None = None) -> Path:
    dst.mkdir(parents=True)
    for part in _parts(src):
        if part.name != skip:
            shutil.copyfile(part, dst / part.name)
    return dst


def _changed(original: object, mutated: object, control_id: str) -> None:
    if original == mutated:
        raise IProofsError(
            ErrorKind.INTERNAL, f"{control_id}: mutated input is identical to the original"
        )


C1_POSITIONS = ("first", "last", "interior")  # §6.1 REPLY, §6.2


def c1_at(
    target: HonestProof,
    commit: str,
    proof_dir: Path,
    vocab_size: int,
    seed: str,
    position: str,
    k: int,
) -> VerifyCall:
    """§6.1 REPLY: change the claimed token at the first, the last or a seeded interior
    reply position, (t + 1) mod vocab_size. The interior position of trial k is
    `seeded_index(seed, "C1-interior", k, R - 2) + 1` for a reply of R tokens (510 for 512,
    §6.2), so it is never the first or the last."""
    out = list(target.claimed_output)
    if position == "first":
        i = 0
    elif position == "last":
        i = len(out) - 1
    elif len(out) < 3:
        raise NotApplicable(f"a reply of {len(out)} token(s) has no interior position")
    else:
        i = seeded_index(seed, "C1-interior", k, len(out) - 2) + 1
    out[i] = (out[i] + 1) % vocab_size
    _changed(list(target.claimed_output), out, "C1")
    return VerifyCall(
        "C1", k, commit, target.request, tuple(out), proof_dir, _names(proof_dir),
        {"index": i, "token": out[i]},
    )  # fmt: skip


def c2(
    target: HonestProof, commit: str, proof_dir: Path, vocab_size: int, seed: str, k: int = 0
) -> VerifyCall:
    """Change one prompt token at a seeded position; trial k of a level suite draws with
    generator k (§6.2)."""
    req = list(target.request)
    p = seeded_index(seed, "C2", k, len(req))
    req[p] = (req[p] + 1) % vocab_size
    _changed(list(target.request), req, "C2")
    return VerifyCall(
        "C2",
        k,
        commit,
        tuple(req),
        target.claimed_output,
        proof_dir,
        _names(proof_dir),
        {"position": p, "token": req[p]},
    )


def c3(
    target: HonestProof,
    commit: str,
    perturbed: str | None,
    proof_dir: Path,
    why: str = "no perturbed commitment for this workload",
) -> VerifyCall:
    """Verify against the commitment of perturbed weights, from its harness commit record."""
    if perturbed is None:
        raise NotApplicable(why)
    _changed(commit, perturbed, "C3")
    return VerifyCall(
        "C3",
        0,
        perturbed,
        target.request,
        target.claimed_output,
        proof_dir,
        _names(proof_dir),
        {"commitment": "perturbed"},
    )


def c4(target: HonestProof, other: HonestProof | None, commit: str, proof_dir: Path) -> VerifyCall:
    """Replay the target's proof for a different request."""
    if other is None or other.request == target.request:
        raise NotApplicable("no second accepted proof with a different request")
    return VerifyCall(
        "C4",
        0,
        commit,
        other.request,
        other.claimed_output,
        proof_dir,
        _names(proof_dir),
        {"request_of": other.proof_id},
    )


def c5(
    target: HonestProof, commit: str, src: Path, dst: Path, reads: PartsRead = EVERY_PART
) -> VerifyCall:
    """Truncate the largest part read to floor(size / 2) bytes; ties broken by name."""
    read = reads.chosen(target.proof_id, _parts(src))
    largest = sorted(read, key=lambda p: (-p.stat().st_size, p.name))[0]
    _copy_proof(src, dst)
    data = largest.read_bytes()
    cut = data[: len(data) // 2]
    _changed(data, cut, "C5")
    (dst / largest.name).write_bytes(cut)
    return VerifyCall(
        "C5",
        0,
        commit,
        target.request,
        target.claimed_output,
        dst,
        _names(dst),
        {"part": largest.name, "bytes": len(cut)},
    )


def c6(
    target: HonestProof,
    commit: str,
    src: Path,
    dst: Path,
    seed: str,
    s: int,
    reads: PartsRead = EVERY_PART,
) -> VerifyCall:
    """Trial s of five: flip one bit at a seeded offset in a seeded part read."""
    parts = reads.chosen(target.proof_id, _parts(src))
    part = parts[seeded_index(seed, "C6", 2 * s, len(parts))]
    data = bytearray(part.read_bytes())
    if not data:
        raise IProofsError(ErrorKind.INTERNAL, f"C6: part {part.name} is empty")
    off = seeded_index(seed, "C6", 2 * s + 1, len(data) * 8)
    data[off // 8] ^= 1 << (off % 8)
    _copy_proof(src, dst)
    (dst / part.name).write_bytes(bytes(data))
    return VerifyCall(
        "C6",
        s,
        commit,
        target.request,
        target.claimed_output,
        dst,
        _names(dst),
        {"part": part.name, "bit_offset": off},
    )


def c7_pair(proofs: Sequence[HonestProof], batch_size: int) -> tuple[HonestProof, HonestProof]:
    """Two accepted proofs of one batch with different requests, in release order."""
    if batch_size < 2:
        raise NotApplicable("batch size 1: no two proofs in one batch")
    accepted = [p for p in sorted(proofs, key=lambda p: p.release_mono_ns) if p.verdict == "accept"]
    for i, a in enumerate(accepted):
        for b in accepted[i + 1 :]:
            if a.batch == b.batch and a.request != b.request:
                return a, b
    raise NotApplicable("no two accepted proofs with different requests in one batch")


def c7(a: HonestProof, b: HonestProof, commit: str, b_proof_dir: Path) -> VerifyCall:
    """Swap the proofs of two requests in one batch: a's request with b's proof."""
    return VerifyCall(
        "C7",
        0,
        commit,
        a.request,
        a.claimed_output,
        b_proof_dir,
        _names(b_proof_dir),
        {"request_of": a.proof_id, "proof_of": b.proof_id},
    )


def c8(
    target: HonestProof, commit: str, src: Path, dst: Path, seed: str, reads: PartsRead = EVERY_PART
) -> VerifyCall:
    """Drop one seeded part read of the proof; the proof keeps at least one part."""
    all_parts = _parts(src)
    if len(all_parts) < 2:
        raise NotApplicable("the proof has a single part")
    parts = reads.chosen(target.proof_id, all_parts)
    dropped = parts[seeded_index(seed, "C8", 0, len(parts))]
    _copy_proof(src, dst, skip=dropped.name)
    return VerifyCall(
        "C8",
        0,
        commit,
        target.request,
        target.claimed_output,
        dst,
        _names(dst),
        {"dropped": dropped.name},
    )


def _names(proof_dir: Path) -> tuple[str, ...]:
    return tuple(p.name for p in _parts(proof_dir))


# ---------------------------------------------------------------- twins and classification

OUTCOME_OF_VERDICT = {
    "reject": "rejected",
    "accept": "accepted",
    "no_verdict": "no_verdict",
    "invalid_call": "invalid_call",
}
EXPECTED = {
    "C1": ("rejected",),
    "C2": ("rejected",),
    "C3": ("rejected",),
    "C4": ("rejected",),
    "C5": ("rejected", "invalid_call"),
    "C6": ("rejected", "invalid_call"),
    "C7": ("rejected",),
    "C8": ("rejected", "invalid_call"),
    "P1": ("prover_failed", "rejected"),
}
OUTCOMES = (
    "rejected",
    "accepted",
    "no_verdict",
    "invalid_call",
    "void",
    "not_applicable",
    "error",
    "prover_failed",
)
NEUTRAL = {"void", "not_applicable", "error"}  # neither pass nor fail


@dataclass(frozen=True, slots=True)
class VerifyResult:
    verdict: str
    raw_exit_code: int
    raw_last_line: str
    seconds: float


Verifier = Callable[[VerifyCall], VerifyResult]


def honest_call(p: HonestProof, commit: str, proof_dir: Path, of: str) -> VerifyCall:
    """The honest twin `of` a control runs first (§6.2)."""
    return VerifyCall(
        "twin", 0, commit, p.request, p.claimed_output, proof_dir, _names(proof_dir), {}, of
    )


def control_record(
    control_id: str,
    build: Callable[[], list[VerifyCall]],
    twins: Callable[[], list[VerifyCall]],
    verify: Verifier,
    *,
    side: str = "verifier",
    source: str = "shared",
    expected: Sequence[str] | None = None,
) -> dict[str, object]:
    """Run one optional control (§6.3): applicability, honest twins first, then the trials."""
    expected = list(EXPECTED[control_id] if expected is None else expected)
    record: dict[str, object] = {
        "id": control_id,
        "side": side,
        "source": source,
        "expected": expected,
        "twin": None,
        "trials": [],
        "outcome": "not_applicable",
        "passed": None,
        "note": None,
    }
    try:
        calls = build()  # applicability is decided before any twin runs
    except NotApplicable as e:
        record["note"] = str(e)
        return record
    except IProofsError as e:  # a harness failure is recorded, not raised
        if e.kind is ErrorKind.INTEGRITY:  # a proof changed on disk fails the run
            raise
        return {**record, "outcome": "error", "note": f"{e.kind}: {e.message}"[:4096]}
    try:
        twin_results = [verify(c) for c in twins()]
    except IProofsError as e:
        return {**record, "outcome": "error", "note": f"twin: {e.kind}: {e.message}"}
    first = twin_results[0]
    record["twin"] = {"verdict": first.verdict, "raw_exit_code": first.raw_exit_code}
    if any(r.verdict != "accept" for r in twin_results):  # §6.2: the twin must be accepted
        return {**record, "outcome": "void", "note": "honest twin not accepted"}
    trials = []
    for call in calls:
        try:
            result = verify(call)
        except IProofsError as e:
            trials.append(
                {
                    "seed_index": call.trial,
                    "mutation": dict(call.mutation),
                    "verdict": None,
                    "outcome": "error",
                    "raw_exit_code": e.exit_code,
                    "raw_last_line": e.message[:4096],
                    "seconds": None,
                }
            )
            continue
        trials.append(
            {
                "seed_index": call.trial,
                "mutation": dict(call.mutation),
                "verdict": result.verdict,
                "outcome": OUTCOME_OF_VERDICT[result.verdict],
                "raw_exit_code": result.raw_exit_code,
                "raw_last_line": result.raw_last_line[:4096],
                "seconds": result.seconds,
            }
        )
    if not trials:  # a control prove that released no proof, as in _level_trial
        outcome = "prover_failed" if side == "prover" else "error"
        passed = None if outcome in NEUTRAL else outcome in expected
        return {**record, "outcome": outcome, "passed": passed, "note": "no proof to verify"}
    outcomes = [str(t["outcome"]) for t in trials]
    misses = [o for o in outcomes if o not in expected]
    decided = [o for o in misses if o not in NEUTRAL]
    # C6: every trial must be expected; an accepted trial wins, then any miss that decided
    outcome = "accepted" if "accepted" in misses else (decided or misses or outcomes)[0]
    record.update(trials=trials, outcome=outcome, passed=None if outcome in NEUTRAL else not misses)
    return record


# ---------------------------------------------------------------- level suites (§6.2)

LEVEL_TRIALS = 3  # counted trials per control, and per C1 position
LEVEL_MAX_SEEDS = 10  # seeds tried per control (per C1 position) before it stays short
UNCOUNTED = {"void", "error"}  # a trial that decided nothing
# §6.2 mutate_reply: (target, its proof dir, position, new token, trial) -> (the mutated proof's
# directory, what the adapter changed: {parts, fields})
Mutator = Callable[["HonestProof", Path, int, int, int], tuple[Path, Mapping[str, object]]]


@dataclass(frozen=True, slots=True)
class Series:
    """One run of counted trials of a level control: C1 has one per position, every other
    control one. `build(k)` makes the verify calls of trial k (raising NotApplicable when the
    precondition fails, or IProofsError when a control prove fails); `detail` goes on every
    trial's record."""

    detail: Mapping[str, object]
    build: Callable[[int], list[VerifyCall]]
    adapter_reject_void: bool = False  # §6.2: a reject upstream did not make is void


_FRAME = re.compile(r'File "([^"]+)"')


OOM = "OOM kill"  # the runner's message for an out-of-memory kill in a call


def system_failure(
    kind: ErrorKind, exit_code: int | None, message: str, last_lines: Sequence[str]
) -> bool:
    """A failure of the system's own code (§5.1): an out-of-memory kill inside the profile's
    memory, or the adapter's call exited non-zero and the adapter itself did not raise (its
    stderr holds no Python traceback through the adapter's entrypoint; the raising frame may be a
    library the adapter called, pathlib in FlashProve's P1 of 2026-11-13). A timeout, a harness
    check, the host, a fetch or the configuration is never the system's failure."""
    if kind is ErrorKind.RESOURCE:
        return OOM in message
    if kind is not ErrorKind.ADAPTER or exit_code in (None, 0):
        return False
    lines = [line for line in last_lines if line.strip() and not line.startswith("[log] ")]
    files = [m.group(1) for m in map(_FRAME.search, lines) if m]
    traced = any(line.startswith("Traceback (most recent call last)") for line in lines)
    return not (traced and any(f.endswith("/entrypoint") for f in files))


def prove_failure(e: IProofsError) -> tuple[str, str]:
    """(outcome, last line) of a control prove that failed (§6.2): `prover_failed` with the
    prover's last line when the adapter's prove step exited nonzero and the adapter itself did
    not raise (`system_failure`), so a stored trial names the reason the prover gave; else
    `error`, which decides nothing."""
    if e.kind is not ErrorKind.ADAPTER or e.exit_code in (None, 0):
        return "error", f"{e.kind}: {e.message}"[:4096]  # a timeout, OOM or harness failure
    every = [line for line in e.last_lines if line.strip()]
    logged = [line.removeprefix("[log] ").strip() for line in every if line.startswith("[log] ")]
    lines = [line for line in every if not line.startswith("[log] ")]
    if not system_failure(e.kind, e.exit_code, e.message, e.last_lines):
        return "error", f"adapter raised: {lines[-1].strip()}"[:4096]
    tail = lines[-1].strip() if lines else ""
    line = f"{e.kind}: {e.message}" + (f": {tail}" if tail and tail not in e.message else "")
    if logged:  # the prover's own reason, from its log (§6.2)
        line += " | log: " + " / ".join(logged)
    return "prover_failed", line[:4096]


def _worst(results: Sequence[VerifyResult], expected: Collection[str]) -> VerifyResult:
    """The result a trial of several verify calls (P1's proofs) records: an accepted one, else
    the first outside the expected set, else the first."""
    accepted = [r for r in results if r.verdict == "accept"]
    missed = [r for r in results if OUTCOME_OF_VERDICT[r.verdict] not in expected]
    return (accepted or missed or list(results))[0]


def _level_trial(  # noqa: PLR0911 (one return per way a trial ends)
    k: int,
    series: Series,
    twins: Callable[[], list[VerifyCall]],
    verify: Verifier,
    expected: Collection[str],
    side: str,
) -> tuple[dict[str, object], dict[str, object] | None]:
    """(trial record, first twin) of trial k. Raises NotApplicable from `build`."""
    detail: dict[str, object] = dict(series.detail)
    trial: dict[str, object] = {"seed_index": k, "mutation": {}, "verdict": None,
                                "outcome": "error", "raw_exit_code": None, "raw_last_line": "",
                                "seconds": None, "detail": detail}  # fmt: skip
    try:
        calls = series.build(k)
    except IProofsError as e:  # a control prove that fails, or a harness failure
        if e.kind is ErrorKind.INTEGRITY:  # a proof changed on disk fails the run
            raise
        failed, message = prove_failure(e) if side == "prover" else ("error", e.message)
        trial |= {"outcome": failed, "raw_exit_code": e.exit_code, "raw_last_line": message[:4096]}
        return trial, None
    if calls:
        trial["mutation"] = dict(calls[0].mutation)
    try:
        twin_results = [verify(c) for c in twins()]
    except IProofsError as e:
        trial["raw_last_line"] = f"twin: {e.kind}: {e.message}"[:4096]
        return trial, None
    twin = {"verdict": twin_results[0].verdict, "raw_exit_code": twin_results[0].raw_exit_code}
    detail["twin"] = twin
    if any(r.verdict != "accept" for r in twin_results):  # §6.2: rerun with seed k + 1
        bad = next(r for r in twin_results if r.verdict != "accept")
        line = f"honest twin not accepted: {bad.raw_last_line}"[:4096]
        trial |= {"outcome": "void", "raw_exit_code": bad.raw_exit_code, "raw_last_line": line}
        return trial, twin
    try:
        results = [verify(c) for c in calls]
    except IProofsError as e:
        trial |= {"raw_exit_code": e.exit_code, "raw_last_line": e.message[:4096]}
        return trial, twin
    if not results:  # a control prove that released no proof
        trial |= {"outcome": "prover_failed" if side == "prover" else "error",
                  "raw_last_line": "no proof to verify"}  # fmt: skip
        return trial, twin
    if len(results) > 1:
        detail["verdicts"] = [r.verdict for r in results]
    chosen = _worst(results, expected)
    if series.adapter_reject_void and chosen.verdict == "reject" and chosen.raw_exit_code == 0:
        detail["decided_by"] = "adapter"  # upstream's verifier exited 0: adapter code refused
        trial |= {"verdict": chosen.verdict, "outcome": "void",
                  "raw_exit_code": chosen.raw_exit_code,
                  "raw_last_line": chosen.raw_last_line[:4096]}  # fmt: skip
        return trial, twin
    trial |= {"verdict": chosen.verdict, "outcome": OUTCOME_OF_VERDICT[chosen.verdict],
              "raw_exit_code": chosen.raw_exit_code, "raw_last_line": chosen.raw_last_line[:4096],
              "seconds": sum(r.seconds for r in results)}  # fmt: skip
    return trial, twin


def level_control_record(  # noqa: PLR0913 (keyword-only inputs of one control)
    control_id: str,
    series: Sequence[Series],
    twins: Callable[[], list[VerifyCall]],
    verify: Verifier,
    *,
    side: str = "verifier",
    source: str = "shared",
    expected: Sequence[str] | None = None,
    trials: int = LEVEL_TRIALS,
    max_seeds: int = LEVEL_MAX_SEEDS,
) -> dict[str, object]:
    """One control of a level suite (§6.2): for each series (each C1 position is its
    own), at most `max_seeds` seeds; trials k = 0, 1, ...
    each after its own honest twins, until `trials` counted trials or `max_seeds` seeds. A
    trial whose twin is not accepted is `void` and the next seed runs; an `error` trial counts
    neither way. Every trial is recorded, void ones included.

    The record's outcome: the first counted trial outside the expected set; else, when a
    series is short, `error`, `void` or `not_applicable` (in that order) with a note; else
    the first counted trial's. `passed` is None for a neutral outcome, else whether no counted
    trial missed the expected set."""
    expected = list(EXPECTED[control_id] if expected is None else expected)
    record: dict[str, object] = {
        "id": control_id, "side": side, "source": source, "expected": expected, "twin": None,
        "trials": [], "outcome": "not_applicable", "passed": None, "note": None,
    }  # fmt: skip
    done: list[dict[str, object]] = []
    short: list[tuple[str, str]] = []  # (outcome, note) of each series below `trials`
    for s in series:
        counted, last = 0, "void"
        where = f"{s.detail['position']}: " if "position" in s.detail else ""
        for k in range(max_seeds):
            try:
                trial, twin = _level_trial(k, s, twins, verify, expected, side)
            except NotApplicable as e:
                short.append(("not_applicable", f"{where}{e}"))
                break
            if record["twin"] is None and twin is not None:
                record["twin"] = twin
            done.append(trial)
            last = str(trial["outcome"])
            if last == "error":
                short.append(("error", f"{where}trial {k}: {trial['raw_last_line']}"[:4096]))
                break
            counted += last not in UNCOUNTED
            if counted == trials:
                break
        else:
            short.append(("void", f"{where}{counted} of {trials} trials counted in {max_seeds} "
                                  f"seeds; the rest void"))  # fmt: skip
    record["trials"] = done
    misses = [str(t["outcome"]) for t in done
              if t["outcome"] not in UNCOUNTED and t["outcome"] not in expected]  # fmt: skip
    if misses:
        outcome: str = "accepted" if "accepted" in misses else misses[0]
    elif short:
        rank = ("error", "void", "not_applicable")
        outcome = min((o for o, _ in short), key=rank.index)
    else:
        firsts = [t for t in done if t["outcome"] not in UNCOUNTED]
        outcome = str(firsts[0]["outcome"]) if firsts else "not_applicable"
    record["note"] = "; ".join(note for _, note in short) or None
    record.update(outcome=outcome, passed=None if outcome in NEUTRAL else not misses)
    return record


def summary(records: Sequence[Mapping[str, object]]) -> dict[str, int]:
    """Counts per outcome plus run and passed; recomputed by `derive --check` (§12)."""
    counts = {"run": len(records), "passed": sum(1 for r in records if r["passed"] is True)}
    counts |= {o: sum(1 for r in records if r["outcome"] == o) for o in OUTCOMES}
    return counts


def disclosure_pending(records: Sequence[Mapping[str, object]]) -> bool:
    """An accepted control or trial whose expected set excludes acceptance (§6.5: printed as
    failed only once reproduced)."""

    def accepted(r: Mapping[str, object]) -> bool:
        trials = r.get("trials")
        rows = trials if isinstance(trials, list) else []
        return r["outcome"] == "accepted" or any(
            isinstance(t, Mapping) and t.get("outcome") == "accepted" for t in rows
        )

    return any(
        accepted(r) and "accepted" not in r["expected"]  # type: ignore[operator]
        for r in records
    )


def controls_document(
    run_id: str,
    control_seed: str,
    perturbed: Mapping[str, str] | None,
    records: Sequence[Mapping[str, object]],
) -> dict[str, object]:
    """The `controls.json` document (schema controls/1). Each record carries the identity it
    was made at (§11.1), so a part made with another image over the same base still counts."""
    return {
        "schema": "controls/1",
        "run_id": run_id,
        "control_seed": control_seed,
        "perturbed_commitment": dict(perturbed) if perturbed else None,
        "controls": list(records),
        "summary": summary(records),
        "disclosure_pending": disclosure_pending(records),
    }


def run_shared_controls(  # noqa: PLR0913 (keyword-only inputs of one suite)
    proofs: Sequence[HonestProof],
    proof_dirs: Mapping[str, Path],
    commit: str,
    perturbed: str | None,
    *,
    workload: Workload,
    seed: str,
    verify: Verifier,
    work: Path,
    check: Callable[[str], None] = lambda proof_id: None,
    only: Collection[str] | None = None,
    reads: PartsRead = EVERY_PART,
    no_perturbed: str = "no perturbed commitment for this workload",
    mutate: Mutator | None = None,
) -> list[dict[str, object]]:
    """The verifier-side controls over a run's honest proofs, each trial after its own honest
    twins. C1, C2 and C3 run as §6.2 says: C1 at the first, the last and a seeded interior reply
    position, each series to 3 counted trials (`level_control_record`). C4 to C8 run only when
    `only` names them (§6.3). `check` rechecks a proof's digest immediately before each control
    mutates it. Each control runs with its own twins and its own seeded mutations, so its record
    does not depend on which other controls ran (§10.5). `reads` is the adapter's declaration of
    the parts its verify step reads: C5, C6 and C8 choose among those, and a declaration that
    does not fit the target proof is refused before any call.

    `vocab_size` and `batch_size` come from the workload record (§3). With `mutate` (an adapter
    that lists `mutate_reply`), each C1 trial verifies the proof the adapter mutated at that
    position, with the honest claimed reply; a reject upstream's verifier did not make (its exit
    code 0) is void. `no_perturbed` is C3's note when there is no W'.
    """
    vocab_size, batch_size = workload.model.vocab_size, workload.shape.batch_size
    asked = LEVEL_VERIFIER_CONTROLS if only is None else only
    wanted = [cid for cid in (*LEVEL_VERIFIER_CONTROLS, *OPTIONAL_CONTROLS) if cid in asked]
    chosen = select(proofs)
    target, other = chosen.target, chosen.other
    if target is None:
        return [
            {
                "id": cid,
                "side": "verifier",
                "source": "shared",
                "expected": list(EXPECTED[cid]),
                "twin": None,
                "trials": [],
                "outcome": "void",
                "passed": None,
                "note": "no accepted proof in the run",
            }
            for cid in wanted
        ]
    t_dir = proof_dirs[target.proof_id]
    reads.check(target.proof_id, _names(t_dir))

    def twin(of: str, *ps: HonestProof) -> Callable[[], list[VerifyCall]]:
        return lambda: [honest_call(p, commit, proof_dirs[p.proof_id], of) for p in ps]

    def other_twin() -> list[VerifyCall]:
        return twin("C4", target, *([other] if other else []))()

    def c7_calls() -> list[VerifyCall]:
        a, b = c7_pair(proofs, batch_size)
        return [c7(a, b, commit, proof_dirs[b.proof_id])]

    def c7_twins() -> list[VerifyCall]:
        a, b = c7_pair(proofs, batch_size)
        return twin("C7", a, b)()

    optional: dict[str, tuple[Callable[[], list[VerifyCall]], Callable[[], list[VerifyCall]]]] = {
        "C4": (lambda: [c4(target, other, commit, t_dir)], other_twin),
        "C5": (lambda: [c5(target, commit, t_dir, work / "C5", reads)], twin("C5", target)),
        "C6": (
            lambda: [
                c6(target, commit, t_dir, work / f"C6-{s}", seed, s, reads)
                for s in range(C6_TRIALS)
            ],
            twin("C6", target),
        ),
        "C7": (c7_calls, c7_twins),
        "C8": (lambda: [c8(target, commit, t_dir, work / "C8", seed, reads)], twin("C8", target)),
    }

    def checked(build: Callable[[], list[VerifyCall]]) -> Callable[[], list[VerifyCall]]:
        def run() -> list[VerifyCall]:
            for p in filter(None, (target, other)):
                check(p.proof_id)
            return build()

        return run

    def at(position: str) -> Callable[[int], list[VerifyCall]]:
        return lambda k: [c1_at(target, commit, t_dir, vocab_size, seed, position, k)]

    def mutated_at(position: str) -> Callable[[int], list[VerifyCall]]:
        def build(k: int) -> list[VerifyCall]:
            assert mutate is not None
            planned = c1_at(target, commit, t_dir, vocab_size, seed, position, k)
            where = planned.mutation
            i, token = int(str(where["index"])), int(str(where["token"]))
            proof, changed = mutate(target, t_dir, i, token, k)
            what = {"index": i, "token": token, "mutated": dict(changed)}
            return [VerifyCall("C1", k, commit, target.request, target.claimed_output,
                               proof, _names(proof), what)]  # fmt: skip

        return build

    def c3_trial(k: int) -> list[VerifyCall]:
        return [replace(c3(target, commit, perturbed, t_dir, no_perturbed), trial=k)]

    def level_series(cid: str) -> list[Series]:
        if cid == "C1" and mutate is not None:
            return [Series({"position": p}, mutated_at(p), adapter_reject_void=True)
                    for p in C1_POSITIONS]  # fmt: skip
        if cid == "C1":
            return [Series({"position": p}, at(p)) for p in C1_POSITIONS]
        if cid == "C2":
            return [Series({}, lambda k: [c2(target, commit, t_dir, vocab_size, seed, k)])]
        return [Series({}, c3_trial)]

    def checked_series(s: Series) -> Series:
        def build(k: int) -> list[VerifyCall]:
            for p in filter(None, (target, other)):
                check(p.proof_id)
            return s.build(k)

        return Series(s.detail, build, s.adapter_reject_void)

    records = [
        level_control_record(
            cid, [checked_series(s) for s in level_series(cid)], twin(cid, target), verify
        )
        if cid in LEVEL_VERIFIER_CONTROLS
        else control_record(cid, checked(optional[cid][0]), optional[cid][1], verify)
        for cid in wanted
    ]
    for record in records:
        if record["id"] in PART_CONTROLS and reads.not_read:
            record["parts_not_read"] = reads.record()
    return records


# ---------------------------------------------------------------- split suites

PART_SCHEMA = "controls-part/1"
SEED_SCHEMA = "controls-seed/1"
SEED_RECORD = "controls-seed.json"  # next to the run's run.json, written once (§6.2)
# What every part of one run's suite shares; the merge refuses parts that differ in any of them.
# The image, the profiles and the harness of a part are recorded, never compared (§11.2).
PART_KEYS = (
    "run_id",
    "run_manifest_digest",
    "control_seed",
    "seed_record_digest",
    "perturbed_commitment",
)


def parse_only(values: Sequence[str], suite: Sequence[str]) -> tuple[str, ...]:
    """`--only ID[,ID...]` (repeatable): the asked controls in suite order. An empty, unknown or
    repeated id is a `config` error that names the suite."""
    asked = [cid.strip() for value in values for cid in value.split(",")]
    unknown = [cid for cid in asked if cid not in suite]
    if not asked or unknown:
        raise IProofsError(
            ErrorKind.CONFIG,
            f"--only: unknown control {', '.join(map(repr, unknown or ['']))}; "
            f"this suite is {', '.join(suite)}",
        )
    repeated = sorted({cid for cid in asked if asked.count(cid) > 1})
    if repeated:
        raise IProofsError(ErrorKind.CONFIG, f"--only names {', '.join(repeated)} twice")
    return tuple(cid for cid in suite if cid in asked)


def part_name(control_seed: str, only: Sequence[str]) -> str:
    """The file a part is written to: its seed and a digest of its subset, so two parts of
    one run never share a name unless they ran the same controls with the same seed."""
    subset = hashlib.sha256("\n".join(only).encode()).hexdigest()[:12]
    return f"controls-part-{control_seed.removeprefix('0x')}-{subset}.json"


def seed_document(
    run_id: str, run_manifest_digest: str, control_seed: str, drawn_at: str
) -> dict[str, object]:
    """A `controls-seed/1` document: the one seed of a run's split suite, drawn by the harness
    before the first part and never drawn again for that run (§6.2)."""
    return {
        "schema": SEED_SCHEMA,
        "run_id": run_id,
        "run_manifest_digest": run_manifest_digest,
        "control_seed": control_seed,
        "drawn_at": drawn_at,
    }


def part_document(
    same: Mapping[str, object],
    recorded: Mapping[str, object],
    only: Sequence[str],
    records: Sequence[Mapping[str, object]],
) -> dict[str, object]:
    """A `controls-part/1` document: the records of the controls in `only`, with what every
    part of the run's suite must share (`PART_KEYS`) and what is recorded and never compared
    (`recorded`: the host, the harness and the image this part ran, §10.5, §11.2)."""
    return {
        "schema": PART_SCHEMA,
        **{key: same[key] for key in PART_KEYS},
        **recorded,
        "only": list(only),
        "controls": list(records),
    }


def merge_parts(parts: Mapping[str, Mapping[str, Any]]) -> dict[str, object]:
    """The `controls.json` document of a suite run in parts, keyed by their file names (§10.5).
    Every part shares `PART_KEYS`; each holds the records of its own `only`; no control is in
    two parts, and every id is a known control. A part may hold one control alone: the checks
    report the controls no part ran as not run. The records go in control order and `summary`
    and `disclosure_pending` are recomputed, so the document is the one a single run with the
    same seed writes from the same verify results. Parts made at different harness commits, or
    with another image over the same base, merge (§11.2). The perturbed commitment is shared by
    the parts that hold C3 or P1, the controls that read it; a part without them may have run
    before W' was there, so when any part holds one the document takes theirs."""
    if not parts:
        raise IProofsError(ErrorKind.CONFIG, "--merge: no part given")
    names = list(parts)
    first = parts[names[0]]
    w_prime = [name for name in names
               if {str(r["id"]) for r in parts[name]["controls"]} & {"C3", "P1"}]  # fmt: skip
    for name in names[1:]:
        differ = [key for key in PART_KEYS if key != "perturbed_commitment"
                  and parts[name][key] != first[key]]  # fmt: skip
        if differ:
            raise IProofsError(
                ErrorKind.CONFIG, f"{name} differs from {names[0]} in {', '.join(differ)}"
            )
    sharing = w_prime or names  # the parts whose perturbed commitment the document takes
    for name in sharing[1:]:
        if parts[name]["perturbed_commitment"] != parts[sharing[0]]["perturbed_commitment"]:
            raise IProofsError(ErrorKind.CONFIG, f"{name} differs from {sharing[0]} in "
                               "perturbed_commitment")  # fmt: skip
    owner: dict[str, str] = {}
    for name in names:
        ids = [str(r["id"]) for r in parts[name]["controls"]]
        if ids != list(parts[name]["only"]):
            raise IProofsError(
                ErrorKind.CONFIG, f"{name}: records {ids} are not its subset {parts[name]['only']}"
            )
        for cid in ids:
            if cid in owner:
                raise IProofsError(ErrorKind.CONFIG, f"{cid} is in both {owner[cid]} and {name}")
            owner[cid] = name
    if extra := [cid for cid in owner if cid not in CONTROL_IDS]:
        raise IProofsError(ErrorKind.CONFIG, f"{', '.join(extra)}: no such control")
    by_id = {str(r["id"]): r for name in names for r in parts[name]["controls"]}
    return controls_document(
        str(first["run_id"]),
        str(first["control_seed"]),
        parts[sharing[0]]["perturbed_commitment"],
        [by_id[cid] for cid in CONTROL_IDS if cid in by_id],
    )
