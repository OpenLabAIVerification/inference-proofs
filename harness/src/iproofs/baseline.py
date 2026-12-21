"""The Level 1 serving baseline at full load (STANDARD.md §4.5), from a stored `ref-serve` run.

A ladder run (`manifest.json` `workload.load_point: ladder`) serves the rung's ladder prompts
(`baseline.prompts`) at each concurrency c of its ladder: the level's `baseline.ladder` up to the
run's top, then doubling to it (`run_ladder`). The top is the `--max-num-seqs` of the last
`vllm serve` command in the run's `logs/commands.jsonl`, the engine that served; a run whose
command does not set it (records made before the adapter set it) ran at the engine's default,
the list's top (1,024). At each c: `baseline.warmup_batches` warm-up batches, then
`baseline.timed_batches` timed batches of c distinct prompts, one after another, each output
released with an id that names its concurrency, batch and whether it is a warm-up
(`systems/ref-serve/entrypoint`, `proof_id`).

For each c, the timed span runs from the last warm-up release to the last timed release, and
the rate is r_c = timed replies / (span x GPUs), the GPUs being those the run bound
(`manifest.json` `machine.gpu.bound_indices`). Full load is the lowest c with
r_c >= (1 - `baseline.plateau`) x max r; the baseline's GPU-seconds per reply is 1 / r there.
A rung whose outputs are not the plan's (a failed request, a missing batch) is recorded failed
and skipped. Pure: it reads the run's files and returns values.
"""

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from iproofs import __version__
from iproofs.derive import Input, QuantityTree, derived, measured, nonzero
from iproofs.quantity import NullReason, Scope, Unit

RATE_FORMULA = "D-L1-BASELINE-RATE"  # timed replies / (span x GPUs)
FORMULA = "D-L1-BASELINE"  # span x GPUs / timed replies, at full load
_ID = re.compile(r"^c([1-9][0-9]*)-([wb])([0-9]+)-r([0-9]+)$")


class BaselineRule(Protocol):
    @property
    def ladder(self) -> Sequence[int]: ...
    @property
    def plateau(self) -> float: ...
    @property
    def warmup_batches(self) -> int: ...
    @property
    def timed_batches(self) -> int: ...
    @property
    def prompts(self) -> int: ...


class RungLike(Protocol):
    @property
    def id(self) -> str: ...
    @property
    def workloads(self) -> Mapping[str, str]: ...


class LevelLike(Protocol):
    """What full_load reads of `iproofs.level.Level` (levels/L1.yaml)."""

    @property
    def baseline(self) -> BaselineRule: ...
    @property
    def rungs(self) -> Sequence[RungLike]: ...


@dataclass(frozen=True)
class FullLoad:
    run_id: str
    rung: str
    concurrency: int  # the full-load rung of the ladder
    gpus: int
    profile: str  # the serving profile the run held (manifest.json `profile.prover`)
    gpu_seconds_per_reply: QuantityTree  # gpu_s/request, scope serve.full_load
    ladder: tuple[tuple[int, QuantityTree], ...]  # (c, replies per GPU-second), ladder order
    failed: tuple[tuple[int, str], ...]  # (c, cause) of each failed ladder rung


@dataclass(frozen=True)
class _Output:
    warmup: bool
    batch: int
    position: int
    request_index: int | None
    released_ns: int


def _record_path(run_dir: Path, name: str) -> str:
    """The record's path from the repository root (`results/...`) when the run lies under it."""
    parts = run_dir.parts
    if "results" in parts:
        at = len(parts) - 1 - parts[::-1].index("results")
        return "/".join((*parts[at:], name))
    return (run_dir / name).as_posix()


def _rung_for(level: LevelLike, workload: str, named: object = None) -> RungLike | None:
    """The rung the run was made on: the one its manifest names (`session.rung`, §5.1), else
    the rung that runs `workload`."""
    if named is not None:
        return next((r for r in level.rungs if r.id == named), None)
    return next((r for r in level.rungs if workload in r.workloads.values()), None)


def _plan_problem(outputs: Sequence[_Output], c: int, rule: BaselineRule) -> str | None:
    """None when the rung released exactly its plan (`ladder_plan` in the adapter): batch s of
    the rung (warm-ups first) serving ladder prompts (s x c + j) mod `prompts`, every timed
    release after the last warm-up release; else the cause."""
    warmup, timed, count = rule.warmup_batches, rule.timed_batches, rule.prompts
    warm = [o for o in outputs if o.warmup]
    done = [o for o in outputs if not o.warmup]
    if len(warm) != warmup * c:
        return f"{len(warm)} of {warmup * c} warm-up replies released"
    if len(done) != timed * c:
        return f"{len(done)} of {timed * c} timed replies released"
    for kind, got, batches, first in (("warm-up", warm, warmup, 0), ("timed", done, timed, warmup)):
        want = {(k, j, ((first + k) * c + j) % count) for k in range(batches) for j in range(c)}
        if {(o.batch, o.position, o.request_index) for o in got} != want:
            return f"{kind} replies differ from the plan of {batches} batch(es) of {c}"
    if min(o.released_ns for o in done) <= max(o.released_ns for o in warm):
        return "a timed reply was released before the warm-up ended"
    return None


def run_ladder(ladder: Sequence[int], top: int) -> tuple[int, ...]:
    """§4.5: the level's list up to the run's top, then doubling past its last entry up to the
    top (`served_ladder` in the adapter)."""
    served = [c for c in ladder if c <= top]
    while served and served[-1] * 2 <= top:
        served.append(served[-1] * 2)
    return tuple(served)


def _serve_command(run_dir: Path) -> dict[str, object] | str | None:
    """The last `vllm serve` command of `logs/commands.jsonl`, the engine that served; None
    when no command is stored, or why the log is unreadable."""
    path = run_dir / "logs" / "commands.jsonl"
    found: dict[str, object] | None = None
    if path.is_file():
        for line in path.read_text().splitlines():
            try:
                doc = json.loads(line)
            except ValueError:
                return f"{_record_path(run_dir, 'logs/commands.jsonl')}: a line is not JSON"
            got = doc.get("argv") if isinstance(doc, dict) else None
            if isinstance(got, list) and got[:2] == ["vllm", "serve"]:
                found = doc
    return found


def _top(run_dir: Path, ladder: Sequence[int]) -> int | str:
    """The `--max-num-seqs` of the last `vllm serve` command in `logs/commands.jsonl`, the
    list's top when it sets none or no command is stored, or why it is unreadable."""
    command = _serve_command(run_dir)
    if isinstance(command, str):
        return command
    got = command.get("argv") if command else None
    argv = got if isinstance(got, list) else []
    if "--max-num-seqs" not in argv:
        return max(ladder)
    value = argv[argv.index("--max-num-seqs") + 1 :][:1]
    if not value or not isinstance(value[0], str) or not value[0].isdigit():
        return f"the engine command sets --max-num-seqs {value}, not a count"
    return int(value[0])


_RESOLVED_DTYPE = re.compile(r"(?:^|, )dtype=torch\.([a-z0-9]+)(?:,|$)")


def served_dtype(run_dir: Path) -> str | None:
    """§4.5: the dtype the serving engine resolved (`dtype=torch.<name>` of the last `vllm
    serve` command's `resolved_config`, as the adapter records it), or None when the run
    records none (records made before the adapter stored the resolved configuration)."""
    command = _serve_command(run_dir)
    config = command.get("resolved_config") if isinstance(command, dict) else None
    found = _RESOLVED_DTYPE.search(config) if isinstance(config, str) else None
    return found.group(1) if found else None


@dataclass(frozen=True)
class _Records:
    run_id: str
    rung: RungLike
    gpus: int
    gpus_field: str  # the manifest field the count is read from
    profile: str
    ladder: tuple[int, ...]  # the run's ladder (run_ladder)
    outputs: dict[int, list[_Output]]  # by concurrency


def _read(run_dir: Path, level: LevelLike) -> _Records | str:  # noqa: PLR0911 (one cause each)
    """The ladder run's outputs by concurrency, its rung and bound GPUs, or why there are none."""
    try:
        run = json.loads((run_dir / "run.json").read_text())
        manifest = json.loads((run_dir / "manifest.json").read_text())
    except (OSError, ValueError) as e:
        return f"records unreadable: {e}"
    run_id = str(run.get("run_id"))
    if run.get("status") != "completed":
        failure = run.get("failure") or {}
        return f"run {run_id} failed: {failure.get('kind')}: {failure.get('message')}"
    workload = manifest.get("workload") or {}
    if workload.get("load_point") != "ladder":
        return f"run {run_id} is not a ladder run (load point {workload.get('load_point')!r})"
    rung = _rung_for(level, str(workload.get("id")), (manifest.get("session") or {}).get("rung"))
    if rung is None:
        return f"workload {workload.get('id')!r} is on no rung of the level"
    # a multi-GPU host records `bound_indices`, a one-GPU host a single `bound_index`
    # (provenance.machine_record; board.bound_gpus reads both)
    gpu = (manifest.get("machine") or {}).get("gpu") or {}
    bound = gpu.get("bound_indices") or []
    field = "bound_indices"
    if not bound and isinstance(gpu.get("bound_index"), int):
        bound, field = [gpu["bound_index"]], "bound_index"
    if not bound:
        return f"run {run_id} records no bound GPU"
    profile = (manifest.get("profile") or {}).get("prover")
    if not isinstance(profile, str) or not profile:
        return f"run {run_id} records no profile"
    top = _top(run_dir, level.baseline.ladder)
    if isinstance(top, str):
        return f"run {run_id}: {top}"
    by_c: dict[int, list[_Output]] = {}
    for proof in run.get("proofs") or []:
        m = _ID.match(str(proof.get("proof_id")))
        if m is None:
            return f"output {proof.get('proof_id')!r} is not a ladder output"
        out = _Output(m.group(2) == "w", int(m.group(3)), int(m.group(4)),
                      proof.get("request_index"), int(proof["release_mono_ns"]))  # fmt: skip
        by_c.setdefault(int(m.group(1)), []).append(out)
    ladder = run_ladder(level.baseline.ladder, top)
    return _Records(run_id, rung, len(bound), field, profile, ladder, by_c)


def full_load(run_dir: Path, level: LevelLike) -> FullLoad | str:
    """§4.5 from the run's stored records, or the cause there is no full load."""
    records = _read(run_dir, level)
    if isinstance(records, str):
        return records
    run_json = _record_path(run_dir, "run.json")
    gpus_ref = f"{_record_path(run_dir, 'manifest.json')}#/machine/gpu/{records.gpus_field}"
    gpus = measured(records.gpus, Unit.COUNT, None, gpus_ref, None)
    proofs_ref = f"{run_json}#/proofs"
    ladder: list[tuple[int, QuantityTree]] = []
    parts: dict[int, list[Input]] = {}
    failed: list[tuple[int, str]] = []
    for c in records.ladder:
        outputs = records.outputs.get(c, [])
        cause = _plan_problem(outputs, c, level.baseline) if outputs else "no reply released"
        if cause is None:
            done = [o for o in outputs if not o.warmup]
            start = max(o.released_ns for o in outputs if o.warmup)
            span = (max(o.released_ns for o in done) - start) / 1e9
            seconds = measured(span, Unit.S, Scope.SERVE_FULL_LOAD, proofs_ref, None)
            replies = measured(len(done), Unit.COUNT, None, proofs_ref, None)
        else:
            failed.append((c, cause))
            null = NullReason.STEP_FAILED
            seconds = measured(None, Unit.S, Scope.SERVE_FULL_LOAD, proofs_ref, null)
            replies = measured(None, Unit.COUNT, None, proofs_ref, null)
        inputs: list[Input] = [(proofs_ref, replies), (proofs_ref, seconds), (gpus_ref, gpus)]
        rate = derived(RATE_FORMULA, __version__, Unit.REQUEST_PER_GPU_S, Scope.SERVE_FULL_LOAD,
                       inputs, lambda x: x[0] / nonzero(x[1] * x[2]))  # fmt: skip
        ladder.append((c, rate))
        parts[c] = inputs
    rates = {c: v for c, q in ladder if isinstance(v := q["value"], int | float)}
    if not rates:
        return f"every ladder rung failed: {failed}"
    top = max(rates.values())
    full = min(c for c, r in rates.items() if r >= (1 - level.baseline.plateau) * top)
    if len(rates) > 1 and full == max(rates):  # §4.5: the rate still rose at the top rung
        return (f"not saturated: the rate still rises at the ladder's top rung (c = {full}), "
                f"more than {level.baseline.plateau:.0%} above the rung below")  # fmt: skip
    replies_q, seconds_q, gpus_q = parts[full]
    per_reply = derived(FORMULA, __version__, Unit.GPU_S_PER_REQUEST, Scope.SERVE_FULL_LOAD,
                        [seconds_q, gpus_q, replies_q],
                        lambda x: x[0] * x[1] / nonzero(x[2]))  # fmt: skip
    return FullLoad(run_id=records.run_id, rung=records.rung.id, concurrency=full,
                    gpus=records.gpus, profile=records.profile, gpu_seconds_per_reply=per_reply,
                    ladder=tuple(ladder),
                    failed=tuple(failed))  # fmt: skip
