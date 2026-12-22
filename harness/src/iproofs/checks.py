"""The six checks of one row (STANDARD.md §6).

Every state is computed from stored records only (§6.1): the release's sessions at the row's
prover identity (`run.json`, `manifest.json`, `controls.json`, `verify-trace/*.json`), the
rung's fidelity run records and top-token scores (`iproofs.fidelity`), reproduction records
`results/<release>/<system>/reproductions/<check>.json` (§6.5) and refusal records
`results/<release>/<system>/refusals/slot-<k>.json` (§5.1). No reviewer sets a state. Nothing
here writes a file or reads a clock.
"""

import functools
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from iproofs import versions
from iproofs.controls import LEVEL_SUITE, seeded_index, system_failure
from iproofs.end_tokens import recorded_ends, reply_problem, row_ends
from iproofs.errors import ErrorKind, IProofsError
from iproofs.fidelity import row_fidelity, rung_bar
from iproofs.identity import base_of, of_run
from iproofs.level import constants_match
from iproofs.proved_prompt import row_start
from iproofs.runview import REVERIFY_DIR, RunView, ineligible
from iproofs.schema import SchemaRegistry
from iproofs.serialize import load_yaml
from iproofs.versions import session_identity

HELD, FAILED, UNDECIDED = "held", "failed", "undecided"
SYSTEM_LIMIT, NOT_RUN, NOT_RESOLVED, NOT_REPRODUCED = (
    "system limit",
    "not run",
    "not resolved",
    "not reproduced",
)
# The order of the table (§6.1): the glyph draws the checks in this order.
CHECKS = ("run", "model", "prompt", "reply", "no_weight_file", "fidelity")
COUNTED_TRIALS = 3  # §6.1: 3 counted trials per control (per position for C1)
C1_POSITIONS = ("first", "last", "interior")
UNCOUNTED = frozenset({"void", "error"})  # trials that decided nothing (§6.2)
W_PRIME_CONTROLS = frozenset({"C3", "P1"})  # keyed on the W' digest too (§11.1)
# §6.2: a failed P1 prove counts as the prover's refusal only when its line names a stop the
# system's system.yaml lists under p1_refusals (the weights are not the committed ones); any other
# failed prove (the adapter, the harness, a guard on how the files are laid out) decides nothing.
# When parts of a check disagree, the first state here decides (a failure stands over a gap).
_CAUSE_ORDER = (SYSTEM_LIMIT, NOT_REPRODUCED, NOT_RUN, NOT_RESOLVED)


@dataclass(frozen=True, slots=True)
class CheckState:
    """One check's outcome. `cause` is set only on `undecided` (one of the four causes);
    `evidence` holds repository paths; `note` a publisher's sentence (§6.1) or the reason."""

    state: str
    cause: str | None
    evidence: tuple[str, ...]
    note: str | None = None
    # what the counted trials sent, per control and position (MODEL, PROMPT, REPLY; §6.2)
    trials: tuple[Mapping[str, object], ...] = ()

    def tree(self) -> dict[str, object]:
        out: dict[str, object] = {
            "state": self.state,
            "cause": self.cause,
            "evidence": list(self.evidence),
            "note": self.note,
        }
        if self.trials:
            out["trials"] = [dict(t) for t in self.trials]
        return out


def _held(evidence: Iterable[str]) -> CheckState:
    return CheckState(HELD, None, tuple(evidence))


def _undecided(cause: str, evidence: Iterable[str] = (), note: str | None = None) -> CheckState:
    return CheckState(UNDECIDED, cause, tuple(evidence), note)


def _combine(parts: Sequence[CheckState]) -> CheckState:
    """A check made of parts (MODEL: P1 and C3; REPLY: coverage and three positions): failed if
    any part failed, else undecided with the first cause of `_CAUSE_ORDER`, else held."""
    evidence = tuple(dict.fromkeys(e for p in parts for e in p.evidence))
    failed = [p for p in parts if p.state == FAILED]
    if failed:
        return CheckState(FAILED, None, evidence, _notes(failed))
    open_ = [p for p in parts if p.state == UNDECIDED]
    if open_:
        cause = min((str(p.cause) for p in open_), key=_CAUSE_ORDER.index)
        return CheckState(UNDECIDED, cause, evidence, _notes(p for p in open_ if p.cause == cause))
    return CheckState(HELD, None, evidence)


def _notes(parts: Iterable[CheckState]) -> str | None:
    notes = list(dict.fromkeys(p.note for p in parts if p.note))
    return "; ".join(notes) if notes else None


# ---------------------------------------------------------------- level and release access


def field_of(node: object, name: str, default: object = None) -> object:
    """A field of the level model or of its tree read from `levels/<id>.yaml`."""
    if isinstance(node, Mapping):
        return node.get(name, default)
    return getattr(node, name, default)


def int_of(node: object, name: str, default: int) -> int:
    value = field_of(node, name)
    return value if isinstance(value, int) else default


def level_id(level: object) -> str:
    return str(field_of(level, "id"))


def rung_of(level: object, rung: str) -> object:
    for r in field_of(level, "rungs") or ():  # type: ignore[attr-defined]
        if field_of(r, "id") == rung:
            return r
    raise IProofsError(ErrorKind.CONFIG, f"level {level_id(level)} has no rung {rung!r}")


def rung_workload(level: object, rung: str, system: str) -> str | None:
    workloads = field_of(rung_of(level, rung), "workloads") or {}
    found = field_of(workloads, system)
    return None if found is None else str(found)


def release_run_dirs(root: Path, release: str) -> list[Path]:
    """The release's runs: `releases/<release>/release.yaml` `runs` less its superseded runs
    when the record exists, else every run directory under `results/<release>/`."""
    record = root / "releases" / release / "release.yaml"
    if record.is_file():
        doc = load_yaml(record)
        superseded = {
            str(s.get("run_id")) for s in _list(doc.get("superseded_runs")) if isinstance(s, dict)
        }
        dirs = [root / str(p) for p in _list(doc.get("runs"))]
        return [d for d in dirs if d.name not in superseded and (d / "run.json").is_file()]
    return sorted(p.parent for p in (root / "results" / release).glob("*/*/run.json"))


def _list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def rel(root: Path, path: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


# ---------------------------------------------------------------- sessions (§5.1)


@dataclass(frozen=True, slots=True)
class Session:
    """One stored session of a row: complete or not, with the slot its manifest names."""

    run: RunView
    path: str  # the run directory as a repository path
    slot: int | None
    started: str
    complete: bool
    cause: str | None  # why the session is incomplete

    @property
    def run_id(self) -> str:
        return self.run.run_id

    def incomplete_tree(self) -> dict[str, object]:
        failure = self.run.run.get("failure")
        failure = failure if isinstance(failure, dict) else {}
        lines = failure.get("last_lines")
        last = lines[-1] if isinstance(lines, list) and lines else None
        code = failure.get("exit_code")
        return {
            "run_id": self.run_id,
            "slot": self.slot,
            "exit_code": code if isinstance(code, int) else None,
            "step": None if failure.get("step") is None else str(failure["step"]),
            "cause": self.cause or "incomplete",
            "last_line": None if last is None else str(last)[:500],
        }

    def system_failed(self) -> bool:
        """The session failed in the system's own code (§5.1), never in ours or the host's."""
        failure = self.run.run.get("failure")
        if self.run.ok or not isinstance(failure, dict):
            return False
        try:
            kind = ErrorKind(str(failure.get("kind")))
        except ValueError:
            return False
        code = failure.get("exit_code")
        lines = [str(x) for x in _list(failure.get("last_lines"))]
        message = str(failure.get("message") or "")
        return system_failure(kind, code if isinstance(code, int) else None, message, lines)


@dataclass(frozen=True)
class RowSessions:
    """§5.1: per slot the first complete session by start time at the row's prover identity;
    every incomplete one at that identity. `all` holds the eligible sessions at the identity;
    `archived` the eligible sessions at another identity (listed, never counted, never an
    attempt); `ineligible` the runs kept out of the release, each with its reason codes."""

    counted: dict[int, Session]
    incomplete: list[Session]
    all: list[Session] = field(default_factory=list)
    archived: list[Session] = field(default_factory=list)
    ineligible: list[tuple[Session, tuple[str, ...]]] = field(default_factory=list)

    def counted_in_order(self) -> list[Session]:
        return [self.counted[k] for k in sorted(self.counted)]


def started_at(run: RunView) -> str:
    """The session's start: its first command's `started_at` (ISO, so text order is time)."""
    commands = run.manifest.get("commands")
    times = [str(c["started_at"]) for c in _list(commands)
             if isinstance(c, dict) and c.get("started_at")]  # fmt: skip
    return min(times) if times else ""


def _requests(run: RunView) -> dict[int, list[dict[str, object]]]:
    out: dict[int, list[dict[str, object]]] = {}
    for p in _list(run.run.get("proofs")):
        if isinstance(p, dict) and isinstance(p.get("request_index"), int):
            out.setdefault(int(p["request_index"]), []).append(p)
    return out


NOT_VERIFIED = "not verified on verifier-cpu-hosted yet"  # §5.1, §6.4


VERDICTS = frozenset({"accept", "reject"})  # §5.1: what the verify of §6.4 gives as a verdict


def _accepted(run: RunView, proofs: Sequence[Mapping[str, object]]) -> bool:
    """Every one of a request's proofs has the verdict `accept` that counts for it (§6.4)."""
    verdicts = run.verdicts()
    return bool(proofs) and all(verdicts.get(str(p.get("proof_id"))) == "accept" for p in proofs)


def _verdict_given(run: RunView, proofs: Sequence[Mapping[str, object]]) -> bool:
    """A request has proofs, and the verify of §6.4 gave each a verdict, accept or reject."""
    verdicts = run.verdicts()
    return bool(proofs) and all(verdicts.get(str(p.get("proof_id"))) in VERDICTS for p in proofs)


def accepted_requests(run: RunView, n: int) -> list[int]:
    """§5.1: the indices of the session's N requests whose proofs the verify of §6.4 all
    accepted, in order: the replies a counted session counts in its figures."""
    requests = _requests(run)
    return [i for i in range(n) if _accepted(run, requests.get(i, ()))]


def _incomplete_cause(run: RunView, n: int) -> str | None:
    """§5.1: complete when `prove` exited 0, every one of the N requests has proofs on which
    the verify of §6.4 gave a verdict, and at least one request has accepted proofs; None when
    complete, else the cause. A request not accepted stays in the record and counts in no
    figure."""
    if not run.ok:
        failure = run.run.get("failure")
        message = failure.get("message") if isinstance(failure, dict) else None
        return str(message) if message else "the session did not complete"
    if not run.verdicts():
        return NOT_VERIFIED
    requests = _requests(run)
    given = sum(1 for i in range(n) if _verdict_given(run, requests.get(i, ())))
    if given != n:
        return f"{given} of {n} requests have proofs with a verdict"
    if not accepted_requests(run, n):
        return f"none of the {n} requests has accepted proofs"
    return None


@functools.cache
def _registry(schema: Path) -> SchemaRegistry:
    return SchemaRegistry.from_tree(schema)


def _system_yaml(root: Path, system: str) -> dict[str, object]:
    path = root / "systems" / system / "system.yaml"
    doc = load_yaml(path) if path.is_file() else {}
    return doc if isinstance(doc, dict) else {}


def row_identity(root: Path, system: str) -> str | None:
    """The prover identity the row is at, as `system.yaml` names it (§5.1, §11.1)."""
    return session_identity(root, system)


def w_prime(root: Path, system: str) -> str | None:
    """The W' digest `system.yaml` records (§6.2); without it MODEL has no W'."""
    found = _system_yaml(root, system).get("w_prime")
    return found if isinstance(found, str) else None


# The constants a session used and must share with the level to count (STANDARD.md §3.1)
SESSION_CONSTANTS = ("request", "prompts")


def row_sessions(root: Path, release: str, level: object, rung: str, system: str) -> RowSessions:
    """The row's sessions among the release's runs: the system's runs of the rung's workload
    whose manifest's level used the level's request and prompts (§3.1), ordered by start time.
    A run ineligible for the release is kept apart with its reasons; a session at another prover
    identity than `system.yaml` names, or of another workload the system ran on the rung before
    the level file named this one, is archived (§5.1). Neither is ever counted or an
    attempt. A session at the identity of another version of the prover (`iproofs.versions`) is
    that version's row's, and is not listed here."""
    workload = rung_workload(level, rung, system)
    n = int_of(rung_of(level, rung), "requests_per_session", 0)
    slots = int_of(field_of(level, "sessions"), "slots", 3)
    identity, filed = row_identity(root, system), versions.current(root, system)
    others = {session_identity(root, s) for s in versions.versions(root, system) if s != system}
    found: list[Session] = []
    archived: list[Session] = []
    kept_out: list[tuple[Session, tuple[str, ...]]] = []
    for path in release_run_dirs(root, release):
        run = RunView.read(path)
        current = run.get("manifest", "workload", "id") == workload
        if (run.run.get("system") != filed
                or not (current or run.get("manifest", "session", "rung") == rung)
                or constants_match(root, level, rung, run.get("manifest", "level"),
                                   SESSION_CONSTANTS)):  # fmt: skip
            continue
        ran_at = of_run(run.manifest)
        if ran_at != identity and ran_at in others:
            continue
        slot = run.get("manifest", "session", "slot")
        # a slot is one of the level's, 1 to `sessions.slots`; a bool is no slot
        valid = isinstance(slot, int) and not isinstance(slot, bool) and 1 <= slot <= slots
        slot = slot if valid and isinstance(slot, int) else None
        reasons = tuple(ineligible(run, release, _registry(root / "schema")))
        if reasons:
            kept_out.append((Session(run, rel(root, path), slot, started_at(run), False, None),
                             reasons))  # fmt: skip
            continue
        cause = _incomplete_cause(run, n)
        if slot is None:
            cause = cause or f"the manifest names no session slot from 1 to {slots}"
        session = Session(run, rel(root, path), slot, started_at(run), cause is None, cause)
        (found if current and ran_at == identity else archived).append(session)
    for group in (found, archived):
        group.sort(key=lambda s: (s.started, s.run_id))
    kept_out.sort(key=lambda x: (x[0].started, x[0].run_id))
    counted: dict[int, Session] = {}
    for s in found:
        if s.complete and s.slot is not None and s.slot not in counted:
            counted[s.slot] = s
    return RowSessions(counted, [s for s in found if not s.complete], found, archived, kept_out)


# ---------------------------------------------------------------- RUN


@dataclass(frozen=True)
class P1Refusals:
    """§6.2, from the system's system.yaml `p1_refusals`: the prover's stops that mean the
    weights are not the committed ones, and the pattern of a prove that exited 0 answering every
    request "failed" (`failed_answer.match`, its group `requests` the failed request indices)."""

    stops: tuple[str, ...] = ()
    failed_answer: re.Pattern[str] | None = None


_EXCEPTION = re.compile(r"\b\w+(Error|Exception): ")


def p1_refusals(root: Path, system: str) -> P1Refusals:
    declared = _system_yaml(root, system).get("p1_refusals")
    if not isinstance(declared, dict):
        return P1Refusals()
    answer = declared.get("failed_answer")
    match = answer.get("match") if isinstance(answer, dict) else None
    return P1Refusals(tuple(str(s) for s in _list(declared.get("stops"))),
                      re.compile(str(match)) if match else None)  # fmt: skip


def _p1_refused(line: str, declared: P1Refusals, run: RunView) -> bool:
    """§6.2: the line names a declared stop; or it is the declared failed answer (a) for
    requests whose honest proofs in the same run were all accepted (b), with no Python exception
    in it (c; a layout guard ends the prover non-zero, so it never matches the answer)."""
    if any(re.search(rf"(?<![\w-]){re.escape(s)}(?![\w-])", line) for s in declared.stops):
        return True
    found = declared.failed_answer.search(line) if declared.failed_answer else None
    if found is None or _EXCEPTION.search(line):
        return False
    indices = [int(i) for i in re.findall(r"\d+", found.groupdict().get("requests") or "")]
    honest = _requests(run)
    return bool(indices) and all(_accepted(run, honest.get(i, ())) for i in indices)


def _forbidden_flags(root: Path, system: str) -> list[str]:
    return [str(f) for f in _list(_system_yaml(root, system).get("forbidden_flags"))]


def _weakened(run: RunView, flags: Sequence[str]) -> list[str]:
    """The recorded tokens that match a forbidden flag, by the glob rule of gate G6 (POL-1),
    with a shell's `-c` script read as tokens too."""
    from iproofs.validate.tree import argv_tokens, forbidden_match  # noqa: PLC0415

    used = []
    for c in _list(run.manifest.get("commands")):
        argv = c.get("argv") if isinstance(c, dict) else None
        used += [t for t in argv_tokens(_list(argv)) if any(forbidden_match(t, f) for f in flags)]
    return used


def _upstream(s: Session) -> object:
    return s.run.get("manifest", "system", "upstream", "commit")


def active_commits(sessions: RowSessions) -> set[object]:
    """§5.1: the upstream commit the row runs now: its counted sessions' commit; with none
    counted, the commit of its latest session. An earlier pin's runs stay records and decide
    nothing at this one."""
    if sessions.counted:
        return {_upstream(s) for s in sessions.counted.values()}
    latest = max(sessions.all, key=lambda s: (s.started, s.run_id), default=None)
    return set() if latest is None else {_upstream(latest)}


def _other_row(root: Path, release: str, system: str, run_id: object, workload: object) -> bool:
    """True when `run_id` is a stored run of the system made for another workload (another
    rung): its refusal record is that row's, not this one's."""
    if not isinstance(workload, str) or not isinstance(run_id, str) or "/" in run_id:
        return False
    path = root / "results" / release / versions.current(root, system) / run_id / "manifest.json"
    if not path.is_file():
        return False
    manifest = json.loads(path.read_text())
    named = field_of(manifest.get("workload") if isinstance(manifest, dict) else None, "id")
    return named is not None and named != workload


def refusals(
    root: Path, release: str, system: str, sessions: RowSessions, workload: str | None = None
) -> dict[int, str]:
    """§5.1: slot -> the refusal record's repository path, for each record
    `results/<release>/<system>/refusals/slot-<k>.json` (schema `refusal/1`) made at the upstream
    commit the row runs now (`active_commits`) and whose `run_id` is an incomplete run of that
    slot at that commit. A record made at another upstream commit is a record of that pin and is
    not read here, nor is one whose run is of another rung's workload. A
    record at the row's commit naming another run is refused, so it cannot stand for a run it
    does not describe."""
    out: dict[int, str] = {}
    folder = root / "results" / release / versions.current(root, system) / "refusals"
    commits = active_commits(sessions)
    for path in sorted(folder.glob("slot-*.json")) if folder.is_dir() else []:
        where = rel(root, path)
        doc = json.loads(path.read_text())
        if not isinstance(doc, dict):
            raise IProofsError(ErrorKind.CONFIG, f"{where}: not a refusal record")
        made_at = (doc.get("upstream") or {}).get("commit")
        if not isinstance(made_at, str):
            raise IProofsError(ErrorKind.CONFIG, f"{where}: names no upstream commit")
        number = path.stem.removeprefix("slot-")
        if not number.isdecimal():
            raise IProofsError(ErrorKind.CONFIG, f"{where}: the file name names no slot")
        slot = int(number)
        named_slot = doc.get("slot", slot)
        if isinstance(named_slot, bool) or named_slot != slot:
            message = f"{where}: slot {named_slot!r} is not the slot its file name gives"
            raise IProofsError(ErrorKind.CONFIG, message)
        if made_at not in commits:
            continue  # a refusal at another pin: kept as a record, it decides nothing here
        ids = {s.run_id for s in sessions.incomplete if s.slot == slot and _upstream(s) in commits}
        named = doc.get("run_id")
        if named not in ids:
            if _other_row(root, release, system, named, workload):
                continue  # a refusal on another rung of the same system
            message = f"{where}: run_id {named!r} is no incomplete run of slot {slot}"
            raise IProofsError(ErrorKind.CONFIG, message)
        out[slot] = where
    return out


def check_run(
    sessions: RowSessions,
    level: object,
    flags: Sequence[str],
    refused: Mapping[int, str] | None = None,
) -> CheckState:
    """RUN (§6.1): held when every slot has a complete session and no counted session used a
    weakening flag; failed on a weakening flag, a slot with `attempts_per_slot` failures of the
    system's own code and none complete, or a slot with a refusal record (§5.1) and none
    complete; else undecided, `not run`. Only a failure of the system's own code is an attempt
    (`Session.system_failed`), at the row's current upstream commit only (`active_commits`):
    our adapter, the host and the harness never count against the system (§5.1)."""
    for s in sessions.counted_in_order():
        used = _weakened(s.run, flags)
        if used:
            return CheckState(FAILED, None, (f"{s.path}/manifest.json",),
                              f"{s.run_id} used {', '.join(sorted(set(used)))}")  # fmt: skip
    slots = int_of(field_of(level, "sessions"), "slots", 3)
    attempts = int_of(field_of(level, "sessions"), "attempts_per_slot", 5)
    commits = active_commits(sessions)
    for k in range(1, slots + 1):
        tried = [s for s in sessions.incomplete if s.slot == k and _upstream(s) in commits]
        if k not in sessions.counted and refused and k in refused:
            return CheckState(FAILED, None, (refused[k], *(f"{s.path}/run.json" for s in tried)),
                              f"slot {k}: the system refused the request (§5.1)")  # fmt: skip
        tried = [s for s in tried if s.system_failed()]
        if k not in sessions.counted and len(tried) >= attempts:
            return CheckState(FAILED, None, tuple(f"{s.path}/run.json" for s in tried),
                              f"slot {k} has {len(tried)} failed runs")  # fmt: skip
    evidence = [f"{s.path}/run.json" for s in sessions.counted_in_order()]
    missing = [k for k in range(1, slots + 1) if k not in sessions.counted]
    if missing:
        slots_text = ", ".join(str(k) for k in missing)
        return _undecided(NOT_RUN, evidence, f"no complete session in slot {slots_text}")
    return _held(evidence)


# ---------------------------------------------------------------- MODEL, PROMPT, REPLY


@dataclass(frozen=True, slots=True)
class Trial:
    control: str
    position: str | None
    outcome: str
    seed_index: int
    evidence: str
    sent: str = ""  # the changed input as recorded (`mutation`), with the session it was sent in


def _position(trial: Mapping[str, object]) -> str | None:
    """C1's reply position, as the runner records it on each trial (`detail.position`); a C1
    trial without one counts at no position."""
    detail = trial.get("detail")
    position = detail.get("position") if isinstance(detail, Mapping) else None
    return str(position) if position in C1_POSITIONS else None


def _interior_ok(seed: object, trial: Mapping[str, object], output: int) -> bool:
    """§6.2: an interior trial k mutates `seeded_index(control_seed, "C1-interior", k, R - 2)
    + 1`, `R` = `output` the target's reply tokens; a trial at another index does not count."""
    mutation = trial.get("mutation")
    index = mutation.get("index") if isinstance(mutation, Mapping) else None
    k = trial.get("seed_index")
    if not isinstance(index, int) or not isinstance(k, int) or not isinstance(seed, str):
        return False
    return index == seeded_index(seed, "C1-interior", k, output - 2) + 1


def _record_counts(s: Session, doc: Mapping[str, object], record: Mapping[str, object],
                   w: str | None) -> bool:  # fmt: skip
    """§11.1, §11.2: a control record counts for the row when it was made on this session at its
    identity, under the verifier build of the session's base; C3 and P1 also at the W' digest
    `system.yaml` records. A record made before STANDARD.md names no identity: it counts when its
    suite ran in the session's own image (§11.4)."""
    made = record.get("identity")
    if isinstance(made, Mapping):
        if made.get("session") != of_run(s.run.manifest):
            return False
        verifier, made_w = made.get("verifier"), made.get("w_prime")
    else:
        verifier = doc.get("image")
        perturbed = doc.get("perturbed_commitment")
        made_w = perturbed.get("model_digest") if isinstance(perturbed, Mapping) else None
    if verifier != base_of(s.run.manifest):
        return False
    return record.get("id") not in W_PRIME_CONTROLS or (w is not None and made_w == w)


def control_trials(
    sessions: RowSessions, output: int, refusals: P1Refusals | None = None, w: str | None = None
) -> tuple[list[Trial], list[str], str | None]:
    """Every trial of C1, C2, C3 and P1 in the `controls.json` of the stored runs at the row's
    identity whose record counts for the row (`_record_counts`; `w` is the W' digest), with the
    ids of the controls present and the note of a perturbed commitment equal to the honest one.
    C1 and C2 come from complete sessions, counted or not (§6.2). C3 and P1 are keyed on the
    identity and the W' digest (§11.1) and count for every counted session of it whichever job
    ran them (§11.2), so they come from any run at the identity, complete session or not; their
    honest twin is the same run's (`_p1_refused`, and a `void` trial). C4 to C8 set no check
    (§6.3). A P1 `prover_failed` trial that is not a declared refusal counts as `error`
    (§6.2)."""
    declared = refusals or P1Refusals()
    trials: list[Trial] = []
    present: list[str] = []
    same_commitment = None
    for s in sessions.all:
        doc = s.run.controls
        if not isinstance(doc, dict):
            continue
        path = f"{s.path}/controls.json"
        counted = [
            (i, c)
            for i, c in enumerate(_list(doc.get("controls")))
            if isinstance(c, dict)
            and c.get("id") in (LEVEL_SUITE if s.complete else W_PRIME_CONTROLS)
            and _record_counts(s, doc, c, w)
        ]
        perturbed = doc.get("perturbed_commitment")
        honest = s.run.get("manifest", "commitment", "commitment_id")
        if (
            any(c["id"] in W_PRIME_CONTROLS for _, c in counted)
            and isinstance(perturbed, dict)
            and perturbed.get("commitment_id") == honest
        ):
            same_commitment = "the weight change left the commitment unchanged (§6.2)"
        seed = doc.get("control_seed")
        reply = _target_tokens(s.run, output)
        for i, c in counted:
            cid = str(c["id"])
            present.append(cid)
            for t in _list(c.get("trials")):
                if not isinstance(t, dict):
                    continue
                position = _position(t) if cid == "C1" else None
                outcome = str(t.get("outcome"))
                if outcome == "prover_failed" and not _p1_refused(
                    str(t.get("raw_last_line") or ""), declared, s.run
                ):
                    outcome = "error"
                if (
                    position == "interior"
                    and outcome not in UNCOUNTED
                    and not _interior_ok(seed, t, reply)
                ):
                    continue  # not the seeded interior position: it does not count
                sent = json.dumps([s.path, t.get("mutation")], sort_keys=True)
                trials.append(Trial(cid, position, outcome, int(t.get("seed_index") or 0),
                                    f"{path}#/controls/{i}", sent))  # fmt: skip
    return trials, present, same_commitment


def _target_tokens(run: RunView, output: int) -> int:
    """§3.1, §6.2: the reply tokens of the proof C1 changes, `output` unless the session
    declared end tokens; then the claimed reply of its first accepted proof released, the
    target `iproofs.controls.select` takes."""
    if recorded_ends(run.manifest) is None:
        return output
    verdicts = run.verdicts()
    proofs = [p for p in _list(run.run.get("proofs")) if isinstance(p, dict)
              and verdicts.get(str(p.get("proof_id"))) == "accept"]  # fmt: skip
    first = min(proofs, key=lambda p: int(p.get("release_mono_ns") or 0), default=None)
    claimed = None if first is None else first.get("claimed_output")
    return len(claimed) if isinstance(claimed, list) else output


@dataclass(frozen=True)
class RowPin:
    """The row a reproduction record must name (§6.5): its rung and the upstream commit it runs
    now (`active_commits`)."""

    rung: str
    commits: frozenset[object]


def _reproduction(root: Path, release: str, system: str, check: str, row: RowPin) -> Path | None:
    """§6.5: the record `results/<release>/<system>/reproductions/<check>.json` when it is a JSON
    object that names this row's rung (`rung`) and upstream commit (`upstream.commit`) and says
    upstream's own command accepted the changed input (`accepted: true`); else None."""
    folder = root / "results" / release / versions.current(root, system)
    path = folder / "reproductions" / f"{check}.json"
    if not path.is_file():
        return None
    try:
        doc = json.loads(path.read_text())
    except ValueError:
        return None
    if not isinstance(doc, dict):
        return None
    upstream = doc.get("upstream")
    commit = upstream.get("commit") if isinstance(upstream, dict) else None
    if doc.get("accepted") is not True or doc.get("rung") != row.rung:
        return None
    return path if isinstance(commit, str) and commit in row.commits else None


def control_state(
    trials: Sequence[Trial],
    present: Sequence[str],
    control: str,
    refused: frozenset[str],
    position: str | None = None,
) -> CheckState:
    """One control at one position: failed when a counted trial was accepted, held when at
    least 3 counted trials (`void` and `error` left out, §6.2) were all refused, else
    undecided: `not run` when the control is absent or has no trial here, `not resolved`
    otherwise (trials ran and none counted, or too few were refused)."""
    mine = [t for t in trials if t.control == control and t.position == position]
    counted = [t for t in mine if t.outcome not in UNCOUNTED]
    evidence = tuple(dict.fromkeys(t.evidence for t in mine))
    where = control if position is None else f"{control} at the {position} position"
    if any(t.outcome == "accepted" for t in counted):
        return CheckState(FAILED, None, evidence, f"{where}: a trial was accepted")
    if control not in present or not mine:
        return _undecided(NOT_RUN, evidence, f"{where}: no trial stored")
    if not counted:  # the trials ran and decided nothing (§6.1)
        return _undecided(NOT_RESOLVED, evidence, f"{where}: no counted trial stored")
    if len(counted) >= COUNTED_TRIALS and all(t.outcome in refused for t in counted):
        return CheckState(HELD, None, evidence)
    held = sum(t.outcome in refused for t in counted)
    return _undecided(NOT_RESOLVED, evidence, f"{where}: {held} of {COUNTED_TRIALS} trials refused")


def _reproduced(
    state: CheckState, root: Path, release: str, system: str, check: str, row: RowPin
) -> CheckState:
    """§6.5: a failure from an accepted trial stands only with a reproduction record."""
    if state.state != FAILED:
        return state
    found = _reproduction(root, release, system, check, row)
    if found is None:
        return _undecided(NOT_REPRODUCED, state.evidence, state.note)
    return CheckState(FAILED, None, (*state.evidence, rel(root, found)), state.note)


def what_ran(
    trials: Sequence[Trial],
    parts: Sequence[tuple[str, str | None]],
    refused: Mapping[str, frozenset[str]],
) -> tuple[dict[str, object], ...]:
    """§6.2: per control and position, the counted trials (`void` and `error` left out), how many
    of them were refused, how many of those the prover refused by making no proof (`no_proof`: a
    declared P1 stop; the rest reached a verifier), and how many distinct changed inputs
    they sent: a trial at a fixed change (C1 at the first and last positions, C3, P1) sends the
    same input as the others."""
    out: list[dict[str, object]] = []
    for control, position in parts:
        counted = [t for t in trials if t.control == control and t.position == position
                   and t.outcome not in UNCOUNTED]  # fmt: skip
        if not counted:
            continue
        out.append({"control": control, "position": position, "trials": len(counted),
                    "refused": sum(t.outcome in refused[control] for t in counted),
                    "no_proof": sum(t.outcome == "prover_failed" for t in counted),
                    "inputs": len({t.sent for t in counted})})  # fmt: skip
    return tuple(out)


VERIFIER_REFUSED = frozenset({"rejected"})
PROVER_REFUSED = frozenset({"rejected", "prover_failed"})  # P1: no accepted proof


def coverage_state(sessions: RowSessions, output: int) -> CheckState:
    """REPLY, first half (§6.1): every request's accepted proofs claim `output` reply tokens
    between them; where the counted sessions declared end tokens (§3.1), 1 to `output`, a
    shorter reply ending at one and none before its last. A request not accepted counts in no
    figure (§5.1) and is not read."""
    ends = row_ends(s.run.manifest for s in sessions.counted.values())
    for s in sessions.counted_in_order():
        for i, proofs in sorted(_requests(s.run).items()):
            if not _accepted(s.run, proofs):
                continue
            claimed = [t for p in proofs for t in _list(p.get("claimed_output"))
                       if isinstance(t, int)]  # fmt: skip
            problem = reply_problem(claimed, output, ends)
            if problem is not None:
                why = (f"{len(claimed)} of {output} reply tokens covered" if ends is None
                       else f"{problem}, the request has {output}")  # fmt: skip
                return CheckState(FAILED, None, (f"{s.path}/run.json",),
                                  f"{s.run_id} request {i}: {why}")  # fmt: skip
    return _held(f"{s.path}/run.json" for s in sessions.counted_in_order())


# ---------------------------------------------------------------- VERIFY WITHOUT WEIGHTS (§6.4)


GPU_SEEN = "a GPU was visible"


def _trace_gap(trace: Mapping[str, object]) -> str | None:
    """Why one verify trace does not meet §6.4, `opened` when it names a model file
    the call read, or None when it meets them."""
    files = [
        f
        for f in _list(trace.get("model_files_opened"))
        if isinstance(f, dict) and f.get("ok") is True
    ]  # a failed open read nothing
    if files:
        return "opened"
    if trace.get("tool") is None:
        return "no trace tool"
    if trace.get("gpu_visible") is not False:
        return GPU_SEEN
    if trace.get("model_files_present") is not False:
        return "model files were present"
    return None


def _inside_reverify(s: Session, trace: str) -> bool:
    """A re-verify trace is a file of the verify-trace/ of this run's own re-verify that counts,
    never a path that leads to another run's trace or to an earlier re-verify's."""
    folder = (s.run.path / (s.run.reverify_dir or REVERIFY_DIR) / "verify-trace").resolve()
    return (s.run.path / trace).resolve().is_relative_to(folder)


def _traces(s: Session) -> dict[str, str | None]:
    """Proof id -> the repository path, inside the run, of the trace of the verify call whose
    verdict counts (`RunView.verdicts`): the re-verify's when the run has one, else the run's
    own `verify-trace/` (a run made before STANDARD.md, §11.4); None when that call left none."""
    if s.run.reverify is not None:
        return {str(p["proof_id"]): str(p["trace"]) if p.get("trace")
                and _inside_reverify(s, str(p["trace"])) else None
                for p in s.run.reverified() if p.get("verdict") is not None}  # fmt: skip
    return {pid: f"verify-trace/{pid}.json" for pid in s.run.verdicts()}


def _session_traces(s: Session) -> tuple[list[str], list[str], list[str]]:
    """(traces that name an opened model file, gaps, evidence) of one session's verdicts: each
    verdict meets §6.4 through the trace of the verify call that reached it."""
    opened: list[str] = []
    gaps: list[str] = []
    where = ["verify-trace/"]
    if s.run.reverify is not None:  # the record that holds the verdicts, then their traces
        where = [s.run.reverify_record, f"{s.run.reverify_dir}/verify-trace/"]
    for pid, trace in _traces(s).items():
        if trace is None or not (s.run.path / trace).is_file():
            gaps.append(f"{s.run_id}/{pid}: no trace")
            continue
        gap = _trace_gap(json.loads((s.run.path / trace).read_text()))
        if gap == "opened":
            opened.append(f"{s.path}/{trace}")
        elif gap is not None:
            gaps.append(f"{s.run_id}/{pid}: {gap}")
    return opened, gaps, [f"{s.path}/{w}" for w in where]


def gaps_note(gaps: Sequence[str]) -> str:
    """The note of a Verify without weights check short of passing, from its gaps ("<run>/<proof>:
    <why>"): the first session's run id, why its verdicts miss §6.4 and on how many requests'
    verify calls; a visible GPU adds that none of them was verified again on a host with no GPU
    (§6.4); then how many more sessions miss it."""
    by: dict[str, dict[str, int]] = {}
    for g in gaps:
        where, _, why = g.partition(": ")
        run = where.rpartition("/")[0] or where
        by.setdefault(run, {})
        by[run][why] = by[run].get(why, 0) + 1
    run, whys = next(iter(by.items()))
    said = []
    for why, k in whys.items():
        calls = f"{k} request's verify call" if k == 1 else f"{k} requests' verify calls"
        again = (", and none was verified again on a host with no GPU" if why == GPU_SEEN
                 else "")  # fmt: skip
        said.append(f"{why} on {calls}{again}")
    more = len(by) - 1
    tail = f"; {more} more {'session' if more == 1 else 'sessions'} too" if more else ""
    return f"{run}: {'; '.join(said)}{tail}"


def no_weight_file_state(sessions: RowSessions) -> CheckState:
    """Held when every counted verdict has a trace written by a trace tool, with no GPU
    visible, no model file present and no model file opened, its own or a re-verify's of the same
    proof (§6.4); failed when a trace names a model file; else undecided: `not run` for a
    missing trace or no trace tool, `not resolved` when every verdict was traced but a GPU
    or a model file was in reach (the test ran and decided nothing)."""
    if not sessions.counted:
        return _undecided(NOT_RUN, (), "no counted session")
    opened: list[str] = []
    gaps: list[str] = []
    evidence: list[str] = []
    for s in sessions.counted_in_order():
        o, g, ev = _session_traces(s)
        opened += o
        gaps += g
        evidence += ev
    if opened:
        return CheckState(FAILED, None, tuple(opened), "a verify call opened a model file")
    if gaps:
        traced = not any(g.endswith((": no trace", ": no trace tool")) for g in gaps)
        return _undecided(NOT_RESOLVED if traced else NOT_RUN, evidence, gaps_note(gaps))
    return _held(evidence)


# ---------------------------------------------------------------- FIDELITY (§7.3)


def fidelity_state(
    root: Path, release: str, level: object, rung: str, system: str, sessions: RowSessions
) -> CheckState:
    """FIDELITY: the top-token agreement of the row's counted sessions' replies against the
    rung's bar (§7.3), from the rung's stored fidelity run and top-token scores; undecided with
    the cause and why the row's result gives (no fidelity run, no counted session in every slot,
    no bar, replies not scored, or neither test decided)."""
    stored = rung_bar(root, release, level, rung)
    if stored.fidelity is None:
        return _undecided(NOT_RUN, stored.evidence, stored.cause)
    counted = {k: s.run.verified_run() for k, s in sessions.counted.items()}
    start = row_start(s.run.manifest for s in sessions.counted.values())  # §3.2, §7.4
    found = row_fidelity(stored, system, counted, start)
    if found.state in (HELD, FAILED):
        return CheckState(found.state, None, stored.evidence)
    return _undecided(found.cause or NOT_RESOLVED, stored.evidence, found.note)


# ---------------------------------------------------------------- the row


def _limit(level: object, system: str, check: str) -> CheckState | None:
    """§6.1: a test the system's design makes impossible, recorded in the level file as
    `systems.<id>.limits.<check>` {words, source}: undecided, `system limit`."""
    limits = field_of(field_of(field_of(level, "systems") or {}, system) or {}, "limits") or {}
    found = field_of(limits, check)
    if found is None:
        return None
    source = field_of(found, "source")
    return _undecided(SYSTEM_LIMIT, () if source is None else (str(source),),
                      str(field_of(found, "words") or "") or None)  # fmt: skip


def row_checks(
    root: Path, release: str, level: object, rung: str, system: str
) -> dict[str, CheckState]:
    """The six checks of one row, in table order (§6.1)."""
    sessions = row_sessions(root, release, level, rung, system)
    return checks_from(root, release, level, rung, system, sessions)


def checks_from(
    root: Path,
    release: str,
    level: object,
    rung: str,
    system: str,
    sessions: RowSessions,
) -> dict[str, CheckState]:
    """`row_checks` over sessions already read."""
    output = int_of(field_of(level, "request"), "output_tokens", 0)
    trials, present, same = control_trials(
        sessions, output, p1_refusals(root, system), w_prime(root, system)
    )

    def control(cid: str, refused: frozenset[str], position: str | None = None) -> CheckState:
        return control_state(trials, present, cid, refused, position)

    row = RowPin(rung, frozenset(active_commits(sessions)))
    model = _combine([control("P1", PROVER_REFUSED), control("C3", VERIFIER_REFUSED)])
    model = _reproduced(model, root, release, system, "model", row)
    if same is not None:  # §6.2: W' committed as W, so no trial of MODEL tested anything
        model = _undecided(NOT_RUN, model.evidence, same)
    coverage = coverage_state(sessions, output)
    positions = _combine([control("C1", VERIFIER_REFUSED, p) for p in C1_POSITIONS])
    positions = _reproduced(positions, root, release, system, "reply", row)
    reply = coverage if coverage.state == FAILED else _combine([coverage, positions])
    how = {"P1": PROVER_REFUSED, "C1": VERIFIER_REFUSED, "C2": VERIFIER_REFUSED,
           "C3": VERIFIER_REFUSED}  # fmt: skip
    model = replace(model, trials=what_ran(trials, (("P1", None), ("C3", None)), how))
    reply = replace(reply, trials=what_ran(trials, [("C1", p) for p in C1_POSITIONS], how))
    out = {
        "run": check_run(
            sessions,
            level,
            _forbidden_flags(root, system),
            refusals(root, release, system, sessions, rung_workload(level, rung, system)),
        ),
        "model": model,
        "prompt": replace(
            _reproduced(control("C2", VERIFIER_REFUSED), root, release, system, "prompt", row),
            trials=what_ran(trials, (("C2", None),), how),
        ),
        "reply": reply,
        "no_weight_file": no_weight_file_state(sessions),
        "fidelity": fidelity_state(root, release, level, rung, system, sessions),
    }
    if not sessions.counted:  # §6.1: the checks run against counted sessions' proofs
        for name in ("model", "prompt", "reply", "no_weight_file"):
            if out[name].state != FAILED:
                out[name] = _undecided(NOT_RUN, out[name].evidence, "no counted session")
    for name in CHECKS:
        limit = _limit(level, system, name)
        if limit is not None and out[name].state != FAILED:
            out[name] = limit
    return out


def passed(checks: Mapping[str, CheckState]) -> bool:
    """A row passed when all six checks held."""
    return all(checks[name].state == HELD for name in CHECKS)
