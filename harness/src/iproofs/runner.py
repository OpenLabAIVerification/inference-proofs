"""Job state machine, run-id allocation and run directory writing (§5.1).

One job is one system, one workload, one shape and one repetition on one machine. Every job
reaches `written`; a failed job is written with its failure record, never dropped
(INV-RUN-4, AGENTS.md rule 5).
"""

import contextlib
import errno
import hashlib
import json
import math
import os
import re
import shutil
import stat
import statistics
import sys
import time
import traceback
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Protocol, TextIO

from iproofs import __version__, identity, selftest
from iproofs.adapter import (
    NO_GPU_CALLS,
    TRACE_FILE,
    TRACE_MOUNT,
    ContainerRunner,
    DockerRunner,
    IoDirs,
    StepResult,
    check_proofs,
    check_requests,
    check_tree,
    give_io_to_adapter,
    read_untrusted,
    real_dir,
)
from iproofs.controls import (
    CONTROL_IDS,
    CONTROLS_P1,
    LEVEL_SUITE,
    LEVEL_TRIALS,
    P1_RECORD,
    SEED_RECORD,
    SEED_SCHEMA,
    HonestProof,
    Mutator,
    NotApplicable,
    Series,
    VerifyCall,
    VerifyResult,
    controls_document,
    disclosure_pending,
    level_control_record,
    merge_parts,
    new_control_seed,
    parse_only,
    part_document,
    part_name,
    parts_read,
    prove_failure,
    run_shared_controls,
    seed_document,
)
from iproofs.derive import (
    QuantityTree,
    derive_repetition,
    honest_verdict_failure,
    measured,
    scope_seconds,
    tokens_metrics,
    tokens_per_proof,
)
from iproofs.end_tokens import MANIFEST_KEY as ENDS_KEY
from iproofs.end_tokens import end_ids, recorded_ends
from iproofs.end_tokens import manifest_block as end_tokens_block
from iproofs.errors import ErrorKind, Failure, IProofsError
from iproofs.inputs import link_inputs
from iproofs.log import Event, JsonlLogger, Progress
from iproofs.log.redact import Redactor
from iproofs.measure import (
    Capture,
    CgroupReader,
    EventLog,
    IdleWatch,
    NullCgroupReader,
    ReleaseWatcher,
    Sampler,
    StepResources,
    check_gpu_free,
    proof_size,
    reduce_strace,
    select_readers,
    span_seconds,
)
from iproofs.model import (
    AdapterOut,
    ClaimCard,
    PerturbedCommitmentRecord,
    ProofEntry,
    ProverProfile,
    ReferenceFile,
    ReferenceWorkload,
    ServingModel,
    ServingProfile,
    System,
    VerifierProfile,
    Workload,
    card_path,
    load,
    load_reference,
)
from iproofs.plan import VERIFIER_PROFILE, Plan, call_limit, load_plan
from iproofs.proved_prompt import (
    MANIFEST_KEY,
    PROVED_PROMPTS,
    check_proved,
    manifest_block,
    proved_prompt,
    proved_prompts,
    recorded_start,
    start_id,
)
from iproofs.provenance import (
    ConformanceFailure,
    CpuBinding,
    Host,
    check_profile,
    fewest_on_gpu_nodes,
    file_digest,
    file_records,
    git_state,
    gpu_identifiers,
    idle_use,
    machine_drift,
    machine_record,
    model_digest,
    proof_digest,
    select_cpus,
    select_verifier_cpus,
    usable_topology,
)
from iproofs.quantity import (
    Grade,
    NullReason,
    Scope,
    SourceKind,
    Unit,
    check_closed_division,
)
from iproofs.replies import read_replies, split_replies
from iproofs.runview import REVERIFY_DIR, REVERIFY_FILE, RunView, next_reverify_dir
from iproofs.schema import SchemaRegistry
from iproofs.serialize import write_json, write_jsonl, write_text
from iproofs.serving import (
    ensure_serving_model,
    record_for,
    serving_manifest,
)
from iproofs.setups import (
    ARCHIVE,
    ARCHIVE_ROOT,
    GPU_SECONDS_REF,
    IN_PLACE_PERTURBED,
    IN_PLACE_SETUP,
    SETUP_RECORD,
    SETUP_SCHEMA,
    SETUPS,
    Setup,
    archive_state,
    check_made,
    gpu_seconds,
    is_in_place,
    link_state,
    new_in_place,
    record_problems,
    write_made,
)
from iproofs.workloads import (
    BEACON_WINDOW,
    asserted_inputs,
    default_cache,
    ensure_model,
    generator_seed,
    hub_download,
    load_workload,
    materialise_prompts,
    model_dir,
    workload_digest,
)

VERIFY_TRACE = "verify-trace"  # §6.4: <run-dir>/verify-trace/<proof_id>.json
UNTIMED = ("verify", "perturb", "mutate_reply", "verifier_setup")  # no step of the run's timing
MARKS = ("generation.start", "generation.end")  # §4.3, under /io/marks
RAW_DIR = "raw"  # §4.3: /io/raw/<call>.{out,err}, kept under <record dir>/raw/
CONTROLS_RAW = "controls-raw"  # a control suite's, whole or in parts: <run dir>/controls-raw/
RAW_STREAMS = {".out": "stdout", ".err": "stderr"}
RAW_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,199}")

# AGENTS.md hard rule 6: <job tmp>/commitment/{verifier,prover}/, never mounted
# read-write (kept with io/ under --keep-io); prover-ro/ holds the rechecked copies mounted
# read-only for prove.
COMMITMENT_STORE = "commitment"
STORE_SIDES = {"verifier_files": "verifier", "prover_files": "prover"}
SCRATCH = (COMMITMENT_STORE, "prover-ro")

STATES = (
    "pending",
    "resolved",
    "image_ready",
    "machine_recorded",
    "info",
    "setup",
    "commit",
    "prove",
    "verify",
    "controls",
    "written",
)
MIN_REPETITIONS = 3


@dataclass(frozen=True, slots=True)
class JobSpec:
    system: str
    workload: str
    workload_version: int
    profile: str
    repetition: int  # 1-based index within this invocation
    control_suite: bool
    results_root: str
    release: str


@dataclass(frozen=True, slots=True)
class LevelRun:
    """A session of a level (STANDARD.md §5.1): the level file by digest and the digests of the
    constants the run uses (§3.1), the rung whose workload the system runs, the slot k (1 to
    `slots`) whose N prompts prove gets, and the request every reply must meet. `beacon` is the
    level's stored beacon record (`beacon/1`), the seed of a `beacon-window/1` workload; None
    while no round is stored."""

    id: str
    digest: str
    constants: Mapping[str, str]
    rung: str
    slot: int | None  # None: the serving baseline's ladder run (§4.5), which proves no slot
    slots: int
    requests: int
    prompt_tokens: int
    output_tokens: int
    beacon: Mapping[str, object] | None = None
    ladder: tuple[int, ...] = ()  # §4.5: `baseline.ladder`, `warmup_batches`, `timed_batches`,
    warmup_batches: int = 0  # and the count of distinct ladder prompts (`baseline.prompts`)
    timed_batches: int = 0
    ladder_prompts: int = 0
    probe: bool = False  # §10.4: the slot's first batch only, never a complete session
    probe_prompt: int | None = None  # §10.4: or this prompt of the slot alone, at batch size 1

    def block(self) -> dict[str, object]:
        """The `level` block a record of this run stores (schema `levelRef`)."""
        return {"id": self.id, "digest": self.digest, "rung": self.rung,
                "constants": dict(self.constants)}  # fmt: skip


def level_run(
    root: Path,
    registry: SchemaRegistry,
    level_id: str,
    system: str,
    workload: str,
    slot: int | None,
    *,
    probe: bool = False,
    probe_prompt: int | None = None,
) -> LevelRun:
    """`iproofs run --level ID --session K`: the level file, the rung on which `system` runs
    `workload`, and slot K. A workload on no rung, or a slot outside 1..slots, is `config`.
    Without a slot (`--load ladder`, §4.5) the rung is the one any system runs `workload` on,
    or whose serving record serves it (the reference systems' workload, §4.5).
    `probe` (§10.4) proves the slot's first batch only; with `probe_prompt` the slot's prompt of
    that 0-based index alone, at batch size 1 (the prompt most likely to trip the prover's input
    checks), refused outside 0..N-1."""
    from iproofs.level import (  # noqa: PLC0415 (Level 1 only)
        beacon_file,
        constant_digests,
        level_digest,
        level_file,
        load_beacon,
        load_level,
    )

    level = load_level(root, level_id, registry=registry)
    served = record_for(root, registry, workload) if slot is None else None
    rung = next((r for r in level.rungs if r.workloads.get(system) == workload
                 or (slot is None and workload in r.workloads.values())
                 or (served is not None and served.id == r.serving)), None)  # fmt: skip
    if rung is None:
        raise IProofsError(ErrorKind.CONFIG, f"{level_id} has no rung on which {system} runs "
                           f"{workload}")  # fmt: skip
    if slot is not None and not 1 <= slot <= level.sessions.slots:
        raise IProofsError(ErrorKind.CONFIG, f"--session {slot}: {level_id} has slots 1 to "
                           f"{level.sessions.slots}")  # fmt: skip
    if probe_prompt is not None and not (probe and 0 <= probe_prompt < rung.requests_per_session):
        raise IProofsError(ErrorKind.CONFIG, f"--probe-prompt {probe_prompt}: a probe proves one "
                           f"of the slot's {rung.requests_per_session} prompts, 0 to "
                           f"{rung.requests_per_session - 1}")  # fmt: skip
    beacon = (
        load_beacon(root, level, registry=registry)
        if beacon_file(root, level.id).is_file()
        else None
    )
    b = level.baseline
    return LevelRun(level.id, level_digest(level_file(root, level.id)),
                    constant_digests(root, level, rung.id), rung.id, slot,
                    level.sessions.slots, rung.requests_per_session,
                    level.request.prompt_tokens, level.request.output_tokens, beacon,
                    tuple(b.ladder), b.warmup_batches, b.timed_batches, b.prompts,
                    probe, probe_prompt)  # fmt: skip


@dataclass(frozen=True, slots=True)
class ModelPaths:
    """§6.4: what a trace path is matched against (container and host forms, with
    their realpaths, taken before any file is removed) and the host files whose presence the
    verify-trace record states."""

    files: frozenset[str]
    dirs: frozenset[str]
    host_files: tuple[Path, ...]


def model_paths(wl: Workload, models: Path | None) -> ModelPaths:
    """The workload's `model.files` under /models and under the host model directory, each
    with its realpath, and the directories themselves."""
    files = {f"/models/{f.path}" for f in wl.model.files}
    dirs = {"/models"}
    host: list[Path] = []
    if models is not None:
        dirs |= {str(models), os.path.realpath(models)}
        for f in wl.model.files:
            host.append(models / f.path)
            files |= {str(models / f.path), os.path.realpath(models / f.path)}
    return ModelPaths(frozenset(files), frozenset(dirs), tuple(host))


Role = Literal["prover", "verifier"]


class Environment(Protocol):
    """The host side of a job: machine record, GPU and CPU binding (§4.6)."""

    def host(self) -> Host: ...
    def gpu(self) -> int | None: ...
    def cpus(self, role: Role) -> tuple[str, str]: ...


# §6.4: the traced verify call runs on at most this many of the verifier's CPUs. Its time is
# never a figure, and the tracer's cost grows with the threads it follows: SASH's verifier on
# one stored proof took 1,656 s untraced and 2,157 s traced on 8 CPUs, 1,741 s and 5,210 s on 16.
TRACE_CPUS = 8


def bound_gpus(env: "Environment") -> tuple[int, ...]:
    """Every GPU the environment binds (§4.6): a serving environment's list, else the
    one bound GPU, else none."""
    many = getattr(env, "gpus", None)
    if callable(many):
        return tuple(many())
    one = env.gpu()
    return () if one is None else (one,)


@dataclass(frozen=True, slots=True)
class RunnerIdentity:
    """Who ran the job, as declared (recorded in the manifest)."""

    handle: str
    organisation: str
    affiliated_systems: tuple[str, ...] = ()

    @classmethod
    def from_env(cls) -> "RunnerIdentity":
        systems = os.environ.get("IPROOFS_RUNNER_SYSTEMS", "")
        return cls(
            os.environ.get("IPROOFS_RUNNER", "undeclared"),
            os.environ.get("IPROOFS_RUNNER_ORG", "undeclared"),
            tuple(s for s in systems.split(",") if s),
        )


class GpuEnvironment:
    """A GPU host (§4.6): the bound GPU by NVML index and the prover's CPUs on its NUMA node, a
    pure function of the topology. `n_prover` is the profile's
    `cpu.logical_cpus_on_gpu_numa_node`; a hosted host binds only CPUs of its own scheduler
    affinity (`usable_topology`). It binds no verifier: no job that holds a GPU verifies
    (§6.4)."""

    def __init__(self, gpu_index: int, host: Host, n_prover: int) -> None:
        self._host, self._gpu = host, gpu_index
        node = host.gpu(gpu_index).get("numa_node")
        if not isinstance(node, int) or node < 0:
            raise IProofsError(ErrorKind.ENVIRONMENT, f"no NUMA node for GPU {gpu_index} (NVML)")
        self.binding = select_cpus(usable_topology(host), node, n_prover=n_prover)

    def host(self) -> Host:
        return self._host

    def gpu(self) -> int | None:
        return self._gpu

    def cpus(self, role: Role) -> tuple[str, str]:
        if role != "prover":
            raise IProofsError(ErrorKind.CONFIG, "a host holding a GPU runs no verify (§6.4)")
        return ",".join(map(str, self.binding.prover)), ",".join(map(str, self.binding.mems))


class ServingEnvironment(GpuEnvironment):
    """A hosted host of several bound GPUs (§4.6): a serving profile's, or a prover profile's
    of several, `gpu.count` GPUs bound by index (`--gpus`). The server and its tensor-parallel
    workers, or the prover's processes, get every CPU the container may use, over every NUMA
    node; the first GPU's node must still hold `n_prover` of them, and PC-CPU-NUMA records any
    bound GPU's node that holds fewer."""

    def __init__(self, gpu_indices: Sequence[int], host: Host, n_prover: int) -> None:
        if not gpu_indices or len(set(gpu_indices)) != len(gpu_indices):
            raise IProofsError(ErrorKind.CONFIG, f"--gpus {list(gpu_indices)}: distinct indices")
        super().__init__(gpu_indices[0], host, n_prover)
        cpus = usable_topology(host).cpus
        every, nodes = tuple(sorted(c.id for c in cpus)), tuple(sorted({c.node for c in cpus}))
        self.binding = CpuBinding(prover=every, mems=nodes)
        self._gpus = tuple(gpu_indices)

    def gpus(self) -> tuple[int, ...]:
        return self._gpus


class CpuOnlyEnvironment:
    """A CPU-only host for profiles without a GPU (`ci-cpu`); the GPU host path is #73 to #76."""

    def host(self) -> Host:
        return Host()

    def gpu(self) -> int | None:
        return None

    def cpus(self, role: Role) -> tuple[str, str]:
        """Prover on CPU 0, verifier on CPU 1 (§4.6: the two never overlap); a one-CPU
        host has nowhere else to put the verifier and is refused by the overlap check."""
        verifier = "1" if (os.cpu_count() or 1) > 1 else "0"
        return ("0" if role == "prover" else verifier), "0"


class VerifierEnvironment:
    """`verifier-cpu-hosted` (§4.6, §6.4): a host without a GPU that verifies the kept proofs of
    a stored session and runs the verifier side of its controls, on `n_verifier` CPUs from those
    this process may use (`usable_topology`); it binds no prover, so no prove step runs on
    it."""

    def __init__(self, host: Host, n_verifier: int) -> None:
        topology = usable_topology(host)
        self._host = host
        self._cpus = select_verifier_cpus(topology, n_verifier)
        node = {c.id: c.node for c in topology.cpus}
        self._mems = ",".join(map(str, sorted({node[c] for c in self._cpus})))

    def host(self) -> Host:
        return self._host

    def gpu(self) -> int | None:
        return None

    def cpus(self, role: Role) -> tuple[str, str]:
        if role == "prover":
            raise IProofsError(ErrorKind.CONFIG, "a verifier host binds no prover CPUs")
        return ",".join(map(str, self._cpus)), self._mems


def bound_roles(env: Environment) -> tuple[Role, ...]:
    """The roles a host binds CPUs to (§4.6, §6.4): a verifier host the verifier only, a host
    holding a GPU the prover only, a CPU host both."""
    if isinstance(env, VerifierEnvironment):
        return ("verifier",)
    return ("prover",) if bound_gpus(env) else ("prover", "verifier")


def bound_cpus(env: Environment) -> dict[str, list[int]]:
    """The machine record's bound CPUs by role (`bound_roles`)."""
    return {role: _cpu_list(env.cpus(role)[0]) for role in bound_roles(env)}


STATE_AFTER_COMMIT = "state-after-commit.json"  # what io held once commit ended
VERIFIER_HOME = "verifier-home"  # §6.4: io's link to the verifier's home for one commitment
# Caps on adapter-written files the harness reads (AGENTS.md hard rule 7: untrusted input).
MAX_REPORT_BYTES = 16 * 1024 * 1024  # a binding report
MAX_COMMANDS_BYTES = 64 * 1024 * 1024  # /io/commands.jsonl
MAX_FAILURE_BYTES = 1024 * 1024  # /io/failure.json
MAX_TRACE_BYTES = 256 * 1024 * 1024  # a verify call's strace output
_NOT_SETUP = frozenset({"state", "proofs"})  # io directories that are not setup's or commit's


def _setup_dirs(io: Path) -> list[str]:
    """The folders beside io/state that setup or commit left files in (FlashProve 0.16's
    /io/fit): not a link the harness made (/io/inputs, an in-place /io/state), not an emptied
    /io/raw."""
    return sorted(p.name for p in io.iterdir() if p.name != ARCHIVE_ROOT and real_dir(p)
                  and any(p.iterdir()))  # fmt: skip


def copy_state_after_commit(src_io: Path, dst_io: Path) -> list[Path]:
    """A control prove's io as setup and commit left it (§6.2 P1: commit W, then prove with
    W'), not what the run's own prove wrote after it (a work directory an adapter makes anew, a
    build cache): io/state's recorded entries and every other directory setup or commit left in
    io (FlashProve's /io/fit, the weights cp_commit recorded), as real copies. A prover may
    refuse a file with a second name (FlashProve's cp_prove: st_nlink != 1, cp-weights-files),
    so nothing is linked. Returns the copied directories, which the caller removes once the
    prove ended (one copy on disk at a time). A run with no record (made before it was kept)
    gives its whole state, as before."""
    record = src_io / STATE_AFTER_COMMIT
    doc = json.loads(record.read_text()) if record.is_file() else None
    names = doc.get("state", []) if isinstance(doc, dict) else doc
    made: list[Path] = []
    for name in doc.get("dirs", []) if isinstance(doc, dict) else []:
        _one_component(name)
        if name not in _NOT_SETUP and real_dir(src_io / name):
            shutil.copytree(src_io / name, dst_io / name, symlinks=True)
            made.append(dst_io / name)
    state = src_io / "state"
    if not real_dir(state):
        return made
    made.append(dst_io / "state")
    if names is None:
        shutil.copytree(state, dst_io / "state", symlinks=True)
        return made
    (dst_io / "state").mkdir(parents=True)
    for name in names:
        _one_component(name)
        entry = state / name
        if entry.is_dir() and not entry.is_symlink():
            shutil.copytree(entry, dst_io / "state" / name, symlinks=True)
        elif entry.exists() or entry.is_symlink():
            shutil.copy2(entry, dst_io / "state" / name, follow_symlinks=False)
    return made


def _one_component(name: object) -> None:
    """A name from state-after-commit.json, which a prove can rewrite: one path component, so
    the copy stays inside both io dirs (a linked directory is never followed)."""
    if not isinstance(name, str) or name in {"", ".", ".."} or "/" in name or "\0" in name:
        raise IProofsError(ErrorKind.ADAPTER, f"{STATE_AFTER_COMMIT} names {name!r}, not a "
                           "file or directory of io", step="controls")  # fmt: skip


CONTROL_LOG_TAIL_BYTES = 64 * 1024  # the end of a control prove's log, for its last lines


def log_tail(raw: Path, lines: int = 3) -> tuple[str, ...]:
    """The last lines of the last upstream call a control prove's io kept under /io/raw (§4.3),
    its stdout's then its stderr's, each marked `[log]`: a prover's own reason (FlashProve's
    cp_prove, before `p258 end 1 <name>`), kept in the trial's line (§6.2). `raw` is where the
    harness stored that io's raw files; calls are named in order (`<sub>-<NNN>-<program>`)."""
    files = [p for p in raw.iterdir() if p.suffix in RAW_STREAMS] if raw.is_dir() else []
    if not files:
        return ()
    last = max((p.stem for p in files), key=_call_order)
    tail: list[str] = []
    for suffix in RAW_STREAMS:
        path = raw / f"{last}{suffix}"
        if not path.is_file():
            continue
        with path.open("rb") as f:
            f.seek(max(path.stat().st_size - CONTROL_LOG_TAIL_BYTES, 0))
            text = f.read(CONTROL_LOG_TAIL_BYTES).decode(errors="replace").splitlines()
        tail += [ln.strip()[:500] for ln in text if ln.strip()][-lines:]
    return tuple(f"[log] {ln}" for ln in tail)


def _call_order(stem: str) -> list[tuple[int, int, str]]:
    """A raw call name's sort key with its numbers as numbers: prove-999 before prove-1000."""
    return [(0, int(t), "") if t.isdigit() else (1, 0, t) for t in re.split(r"(\d+)", stem)]


def allocate_run_id(results_root: Path, spec: JobSpec, date: str) -> tuple[str, Path]:
    """INV-RUN-6: the smallest unused n; the staging directory is created atomically."""
    parent = results_root / spec.release / spec.system
    parent.mkdir(parents=True, exist_ok=True)
    n = 1
    while True:
        run_id = f"{date}-{spec.system}-{spec.workload}-{spec.profile}-{n}"
        staging = parent / f".staging-{run_id}"
        if not (parent / run_id).exists():
            try:
                staging.mkdir()
            except FileExistsError:
                pass
            else:
                return run_id, staging
        n += 1


def allocate_setup_id(results_root: Path, spec: JobSpec, date: str) -> tuple[str, Path]:
    """A setup run's id, `<date>-setup-<system>-<workload>-<profile>-<n>` with the smallest
    unused n, and its staging directory under <results>/<release>/<system>/_setups/."""
    parent = results_root / spec.release / spec.system / SETUPS
    parent.mkdir(parents=True, exist_ok=True)
    n = 1
    while True:
        setup_id = f"{date}-setup-{spec.system}-{spec.workload}-{spec.profile}-{n}"
        staging = parent / f".staging-{setup_id}"
        if not (parent / setup_id).exists():
            try:
                staging.mkdir()
            except FileExistsError:
                pass
            else:
                return setup_id, staging
        n += 1


JOB_CONFIGURATION = "default"  # v0.1 jobs carry no configuration (JobSpec, system.yaml)


def job_card(root: Path, registry: SchemaRegistry, system: str) -> tuple[Path, ClaimCard] | None:
    """The claim card a job of `system` records in its manifest, with its path:
    `claims/default.yaml`, else a single `claim.yaml` (§3). A v0.1 job
    names no configuration, so a system whose only cards are `claims/<other>.yaml` records
    none."""
    card = card_path(root, system, JOB_CONFIGURATION)
    doc = load(card, registry) if card else None
    return (card, doc) if card and isinstance(doc, ClaimCard) else None


def check_card_class(root: Path, registry: SchemaRegistry, system: System, wl: Workload) -> None:
    """§3: a closed workload admits only a card with its exact `claim_class`,
    so a job of another class, or of a system with no card the job records (`job_card`), is a
    `config` error before any container starts. A reference system has no card (§4.5) and
    runs on every workload."""
    if wl.division != "closed" or system.kind == "reference":
        return
    found = job_card(root, registry, system.name)
    if found is None:
        where = f"systems/{system.name}/claims/{JOB_CONFIGURATION}.yaml"
        raise IProofsError(
            ErrorKind.CONFIG,
            f"closed workload {wl.id} fixes claim_class {wl.claim_class!r}; "
            f"{system.name} has no claim card a job records ({where} or "
            f"systems/{system.name}/claim.yaml)",
        )
    check_closed_division(wl.division, wl.claim_class, found[1].claim_class)


@dataclass(slots=True)
class Job:
    spec: JobSpec
    run_id: str
    staging: Path
    state: str = "pending"
    steps: dict[str, StepResult] = field(default_factory=dict)
    failure: Failure | None = None
    events: EventLog = field(default_factory=EventLog)
    # resolved inputs
    system: System | None = None
    plan: Plan | None = None  # systems/<system>/plan.yaml: every call's limit (STANDARD.md §10.2)
    workload: Workload | None = None
    reference: ReferenceFile | None = None
    reference_file: str = ""
    models: Path | None = None
    seed: int = 0
    prompts: list[list[int]] = field(default_factory=list)
    image: str = ""
    machine: dict[str, object] = field(default_factory=dict)
    commit: AdapterOut | None = None
    proofs: AdapterOut | None = None
    releases: list[tuple[str, int]] = field(default_factory=list)
    verify_seconds: dict[str, float] = field(default_factory=dict)
    # §6.4: the verifier's one-time work, once per commitment in this job: its home (shared by
    # every verify call against that commitment) and {commitment_id, seconds} of each call
    verifier_homes: dict[str, Path] = field(default_factory=dict)
    verifier_setups: list[dict[str, object]] = field(default_factory=list)
    verdicts: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    commands: list[dict[str, object]] = field(default_factory=list)
    # §5.2: the adapters' /io/commands.jsonl lines, redacted, for
    # logs/commands.jsonl; the digest of the lines as written; the lines taken from each io
    command_log: list[str] = field(default_factory=list)
    command_hash: Any = field(default_factory=hashlib.sha256)
    command_seen: dict[Path, int] = field(default_factory=dict)
    prompt_set_digest: str = ""
    # §3.2: the documented start token the system's prompts are proved with (None: the level's
    # ids alone), and the digest of io/proved-prompts.jsonl when there is one
    start: int | None = None
    proved_prompt_digest: str = ""
    # §3.1: the end tokens the system's reply writer ends a reply at (None: ignore_eos, exactly
    # the request's reply tokens)
    ends: frozenset[int] | None = None
    image_inputs: list[dict[str, object]] = field(default_factory=list)
    adapter_build: tuple[str | None, bool | None] = (None, None)  # (commit, dirty) from info
    commitment_record: dict[str, object] | None = None
    logs: dict[str, Capture] = field(default_factory=dict)  # "<step>.stdout" -> bounded capture
    log_prefix: str = ""  # "controls-" when `iproofs controls` adds calls to a written run
    resources: dict[str, StepResources] = field(default_factory=dict)  # step -> readings
    proof_records: list[dict[str, object]] = field(default_factory=list)
    proof_bytes: dict[str, int] = field(default_factory=dict)
    agreement: dict[str, dict[str, int | None]] = field(default_factory=dict)  # §7.1
    # §3.2, §4.5 (SRV-6): a production-serving job's entry, record and shape
    serving_entry: ReferenceWorkload | None = None
    serving_record: ServingModel | None = None
    run_shape: tuple[int, int] | None = None  # (batch size, batches) when not the workload's
    prompt_prefix_digest: str | None = None
    engine_interface: str | None = None  # from the recorded engine command (§4.5)
    engine_observed: dict[str, object] | None = None  # the engine as the adapter saw it run
    level: Mapping[str, object] | None = None  # manifest `level` of a level session (§5.1)
    model_paths: ModelPaths | None = None  # §6.4, what a traced verify matches its trace to
    optional_subcommands: tuple[str, ...] = ()  # from info (§6.2)
    mutate_reply_digest: str | None = None  # from info: the module C1 keys on (§11.1)
    ladder: dict[str, object] | None = None  # prove job.json of a ladder run (§4.5)
    marks: list[tuple[str, int]] = field(default_factory=list)  # (name, mono_ns), §4.3
    job_inputs: dict[str, dict[str, object]] = field(default_factory=dict)  # sub -> its job.json
    setup_restore_seconds: float | None = None  # a session's restore of its setup (--setup)
    setup_archive: tuple[str, int, float] | None = None  # a setup run's (digest, bytes, seconds)
    session_identity: str = ""  # a written session's identity digest, read from its manifest
    # §4.3, §5.2: upstream's raw output of every call, {call, stream, bytes, digest, path}, its
    # path relative to the record that lists it; stored under `raw_dir` (default <staging>/raw)
    raw: list[dict[str, object]] = field(default_factory=list)
    raw_dir: Path | None = None


class Runner:
    def __init__(  # noqa: PLR0913 (keyword-only configuration)
        self,
        containers: ContainerRunner,
        *,
        root: Path,
        registry: SchemaRegistry,
        env: Environment | None = None,
        clock: Callable[[], int] = time.monotonic_ns,
        image: str | None = None,
        operator: RunnerIdentity | None = None,
        provider: str = "undeclared",
        replay_seed: int | None = None,
        keep_io: bool = False,
        progress: TextIO | None = None,
        log_level: str = "info",
        prompts_from: str | None = None,
        claims: list[list[int]] | None = None,
        hosted: bool = False,
        load: str = "matched",
        source_prompt_digest: str | None = None,
        level: LevelRun | None = None,
        setup: Setup | None = None,
        in_place: Path | None = None,
        inputs: Path | None = None,
    ) -> None:
        self.containers = containers
        self.root = root
        self.registry = registry
        self.env = env or CpuOnlyEnvironment()
        self.clock = clock
        self.image = image
        self.operator = operator or RunnerIdentity.from_env()
        self.provider = provider
        # §3.2: a fresh seed per job, or a recorded one replayed (--prompts-from)
        self.replay_seed = replay_seed
        self.prompts_from = prompts_from  # the source run id, recorded in the manifest
        self.claims = claims  # the source run's claimed outputs, for ref-recompute (§7.1)
        self.keep_io = keep_io
        self.progress = progress  # stderr for progress lines; None with --quiet
        self.log_level = log_level
        self.repetitions = 1
        self.nonconforming: list[ConformanceFailure] = []
        self.controls_done = False
        serials = gpu_identifiers() if self.env.gpu() is not None else []
        self.redact = Redactor.from_host(gpu_serials=serials)
        self.hosted = hosted  # §4.6
        self.load = load  # §4.5: a production-serving job's load point
        self.source_prompt_digest = source_prompt_digest  # the --prompts-from run's (§3.2)
        self.readers: CgroupReader = NullCgroupReader()
        self.level = level  # §5.1: one run is one session of this slot
        self.setup = setup  # --setup: commit restores and checks this setup, makes nothing
        # --in-place ROOT: this job's in-place state (iproofs.setups, §10.5), on this machine
        self.in_place = in_place
        self.inputs = inputs  # --inputs DIR: the job's loaded inputs at /io/inputs
        self._log: JsonlLogger | None = None  # the running job's harness log

    # ---------------------------------------------------------------- public

    def run_many(self, base: JobSpec, repetitions: int) -> list[Path]:
        if self.level is not None and repetitions != 1:
            raise IProofsError(ErrorKind.CONFIG, "a level run is one session; it takes no "
                               "repetitions (STANDARD.md §5.1)")  # fmt: skip
        below = repetitions < MIN_REPETITIONS and self.level is None  # tests; always marked
        self.repetitions = repetitions
        self._conform(base)
        return [
            self.run(replace(base, repetition=r), below_minimum=below)
            for r in range(1, repetitions + 1)
        ]

    def run(self, spec: JobSpec, *, below_minimum: bool = False, seed: int | None = None) -> Path:
        """Drive one job from `pending` to `written`; returns the run directory."""
        self._verify_placement(spec)
        date = datetime.now(UTC).date().isoformat()
        results = Path(spec.results_root)
        run_id, staging = allocate_run_id(results, spec, date)
        job = Job(spec, run_id, staging, events=EventLog(clock=self.clock))
        if self.level is not None:
            job.level = self.level.block()
        seed = self.replay_seed if seed is None else seed
        job.seed = int.from_bytes(os.urandom(8), "big") if seed is None else seed
        if below_minimum:
            job.warnings.append("repetitions_below_minimum")
        job.warnings += [f"conformance: {f.line()}" for f in self.nonconforming]
        (staging / "logs").mkdir()
        lock = {
            "pid": os.getpid(),
            "boot_id": _boot_id(),
            "run_id": run_id,
            "spec": asdict(spec),
            "seed": f"0x{job.seed:016x}",
        }
        write_text(staging / "job.lock.tmp", json.dumps(lock))
        os.replace(staging / "job.lock.tmp", staging / "job.lock")  # whole or absent (§5.1)
        with (staging / "logs/harness.jsonl").open("w") as stream:
            progress = (
                Progress(self.progress, spec.repetition, self.repetitions, self.redact)
                if self.progress is not None
                else None
            )
            log = JsonlLogger(
                stream,
                level=self.log_level,
                redactor=self.redact,
                mono=self.clock,
                on_record=progress,
            )
            log.log(Event.RUNNER_START, job=run_id, harness_version=__version__)
            self._log = log
            actions: dict[str, Callable[[Job], object]] = {
                "resolved": lambda j: self._resolve(j, log),
                "image_ready": self._image,
                "machine_recorded": self._machine,
                "info": self._info,
                "setup": self._setup,
                "commit": self._commit,
                "prove": lambda j: self._prove(j, log),
                "verify": lambda j: self._verify(j, log),
                "controls": lambda j: self._controls(j, log),
            }
            for state in STATES[1:-1]:  # resolved .. controls
                if self._skip(job, state, log):
                    continue
                if not self._attempt(job, state, actions[state], log):
                    break
            self._machine_drift(job, log)
            self._log = None
            final = self._write(job, log)
            log.log(
                Event.JOB_WRITTEN,
                job=run_id,
                step="written",
                run_dir=final.name,
                outcome="failed" if job.failure else "completed",
            )
        self._log_digests(job)
        final.parent.joinpath(f".staging-{run_id}").rename(final)
        _fsync_dir(final.parent)  # the run directory exists only complete (INV-RUN-2)
        return final

    def _attempt(
        self, job: Job, state: str, action: Callable[[Job], object], log: JsonlLogger
    ) -> bool:
        """One state of a job: a failure is recorded on the job and logged (INV-RUN-4), and
        the job goes no further. False once the job has failed."""
        previous, job.state = job.state, state
        log.log(Event.JOB_STATE, job=job.run_id, step=state, **{"from": previous, "to": state})
        try:
            action(job)
        except IProofsError as e:
            job.failure = self.redact.failure(Failure.from_error(e, step=state))
        except Exception as e:  # a harness bug, or any other OSError, is still recorded (INV-RUN-4)
            if isinstance(e, OSError) and e.errno == errno.ENOSPC:
                job.failure = Failure.build(ErrorKind.RESOURCE, state, "disk full (ENOSPC)")
            else:
                text = self.redact(traceback.format_exc())
                job.failure = Failure.build(
                    ErrorKind.INTERNAL,
                    state,
                    text.splitlines()[-1],
                    last_lines=text.splitlines(),
                )
        if job.failure is None:
            return True
        if job.failure.kind is ErrorKind.TIMEOUT:
            limit = self._limit_of(job, job.failure.step or state)
            log.log(Event.STEP_TIMEOUT, job=job.run_id, step=state, timeout_s=limit)
        elif job.failure.kind is ErrorKind.RESOURCE:
            log.log(Event.STEP_OOM, job=job.run_id, step=state)
        log.log(
            Event.JOB_FAILED,
            job=job.run_id,
            step=state,
            kind=str(job.failure.kind),
            message=job.failure.message,
            exit_code=job.failure.exit_code,
        )
        return False

    def make_setup(self, spec: JobSpec) -> Path:
        """A setup run (`iproofs run --make-setup`): info, setup and commit with no prompt, then
        the state commit left in /io/state archived beside its setup record (`setup/1`), under
        <results>/<release>/<system>/_setups/<setup id>/. A failed setup is written with its
        failure and no archive, and no session can reuse it. Returns the setup directory."""
        assert self.setup is None, "a setup run reuses no setup"
        started = self.clock()
        started_at = _utc_now()
        date = datetime.now(UTC).date().isoformat()
        setup_id, staging = allocate_setup_id(Path(spec.results_root), spec, date)
        job = Job(spec, setup_id, staging, events=EventLog(clock=self.clock))
        if self.level is not None:
            job.level = self.level.block()
        (staging / "logs").mkdir()
        try:  # §4.6: recorded, never refused
            self._conform(spec)
        except IProofsError as e:
            job.warnings.append(f"conformance: not checked ({e.message})")
        job.warnings += [f"conformance: {f.line()}" for f in self.nonconforming]
        actions: dict[str, Callable[[Job], object]] = {
            "resolved": self._resolve_setup,
            "image_ready": self._image,
            "machine_recorded": self._machine,
            "info": self._info,
            "setup": self._setup,
            "commit": self._commit,
            "archive": self._archive_setup,
        }
        final = staging.parent / setup_id
        with (staging / "logs/harness.jsonl").open("w") as stream:
            progress = (
                Progress(self.progress, 1, 1, self.redact) if self.progress is not None else None
            )
            log = JsonlLogger(stream, level=self.log_level, redactor=self.redact,
                              mono=self.clock, on_record=progress)  # fmt: skip
            log.log(Event.RUNNER_START, job=setup_id, harness_version=__version__)
            for state, action in actions.items():
                if not self._attempt(job, state, action, log):
                    break
            self._machine_drift(job, log)
            total = (self.clock() - started) / 1e9
            doc = self._setup_doc(job, started_at, total, self._pointer(final / SETUP_RECORD))
            errors = self.registry.errors(SETUP_SCHEMA, doc) + record_problems(doc)
            if errors:  # a harness bug: kept under logs/invalid, recorded as failed
                kept = staging / "logs/invalid"
                kept.mkdir(parents=True, exist_ok=True)
                (kept / SETUP_RECORD).write_text(json.dumps(doc, indent=2, default=str))
                message = f"{SETUP_RECORD} fails its schema: {errors[0]}"
                job.failure = Failure.build(ErrorKind.INTERNAL, "written", message)
                if (staging / ARCHIVE).is_file():  # paid work: kept beside the refused record,
                    (staging / ARCHIVE).rename(kept / ARCHIVE)  # where no session can load it
                job.setup_archive = None
                doc = self._setup_doc(job, started_at, total, self._pointer(final / SETUP_RECORD),
                                      bare=True)  # fmt: skip
            write_json(staging / SETUP_RECORD, doc)
            lines = [f"{ARCHIVE}\t{job.setup_archive[0]}\n"] if job.setup_archive else []
            lines += [f"logs/{name}\t{c.digest}\n" for name, c in sorted(job.logs.items())
                      if c.total]  # fmt: skip
            lines += [f"{r['path']}\t{r['digest']}\n" for r in job.raw]
            write_text(staging / "digests.txt", "".join(sorted(lines)))
            log.log(Event.JOB_WRITTEN, job=setup_id, step="written", run_dir=setup_id,
                    outcome="failed" if job.failure else "completed")  # fmt: skip
        for scratch in ("io", "prover-ro"):  # the state is in the archive; the commitment stays
            shutil.rmtree(staging / scratch, ignore_errors=True)
        if self.in_place is not None:  # the prover side stays in place, never beside the record
            shutil.rmtree(staging / COMMITMENT_STORE / STORE_SIDES["prover_files"],
                          ignore_errors=True)  # fmt: skip
        staging.rename(final)
        _fsync_dir(final.parent)
        if self.in_place is not None and job.failure is None:  # what the sessions check
            write_made(
                self.in_place,
                IN_PLACE_SETUP,
                {"setup_id": setup_id, "record_digest": file_digest(final / SETUP_RECORD)},
            )
        return final

    def _resolve_setup(self, job: Job, log: JsonlLogger | None = None) -> None:
        """A setup run's inputs: the system, the workload, its hash-checked weights and the
        image. No prompt is drawn or written (a setup exists before any session)."""
        self._resolve_inputs(job, log)
        self._image(job)
        self._require_limits(job, ("info", "setup", "commit"))
        if _reference(job) or _serve(job):
            raise IProofsError(ErrorKind.CONFIG, f"{job.spec.system} makes no commitment "
                               "(§4.5): it has no setup")  # fmt: skip
        if self.level is not None:
            self._level_shape(job)
        (job.staging / "io").mkdir()
        if self.in_place is not None:  # §10.5: the state stays on this machine's disk
            link_state(job.staging / "io", self._new_state(IN_PLACE_SETUP))

    def _new_state(self, part: str) -> Path:
        """An in-place part's empty state folder under --in-place ROOT, the adapter's."""
        assert self.in_place is not None
        state = new_in_place(self.in_place, part)
        give_io_to_adapter(state)
        return state

    def _archive_setup(self, job: Job) -> None:
        """The state commit left, as one archive with its digest (iproofs.setups); an in-place
        setup's stays where it is, and nothing outside it may hold setup state."""
        io = job.staging / "io"
        state = io / ARCHIVE_ROOT
        others = _setup_dirs(io)
        if self.in_place is not None:
            if others:
                message = f"commit left io/{others[0]}: an in-place setup keeps all under /io/state"
                raise IProofsError(ErrorKind.ADAPTER, message, step="archive")
            return
        if not state.is_dir() or state.is_symlink():
            raise IProofsError(ErrorKind.ADAPTER, "commit left no /io/state to archive",
                               step="archive")  # fmt: skip
        for other in others:
            job.warnings.append(f"setup: commit left io/{other}, which the archive leaves out")
        started = self.clock()
        archive_state(state, job.staging / ARCHIVE)
        digest = file_digest(job.staging / ARCHIVE)
        seconds = (self.clock() - started) / 1e9
        job.setup_archive = (digest, (job.staging / ARCHIVE).stat().st_size, seconds)

    def _setup_doc(
        self, job: Job, started_at: str, total: float, ref: str, *, bare: bool = False
    ) -> dict[str, object]:
        """The setup record (`setup/1`). `bare`: what any failed setup can state, after a
        record failed its schema (a harness bug)."""
        spec, system, wl = job.spec, job.system, job.workload
        harness_commit, harness_dirty = git_state(
            self.root, ["harness", "pyproject.toml", "uv.lock"]
        )
        resolved = system is not None and wl is not None and not bare
        commit = job.commit if not bare else None
        kernels = commit.kernels if commit is not None else None
        sub_seconds = {
            sub: measured((r.ended_mono_ns - r.started_mono_ns) / 1e9, Unit.S,
                          Scope.COMMIT if sub == "commit" else Scope.SETUP,
                          f"{ref}#/steps/{sub}", None)
            for sub, r in job.steps.items() if sub in ("info", "setup", "commit") and not bare
        }  # fmt: skip
        archive = job.setup_archive if not bare else None
        count = self._gpu_count(job) if job.reference is not None else None
        n = count["value"] if count is not None else None
        count_tree = count or {
            "value": None, "unit": str(Unit.COUNT), "scope": None,
            "grade": str(Grade.ASSERTED),
            "source": {"kind": str(SourceKind.REFERENCE_FILE),
                       "ref": f"{job.reference_file or 'reference'}#/profiles/{spec.profile}"},
            "null_reason": str(NullReason.NOT_APPLICABLE),
        }  # fmt: skip
        total_ok = job.failure is None
        gpus = gpu_seconds(n if isinstance(n, int) else None, total) if total_ok else None
        reason = None if gpus is not None else (
            NullReason.NOT_APPLICABLE if total_ok else NullReason.STEP_FAILED)  # fmt: skip
        phases = self._adapter_phases(job, ref, pointer="phases")
        doc: dict[str, object] = {
            "schema": SETUP_SCHEMA,
            "setup_id": job.run_id,
            "release": spec.release,
            "status": "failed" if job.failure else "completed",
            "failure": job.failure.to_json() if job.failure else None,
            "started_at": started_at,
            "ended_at": _utc_now(),
            "harness": {
                "version": __version__,
                "git_commit": harness_commit,
                "git_dirty": harness_dirty,
                "lock_digest": file_digest(self.root / "uv.lock"),
                "nonconforming": bool(self.nonconforming),
            },
            "runner": {
                "handle": self.operator.handle,
                "organisation": self.operator.organisation,
                "affiliated_systems": list(self.operator.affiliated_systems),
            },
            "provider": self.provider,
            "system": self._system_record(job) if resolved else None,
            "workload": self._setup_workload(job) if resolved else None,
            "profile": {
                "prover": spec.profile,
                "reference_file": job.reference_file,
                "reference_digest": file_digest(self.root / job.reference_file),
            } if resolved and job.reference_file else None,
            "machine": job.machine or None,
            "prompts_file": None,
            "jobs": {k: v for k, v in job.job_inputs.items()
                     if k in ("info", "setup", "commit")} if not bare else {},
            "commands": job.commands if not bare else [],
            "commitment": job.commitment_record if not bare else None,
            "kernels": dict(kernels) if kernels else None,
            "archive": {"name": ARCHIVE, "digest": archive[0], "bytes": archive[1],
                        "root": "/io/state"} if archive else None,
            "steps": sub_seconds,
            "phases": {"commit": phases["commit"]} if "commit" in phases and not bare else {},
            "archive_seconds": measured(archive[2] if archive else None, Unit.S,
                                        Scope.PRIMITIVE, f"{ref}#/archive",
                                        None if archive else NullReason.NOT_APPLICABLE
                                        if self.in_place is not None and total_ok
                                        else NullReason.STEP_FAILED),
            "total_seconds": measured(total if total_ok else None, Unit.S, Scope.WHOLE_WALL,
                                      f"{ref}#/started_at",
                                      None if total_ok else NullReason.STEP_FAILED),
            "gpu_count": count_tree,
            "gpu_seconds": {
                "value": gpus, "unit": str(Unit.GPU_S), "scope": str(Scope.WHOLE_WALL),
                "grade": str(Grade.DERIVED),
                "source": {"kind": str(SourceKind.DERIVATION), "ref": GPU_SECONDS_REF,
                           "inputs": [f"{ref}#/gpu_count", f"{ref}#/total_seconds"]},
                "null_reason": None if reason is None else str(reason),
            },
            "logs": [{"name": f"logs/{name}", "digest": c.digest}
                     for name, c in sorted(job.logs.items()) if c.total],
            "raw": list(job.raw),
            "warnings": list(job.warnings),
        }  # fmt: skip
        if job.level is not None:
            doc["level"] = dict(job.level)
        if self.in_place is not None:
            doc["in_place"] = True
        if resolved:
            doc["identity"] = self._identity(job, identity.SETUP_CALLS)
        return doc

    def _setup_workload(self, job: Job) -> dict[str, object]:
        assert job.workload is not None
        wl, source = job.workload, job.workload.model.source
        return {
            "id": wl.id,
            "version": wl.version,
            "file_digest": workload_digest(self.root, wl.id),
            "model": {"source": f"{source.hub}:{source.path or source.repo}",
                      "revision": wl.model.revision, "digest": wl.model.digest},
            "shape": _shape(job),
        }  # fmt: skip

    def _adapter_state(self, job: Job) -> tuple[str, bool]:
        """The adapter's commit and dirty flag as a manifest records them: the image's own
        record when it bakes one in (§11.1), else this checkout's."""
        assert job.system is not None
        harness_commit, _ = git_state(self.root, ["harness", "pyproject.toml", "uv.lock"])
        _, adapter_dirty = git_state(self.root, [f"systems/{job.system.name}"])
        built, built_dirty = job.adapter_build
        commit = built if built is not None and re.fullmatch(r"[0-9a-f]{40}", built) else None
        return commit or harness_commit, adapter_dirty if built_dirty is None else built_dirty

    def _base(self, job: Job) -> str:
        """The prover base the job runs over (§11.1): `system.yaml` `base`; a system that names
        none (a test system) runs over its own image."""
        assert job.system is not None
        return job.system.base_ref or job.image

    def _fixed(self, job: Job) -> dict[str, object]:
        """The fixed fields of the job's prover identity (§11.1), which a setup must share."""
        assert job.system is not None
        assert job.workload is not None
        return {
            "upstream_commit": job.system.upstream.commit if job.system.upstream else None,
            "base": self._base(job),
            "model_digest": job.workload.model.digest,
            "shape": _shape(job),
        }

    def _identity(self, job: Job, calls: Sequence[str]) -> dict[str, object]:
        """The job's prover identity key (§11.1) over the command-log lines of `calls`. A
        session that loaded a stored setup keys on that setup's identity too, unless the plan
        states the setup deterministic (§11.2)."""
        lines = [doc for doc in map(_json_object, job.command_log) if doc is not None]
        deterministic = job.plan is not None and job.plan.tree.get("setup_deterministic") is True
        setup = (self.setup.identity_digest
                 if self.setup is not None and calls == identity.SESSION_CALLS
                 and not deterministic else None)  # fmt: skip
        return identity.key(self._fixed(job), lines, calls, job.run_id, setup)

    def _session_digest(self, job: Job) -> str:
        """The identity digest of the session a control suite runs on."""
        return job.session_identity or str(self._identity(job, identity.SESSION_CALLS)["digest"])

    def _restore_setup(self, job: Job) -> dict[str, object]:
        """--setup: the setup made for this session's fixed identity fields (§11.1), its archive
        checked against the record's digest and restored under io/state, timed apart. Returns
        commit's `setup_state`, whose values come from the record alone."""
        setup = self.setup
        assert setup is not None
        assert job.system is not None
        wrong = setup.mismatches(job.system.name, self._fixed(job))
        if wrong:
            raise IProofsError(ErrorKind.CONFIG, f"setup {setup.setup_id} was not made for this "
                               f"session: {'; '.join(wrong)}", step="commit")  # fmt: skip
        started = self.clock()
        setup.restore(job.staging / "io", self.in_place)  # in place: io/state links its state
        job.setup_restore_seconds = (self.clock() - started) / 1e9
        state: dict[str, object] = {"commitment_id": setup.commitment_id}
        if setup.build_key is not None:
            state["build_key"] = setup.build_key
        return state

    def _setup_ref(self, job: Job, run_json: str) -> dict[str, object] | None:
        """run.json `setup`: the setup a session reused, by its record's digest, and the
        restore's seconds, apart from the commit step's."""
        setup = self.setup
        if setup is None:
            return None
        seconds = job.setup_restore_seconds
        return {
            "setup_id": setup.setup_id,
            "record_digest": setup.digest,
            "identity_digest": setup.identity_digest,
            "archive_digest": setup.archive_digest,
            "commitment_id": setup.commitment_id,
            "build_key": setup.build_key,
            "restore_seconds": measured(seconds, Unit.S, Scope.PRIMITIVE, f"{run_json}#/setup",
                                        None if seconds is not None else NullReason.STEP_FAILED),
        }  # fmt: skip

    def recover(self, results_root: Path) -> list[Path]:
        """Crash recovery (§5.1): an abandoned staging directory becomes a failed run.

        A staging directory whose runner is still alive on this boot means another runner is
        active on the tree: exit 3. A recovered job is never continued (INV-RUN-3).
        """
        recovered = []
        for staging in sorted(results_root.glob("*/*/.staging-*")):
            lock_file = staging / "job.lock"
            try:
                lock = json.loads(lock_file.read_text()) if lock_file.is_file() else {}
            except ValueError:  # cut short by the crash: nothing to recover from
                lock = {}
            if lock.get("boot_id") == _boot_id() and _alive(int(lock.get("pid", 0))):
                raise IProofsError(
                    ErrorKind.ENVIRONMENT,
                    f"another runner is active on {results_root} (pid {lock['pid']})",
                )
            if "spec" not in lock:
                raise IProofsError(
                    ErrorKind.INTERNAL, f"{staging.name}: no job.lock to recover from"
                )
            recovered.append(self._recover_one(staging, lock))
        return recovered

    def _recover_one(self, staging: Path, lock: dict[str, object]) -> Path:
        spec = JobSpec(**lock["spec"])  # type: ignore[arg-type]
        run_id = str(lock["run_id"])
        job = Job(spec, run_id, staging, seed=int(str(lock["seed"]), 16))
        log_path = staging / "logs/harness.jsonl"
        states = [_state_to(line) for line in log_path.open()] if log_path.exists() else []
        last = next((st for st in reversed(states) if st), "pending")
        try:  # inputs for the manifest; nothing is run again
            self._resolve_inputs(job)
            self._image(job)
            prompts = staging / "io/prompts.jsonl"
            job.prompt_set_digest = file_digest(prompts) if prompts.is_file() else ""
            proved = staging / "io" / PROVED_PROMPTS
            job.proved_prompt_digest = file_digest(proved) if proved.is_file() else ""
            job.start = start_id(job.system.start_token) if job.system else None
            job.ends = end_ids(job.system.end_tokens) if job.system else None
        except IProofsError:
            job.workload = None
        job.failure = Failure.build(ErrorKind.INTERNAL, last, "runner terminated before completion")
        if not job.prompt_set_digest:
            job.workload = None  # never resolved: no manifest can be written
        (staging / "logs").mkdir(exist_ok=True)
        with log_path.open("a") as stream:
            JsonlLogger(stream, redactor=self.redact, mono=self.clock).log(
                Event.RUNNER_RECOVERED, job=run_id, run_id=run_id, last_state=last
            )
        final = self._write(job)
        self._log_digests(job)
        staging.rename(final)
        _fsync_dir(final.parent)
        return final

    # ---------------------------------------------------------------- states

    def _resolve(self, job: Job, log: JsonlLogger | None = None) -> None:
        assert job.workload is None
        self._resolve_inputs(job, log)
        assert job.workload is not None
        assert job.models is not None
        self._image(job)  # named before anything below can fail
        # a counted session, or a job that holds a GPU, runs no verify (§6.4): its plan names
        # verify's limit on the verifier profile, where the verify job runs
        calls = ("info", "setup", "prove") if _reference(job) else ("info", "setup", "commit",
                                                                    "prove")  # fmt: skip
        self._require_limits(job, calls if self._no_verify() or _reference(job)
                             else (*calls, "verify"))  # fmt: skip
        if _reference(job) and self._coverage(job) is None:
            raise IProofsError(
                ErrorKind.CONFIG,
                f"{job.spec.workload} lists no proving system whose token rule a reference row"
                " counts by (§4.5)",
            )
        if self.level is not None and self.level.probe:  # §10.4: one batch, or one prompt
            alone = self.level.probe_prompt is not None
            job.run_shape = (1 if alone else _run_shape(job)[0], 1)
        batch, batches = _run_shape(job)
        count = batch * batches
        if self.level is not None and self.load == "ladder":
            job.prompts = self._ladder_prompts(job, count)
        elif self.level is not None:
            job.prompts = self._level_prompts(job, count)
        else:
            job.prompts = materialise_prompts(
                self.root, job.workload, job.models, job.seed,
                count=count, own_tokenizer=job.serving_record is not None,
            )  # fmt: skip
        io = job.staging / "io"
        io.mkdir()
        assert job.system is not None
        job.start = start_id(job.system.start_token)
        job.ends = end_ids(job.system.end_tokens)  # §3.1
        if job.start is not None:  # §3.2: written first, so a run with the set has both
            proved = proved_prompts(job.prompts, job.start)
            job.proved_prompt_digest = write_jsonl(io / PROVED_PROMPTS, proved)
        job.prompt_set_digest = write_jsonl(io / "prompts.jsonl", job.prompts)
        probe = self.level is not None and self.level.probe
        if count != job.workload.prompts.count and self.load != "ladder" and not probe:
            # §3.2: an extended set
            prefix = job.staging / "logs/prompt-prefix.jsonl"
            job.prompt_prefix_digest = write_jsonl(
                prefix, job.prompts[: job.workload.prompts.count]
            )
            prefix.unlink()
        own = job.prompt_prefix_digest or job.prompt_set_digest
        if self.source_prompt_digest is not None and own != self.source_prompt_digest:
            raise IProofsError(ErrorKind.CONFIG, f"the first {job.workload.prompts.count} "
                               f"prompts have digest {own}, the --prompts-from run "
                               f"{self.source_prompt_digest} (§3.2)")  # fmt: skip
        if _recompute(job):  # §7.1: the claims come from the --prompts-from run
            if self.claims is None or len(self.claims) < len(job.prompts):
                raise IProofsError(
                    ErrorKind.CONFIG, "a ref-recompute job needs --prompts-from a run with claims"
                )
            write_jsonl(io / "claimed.jsonl", self.claims)

    def _level_shape(self, job: Job) -> None:
        lv, wl = self.level, job.workload
        assert lv is not None
        assert wl is not None
        shape = (wl.shape.prompt_tokens, wl.shape.output_tokens)
        if shape != (lv.prompt_tokens, lv.output_tokens):
            raise IProofsError(ErrorKind.CONFIG, f"{wl.id} has shape {shape[0]} + {shape[1]} "
                               f"tokens; {lv.id} requests {lv.prompt_tokens} + "
                               f"{lv.output_tokens}")  # fmt: skip

    def _ladder_prompts(self, job: Job, count: int) -> list[list[int]]:
        """§4.5: the rung's ladder prompts, after its slots' prompts and KL windows in
        the beacon stream (`iproofs.level.baseline_prompts`). A workload that draws from a seed
        (the fake systems) draws `count` prompts from the job's seed instead."""
        lv, wl = self.level, job.workload
        assert lv is not None
        assert wl is not None
        assert job.models is not None
        self._level_shape(job)
        if wl.prompts.generator != BEACON_WINDOW:
            return materialise_prompts(self.root, wl, job.models, job.seed, count=count,
                                       own_tokenizer=job.serving_record is not None)  # fmt: skip
        if lv.beacon is None:
            raise IProofsError(ErrorKind.CONFIG, f"{wl.id} draws from the {lv.id} beacon; "
                               f"no levels/{lv.id}-beacon.json is stored yet")  # fmt: skip
        from iproofs.level import (  # noqa: PLC0415 (Level 1 only)
            baseline_prompts,
            load_level,
            rung_stream,
            rung_tokenizer_workload,
        )
        from iproofs.workloads import (  # noqa: PLC0415
            local_corpus,
            pinned_corpus,
            tokenizer_file,
            tokenizer_for,
        )

        level = load_level(self.root, lv.id, registry=self.registry)
        rung = level.rung(lv.rung)
        digest = level.prompts.corpus_digest
        texts = local_corpus(self.root, digest) or pinned_corpus(self.root, digest)
        if texts is None:
            raise IProofsError(ErrorKind.CONFIG, f"corpus {digest} is not available locally")
        source = rung_tokenizer_workload(self.root, level, rung)
        tokenizer = tokenizer_for(tokenizer_file(self.root, source, default_cache()))
        stream = rung_stream(texts, tokenizer, level, rung, str(lv.beacon["randomness"]))
        job.seed = generator_seed(wl, lv.beacon)
        prompts = baseline_prompts(stream, level, rung)
        if len(prompts) != count:
            raise IProofsError(ErrorKind.CONFIG, f"{len(prompts)} ladder prompts, a run of "
                               f"{count}")  # fmt: skip
        return prompts

    def _level_prompts(self, job: Job, count: int) -> list[list[int]]:
        """§5.1: slot k's N prompts of the rung's stream, or its first batch for a probe
        (§10.4). The workload's shape is the level's request and its prompt count (one session)
        is the rung's N, or `config` before any step. A `beacon-window/1` workload draws with the
        stored beacon record."""
        lv, wl = self.level, job.workload
        assert lv is not None
        assert wl is not None
        assert job.models is not None
        self._level_shape(job)
        if lv.slot is None:
            raise IProofsError(ErrorKind.CONFIG, "a level session needs --session (§5.1)")
        if wl.prompts.count != lv.requests or (count != lv.requests and not lv.probe):
            raise IProofsError(ErrorKind.CONFIG, f"{wl.id} proves {count} prompts of a set of "
                               f"{wl.prompts.count}; a {lv.id} session of rung {lv.rung} "
                               f"proves {lv.requests}")  # fmt: skip
        seed: int | Mapping[str, object] = job.seed
        if wl.prompts.generator == BEACON_WINDOW:
            if lv.beacon is None:
                raise IProofsError(ErrorKind.CONFIG, f"{wl.id} draws from the {lv.id} beacon; "
                                   f"no levels/{lv.id}-beacon.json is stored yet")  # fmt: skip
            seed = lv.beacon
        job.seed = generator_seed(wl, seed)  # the manifest's prompt_seed
        prompts = materialise_prompts(self.root, wl, job.models, seed, slot=lv.slot)
        if lv.probe_prompt is not None:  # §10.4: that prompt of the slot alone
            return prompts[lv.probe_prompt : lv.probe_prompt + 1]
        return prompts[:count]

    def _resolve_inputs(
        self, job: Job, log: JsonlLogger | None = None, *, models: bool = True
    ) -> None:
        """System, workload, reference file and the hash-checked model directory (left out
        with `models=False`, for verify calls only: a verifier never sees the weights)."""
        spec = job.spec
        system = load(self.root / "systems" / spec.system / "system.yaml", self.registry)
        if not isinstance(system, System):
            raise IProofsError(
                ErrorKind.CONFIG, f"systems/{spec.system}/system.yaml is not a system"
            )
        if spec.workload not in system.workload_ids():
            raise IProofsError(
                ErrorKind.CONFIG, f"{spec.system} does not list workload {spec.workload}"
            )
        wl = load_workload(
            spec.workload, spec.workload_version, root=self.root, registry=self.registry
        )
        check_card_class(self.root, self.registry, system, wl)
        job.plan = load_plan(self.root, system.name, self.registry)
        job.reference, job.reference_file = self._reference(spec)
        profile = job.reference.profiles[spec.profile]
        count = profile_gpu_count(profile, spec.profile)  # INV-DERIVE-8
        job.system, job.workload = system, wl
        if _serve(job):
            self._serving(job, profile, count)
        elif isinstance(profile, ServingProfile):
            raise IProofsError(ErrorKind.CONFIG, f"profile {spec.profile} runs production "
                               "serving only (§4.6)")  # fmt: skip
        elif self.load != "matched":
            raise IProofsError(ErrorKind.CONFIG, "--load is for production serving (§4.5)")
        bound = bound_gpus(self.env)
        if count is not None and bound and len(bound) != count:  # PC-GPU-COUNT, INV-DERIVE-8
            raise IProofsError(ErrorKind.CONFIG, f"{len(bound)} bound GPU(s) {list(bound)}, "
                               f"profile {spec.profile} holds {count}")  # fmt: skip
        if not models:  # a verify call only: a verifier never sees the weights
            job.models = None
        elif job.serving_record is not None:  # the publisher's release, not the workload's
            job.models = self._serving_models(job.serving_record, log)
        else:
            job.models = self._models(wl, log)

    def _serving(self, job: Job, profile: object, count: int | None) -> None:
        """§4.5 (SRV-6) and §4.6 for a production-serving job: a serving
        profile (a GPU prover profile is refused; the CPU-only CI profile runs the fake
        reference), the system.yaml entry of the load point and GPU count, the serving record
        that names the workload, and the placement rule."""
        assert job.system is not None
        assert job.workload is not None
        spec = job.spec
        if not isinstance(profile, ServingProfile) and getattr(profile, "gpu", None) is not None:
            raise IProofsError(ErrorKind.CONFIG, f"production serving runs on a serving profile "
                               f"(§4.6), not {spec.profile}")  # fmt: skip
        entries = [w for w in job.system.workloads if isinstance(w, ReferenceWorkload)
                   and w.id == spec.workload and (w.load_point or "matched") == self.load
                   and (count is None or w.gpus in (None, count))]  # fmt: skip
        if not entries:
            raise IProofsError(ErrorKind.CONFIG, f"{spec.system} lists no {self.load} entry for "
                               f"{spec.workload} on {count} GPU(s) (SRV-6)")  # fmt: skip
        job.serving_entry = entry = entries[0]
        wl = job.workload
        if self.load == "ladder":  # §4.5: one batch of every ladder prompt
            if self.level is None:
                raise IProofsError(ErrorKind.CONFIG, "--load ladder serves a level's baseline: "
                                   "give --level (§4.5)")  # fmt: skip
            job.run_shape = (self.level.ladder_prompts, 1)
            job.ladder = {"ladder": list(self.level.ladder),
                          "warmup_batches": self.level.warmup_batches,
                          "timed_batches": self.level.timed_batches}  # fmt: skip
        elif self.load == "high":
            job.run_shape = (entry.batch_size or wl.shape.batch_size,
                             max(wl.shape.batches_per_session, 2))  # fmt: skip
        else:
            batches = entry.batches_per_session_run or wl.shape.batches_per_session
            job.run_shape = (wl.shape.batch_size, batches)
        job.serving_record = record_for(self.root, self.registry, wl.id)
        if job.serving_record is None and wl.model.source.hub != "repository":
            raise IProofsError(ErrorKind.CONFIG, f"no serving record names {wl.id} "
                               "(workloads/serving/, SRV-6)")  # fmt: skip

    def _serving_models(self, record: ServingModel, log: JsonlLogger | None) -> Path:
        """The serving record's files, fetched and checked (AGENTS.md hard rule 11), rehashed
        per job."""
        start = self.clock()
        path = ensure_serving_model(
            record,
            default_cache(),
            download=hub_download,
            retry=lambda op: retry_fetch(op, f"serving model {record.id}", log=log),
            token=os.environ.get("HF_TOKEN"),  # publisher files only (Q7)
        )
        if log is not None:
            log.log(Event.INTEGRITY_MODEL_REHASH, what=record.id,
                    seconds=span_seconds(start, self.clock()))  # fmt: skip
        return path

    def _models(self, wl: Workload, log: JsonlLogger | None) -> Path:
        """Repository toy data (the fake systems) or the verified cache entry (AGENTS.md hard
        rule 11): fetched once, rehashed at every job start outside every timed scope."""
        if wl.model.source.hub == "repository":
            return model_dir(self.root, wl)
        start = self.clock()
        path = ensure_model(
            wl,
            default_cache(),
            retry=lambda op: retry_fetch(op, f"model {wl.id}", log=log),
            token=os.environ.get("HF_TOKEN"),  # to the fetch call only (AGENTS.md hard rule 7)
        )
        if log is not None:
            seconds = span_seconds(start, self.clock())
            log.log(Event.INTEGRITY_MODEL_REHASH, what=wl.id, seconds=seconds)
        return path

    def _reference(self, spec: JobSpec) -> tuple[ReferenceFile, str]:
        """The release's reference file, or the CI file for CI-only profiles (`ci-cpu`)."""
        for release in (spec.release, "ci"):
            path = self.root / "reference" / f"{release}.yaml"
            if path.is_file():
                ref = load_reference(release, self.root, self.registry)
                if spec.profile in ref.profiles:
                    return ref, f"reference/{release}.yaml"
        raise IProofsError(ErrorKind.CONFIG, f"profile {spec.profile!r} is in no reference file")

    def _image(self, job: Job) -> None:
        assert job.system is not None
        if self.image is not None:
            job.image = self.image
        elif job.system.image is not None:
            job.image = f"{job.system.image.repository}@{job.system.image.digest}"
        else:
            raise IProofsError(ErrorKind.CONFIG, f"{job.spec.system} has no pinned image")

    def _conform(self, spec: JobSpec) -> None:
        """§4.6, once per invocation: every failure is recorded
        (manifest `harness.nonconforming`, run.json warnings) and none refuses the run."""
        profile = self._reference(spec)[0].profiles[spec.profile]
        if not isinstance(profile, ProverProfile):
            return
        record = self._record_for(spec)
        nodes = [c.node for c in usable_topology(self.env.host()).cpus]
        failures = check_profile(record, profile, numa_node_cpus=fewest_on_gpu_nodes(record, nodes))
        saved = selftest.saved(Path(spec.results_root))
        if saved is not None and not saved.get("passed"):
            failures.append(ConformanceFailure("ST", "the host's last self-test failed"))
        self.nonconforming = failures

    def _verify_placement(self, spec: JobSpec) -> None:
        """§6.4, before any step: a counted session never verifies in its own job, so it keeps
        its proofs for the verify on verifier-cpu-hosted (§5.1) and runs no control suite; nor
        does any job that holds a GPU."""
        if self.level is not None and self.level.slot is not None and not self.keep_io:
            raise IProofsError(
                ErrorKind.CONFIG,
                "a counted session keeps its proofs for the "
                "verify on verifier-cpu-hosted: give --keep-io (§5.1, §6.4)",
            )
        if spec.control_suite and (self._no_verify() or self.level is not None):
            raise IProofsError(ErrorKind.CONFIG, "a session, or a job that holds a GPU, runs no "
                               "control suite: run `iproofs controls RUN_DIR` on its kept "
                               "proofs (§6.4)")  # fmt: skip

    def _no_verify(self) -> bool:
        """§6.4: a counted session, or any job that holds a GPU, runs no verify."""
        return (self.level is not None and self.level.slot is not None) or bool(
            bound_gpus(self.env)
        )

    def _skip(self, job: Job, state: str, log: JsonlLogger) -> bool:
        """Controls run once per configuration, on the first successful repetition (§6.2); a
        counted session and a job that holds a GPU skip verify (§6.4); a reference system skips
        commit, verify and controls (§4.5)."""
        if state == "controls" and not (job.spec.control_suite and not self.controls_done):
            return True
        skipped = ("commit", "verify", "controls") if _reference(job) else ()
        if state in skipped or (state == "verify" and self._no_verify()):
            log.log(Event.JOB_STATE, job=job.run_id, step=state, skipped=True,
                    **{"from": job.state, "to": state})  # fmt: skip
            return True
        return False

    def _record(self, job: Job) -> dict[str, object]:
        return self._record_for(job.spec)

    def _record_for(self, spec: JobSpec) -> dict[str, object]:
        """§4.6 from the environment's allowlisted probes."""
        shm_bytes = self.containers.shm_bytes if isinstance(self.containers, DockerRunner) else None
        return machine_record(
            self.env.host(),
            results=Path(spec.results_root),
            gpu_index=self.env.gpu(),
            cpus=bound_cpus(self.env),
            mems=_cpu_list(self.env.cpus(bound_roles(self.env)[0])[1]),
            provider=self.provider,
            redact=self.redact,
            gpu_indices=bound_gpus(self.env),
            shm_bytes=shm_bytes,
        )

    def _machine_drift(self, job: Job, log: JsonlLogger) -> None:
        """INV-MR-2: collected again after the last step; drift is an environment failure."""
        if job.failure is not None or not job.machine:
            return
        after = self._record(job)
        changed = machine_drift(job.machine, after)
        if changed:
            message = f"machine record changed during the job: {'; '.join(changed)}"
            job.failure = Failure.build(ErrorKind.ENVIRONMENT, "written", self.redact(message))
            log.log(
                Event.JOB_FAILED,
                job=job.run_id,
                step="written",
                kind="environment",
                message=job.failure.message,
                exit_code=None,
            )

    def _unbound(self, job: Job) -> list[int]:
        """The visible GPUs no step of the job binds (PC-GPU-IDLE), by the machine
        record's visible count."""
        gpu = job.machine.get("gpu") if isinstance(job.machine, dict) else None
        visible = gpu.get("count_visible") if isinstance(gpu, dict) else None
        if not isinstance(visible, int):
            return []
        bound = set(bound_gpus(self.env))
        return [i for i in range(visible) if i not in bound]

    def _machine(self, job: Job) -> None:
        # §4.6: verification is never disturbed by the prover; a host that binds one role only
        # (a GPU host the prover, a verifier host the verifier, §6.4) has nothing to overlap
        bound = bound_cpus(self.env)
        prover, verifier = set(bound.get("prover", [])), set(bound.get("verifier", []))
        if prover & verifier:
            raise IProofsError(
                ErrorKind.ENVIRONMENT,
                f"verifier CPUs {sorted(verifier)} overlap prover CPUs {sorted(prover)}",
            )
        job.machine = self._record(job)
        assert job.reference is not None
        profile = job.reference.profiles[job.spec.profile]
        gpu = isinstance(profile, ProverProfile) and profile.gpu is not None
        # §4.2 #12: hosted jobs read their cgroup on every profile; null readers only for a
        # local profile without a GPU, never a fallback
        self.readers = select_readers(gpu_profile=gpu, hosted=self.hosted)

    def _call(  # noqa: PLR0913 (keyword-only options of one call)
        self,
        job: Job,
        sub: str,
        extra: dict[str, object],
        io: Path | None = None,
        *,
        control: bool | Mapping[str, object] = False,
        hide_control: bool = False,
        ro_mounts: Sequence[tuple[Path, str]] = (),
        trace_dir: Path | None = None,
        on_exit: Callable[[], None] | None = None,
        max_cpus: int | None = None,
    ) -> tuple[AdapterOut, StepResult]:
        assert job.system is not None
        assert job.workload is not None
        io = io or job.staging / "io"
        shape = job.workload.shape
        if self.inputs is not None:
            link_inputs(io, self.inputs)
        write_json(
            io / "job.json",
            {
                "schema": "adapter-job/1",
                "contract": "adapter/1",
                "subcommand": sub,
                "run_id": job.run_id,
                "workload": {"id": job.workload.id, "version": job.workload.version},
                "shape": {
                    "prompt_tokens": shape.prompt_tokens,
                    "output_tokens": shape.output_tokens,
                    "batch_size": shape.batch_size,
                    "batches_per_session": shape.batches_per_session,
                    "context_window": shape.context_window,
                },
                # `hide_control` writes `control: false` for a verifier-side control trial, so the
                # job file does not tell a verifier it is being tested (§6.2). The
                # call is still a control to the harness: `control` below keeps it out of
                # measurement and timing.
                "control": False
                if hide_control
                else (control if isinstance(control, bool) else dict(control)),
                **extra,
            },
        )
        role: Role = "prover" if sub not in NO_GPU_CALLS else "verifier"
        job_json = json.loads((io / "job.json").read_text())
        job.job_inputs[sub] = job_json  # the exact input, kept by a setup record (setup/1)
        cpuset, mems = self.env.cpus(role)
        if max_cpus is not None:  # the first `max_cpus` of the role's CPUs, in binding order
            cpuset = ",".join(map(str, _cpu_list(cpuset)[:max_cpus]))
        started_at = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
        bound = bound_gpus(self.env) if sub not in NO_GPU_CALLS else ()
        sampler = Sampler(bound or None, self.readers)  # every bound GPU (§4.6)
        idle = IdleWatch(self._unbound(job), self.env.host().gpu_usage)  # PC-GPU-IDLE
        if sub == "info" and sampler.gpu is not None:  # S-7, PC-GPU-BUSY: before the job
            check_gpu_free(sampler.gpu)
        cpu0, oom0 = self.readers.cpu_usage_usec(), self.readers.oom_kills()
        sampler.start()
        idle.start()
        try:
            result = self._run_container(job, sub, io, cpuset, mems, ro_mounts, trace_dir,
                                         on_exit)  # fmt: skip
        except BaseException:
            try:  # the call failed before it ended; nothing is recorded, nothing hides its error
                sampler.halt()
            finally:
                idle.stop()
                self._raw_evidence(job, sub, io)
            raise
        summary = sampler.stop(result.started_mono_ns, result.ended_mono_ns)
        for line in idle_use(idle.stop(), job.machine):  # PC-GPU-IDLE: recorded, never refused
            if line not in job.warnings:
                job.warnings.append(line)
        cpu1, oom1 = self.readers.cpu_usage_usec(), self.readers.oom_kills()
        gpu_read = sampler.gpu is not None
        # S-5; §5.1: a call that ended before its first sample is degraded too
        degraded = gpu_read and (summary.degraded or summary.samples == 0)
        if gpu_read and (summary.gaps_over_150ms or degraded) and self._log is not None:
            self._log.log(Event.SAMPLER_GAP, job=job.run_id, step=sub, kind="gpu",
                          gap_ms=summary.max_gap_ms, gaps=summary.gaps_over_150ms,
                          gap_fraction=summary.gap_fraction, degraded=degraded,
                          read_errors_stopped=sampler.failed)  # fmt: skip
        if not control:
            resources = StepResources(
                gpu_memory_peak_mib=summary.memory_peak_mib,
                gpu_util_mean_pct=summary.util_mean_pct,
                gpu_util_p95_pct=summary.util_p95_pct,
                gpu_energy_j=summary.energy_j,
                host_memory_peak_kernel=self.readers.memory_peak(),
                host_memory_peak_anon=summary.anon_peak_bytes,
                cpu_seconds=None if cpu0 is None or cpu1 is None else (cpu1 - cpu0) / 1e6,
                degraded=degraded,
            )
            if sub == "verify":  # the peak over every verify call of the job
                resources = _max_anon(job.resources.get("verify"), resources)
            job.resources[sub] = resources
        if oom0 is not None and oom1 is not None and oom1 > oom0:  # G-6, whatever the exit code
            raise IProofsError(ErrorKind.RESOURCE, f"{oom1 - oom0} OOM kill(s) in {sub}", step=sub)
        gpu = self._gpu_arg(sub)
        job.commands.append(
            {
                "step": sub,
                "argv": [self.redact(a) for a in result.argv] or [sub],
                "cpuset": cpuset,
                "mems": mems,
                "gpus": None if gpu is None else f"device={gpu}",
                "network": "provider" if self.hosted else "none",
                "started_at": started_at,
                "exit_code": result.exit_code,
            }
        )
        return self._after_call(job, sub, io, result, bool(control))

    def _run_container(
        self,
        job: Job,
        sub: str,
        io: Path,
        cpuset: str,
        mems: str,
        ro_mounts: Sequence[tuple[Path, str]],
        trace_dir: Path | None = None,
        on_exit: Callable[[], None] | None = None,
    ) -> StepResult:
        assert job.system is not None
        sinks = [job.logs.setdefault(f"{job.log_prefix}{sub}.{s}", Capture())
                 for s in ("stdout", "stderr")]  # fmt: skip
        models = job.models if sub not in NO_GPU_CALLS else None
        timeout = self._limit(job, sub)
        # passed only when set: the call of a run outside a level has neither
        optional: dict[str, Any] = {}
        if trace_dir is not None:
            optional["trace_dir"] = trace_dir
        if on_exit is not None:
            optional["on_exit"] = on_exit
        return self.containers.run(job.image, sub, io, models_dir=models, gpu=self._gpu_arg(sub),
                                   cpuset=cpuset, mems=mems, memory=None, timeout_s=timeout,
                                   ro_mounts=ro_mounts, log_sinks=sinks, **optional)  # fmt: skip

    def _call_profile(self, job: Job) -> str:
        """The profile a call runs on: the job's, or the verifier profile on a verifier host
        (STANDARD.md §6.4)."""
        return VERIFIER_PROFILE if isinstance(self.env, VerifierEnvironment) else job.spec.profile

    def _limit(self, job: Job, sub: str) -> float:
        """The call's wall limit from the system's plan; refused when it names none (§10.2)."""
        assert job.plan is not None
        return call_limit(job.plan, self._call_profile(job), sub)

    def _limit_of(self, job: Job, sub: str) -> float | None:
        try:
            return self._limit(job, sub) if job.plan is not None else None
        except IProofsError:
            return None

    def _require_limits(self, job: Job, calls: Sequence[str]) -> None:
        """Refused before any container when the plan names no limit for a call the job makes
        (§10.2, §13)."""
        for sub in calls:
            self._limit(job, sub)

    def _gpu_arg(self, sub: str) -> int | str | None:
        """The container runner's GPU: the one bound index, or a serving job's list
        (`CUDA_VISIBLE_DEVICES=0,1,2,3`, §4.6); none for NO_GPU_CALLS."""
        bound = bound_gpus(self.env) if sub not in NO_GPU_CALLS else ()
        if not bound:
            return None
        return bound[0] if len(bound) == 1 else ",".join(map(str, bound))

    def _after_call(
        self, job: Job, sub: str, io: Path, result: StepResult, control: bool
    ) -> tuple[AdapterOut, StepResult]:
        if sub not in UNTIMED and not control:  # never moves the run's timing
            job.steps[sub] = result
            job.events.record(f"{sub}.start", result.started_mono_ns)
            job.events.record(f"{sub}.end", result.ended_mono_ns)
        for stream in ("stdout", "stderr"):  # at most 1 MiB each, so a crash keeps them
            name = f"{job.log_prefix}{sub}.{stream}"
            if job.logs[name].total:
                (job.staging / "logs" / name).write_text(self.redact(job.logs[name].text()))
        lines = self._new_command_lines(job, sub, io)
        if not control:
            self._command_log(job, sub, lines)
        self._take_raw(job, sub, io, lines if result.exit_code == 0 else None)
        if sub in {"commit", "prove"} and result.exit_code == 0:
            shutil.copyfile(io / "out.json", io / f"{sub}.out.json")
        if result.exit_code != 0 or result.out is None:
            tail = tuple(self.redact(x) for x in result.stderr_tail)  # a control trial keeps it
            declared = _declared_failure(io, job) if result.exit_code != 0 else None
            if declared is not None:  # a reference adapter's declared failure (§5.1)
                kind, message, evidence = declared
                raise IProofsError(kind, self.redact(f"{sub}: {message}"), step=sub,
                                   exit_code=result.exit_code,
                                   last_lines=(*tail, *map(self.redact, evidence)))  # fmt: skip
            raise IProofsError(
                ErrorKind.ADAPTER,
                f"{sub} exited {result.exit_code}",
                step=sub,
                exit_code=result.exit_code,
                last_lines=tail,
            )
        return result.out, result

    def _raw_evidence(self, job: Job, sub: str, io: Path) -> None:
        """A call that ended in an error (a timeout): whatever raw output it left, kept as
        evidence (§4.3); nothing here hides the call's own error."""
        with contextlib.suppress(IProofsError, OSError):
            self._take_raw(job, sub, io, None)

    def _new_command_lines(self, job: Job, sub: str, io: Path) -> list[str]:
        """The lines this call appended to its io's /io/commands.jsonl (§5.2)."""
        lines = _command_lines(io, sub)
        new, job.command_seen[io] = lines[job.command_seen.get(io, 0) :], len(lines)
        return new

    def _command_log(self, job: Job, sub: str, new: Sequence[str]) -> None:
        """A measured call's command-log lines, kept redacted for logs/commands.jsonl, each with
        the subcommand that ran it (`sub`) and the count of GPUs the harness gave the call
        (`devices`), which the prover identity keys on (§11.1). An upstream command with a
        forbidden flag fails the run (POL-1, by gate G6's own matcher)."""
        from iproofs.validate.tree import argv_tokens, forbidden_match  # noqa: PLC0415

        assert job.system is not None
        flags = job.system.forbidden_flags
        devices = len(bound_gpus(self.env)) if sub not in NO_GPU_CALLS else 0
        used: list[str] = []
        for line in new:
            job.command_hash.update(line.encode() + b"\n")
            doc = _json_object(line)
            if doc is None:  # gate G6 reports a line that is not a JSON object
                job.command_log.append(self.redact(line))
                continue
            kept = {**doc, "sub": sub, "devices": devices}
            kept = {str(k): self.redact.value(v) for k, v in kept.items()}
            job.command_log.append(json.dumps(kept, ensure_ascii=False, separators=(",", ":")))
            argv = doc.get("argv")
            tokens = argv_tokens(argv if isinstance(argv, list) else [])
            used += [t for t in tokens if any(forbidden_match(t, f) for f in flags)]
        if used:
            raise IProofsError(ErrorKind.POLICY, f"{sub} ran an upstream command with forbidden "
                               f"flag(s) {sorted(set(map(self.redact, used)))} (POL-1)",
                               step=sub)  # fmt: skip

    def _take_raw(self, job: Job, sub: str, io: Path, lines: Sequence[str] | None) -> None:
        """§4.3, §5.2: upstream's raw output of the call, `/io/raw/<call>.{out,err}`, moved
        whole under the job's raw directory, redacted line by line (AGENTS.md rule 7), with
        the size and digest of the bytes upstream wrote. Every file is kept first, as evidence;
        then a call that exited 0 (`lines`, its command-log lines) is refused unless each line's
        `raw` names one call whose two files are there, and nothing else is."""
        src = io / RAW_DIR
        if not os.path.lexists(src):
            files: list[Path] = []
        elif not real_dir(src):
            raise IProofsError(ErrorKind.ADAPTER, "/io/raw is not a directory", step=sub)
        else:
            files = sorted(src.iterdir())
        odd = [p.name for p in files if p.suffix not in RAW_STREAMS
               or not RAW_NAME.fullmatch(p.stem)]  # fmt: skip
        if files:
            assert io.is_relative_to(job.staging), f"{io} is not under {job.staging}"
            into = (job.raw_dir or job.staging / RAW_DIR) / io.relative_to(job.staging)
            into.mkdir(parents=True, exist_ok=True)
        for path in (p for p in files if p.name not in odd):
            size, digest = store_raw(path, into / path.name, self.redact, sub)
            job.raw.append(
                {
                    "call": path.stem,
                    "stream": RAW_STREAMS[path.suffix],
                    "bytes": size,
                    "digest": digest,
                    "path": (into / path.name).relative_to(job.staging).as_posix(),
                }
            )
        if lines is None:
            return
        if odd:
            raise IProofsError(ErrorKind.ADAPTER, f"/io/raw/{odd[0]} is not <call>.out or "
                               "<call>.err", step=sub)  # fmt: skip
        want = {f"{n}{suffix}" for n in raw_names(lines, sub) for suffix in RAW_STREAMS}
        unnamed = sorted({p.name for p in files} - want)
        missing = sorted(want - {p.name for p in files})
        if unnamed or missing:
            raise IProofsError(ErrorKind.ADAPTER, f"{sub}: /io/raw holds "
                               f"{', '.join(unnamed) or 'nothing'} no command-log line names; "
                               f"missing {', '.join(missing) or 'nothing'}", step=sub)  # fmt: skip

    def _info(self, job: Job) -> None:
        assert job.system is not None
        out, _ = self._call(job, "info", {})
        job.image_inputs = [
            {"name": i.name, "url": i.url, "digest": i.digest} for i in out.image_inputs or ()
        ]
        job.adapter_build = (out.adapter_commit, out.adapter_dirty)  # baked in at build (§11.1)
        job.optional_subcommands = tuple(out.optional_subcommands or ())
        job.mutate_reply_digest = out.mutate_reply_digest
        if "mutate_reply" in job.optional_subcommands and out.mutate_reply_digest is None:
            raise IProofsError(ErrorKind.ADAPTER, "info lists mutate_reply and no "
                               "mutate_reply_digest, which C1 keys on (§11.1)",
                               step="info")  # fmt: skip
        if job.spec.control_suite:  # the suite's calls, before the first of them runs
            self._require_limits(job, tuple(c for c in ("perturb", "mutate_reply")
                                            if c in job.optional_subcommands))  # fmt: skip
        pinned = job.system.upstream.commit if job.system.upstream else None
        if pinned is not None and out.upstream_commit != pinned:
            raise IProofsError(
                ErrorKind.INTEGRITY,
                f"info reports upstream {out.upstream_commit}, system.yaml pins {pinned}",
            )

    def _setup(self, job: Job, control: Mapping[str, object] | None = None) -> None:
        self._call(job, "setup", {}, control=control or False)

    def _commit(self, job: Job, control: Mapping[str, object] | None = None) -> None:
        """AGENTS.md hard rule 6: copy the commit step's files into a store no
        later container mounts read-write, and record their digests. The output becomes
        `job.commit` only once its files are taken."""
        extra: dict[str, object] = {"model_dir": "/models"}
        reuse = self.setup is not None and control is None  # a MODEL control commits W' anew
        if reuse:
            extra["setup_state"] = self._restore_setup(job)
        out, _ = self._call(job, "commit", extra, control=control or False)
        if reuse and self.setup is not None and out.commitment_id != self.setup.commitment_id:
            raise IProofsError(ErrorKind.INTEGRITY, f"commit over the restored setup returned "
                               f"commitment {out.commitment_id}; the setup record names "
                               f"{self.setup.commitment_id}, the one a verifier checks "
                               "(AGENTS.md hard rule 6)", step="commit")  # fmt: skip
        io = self._io_dirs(job.staging / "io")
        records: dict[str, object] = {"commitment_id": out.commitment_id}
        for kind, side in STORE_SIDES.items():
            store = job.staging / COMMITMENT_STORE / side
            store.mkdir(parents=True)
            copies = []
            for container_path in getattr(out, kind) or ():
                src = io.host(container_path, "commit")
                dst = store / src.name
                if src.is_symlink() or not src.is_file() or dst.exists():
                    raise IProofsError(
                        ErrorKind.ADAPTER,
                        f"{container_path}: not a regular file, or a second file of that name",
                        step="commit",
                    )
                shutil.copyfile(src, dst)
                copies.append(dst)
            records[kind] = file_records(copies)
        if reuse and self.setup is not None and (wrong := self.setup.file_problems(records)):
            raise IProofsError(ErrorKind.INTEGRITY, f"the restored setup's {'; '.join(wrong)}",
                               step="commit")  # fmt: skip
        job.commit, job.commitment_record = out, records
        io_dir = job.staging / "io"
        state = io_dir / "state"
        names = sorted(p.name for p in state.iterdir()) if state.is_dir() else []
        dirs = sorted(p.name for p in io_dir.iterdir() if p.is_dir() and not p.is_symlink())
        (io_dir / STATE_AFTER_COMMIT).write_text(
            json.dumps({"state": names, "dirs": [d for d in dirs if d not in _NOT_SETUP]}) + "\n"
        )

    def _recorded(
        self,
        job: Job,
        kind: str,
        into: Path,
        step: str,
        record: dict[str, object] | None = None,
        store: Path | None = None,
    ) -> list[Path]:
        """Copies of the recorded files of one side in `into`, each digest rechecked against
        the manifest record immediately before the call that uses them (AGENTS.md hard rule 6)."""
        record = record or job.commitment_record
        store = store or job.staging / COMMITMENT_STORE
        assert record is not None
        entries = record[kind]
        assert isinstance(entries, list)
        copies = []
        for entry in entries:
            name, digest = str(entry["name"]), str(entry["digest"])
            dst = into / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.unlink(missing_ok=True)  # a read-only copy an earlier call was given
            shutil.copyfile(store / STORE_SIDES[kind] / name, dst)
            dst.chmod(0o444)
            if file_digest(dst) != digest:
                raise IProofsError(
                    ErrorKind.INTEGRITY,
                    f"{STORE_SIDES[kind]} file {name} does not match the commit record",
                    step=step,
                )
            copies.append(dst)
        return copies

    def _io_dirs(self, io: Path) -> IoDirs:
        """io's paths as the harness reads an adapter's answer: /io/state maps into the in-place
        state this job linked there (--in-place ROOT, §10.5), never into a link the adapter
        made, nor one leading out of ROOT."""
        if self.in_place is None or not is_in_place(io):
            return IoDirs(io)
        state = (io / ARCHIVE_ROOT).resolve()
        if not state.is_relative_to(self.in_place.resolve()):
            raise IProofsError(ErrorKind.INTEGRITY, f"io/state leads to {state}, outside "
                               f"--in-place {self.in_place}")  # fmt: skip
        return IoDirs(io, state=state)

    def _check_in_place(self, job: Job) -> None:
        """An in-place session's prover files, where commit left them, against the commit
        record's digests, immediately before prove: never copied over (§10.5, upstream counts
        its own use there), and a changed one stops the session."""
        assert job.commit is not None
        assert job.commitment_record is not None
        entries = job.commitment_record["prover_files"]
        assert isinstance(entries, list)
        want = {str(e["name"]): str(e["digest"]) for e in entries}
        io = self._io_dirs(job.staging / "io")
        for container_path in job.commit.prover_files or ():
            host = io.host(container_path, "prove")
            if host.is_symlink() or not host.is_file() or file_digest(host) != want.get(host.name):
                raise IProofsError(ErrorKind.INTEGRITY, f"{container_path} is not the file commit "
                                   "recorded", step="prove")  # fmt: skip

    @staticmethod
    def _commitment_id(job: Job) -> str:
        """The commitment a verify is told: the harness record's (AGENTS.md rule 6)."""
        if job.commitment_record is not None:
            return str(job.commitment_record["commitment_id"])
        assert job.commit is not None
        return str(job.commit.commitment_id)

    def _commitment_echo(self, job: Job) -> list[str]:
        """AGENTS.md hard rule 6: prove output that echoes the commitment is noted, never used."""
        assert job.commitment_record is not None
        found = []
        raw = json.loads((job.staging / "io/prove.out.json").read_text())
        if _has_key(raw, "commitment_id"):
            found.append("policy: prove out.json names commitment_id; verify uses the record")
        entries = job.commitment_record["verifier_files"]
        assert isinstance(entries, list)
        recorded = {str(e["digest"]): str(e["name"]) for e in entries}
        report = job.proofs.binding_report if job.proofs else None
        if report and _report_digest(job.staging / "io", report) in recorded:
            found.append(f"policy: binding report {report} equals a recorded verifier file")
        for proof in job.proof_records:
            for part in proof["parts"]:  # type: ignore[attr-defined]
                if part["digest"] in recorded:
                    found.append(
                        f"policy: proof {proof['proof_id']} part {part['name']} equals the "
                        f"recorded verifier file {recorded[part['digest']]}"
                    )
        return found

    def _prove(self, job: Job, log: JsonlLogger | None = None) -> None:  # noqa: PLR0912, PLR0915
        assert job.system is not None
        assert job.workload is not None
        reference = _reference(job)  # §4.5: no commitment, outputs instead of proofs
        assert reference or job.commit is not None
        ro: list[tuple[Path, str]] = []
        if job.commit is not None and is_in_place(job.staging / "io"):
            self._check_in_place(job)  # §10.5: an in-place state is never written over
        elif job.commit is not None:  # the recorded prover files, read-only (AGENTS.md rule 6)
            recorded = self._recorded(job, "prover_files", job.staging / "prover-ro", "prove")
            ro = list(zip(recorded, job.commit.prover_files or (), strict=True))
        watcher = ReleaseWatcher(
            job.staging / "io/proofs",
            clock=self.clock,
            incremental_proofs=job.system.incremental_proofs,
        )
        watcher.start()
        marks = ReleaseWatcher(job.staging / "io/marks", clock=self.clock, names=MARKS)
        marks.start()

        def halt() -> None:  # M-14: both, once the call is over, before its out.json is read
            try:
                marks.halt()
            finally:
                watcher.halt()

        fields: dict[str, object] = {"claims_file": "/io/claimed.jsonl"} if _recompute(job) else {}
        try:
            out, _ = self._call(
                job,
                "prove",
                fields
                | {
                    "commitment_id": job.commit.commitment_id if job.commit else "not_applicable",
                    "prover_files": list(job.commit.prover_files or ()) if job.commit else [],
                    "model_dir": "/models",
                    "prompts_file": _prompts_file(job),
                    "batch_size": _run_shape(job)[0],
                    "batches": _run_shape(job)[1],
                }
                | _serving_fields(job),
                ro_mounts=ro,
                on_exit=halt,
            )
        except IProofsError as failure:
            # a failed step under another configuration is that configuration's failure
            problem = engine_command_problem(job.staging / "io", _engine_args(job), required=False)
            if reference and problem is not None:
                raise IProofsError(ErrorKind.CONFIG, problem, step="prove") from failure
            raise
        finally:
            halt()  # a no-op when the call ran it; W-5 is checked only once the call succeeded
        end = job.steps["prove"].ended_mono_ns
        marked, releases = marks.halt(), watcher.halt()
        marks.check_late(marked, end)
        watcher.check_late(releases, end)
        job.marks = [(m.proof_id, m.mono_ns) for m in marked]
        problem = engine_command_problem(job.staging / "io", _engine_args(job), required=True)
        if reference and problem is not None:
            raise IProofsError(ErrorKind.CONFIG, problem, step="prove")
        job.engine_interface = engine_interface(job.staging / "io")
        job.engine_observed = engine_observed(job.staging / "io")
        if job.serving_record is not None and watcher.mechanism != "inotify":  # §4.5, W-1
            message = "a production-serving run needs the inotify release watcher; it polled"
            raise IProofsError(ErrorKind.ENVIRONMENT, message, step="prove")
        job.warnings += check_proofs(IoDirs(job.staging / "io"), out, job.system)
        job.warnings += [self.redact(f"prove: {w}") for w in out.warnings]  # the adapter's
        # §6.1 REPLY; under a level, every request claims the level's reply (§3.1). A
        # serving ladder serves each ladder prompt once per concurrency (§4.5), so there each
        # served reply, not each prompt, holds the level's reply length.
        tokens = self.level.output_tokens if self.level else job.workload.shape.output_tokens
        if self.load == "ladder":
            short = sorted(
                {p.proof_id for p in out.proofs or () if len(p.claimed_output) != tokens}
            )
            if short:
                raise IProofsError(ErrorKind.ADAPTER, f"ladder replies of another length than "
                                   f"{tokens}: {short[:5]}", step="prove")  # fmt: skip
        else:
            check_requests(out, tokens, len(job.prompts), job.ends)
            check_proved(out, proved_prompts(job.prompts, job.start),
                         required=job.start is not None)  # fmt: skip
        io_root = job.staging / "io"
        sizes = {e.proof_id: proof_size(io_root / "proofs" / e.proof_id, io_root)  # Z-1 to Z-3
                 for e in out.proofs or ()}  # fmt: skip
        # W-3: each part's bytes and sha256 as at its release (§12)
        watcher.check_unchanged({pid: {n: (b, d) for n, b, d in size.parts}
                                 for pid, size in sizes.items()})  # fmt: skip
        job.proofs = out
        if _recompute(job):
            assert self.claims is not None
            job.agreement = {
                e.proof_id: agreement(e.claimed_output, self.claims[e.request_index], e.proof_id)
                for e in out.proofs or ()
            }
        for entry in out.proofs or ():
            size = sizes[entry.proof_id]
            job.proof_records.append(
                {
                    "proof_id": entry.proof_id,
                    "digest": size.digest,
                    "parts": [{"name": n, "digest": d, "bytes": b} for n, b, d in size.parts],
                    "archive": None,
                }
            )
            if not reference:  # §4.5: outputs, not proofs; no proof bytes
                job.proof_bytes[entry.proof_id] = size.bytes
        job.releases = [(r.proof_id, r.mono_ns) for r in releases]
        for i, r in enumerate(releases, start=1):
            job.events.record("proof.released", r.mono_ns)
            if log is not None:
                log.log(
                    Event.PROOF_RELEASED,
                    job=job.run_id,
                    step="prove",
                    proof_id=r.proof_id,
                    release_mono_ns=r.mono_ns,
                    index=i,
                    of=len(releases),
                )
        for warning in [] if reference else self._commitment_echo(job):
            job.warnings.append(warning)
            if log is not None:
                log.log(Event.POLICY_WARNING, job=job.run_id, step="prove", detail=warning)

    def _verify(self, job: Job, log: JsonlLogger | None = None) -> None:
        """Every proof on the job's verifier CPUs: a run outside a level, on a host that holds no
        GPU (§6.4; a counted session's verdicts come from `reverify_run`)."""
        assert job.proofs is not None
        assert job.commit is not None
        entries = {p.proof_id: p for p in job.proofs.proofs or ()}
        (job.staging / "verifier").mkdir()
        for i, (proof_id, _) in enumerate(job.releases):
            seconds, verdict = self._verify_one(job, proof_id, entries[proof_id], traced=False)
            job.verify_seconds[proof_id], job.verdicts[proof_id] = seconds, verdict
            if log is not None:
                record = json.loads((job.staging / "verifier" / f"{proof_id}.json").read_text())
                log.log(
                    Event.VERIFY_RESULT,
                    job=job.run_id,
                    step="verify",
                    proof_id=proof_id,
                    verdict=verdict,
                    raw_exit_code=record["raw_exit_code"],
                    cpus=self.env.cpus("verifier")[0],
                    index=i + 1,
                    of=len(job.releases),
                )
        failure = honest_verdict_failure(job.verdicts)
        if failure is not None:
            raise failure

    def _mode(self) -> str:
        if isinstance(self.containers, DockerRunner):
            return DockerRunner.MODE
        return "hosted" if self.hosted else "in-process"

    def _verify_trace(
        self, job: Job, proof_id: str, trace_dir: Path, result: StepResult, io: Path
    ) -> None:
        """§6.4: `verify-trace/<proof_id>.json`, the reduction of the verify call's
        file-open trace, whether a GPU was visible to it and whether the workload's model
        files were on its filesystem. No trace file means no trace tool ran: `tool` null."""
        assert job.model_paths is not None
        paths, mode = job.model_paths, self._mode()
        docker = mode == DockerRunner.MODE
        raw = trace_dir / TRACE_FILE
        # under docker the verify process can write /trace: a link, fifo or huge file is refused
        data = (read_untrusted(raw, trace_dir, f"{TRACE_MOUNT}/{TRACE_FILE}", "verify",
                               MAX_TRACE_BYTES) if os.path.lexists(raw) else None)  # fmt: skip
        text = None if data is None else data.decode("utf-8", errors="replace")
        realpath: Callable[[str], str] = (lambda p: p) if docker else os.path.realpath
        reduced = reduce_strace(text or "", paths.files, paths.dirs, realpath)
        if reduced.unresolved:
            line = f"verify-trace {proof_id}: {len(reduced.unresolved)} relative open(s) unresolved"
            job.warnings.append(line)
        inside = io.resolve()

        def size(path: str) -> int | None:
            if docker or not os.path.isabs(path):  # a container path, or relative to its cwd
                return None
            if mode == "hosted" and not Path(os.path.realpath(path)).is_relative_to(inside):
                return None  # a host file the trace names: its size is not recorded
            try:
                return os.stat(path).st_size if os.path.isfile(path) else None
            except OSError:
                return None

        if docker:  # INV: a verify container is given neither a GPU nor /models
            given_gpu = "--gpus" in result.argv
            present = any(a.endswith((":/models:ro", ":/models")) for a in result.argv)
        else:
            given_gpu = self._gpu_arg("verify") is not None
            present = any(p.exists() for p in paths.host_files)
        doc: dict[str, object] = {
            "schema": "verify-trace/1",
            "run_id": job.run_id,
            "proof_id": proof_id,
            "mode": mode,
            "tool": "strace" if text is not None else None,
            "trace": None
            if data is None
            else {"digest": "sha256:" + hashlib.sha256(data).hexdigest(), "bytes": len(data)},
            "opened": [{"path": self.redact(p), "bytes": size(p)} for p in reduced.opened],
            "failed_opens": reduced.failed,
            "model_files_opened": [
                {"path": self.redact(c.path), "ok": c.ok} for c in reduced.model_files
            ],
            "gpu_devices_opened": list(reduced.gpu_devices),
            "gpu_visible": given_gpu or bool(reduced.gpu_devices),
            "model_files_present": present,
        }
        errors = self.registry.errors("verify-trace/1", doc)
        if errors:
            raise IProofsError(ErrorKind.INTERNAL, f"verify-trace fails its schema: {errors[0]}")
        (job.staging / VERIFY_TRACE).mkdir(exist_ok=True)
        write_json(job.staging / VERIFY_TRACE / f"{proof_id}.json", doc)

    def _check_proof(self, job: Job, proof_id: str, step: str) -> None:
        """AGENTS.md hard rule 6: the proof's digest, rechecked immediately before a verify or a
        control mutation, still equals the one taken at its release."""
        recorded = next(p["digest"] for p in job.proof_records if p["proof_id"] == proof_id)
        if proof_digest(job.staging / "io/proofs" / proof_id) != recorded:
            raise IProofsError(
                ErrorKind.INTEGRITY, f"proof {proof_id} changed on disk after release", step=step
            )

    def _verify_one(
        self, job: Job, proof_id: str, entry: ProofEntry, *, traced: bool
    ) -> tuple[float, str]:
        """A verify of one proof: its verdict, and the harness wall time of an untraced call.
        `traced`: the file-open trace of §6.4 too (the verify of a counted session), from a
        second call of the same proof, whose verdict must be the first's. The traced call is
        never the timed one: the tracer stops every thread the verifier starts, so its time
        grows with the thread count (DeepProve's cli: 5 s untraced, 13 s traced on 8 CPUs,
        27 s on 16). It runs on the first TRACE_CPUS of the verifier's CPUs."""
        seconds, verdict = self._verify_call(job, proof_id, entry, name=proof_id, traced=False)
        if traced:
            _, again = self._verify_call(job, proof_id, entry, name=f"{proof_id}-traced",
                                         traced=True)  # fmt: skip
            if again != verdict:
                raise IProofsError(ErrorKind.ADAPTER, f"verify {proof_id}: {verdict} untraced, "
                                   f"{again} under the file-open trace", step="verify")  # fmt: skip
        return seconds, verdict

    def _verify_call(
        self, job: Job, proof_id: str, entry: ProofEntry, *, name: str, traced: bool
    ) -> tuple[float, str]:
        """One verify call in a fresh io dir `verify/<name>`: the proof, the verifier files from
        the commit record, and the commitment from the harness record, never from the proof
        (AGENTS.md rule 6). The untraced call writes `verifier/<proof_id>.json`; the traced one
        `verify-trace/<proof_id>.json`."""
        assert job.commit is not None
        io = job.staging / "verify" / name
        self._check_proof(job, proof_id, "verify")
        shutil.copytree(job.staging / "io/proofs" / proof_id, io / "proof")
        files = self._verifier_files(job, io)
        request_index = entry.request_index
        trace_dir = job.staging / "verify" / f"{name}-trace" if traced else None
        if trace_dir is not None:
            trace_dir.mkdir(parents=True)
        commitment = self._commitment_id(job)
        out, result = self._call(
            job,
            "verify",
            {
                "commitment_id": commitment,
                "verifier_files": files,
                "request": proved_prompt(job.prompts[request_index], job.start),
                "claimed_output": list(entry.claimed_output),
                "proof_dir": "/io/proof",
                **self._verifier_home(job, io, commitment, files),
            },
            io=io,
            ro_mounts=[(io / "verifier", "/io/verifier")] if files else [],
            trace_dir=trace_dir,
            max_cpus=TRACE_CPUS if trace_dir is not None else None,
        )
        if trace_dir is not None:
            self._verify_trace(job, proof_id, trace_dir, result, io)
        else:
            write_json(
                job.staging / "verifier" / f"{proof_id}.json",
                {
                    "verdict": out.verdict,
                    "raw_exit_code": out.raw_exit_code,
                    "raw_last_line": None
                    if out.raw_last_line is None
                    else self.redact(out.raw_last_line),
                    "seconds": out.seconds,
                },
            )
        # the harness wall time of the call, not the adapter-reported seconds (INV-GRADE-2)
        return span_seconds(result.started_mono_ns, result.ended_mono_ns), str(out.verdict)

    # ---------------------------------------------------------------- controls

    def _honest_twin(self, job: Job) -> VerifyCall:
        """The run's first honest proof against its own commitment: the twin of P1 (§6.2)."""
        assert job.commit is not None
        honest = self.honest_proofs(job)[0]
        honest_dir = job.staging / "io/proofs" / honest.proof_id
        parts = tuple(p.name for p in sorted(honest_dir.iterdir()))
        return VerifyCall("twin", 0, self._commitment_id(job), honest.request,
                          honest.claimed_output, honest_dir, parts, {}, "P1")  # fmt: skip

    def _control_prove(
        self,
        job: Job,
        control_id: str,
        work: Path,
        *,
        models: Path | None = None,
        batches: int | None = None,
        log: JsonlLogger | None = None,
        trial: int = 0,
        control: Mapping[str, object] | None = None,
    ) -> tuple[list[VerifyCall], object]:
        """A `prove` with `control: true` in its own io dir: the run's commitment and prover
        files, optionally other weights (P1), and a copy of the state commit left, or for P1 in
        an in-place campaign the site set up on W' in this job, linked (`_p1_state`). Returns
        the verify calls of its proofs, each against the run's commitment (AGENTS.md hard rule
        6), and the binding report."""
        assert job.commit is not None
        assert job.workload is not None
        commitment = self._commitment_id(job)
        shape = job.workload.shape
        io = work / (f"prove-{control_id}" + (f"-{trial}" if trial else ""))
        io.mkdir(parents=True)
        write_jsonl(io / "prompts.jsonl", job.prompts)  # the harness's, not io's: prove writes io
        if job.start is not None:  # §3.2
            write_jsonl(io / PROVED_PROMPTS, proved_prompts(job.prompts, job.start))
        state = self._p1_state(job) if control_id == "P1" else None
        if state is not None:
            link_state(io, state)
            copies: list[Path] = []
        else:
            copies = copy_state_after_commit(job.staging / "io", io)
        honest_models = job.models
        job.models = models or honest_models
        try:
            out, result = self._call(
                job,
                "prove",
                {
                    "commitment_id": commitment,
                    "prover_files": list(job.commit.prover_files or ()),
                    "model_dir": "/models",
                    "prompts_file": _prompts_file(job),
                    "batch_size": _run_shape(job)[0],
                    "batches": batches or shape.batches_per_session,
                },
                io=io,
                control=control or True,
            )
        except IProofsError as e:  # the prover's own reason goes into the trial's line
            tail = log_tail((job.raw_dir or job.staging / RAW_DIR) / io.relative_to(job.staging))
            for copy in copies:
                shutil.rmtree(copy, ignore_errors=True)
            raise IProofsError(e.kind, e.message, step=e.step, exit_code=e.exit_code,
                               last_lines=(*e.last_lines, *tail)) from e  # fmt: skip
        except BaseException:
            for copy in copies:
                shutil.rmtree(copy, ignore_errors=True)
            raise
        finally:
            job.models = honest_models
        self._log_call(log, job, control_id, None, "prove", result)
        try:
            check_proofs(self._io_dirs(io), out, job.system)  # type: ignore[arg-type]
            check_proved(out, proved_prompts(job.prompts, job.start),
                         required=job.start is not None)  # fmt: skip
            report = None
            if out.binding_report:
                host = IoDirs(io).host(out.binding_report, "prove")
                report = json.loads(read_untrusted(host, io, out.binding_report, "prove",
                                                   MAX_REPORT_BYTES))  # fmt: skip
        finally:
            for copy in copies:
                shutil.rmtree(copy, ignore_errors=True)
        calls = [
            VerifyCall(control_id, i, commitment, tuple(job.prompts[e.request_index]),
                       tuple(e.claimed_output), io / "proofs" / e.proof_id, tuple(e.parts), {})
            for i, e in enumerate(out.proofs or ())
        ]  # fmt: skip
        return calls, report

    def _p1_state(self, job: Job) -> Path | None:
        """P1's prover state in an in-place campaign (--in-place ROOT, §10.5): the site this job
        set up on W' (`prepare_perturbed`), whose made.json names the stored perturbed
        commitment; None outside one, where P1 proves from a copy of the session's state."""
        if self.in_place is None:
            return None
        perturbed = self._perturbed(job)
        if isinstance(perturbed, str):
            raise IProofsError(ErrorKind.CONFIG, f"P1: {perturbed}", step="controls")
        return check_made(self.in_place, IN_PLACE_PERTURBED, perturbed_made(perturbed))

    def _perturbed(self, job: Job) -> PerturbedCommitmentRecord | str:
        """The workload's perturbed commitment for this release and system, or why there is
        none (C3 and P1 are then `not_applicable` with that reason, §6.2). Refused: W' made from
        other weights, and W' whose digest is not the one `system.yaml` `w_prime` records. The
        note records the reason only; the command that makes one goes to the progress
        stream."""
        assert job.workload is not None
        spec = job.spec
        path = perturbed_dir(Path(spec.results_root), spec.release, spec.system, spec.workload)
        if not (path / "perturbed.json").is_file():
            if self.progress is not None:
                print(f"controls: no perturbed commitment for {spec.workload}, so C3 and P1 do "
                      f"not apply; iproofs controls --prepare-perturbed {spec.workload} makes "
                      "one", file=self.progress)  # fmt: skip
            return "no perturbed commitment for this workload"
        record = load(path / "perturbed.json", self.registry)
        assert isinstance(record, PerturbedCommitmentRecord)
        made_for = (record.source_model_digest, record.workload["version"])
        if made_for != (job.workload.model.digest, job.workload.version):
            return "the perturbed commitment was made from other weights or workload version"
        if "digest_w_prime" not in record.perturbation:
            return ("the perturbed commitment was not made by the adapter's perturb with the "
                    "level's model change (§6.2)")  # fmt: skip
        pinned = job.system.w_prime if job.system is not None else None
        if pinned is not None and record.model_digest != pinned:
            return f"W' {record.model_digest} is not the W' system.yaml records ({pinned})"
        # §6.2: where W's committed form is made on the prover's GPUs, perturb converted W again;
        # W' is one code from W only if that conversion is the one the session's setup committed
        committed = job.commit.converted_digest if job.commit is not None else None
        made_from = record.perturbation.get("digest_w")
        if committed is not None and made_from != committed:
            return (f"W' was made from a conversion of W of digest {made_from}, not the "
                    f"session's setup's ({committed}): it may differ from W by more than the "
                    "level's model change")  # fmt: skip
        return record

    def _mutator(self, job: Job, work: Path, log: JsonlLogger | None) -> Mutator:
        """§6.2: the adapter's `mutate_reply` on a copy of an honest proof, in its own
        io dir, with neither the weights nor a GPU. The adapter decides nothing here; the
        mutated proof goes to verify like any control's."""
        calls = 0

        def mutate(
            target: HonestProof, proof: Path, position: int, token: int, k: int
        ) -> tuple[Path, Mapping[str, object]]:
            nonlocal calls
            calls += 1
            self._check_proof(job, target.proof_id, "controls")
            io = work / f"mutate-{calls}"
            shutil.copytree(proof, io / "proof")
            fields = {"proof_dir": "/io/proof", "position": position, "token": token,
                      "out_dir": "/io/mutated"}  # fmt: skip
            out, result = self._call(job, "mutate_reply", fields, io=io, control=True)
            self._log_call(log, job, "C1", k, "mutate_reply", result)
            shutil.rmtree(io / "proof")
            mutated = io / "mutated"
            if mutated.is_symlink():
                raise IProofsError(ErrorKind.ADAPTER, "mutate_reply: /io/mutated is a link",
                                   step="controls")  # fmt: skip
            files = sorted(mutated.iterdir()) if real_dir(mutated) else []
            if (
                out.mutated is None
                or not files
                or any(p.is_symlink() or not p.is_file() for p in files)
            ):
                raise IProofsError(ErrorKind.ADAPTER, "mutate_reply: /io/mutated holds no proof "
                                   "of regular files", step="controls")  # fmt: skip
            return mutated, dict(out.mutated)

        return mutate

    def _perturb(self, job: Job, change: str, weights: Path) -> dict[str, object]:
        """§6.2: the adapter's `perturb` writes W' to /io/perturbed, from the model
        directory and the level's change; W' moves to `weights` (the cache entry P1 reads)
        and the adapter's record of the change is returned."""
        if "perturb" not in job.optional_subcommands:
            raise IProofsError(ErrorKind.CONFIG, f"{job.spec.system} lists no perturb "
                               "subcommand: MODEL has no W' (§6.2)")  # fmt: skip
        io = job.staging / "perturb-io"
        io.mkdir()
        fields: dict[str, object] = {"change": change, "model_dir": "/models",
                                     "out_dir": "/io/perturbed"}  # fmt: skip
        out, _ = self._call(job, "perturb", fields, io=io, control=True)
        made = io / "perturbed"
        if out.perturbation is None or not real_dir(made) or not any(made.iterdir()):
            raise IProofsError(ErrorKind.ADAPTER, "perturb wrote no model to /io/perturbed",
                               step="perturb")  # fmt: skip
        check_tree(made, io, "/io/perturbed", "perturb")  # before it moves or is mounted
        weights.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(made, weights)
        return dict(out.perturbation)

    def _no_perturb(self, job: Job) -> str | None:
        """§6.2: MODEL needs W' from the adapter's own `perturb`."""
        if "perturb" not in job.optional_subcommands:
            return "the adapter lists no perturb subcommand, so MODEL has no W' (§6.2)"
        return None

    def _prover_controls(
        self,
        job: Job,
        perturbed: PerturbedCommitmentRecord | str,
        verify: Callable[[VerifyCall], VerifyResult],
        work: Path,
        only: Collection[str] | None = None,
        log: JsonlLogger | None = None,
    ) -> list[dict[str, object]]:
        """P1 (§6.2): one batch a trial on W', each trial after its own honest twin. A run that
        verified in its own job proves and verifies here; a session's trials were proved on its
        hardware and kept under controls-p1/ (`p1_prove`), and are verified here (§6.4)."""
        if only is not None and "P1" not in only:
            return []
        twin = self._honest_twin(job)
        kept = job.staging / CONTROLS_P1 if "prover" not in bound_roles(self.env) else None

        def p1(k: int = 0) -> list[VerifyCall]:
            if isinstance(perturbed, str):
                raise NotApplicable(perturbed)
            if kept is not None:
                return self._kept_p1(job, kept, k, perturbed)
            weights = perturbed_weights(perturbed)
            if weights is None:
                raise NotApplicable("the perturbed weights are not on this host")
            control = {"id": "P1", "perturbation": dict(perturbed.perturbation)}
            return self._control_prove(job, "P1", work, models=weights, batches=1, log=log,
                                       trial=k, control=control)[0]  # fmt: skip

        if kept is not None and not isinstance(perturbed, str):  # the trials' raw output (§4.3)
            records = [kept / f"trial-{k}" / P1_RECORD for k in range(LEVEL_TRIALS)]
            job.raw += [r for path in records if path.is_file() for r in _json_file(path)["raw"]]
        return [level_control_record("P1", [Series({}, p1)], lambda: [twin], verify,
                                     side="prover", trials=LEVEL_TRIALS)]  # fmt: skip

    def _kept_p1(
        self, job: Job, kept: Path, k: int, perturbed: PerturbedCommitmentRecord
    ) -> list[VerifyCall]:
        """P1 trial k as `p1_prove` kept it (§6.2, §6.4): its prove's failure raised again, so
        the trial is classified as one proved here would be, or a verify call per kept proof,
        each against the session's commitment (AGENTS.md rule 6), its bytes those proved."""
        path = kept / f"trial-{k}" / P1_RECORD
        if not path.is_file():
            raise IProofsError(ErrorKind.CONFIG, f"P1 trial {k} was not proved on the session's "
                               "hardware (iproofs controls RUN_DIR --only P1 --prove)",
                               step="controls")  # fmt: skip
        record = _json_file(path)
        if record["w_prime"] != perturbed.model_digest:
            raise IProofsError(ErrorKind.CONFIG, f"P1 trial {k} proved with W' "
                               f"{record['w_prime']}, not {perturbed.model_digest}",
                               step="controls")  # fmt: skip
        failure = record["failure"]
        if failure is not None:
            raise IProofsError(ErrorKind(failure["kind"]), failure["message"], step="prove",
                               exit_code=failure["exit_code"],
                               last_lines=tuple(failure["last_lines"]))  # fmt: skip
        calls = []
        for i, p in enumerate(record["proofs"]):
            pid = str(p["proof_id"])
            proof = path.parent / "proofs" / pid
            if Path(pid).name != pid or pid in {".", ".."} or proof_digest(proof) != p["digest"]:
                raise IProofsError(ErrorKind.INTEGRITY, f"P1 trial {k}: proof {p['proof_id']} "
                                   "changed after its prove", step="controls")  # fmt: skip
            calls.append(VerifyCall("P1", i, self._commitment_id(job), tuple(p["request"]),
                                    tuple(p["claimed_output"]), proof, tuple(p["parts"]),
                                    {}))  # fmt: skip
        return calls

    def p1_prove(
        self,
        job: Job,
        perturbed: PerturbedCommitmentRecord,
        weights: Path,
        out: Path,
        host: Mapping[str, object],
        log: JsonlLogger,
    ) -> None:
        """P1's prove trials on the session's hardware (§6.2), with no verify (§6.4): trial k
        proves one batch on W' and keeps `out/trial-<k>/{prove.json, proofs/}`: the prove's
        failure, or each released proof with its request, claimed reply, parts and digest, and
        the raw output of its calls (§4.3). The trials stop after `LEVEL_TRIALS`, or at a trial
        that decided nothing (`prove_failure`), as a series does (§6.2)."""
        job.raw_dir = job.staging / CONTROLS_RAW
        control = {"id": "P1", "perturbation": dict(perturbed.perturbation)}
        work = job.staging / "controls-io"
        for k in range(LEVEL_TRIALS):
            first = len(job.raw)
            trial = out / f"trial-{k}"
            trial.mkdir(parents=True)
            failure: dict[str, object] | None = None
            proofs: list[dict[str, object]] = []
            try:
                calls, _ = self._control_prove(job, "P1", work, models=weights, batches=1,
                                               log=log, trial=k, control=control)  # fmt: skip
            except IProofsError as e:
                if e.kind is ErrorKind.INTEGRITY:  # a proof changed on disk fails the step
                    raise
                failure = {"kind": str(e.kind), "message": e.message, "exit_code": e.exit_code,
                           "last_lines": list(e.last_lines)}  # fmt: skip
                outcome = prove_failure(e)[0]
            else:
                for c in calls:
                    kept = trial / "proofs" / c.proof_dir.name
                    shutil.move(c.proof_dir, kept)
                    proofs.append({"proof_id": kept.name, "request": list(c.request),
                                   "claimed_output": list(c.claimed_output),
                                   "parts": list(c.parts),
                                   "digest": proof_digest(kept)})  # fmt: skip
                outcome = "proved"
            write_json(trial / P1_RECORD, {
                "run_id": job.run_id, "trial": k, "control": control,
                "w_prime": perturbed.model_digest, "host": dict(host), "failure": failure,
                "proofs": proofs, "raw": by_path(job.raw[first:])})  # fmt: skip
            log.log(Event.CONTROL_TRIAL, job=job.run_id, step="controls", control="P1",
                    trial=k, outcome=outcome)  # fmt: skip
            if outcome == "error":
                break
        job.raw_dir = None

    @staticmethod
    def _log_call(
        log: JsonlLogger | None,
        job: Job,
        control: str,
        trial: int | None,
        sub: str,
        result: StepResult,
    ) -> None:
        """`control.call` after each control call that returned, so a long suite shows its
        progress and a part stopped at its deadline leaves each finished call's span."""
        if log is not None:
            log.log(Event.CONTROL_CALL, job=job.run_id, step="controls", control=control,
                    trial=trial, subcommand=sub, exit_code=result.exit_code,
                    seconds=span_seconds(result.started_mono_ns, result.ended_mono_ns))  # fmt: skip

    def honest_proofs(self, job: Job) -> list[HonestProof]:
        assert job.proofs is not None
        assert job.workload is not None
        entries = {p.proof_id: p for p in job.proofs.proofs or ()}
        batch = job.workload.shape.batch_size
        return [
            HonestProof(
                pid,
                tuple(job.prompts[entries[pid].request_index]),
                tuple(entries[pid].claimed_output),
                job.verdicts.get(pid, ""),
                ns,
                entries[pid].request_index // batch,
            )
            for pid, ns in job.releases
        ]

    def _controls(
        self,
        job: Job,
        log: JsonlLogger,
        *,
        seed: str | None = None,
        only: Sequence[str] | None = None,
        part: Mapping[str, object] | None = None,
    ) -> Path:
        """The control suite against the honest proofs (§6.2), with a fresh seed unless one is
        given: C1, C2, C3 and P1, or with `only` the controls it names (C4 to C8 run only when
        named, §6.3). Writes `controls.json`, or with `only` a `controls-part/1` file for
        `--merge` (§10.5), whose `part` gives the seed record's digest and the host record;
        returns the path written. Every record carries the identity it was made at (§11.1):
        the session's digest, the base whose verifier build ran and the W' digest."""
        assert job.commit is not None
        assert job.workload is not None
        seed = seed or new_control_seed()
        work = job.staging / "controls-io"
        trials: dict[str, int] = {}
        first = self._raw_apart(job)

        perturbed = self._no_perturb(job) or self._perturbed(job)
        store = perturbed_dir(Path(job.spec.results_root), job.spec.release, job.spec.system,
                              job.spec.workload) / "commitment"  # fmt: skip

        def verify(call: VerifyCall) -> VerifyResult:
            # named by control (a twin by the control it runs before), so a suite run whole
            # and the same suite run in parts keep each call's raw output at one path (§4.3)
            owner = call.of or call.control_id
            trials[owner] = n = trials.get(owner, 0) + 1
            io = work / f"verify-{owner}-{n}"
            if call.proof_dir.parent == job.staging / "io/proofs":  # an honest proof, unmutated
                self._check_proof(job, call.proof_dir.name, "controls")
            shutil.copytree(call.proof_dir, io / "proof")
            if call.mutation.get("commitment") == "perturbed":  # C3: its own verifier files
                assert not isinstance(perturbed, str)
                record = dict(perturbed.commitment)
                files = [f"/io/verifier/{p.name}" for p in self._recorded(
                    job, "verifier_files", io / "verifier", "verify", record, store)]  # fmt: skip
            else:
                files = self._verifier_files(job, io)
            try:
                out, result = self._call(
                    job,
                    "verify",
                    {
                        "commitment_id": call.commitment_id,
                        "verifier_files": files,
                        "request": proved_prompt(call.request, job.start),
                        "claimed_output": list(call.claimed_output),
                        "proof_dir": "/io/proof",
                        **self._verifier_home(job, io, call.commitment_id, files),
                    },
                    io=io,
                    control=True,
                    hide_control=True,  # §6.2: the job file does not say it is a control
                    ro_mounts=[(io / "verifier", "/io/verifier")] if files else [],
                )
            finally:  # one copy at a time: the stored H100 SASH run's proof is 44.6 GB
                shutil.rmtree(io / "proof", ignore_errors=True)
            self._log_call(log, job, call.control_id, call.trial, "verify", result)
            return VerifyResult(
                str(out.verdict),
                int(out.raw_exit_code or 0),
                self.redact(str(out.raw_last_line or "")),
                span_seconds(result.started_mono_ns, result.ended_mono_ns),
            )

        proofs = self.honest_proofs(job)
        dirs = {p.proof_id: job.staging / "io/proofs" / p.proof_id for p in proofs}
        reads = parts_read(job.system)  # refused before any call when it does not fit
        records = run_shared_controls(
            proofs,
            dirs,
            self._commitment_id(job),
            None if isinstance(perturbed, str) else perturbed.commitment["commitment_id"],  # type: ignore[arg-type]
            workload=job.workload,
            seed=seed,
            verify=verify,
            work=work / "mutations",
            check=lambda proof_id: self._check_proof(job, proof_id, "controls"),
            only=only,
            reads=reads,
            no_perturbed=perturbed if isinstance(perturbed, str) else "",
            mutate=self._mutator(job, work, log)
            if job.level is not None and "mutate_reply" in job.optional_subcommands
            else None,
        )
        for r in records:
            for t in r["trials"]:  # type: ignore[attr-defined]
                log.log(
                    Event.CONTROL_TRIAL,
                    job=job.run_id,
                    step="controls",
                    control=r["id"],
                    trial=t["seed_index"],
                    outcome=t["outcome"],
                )
            twin = r["twin"]
            if r["outcome"] == "void" and isinstance(twin, dict):
                log.log(
                    Event.CONTROL_TWIN_MISMATCH,
                    job=job.run_id,
                    step="controls",
                    control=r["id"],
                    twin_verdict=twin["verdict"],
                )
        records += self._prover_controls(job, perturbed, verify, work, only, log)
        made = None if isinstance(perturbed, str) else {
            "commitment_id": str(perturbed.commitment["commitment_id"]),
            "model_digest": perturbed.model_digest,
        }  # fmt: skip
        made_at = {"session": self._session_digest(job), "verifier": self._base(job),
                   "w_prime": made["model_digest"] if made else None}  # fmt: skip
        mutated = job.level is not None and "mutate_reply" in job.optional_subcommands
        mutate = {"mutate_reply": job.mutate_reply_digest} if mutated else {}
        records = [{**r, "identity": made_at | (mutate if r["id"] == "C1" else {})}
                   for r in records]  # fmt: skip
        if disclosure_pending(records):
            log.log(
                Event.CONTROL_DISCLOSURE_PENDING,
                job=job.run_id,
                step="controls",
                control=[r["id"] for r in records if r["outcome"] == "accepted"],
            )
        doc, schema, path = self._controls_doc(job, seed, made, records, only, part, first)
        errors = self.registry.errors(schema, doc)
        if errors:
            raise IProofsError(
                ErrorKind.INTERNAL, f"{path.name} fails {schema}: " + "; ".join(errors)
            )
        write_json(path, doc)
        self.controls_done = True
        return path

    def _raw_apart(self, job: Job) -> int:
        """§4.3: a suite's raw output goes apart from the session's, under
        <run dir>/controls-raw/, at paths named by control. Returns where its entries start in
        `job.raw`."""
        job.raw_dir = job.staging / CONTROLS_RAW
        return len(job.raw)

    def _controls_doc(
        self,
        job: Job,
        seed: str,
        made: Mapping[str, str] | None,
        records: Sequence[Mapping[str, object]],
        only: Sequence[str] | None,
        part: Mapping[str, object] | None,
        first_raw: int,
    ) -> tuple[dict[str, object], str, Path]:
        """(document, schema, path): controls.json, or with `only` a `controls-part/1` part,
        with the raw output of the calls from `first_raw` on (§4.3)."""
        job.raw_dir = None
        raw = {"raw": by_path(job.raw[first_raw:])} if job.raw[first_raw:] else {}
        if only is None:
            doc = controls_document(job.run_id, seed, made, records) | raw
            return doc, "controls/1", job.staging / "controls.json"
        assert part is not None
        same = {
            "run_id": job.run_id,
            "run_manifest_digest": file_digest(job.staging / "manifest.json"),
            "control_seed": seed,
            "seed_record_digest": str(part["seed_record_digest"]),
            "perturbed_commitment": dict(made) if made else None,
        }
        recorded = {"host": part["host"], "harness": self._part_harness(job), "image": job.image}
        doc = part_document(same, recorded, only, records) | raw
        return doc, "controls-part/1", job.staging / part_name(seed, only)

    def _part_harness(self, job: Job) -> dict[str, object]:
        """The harness a part ran, recorded and never compared (§11.2). The dirty flag covers
        what decides a control's inputs and outcome: the harness, the system's directory, the
        schemas and the reference files."""
        paths = ["harness", "pyproject.toml", "uv.lock", f"systems/{job.spec.system}", "schema",
                 "reference"]  # fmt: skip
        commit, dirty = git_state(self.root, paths)
        return {"version": __version__, "commit": commit, "dirty": dirty}

    def _verifier_files(self, job: Job, io: Path) -> list[str]:
        """The recorded verifier files in a fresh verify io dir, never the prover's copies."""
        copies = self._recorded(job, "verifier_files", io / "verifier", "verify")
        return [f"/io/verifier/{p.name}" for p in copies]

    def _verifier_home(
        self, job: Job, io: Path, commitment: str, files: Sequence[str]
    ) -> dict[str, object]:
        """§6.4: where the adapter lists `verifier_setup`, the home of `commitment` linked at
        io/verifier-home, after the verifier's one-time work in it (the first time this job
        verifies against that commitment, with the same verifier files, timed apart); the
        verify job's field naming it. Nothing for an adapter that lists none."""
        if "verifier_setup" not in job.optional_subcommands:
            return {}
        home = job.verifier_homes.get(commitment)
        if home is None:
            home = job.staging / VERIFIER_HOME / str(len(job.verifier_homes))
            home.mkdir(parents=True)
            give_io_to_adapter(home)
            setup_io = job.staging / VERIFIER_HOME / f"setup-io-{len(job.verifier_homes)}"
            setup_io.mkdir(parents=True)
            shutil.copytree(io / "verifier", setup_io / "verifier")
            (setup_io / VERIFIER_HOME).symlink_to(home.resolve(), target_is_directory=True)
            _, result = self._call(
                job,
                "verifier_setup",
                {"commitment_id": commitment, "verifier_files": list(files),
                 "verifier_home": f"/io/{VERIFIER_HOME}"},
                io=setup_io,
                control=True,  # §6.4: never a step of the run's timing; reverify records it
                hide_control=True,  # the same call before an honest or a control verify
                ro_mounts=[(setup_io / "verifier", "/io/verifier")],
            )  # fmt: skip
            job.verifier_homes[commitment] = home
            job.verifier_setups.append(
                {"commitment_id": commitment,
                 "seconds": span_seconds(result.started_mono_ns, result.ended_mono_ns)}
            )  # fmt: skip
        (io / VERIFIER_HOME).symlink_to(home.resolve(), target_is_directory=True)
        return {"verifier_home": f"/io/{VERIFIER_HOME}"}

    def _verifier_profile(self, job: Job) -> str:
        profiles = job.reference.profiles if job.reference else {}
        return "verifier-cpu" if "verifier-cpu" in profiles else job.spec.profile

    # ---------------------------------------------------------------- written

    def _write(self, job: Job, log: JsonlLogger | None = None) -> Path:
        """Assemble, validate and write the run's documents (§5.2).

        A document that fails its schema is a harness bug: it is kept under `logs/invalid/`
        and the job is recorded as failed `internal` with documents that do validate.
        """
        spec = job.spec
        final = Path(spec.results_root) / spec.release / spec.system / job.run_id
        run_json = self._pointer(final / "run.json")
        metrics: dict[str, QuantityTree] = {}
        if job.failure is None:
            try:
                metrics = self._metrics(job, run_json)
            except IProofsError as e:
                job.failure = self.redact.failure(Failure.from_error(e, step="written"))
        # a job that failed before its prompts existed was never resolved: no manifest
        resolved = job.workload and job.system and job.prompt_set_digest
        manifest = self._manifest(job) if resolved else None
        # run.json names the card the manifest records
        claim = manifest.get("claim") if manifest is not None else None
        setup = self._setup_ref(job, run_json)
        doc = self._run_doc(job, metrics, claim, self._adapter_phases(job, run_json), setup)
        if self.load == "ladder":  # the replies go beside run.json (iproofs.replies, SIZE-1)
            doc = split_replies(job.staging, doc)
        invalid = {"run.json": (doc, self.registry.errors("run/1", doc))}
        if manifest is not None:
            invalid["manifest.json"] = (manifest, self.registry.errors("manifest/1", manifest))
        bad = {name: errors for name, (_, errors) in invalid.items() if errors}
        if bad:
            kept = job.staging / "logs/invalid"
            kept.mkdir(parents=True, exist_ok=True)
            for name in bad:
                kept_doc = self.redact.value(json.loads(json.dumps(invalid[name][0], default=str)))
                (kept / name).write_text(json.dumps(kept_doc, indent=2))
            message = "; ".join(f"{n} fails its schema: {e[0]}" for n, e in sorted(bad.items()))
            job.failure = Failure.build(ErrorKind.INTERNAL, "written", message)
            manifest = None if "manifest.json" in bad else manifest
            doc = self._run_doc(job, {}, claim if manifest is not None else None, None, setup)
        write_json(job.staging / "run.json", doc)
        if manifest is not None:
            write_json(job.staging / "manifest.json", manifest)
        lines = [f"proofs/{p['proof_id']}\t{p['digest']}\n" for p in job.proof_records]
        lines += self._write_command_log(job)
        lines += [f"{r['path']}\t{r['digest']}\n" for r in job.raw]  # before redaction (§4.3)
        for name, capture in sorted(job.logs.items()):
            if capture.total:  # the digest of the whole stream, before redaction and cuts
                lines.append(f"logs/{name}\t{capture.digest}\n")
            if capture.elided and log is not None:
                log.log(
                    Event.LOG_TRUNCATED,
                    job=job.run_id,
                    file=f"logs/{name}",
                    elided_bytes=capture.elided,
                )
        write_text(job.staging / "digests.txt", "".join(sorted(lines)))
        # proof bytes never stay in a run directory (§12) unless --keep-io
        for scratch in (
            ("prover-ro", "verify", VERIFIER_HOME, "controls-io")
            if self.keep_io
            else (*SCRATCH, "io", "verify", VERIFIER_HOME, "controls-io")
        ):
            shutil.rmtree(job.staging / scratch, ignore_errors=True)
        (job.staging / "job.lock").unlink()
        return final

    def _write_command_log(self, job: Job) -> list[str]:
        """logs/commands.jsonl (§5.2) and its digests.txt line, the digest of
        the lines as the adapters wrote them, before redaction."""
        if not job.command_log:
            return []
        (job.staging / "logs").mkdir(exist_ok=True)
        write_text(job.staging / "logs/commands.jsonl", "".join(f"{x}\n" for x in job.command_log))
        return [f"logs/commands.jsonl\tsha256:{job.command_hash.hexdigest()}\n"]

    def _resource_metrics(self, job: Job, run_json: str) -> dict[str, QuantityTree]:
        """Resource metrics (§4.2) for the steps that ran; a field nothing read is null with
        `not_applicable` (§4.6, null readers)."""
        m: dict[str, QuantityTree] = {}
        for step, scope in (("commit", Scope.COMMIT), ("prove", Scope.PROVE_SESSION)):
            if step not in job.steps:
                continue
            r = job.resources.get(step, StepResources())
            for metric, value, unit in (
                ("gpu_memory_peak", r.gpu_memory_peak_mib, Unit.MIB),
                ("gpu_util_mean", r.gpu_util_mean_pct, Unit.PERCENT),
                ("gpu_util_p95", r.gpu_util_p95_pct, Unit.PERCENT),
                ("gpu_energy", r.gpu_energy_j, Unit.J),
                ("host_memory_peak_kernel", r.host_memory_peak_kernel, Unit.B),
                ("host_memory_peak_anon", r.host_memory_peak_anon, Unit.B),
                ("cpu_seconds", r.cpu_seconds, Unit.S),
            ):
                m[f"{step}_{metric}"] = measured(
                    value,
                    unit,
                    scope if unit is Unit.S else None,
                    f"{run_json}#/raw/{step}",
                    None if value is not None else self._null_resource(metric),
                )
                if r.degraded and metric.startswith("gpu_") and value is not None:  # S-5
                    m[f"{step}_{metric}"]["quality"] = {"degraded": True}
        if job.verify_seconds:
            anon = job.resources.get("verify", StepResources()).host_memory_peak_anon
            m["verify_host_memory_peak_anon"] = measured(
                anon,
                Unit.B,
                None,
                f"{run_json}#/raw/verify",
                None if anon is not None else NullReason.NOT_APPLICABLE,
            )
        return m

    def _null_resource(self, metric: str) -> NullReason:
        """Hosted execution cannot read a step's kernel memory peak (§4.6)."""
        if self.hosted and metric == "host_memory_peak_kernel":
            return NullReason.NOT_MEASURABLE_ON_PROFILE
        return NullReason.NOT_APPLICABLE

    def _log_digests(self, job: Job) -> None:
        """§12, after the harness log is closed: digests.txt gains every file under logs/ it
        does not list yet (a captured stream keeps the digest of the whole stream)."""
        digests_file = job.staging / "digests.txt"
        lines = digests_file.read_text().splitlines(keepends=True) if digests_file.is_file() else []
        listed = {line.split("\t", 1)[0] for line in lines}
        logs = job.staging / "logs"
        for path in sorted(p for p in logs.rglob("*") if p.is_file()) if logs.is_dir() else []:
            if (name := path.relative_to(job.staging).as_posix()) not in listed:
                lines.append(f"{name}\t{file_digest(path)}\n")
        write_text(digests_file, "".join(sorted(lines)))

    def _claim(self, job: Job, proof_id: str) -> dict[str, object]:
        """The request and claimed output of a proof (§7.1), with its agreement."""
        entries = job.proofs.proofs or () if job.proofs is not None else ()
        entry = next((e for e in entries if e.proof_id == proof_id), None)
        if entry is None:
            return {}
        out: dict[str, object] = {
            "request_index": entry.request_index,
            "claimed_output": list(entry.claimed_output),
        }
        if proof_id in job.agreement:
            out["agreement"] = job.agreement[proof_id]
        return out

    def _adapter_phases(
        self, job: Job, run_json: str, pointer: str = "adapter_phases"
    ) -> dict[str, dict[str, QuantityTree]]:
        """§4.3 `adapter_phases.<step>.<name>`: the seconds the accepted commit and prove
        outputs report for each phase, labelled adapter-reported (INV-GRADE-2: no formula reads
        them). Names come from the adapter, none is expected here. A name a step reports more
        than once holds the sum of its entries (an adapter that times each reply apart). Kept on
        a failed run for the steps whose output the harness accepted."""
        phases: dict[str, dict[str, QuantityTree]] = {}
        for step, out in (("commit", job.commit), ("prove", job.proofs)):
            seconds: dict[str, list[float]] = {}
            for phase in out.phases if out is not None else ():
                seconds.setdefault(phase.name, []).append(phase.seconds)
            if seconds:
                phases[step] = {
                    name: {
                        "value": math.fsum(values),
                        "unit": str(Unit.S),
                        "scope": str(Scope.PRIMITIVE),
                        "grade": str(Grade.MEASURED),
                        "source": {
                            "kind": str(SourceKind.ADAPTER),
                            "ref": f"{run_json}#/{pointer}/{step}/{name}",
                        },
                        "null_reason": None,
                    }
                    for name, values in seconds.items()
                }
        return phases

    def _run_doc(
        self,
        job: Job,
        metrics: dict[str, QuantityTree],
        claim: object = None,
        phases: Mapping[str, Mapping[str, QuantityTree]] | None = None,
        setup: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        spec = job.spec
        tokens = self._tokens(job) if metrics else [(0, 0)] * len(job.releases)
        return (
            {
                "schema": "run/1",
                "run_id": job.run_id,
                "release": spec.release,
                "system": spec.system,
                "workload": {"id": spec.workload, "version": spec.workload_version},
                "profile": spec.profile,
                "repetition": spec.repetition,
                "control": False,
                "system_kind": job.system.kind if job.system else "test",
                "claim": claim,
                "status": "failed" if job.failure else "completed",
                "failure": job.failure.to_json() if job.failure else None,
                "replaces": None,
                "raw": {},
                "adapter_phases": {k: dict(v) for k, v in (phases or {}).items()},
                "metrics": metrics,
                "events": job.events.events,
                "proofs": [
                    {
                        "proof_id": pid,
                        "release_mono_ns": ns,
                        "tokens_covered": sum(tokens[i]),
                        "verdict": job.verdicts.get(pid),
                    }
                    | self._claim(job, pid)
                    for i, (pid, ns) in enumerate(job.releases)
                ],
                "warnings": list(job.warnings),
            }
            | ({"inputs": self._run_inputs(job)} if metrics and job.workload else {})
            | ({"marks": [{"name": n, "mono_ns": ns} for n, ns in job.marks]} if job.marks else {})
            | ({"setup": dict(setup)} if setup is not None else {})
            | ({"kernels": kernels} if (kernels := self._kernels(job)) else {})
        )

    def _kernels(self, job: Job) -> dict[str, object] | None:
        """run.json `kernels`: the device-kernel store each accepted commit and prove output
        reported (adapter-out/1 `kernels`, as the adapter wrote it), kept because io/ is removed
        after the run; None when neither step reported one."""
        steps: dict[str, object] = {
            step: dict(out.kernels) if out is not None and out.kernels else None
            for step, out in (("commit", job.commit), ("prove", job.proofs))
        }
        return steps if any(v is not None for v in steps.values()) else None

    def _run_inputs(self, job: Job) -> dict[str, QuantityTree]:
        """run.json `inputs`: the workload's asserted inputs (§3) and, for a profile
        with a GPU, its GPU count (INV-DERIVE-8)."""
        assert job.workload is not None
        out = asserted_inputs(job.workload)
        if (count := self._gpu_count(job)) is not None:
            out["gpu_count"] = count
        return out

    def _gpu_count(self, job: Job) -> QuantityTree | None:
        """The profile's `gpu.count` as an asserted quantity (INV-DERIVE-8), or None
        for a CPU-only test profile (`gpu: null`)."""
        assert job.reference is not None
        count = profile_gpu_count(job.reference.profiles[job.spec.profile], job.spec.profile)
        if count is None:
            return None
        ref = f"{job.reference_file}#/profiles/{job.spec.profile}/gpu/count"
        return {"value": count, "unit": str(Unit.COUNT), "scope": None,
                "grade": str(Grade.ASSERTED),
                "source": {"kind": str(SourceKind.REFERENCE_FILE), "ref": ref},
                "null_reason": None}  # fmt: skip

    def _manifest(self, job: Job) -> dict[str, object]:
        """manifest.json: everything needed to rerun the job (§5.2)."""
        assert job.system is not None
        assert job.workload is not None
        spec, system, wl = job.spec, job.system, job.workload
        harness_commit, harness_dirty = git_state(
            self.root, ["harness", "pyproject.toml", "uv.lock"]
        )
        found = job_card(self.root, self.registry, system.name)
        card, card_doc = found if found else (None, None)
        claim = (
            {
                "system": system.name,
                "configuration": card_doc.configuration,
                "card_version": card_doc.card_version,
            }
            if card_doc is not None
            else None
        )
        source = wl.model.source
        verifier = self._verifier_profile(job)
        system_record = self._system_record(job, card)
        return (
            {
                "schema": "manifest/1",
                "run_id": job.run_id,
                "release": spec.release,
                "control": False,
                "harness": {
                    "version": __version__,
                    "git_commit": harness_commit,
                    "git_dirty": harness_dirty,
                    "lock_digest": file_digest(self.root / "uv.lock"),
                    "nonconforming": bool(self.nonconforming),
                },
                "runner": {
                    "handle": self.operator.handle,
                    "organisation": self.operator.organisation,
                    "affiliated_systems": list(self.operator.affiliated_systems),
                },
                "claim": claim,
                "provider": self.provider,
                "system": system_record,
                "workload": {
                    "id": wl.id,
                    "version": wl.version,
                    "file_digest": workload_digest(self.root, wl.id),
                    "model": {
                        "source": f"{source.hub}:{source.path or source.repo}",
                        "revision": wl.model.revision,
                        "digest": wl.model.digest,
                    },
                    "corpus_digest": wl.prompts.corpus_digest,
                    "prompt_seed": f"0x{job.seed:016x}",
                    "prompt_set_digest": job.prompt_set_digest,
                }
                | self._serving_workload(job),
                "profile": {
                    "prover": spec.profile,
                    "verifier": verifier,
                    "verifier_host": "same_as_prover",
                    "reference_file": job.reference_file,
                    "reference_digest": file_digest(self.root / job.reference_file),
                },
                "machine": job.machine,
                # the host's last self-test from this harness version (§4.6); none: ineligible
                "prompts_from": self.prompts_from,
                "self_test": selftest.saved(Path(job.spec.results_root))
                or {"passed": False, "checks": []},
                "commands": job.commands,
                "commitment": job.commitment_record if system.kind != "reference" else None,
                "proofs": job.proof_records,
                "warnings": job.warnings,
                "identity": self._identity(job, identity.SESSION_CALLS),
                "raw": list(job.raw),
            }
            | self._serving_manifest(job)
            | self._level_manifest(job)
            | self._proved_manifest(job)
            | self._ends_manifest(job)
        )

    def _proved_manifest(self, job: Job) -> dict[str, object]:
        """§3.2: manifest `proved_prompt` of a system with a documented start token."""
        assert job.system is not None
        block = manifest_block(job.system, job.proved_prompt_digest)
        return {} if block is None else {MANIFEST_KEY: block}

    def _ends_manifest(self, job: Job) -> dict[str, object]:
        """§3.1: manifest `end_tokens` of a system whose reply writer ends a reply at them."""
        assert job.system is not None
        block = end_tokens_block(job.system)
        return {} if block is None else {ENDS_KEY: block}

    def _system_record(self, job: Job, card: Path | None = None) -> dict[str, object]:
        """manifest `system` (and a setup record's): the system by digest, its pins, the
        adapter commit and the image."""
        assert job.system is not None
        system = job.system
        if card is None:
            found = job_card(self.root, self.registry, system.name)
            card = found[0] if found else None
        adapter_commit, adapter_dirty = self._adapter_state(job)
        record: dict[str, object] = {
            "name": system.name,
            "system_manifest_digest": file_digest(
                self.root / "systems" / system.name / "system.yaml"
            ),
            "claim_digest": file_digest(card) if card else None,
            "upstream": (
                {"repo": system.upstream.repo, "commit": system.upstream.commit}
                if system.upstream
                else None
            ),
            "adapter_commit": adapter_commit,
            "adapter_dirty": adapter_dirty,
            "image": {
                "ref": job.image,
                "digest_kind": "config" if job.image.startswith("local/") else "manifest",
            },
            "image_inputs": job.image_inputs,
        }
        if job.optional_subcommands:
            record["optional_subcommands"] = list(job.optional_subcommands)
        if job.mutate_reply_digest:
            record["mutate_reply_digest"] = job.mutate_reply_digest
        return record

    def _level_manifest(self, job: Job) -> dict[str, object]:
        """§5.1: a level session's level file by digest and its slot, rung and request
        count, with the beacon round its prompts were drawn from (null for a workload that
        draws from a seed)."""
        lv = self.level
        if lv is None or job.level is None:
            return {}
        beacon = None
        if lv.beacon is not None and job.workload is not None \
                and job.workload.prompts.generator == BEACON_WINDOW:  # fmt: skip
            beacon = {"round": lv.beacon["round"], "seed": f"0x{job.seed:016x}"}
        requests = lv.requests if lv.slot is not None and not lv.probe else len(job.prompts)
        session: dict[str, object] = {"slot": lv.slot, "rung": lv.rung, "requests": requests,
                                      "beacon": beacon}  # fmt: skip
        if lv.probe_prompt is not None:  # §10.4: which of the slot's prompts the probe proved
            session["probe_prompt"] = lv.probe_prompt
        return {"level": dict(job.level), "session": session}

    def _serving_workload(self, job: Job) -> dict[str, object]:
        """§5.2: manifest `workload` fields of a production-serving run (§3.2, §4.5)."""
        if job.serving_entry is None:
            return {}
        batch, batches = _run_shape(job)
        out: dict[str, object] = {"load_point": job.serving_entry.load_point or "matched",
                                  "batch_size_run": batch, "batches_per_session_run": batches,
                                  "prompt_count_run": batch * batches}  # fmt: skip
        if job.prompt_prefix_digest is not None:
            out["prompt_prefix_digest"] = job.prompt_prefix_digest
        return out

    def _serving_manifest(self, job: Job) -> dict[str, object]:
        """SRV-6: the engine as the run's system.yaml pins it and the serving record;
        `serving_model.digest` and `engine.image` are the overhead's join keys."""
        if job.serving_entry is None or job.system is None or job.system.engine is None:
            return {}
        engine = job.system.engine
        interface = job.engine_interface or "vllm serve"
        pinned = {"name": engine.name, "version": engine.version, "image": engine.image}
        seen = {"observed": job.engine_observed} if job.engine_observed is not None else {}
        out: dict[str, object] = {"engine": {**pinned, "interface": interface, **seen}}
        if job.serving_record is not None:
            out["serving_model"] = serving_manifest(job.serving_record)
        return out

    def _pointer(self, path: Path) -> str:
        full = path.resolve() if path.exists() else path.absolute()
        root = self.root.resolve()
        return full.relative_to(root).as_posix() if full.is_relative_to(root) else str(full)

    def _tokens(self, job: Job) -> list[tuple[int, int]]:
        assert job.system is not None
        assert job.workload is not None
        kind = self._coverage(job)
        if job.proofs is None or kind is None:
            return []
        entries = {p.proof_id: p for p in job.proofs.proofs or ()}
        start = 0 if job.start is None else 1  # §3.2: the start token is a proved position
        # §3.1: a reply that ended at a declared end token binds its own tokens alone
        return [
            tokens_per_proof(kind, job.workload.shape, entries[pid].tokens_covered, pid, start,
                             None if job.ends is None else len(entries[pid].claimed_output))
            for pid, _ in job.releases
        ]  # fmt: skip

    def _substituted(self, job: Job) -> bool:
        assert job.system is not None
        return any(
            isinstance(w, ReferenceWorkload) and w.id == job.spec.workload
            and w.precision_substitution is not None
            for w in job.system.workloads
        )  # fmt: skip

    def _coverage(self, job: Job) -> str | None:
        """The token rule: the system's own, or for a reference row the rule of the system it
        serves, the first proving system the workload lists (§4.5)."""
        assert job.system is not None
        assert job.workload is not None
        if job.system.proofs is not None:
            return job.system.proofs.tokens_covered
        for name in job.workload.systems:
            path = self.root / "systems" / name / "system.yaml"
            served = load(path, self.registry) if path.is_file() else None
            if isinstance(served, System) and served.kind != "reference" and served.proofs:
                return served.proofs.tokens_covered
        return None

    def _untimed_commit(self, job: Job, run_json: str) -> dict[str, QuantityTree]:
        """The commit seconds a run gives no value for: a reference row has no commit step
        (§4.5); a session that reused a setup only checked the setup's state in commit
        (iproofs.setups), so a time from its start would leave the setup's own out under the
        same label. Empty for any other run."""
        if _reference(job):
            ref, reason = f"{run_json}#/events", NullReason.NOT_APPLICABLE
        elif self.setup is not None:
            ref, reason = f"{run_json}#/setup", NullReason.SETUP_REUSED
        else:
            return {}
        return {"commit_seconds": measured(None, Unit.S, Scope.COMMIT, ref, reason)}

    def _metrics(self, job: Job, run_json: str) -> dict[str, QuantityTree]:
        assert job.workload is not None
        assert job.reference is not None
        m = scope_seconds(job.events.first(), [ns for _, ns in job.releases], run_json=run_json)
        per_proof = self._tokens(job)
        m |= tokens_metrics(per_proof, run_json)

        def count(v: int) -> QuantityTree:
            return measured(v, Unit.COUNT, None, f"{run_json}#/proofs", None)

        m["requests_count"] = count(_run_shape(job)[0] * _run_shape(job)[1])
        for name, key in (("agreement_positions", "agree"), ("disagreement_positions", "disagree")):
            if job.agreement:  # §7.1, per position over every request
                m[name] = count(sum(int(a[key] or 0) for a in job.agreement.values()))
        m["proofs_count"] = count(len(job.releases))
        if job.verdicts:  # a job that verified (§6.4)
            m["verdicts_accept_count"] = count(sum(v == "accept" for v in job.verdicts.values()))
        bref = f"{run_json}#/proofs"
        m |= self._untimed_commit(job, run_json)
        if not _reference(job):
            sizes = [float(job.proof_bytes[pid]) for pid, _ in job.releases]
            if sizes:
                m["proof_bytes"] = _statistic(sizes, Unit.B, None, bref)
            m["proof_bytes_total"] = measured(sum(sizes), Unit.B, None, bref, None)
        if job.commitment_record is not None:  # Z-2: commit's files as recorded, not io/ now
            for metric, kind in (
                ("verifier_download_bytes", "verifier_files"),
                ("prover_keep_bytes", "prover_files"),
            ):
                recorded = job.commitment_record[kind]
                assert isinstance(recorded, list)
                m[metric] = measured(
                    sum(int(e["bytes"]) for e in recorded),
                    Unit.B,
                    None,
                    f"{run_json}#/proofs",
                    None,
                )
        m |= self._resource_metrics(job, run_json)
        walls = [job.verify_seconds[pid] for pid, _ in job.releases if pid in job.verify_seconds]
        vref = f"{run_json}#/verifier"
        if walls:
            m["verify_seconds"] = _statistic(walls, Unit.S, Scope.VERIFY, vref)
            m["verify_seconds_total"] = measured(sum(walls), Unit.S, Scope.VERIFY, vref, None)
        gpu_q = self._gpu_count(job)  # INV-DERIVE-8, the input of D-GSPT-S
        gpus = int(str(gpu_q["value"])) if gpu_q is not None else 0
        # §3: the workload's asserted inputs, as copied into run.json `inputs`
        inputs = asserted_inputs(job.workload)
        first = (
            {
                "value": sum(per_proof[0]),
                "source": {"kind": "harness", "ref": ""},
            }
            if per_proof
            else None
        )
        m |= derive_repetition(
            m,
            run_json=run_json,
            harness_version=__version__,
            gpus=gpus,
            active_parameters=(
                f"{run_json}#/inputs/active_parameters_per_token",
                inputs["active_parameters_per_token"],
            ),
            weight_bits=(f"{run_json}#/inputs/weight_bits", inputs["weight_bits"]),
            first_proof_tokens=(f"{run_json}#/proofs/0/tokens_covered", first),
            reference=_reference(job),
            gpu_count=None if gpu_q is None else (f"{run_json}#/inputs/gpu_count", gpu_q),
        )
        if self._substituted(job):  # §4.5: every quantity of the row is flagged
            for q in m.values():
                q["quality"] = {**(q.get("quality") or {}), "precision_substituted": True}  # type: ignore[dict-item]
        return m


def _statistic(values: list[float], unit: Unit, scope: Scope | None, ref: str) -> QuantityTree:
    """A measured statistic over proofs of one repetition (§4.2)."""
    mean = statistics.mean(values)
    q = measured(mean, unit, scope, ref, None)
    q["stats"] = {
        "n": len(values),
        "n_failed": 0,
        "mean": mean,
        "stdev": statistics.stdev(values) if len(values) >= 2 else None,
        "min": min(values),
        "max": max(values),
        "median": statistics.median(values),  # §2
    }
    return q


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _shape(job: Job) -> dict[str, int]:
    """The workload's shape as job.json carries it."""
    assert job.workload is not None
    shape = job.workload.shape
    return {
        "prompt_tokens": shape.prompt_tokens,
        "output_tokens": shape.output_tokens,
        "batch_size": shape.batch_size,
        "batches_per_session": shape.batches_per_session,
        "context_window": shape.context_window,
    }


def _boot_id() -> str:
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return "unknown"


def recorded_seed(run_dir: Path, workload: str, version: int) -> int:
    """The prompt seed a run recorded, for replay; its workload must be the same one."""
    manifest = run_dir / "manifest.json"
    if not manifest.is_file():
        raise IProofsError(ErrorKind.CONFIG, f"{run_dir} has no manifest.json to replay")
    run = run_dir / "run.json"
    if not run.is_file() or json.loads(run.read_text()).get("status") != "completed":
        raise IProofsError(ErrorKind.CONFIG, f"{run_dir} did not complete; nothing to replay")
    recorded = json.loads(manifest.read_text())["workload"]
    if (recorded["id"], recorded["version"]) != (workload, version):
        raise IProofsError(
            ErrorKind.CONFIG,
            f"{run_dir} ran {recorded['id']} v{recorded['version']}, not {workload} v{version}",
        )
    return int(recorded["prompt_seed"], 16)


def perturbed_weights(record: PerturbedCommitmentRecord) -> Path | None:
    """The perturbed weights of a stored perturbed commitment in this host's cache, or None
    when they are absent or have another digest (§6.2)."""
    source = record.source_model_digest.removeprefix("sha256:")
    weights = default_cache() / "perturbed" / record.system / source
    return weights if weights.is_dir() and model_digest(weights) == record.model_digest else None


def _completed_run(run_dir: Path) -> dict[str, Any]:
    doc: dict[str, Any] = json.loads((run_dir / "run.json").read_text())
    if doc["status"] != "completed":
        raise IProofsError(
            ErrorKind.CONFIG, f"{run_dir} did not complete; controls need accepted proofs"
        )
    return doc


def draw_seed(
    registry: SchemaRegistry,
    run_dir: Path,
    *,
    control_seed: str | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Path:
    """`iproofs controls RUN_DIR --draw-seed`: the one seed of a run's split suite, drawn
    from `os.urandom` and written to RUN_DIR/controls-seed.json with the time it was drawn
    (§10.5). Written once: refused when the file or controls.json exists. It needs
    only run.json and manifest.json, so it can run on a copy that holds just those two.
    `control_seed` is for tests, which need a known seed; the command never passes one."""
    for name in ("controls.json", SEED_RECORD):
        if (run_dir / name).exists():
            raise IProofsError(ErrorKind.CONFIG, f"{run_dir / name} exists; it is never redrawn")
    run_id = _completed_run(run_dir)["run_id"]
    drawn_at = now().astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    doc = seed_document(run_id, file_digest(run_dir / "manifest.json"),
                        control_seed or new_control_seed(), drawn_at)  # fmt: skip
    errors = registry.errors(SEED_SCHEMA, doc)
    if errors:
        raise IProofsError(ErrorKind.INTERNAL, f"{SEED_RECORD} fails {SEED_SCHEMA}: {errors[0]}")
    write_json(run_dir / SEED_RECORD, doc)
    return run_dir / SEED_RECORD


def read_seed(registry: SchemaRegistry, run_dir: Path) -> tuple[str, str]:
    """(control_seed, sha256 of the file) of RUN_DIR/controls-seed.json, which must be valid
    and drawn for this run: its run id and the digest of this manifest.json (§10.5)."""
    path = run_dir / SEED_RECORD
    if not path.is_file():
        raise IProofsError(
            ErrorKind.CONFIG,
            f"{run_dir} has no {SEED_RECORD}: draw the suite's seed once with "
            f"iproofs controls {run_dir} --draw-seed",
        )
    doc = json.loads(path.read_text())
    errors = registry.errors(SEED_SCHEMA, doc)
    if errors:
        raise IProofsError(ErrorKind.CONFIG, f"{path} fails {SEED_SCHEMA}: {errors[0]}")
    run_id = json.loads((run_dir / "run.json").read_text())["run_id"]
    if (doc["run_id"], doc["run_manifest_digest"]) != (
        run_id,
        file_digest(run_dir / "manifest.json"),
    ):
        raise IProofsError(ErrorKind.CONFIG, f"{path} was not drawn for {run_dir}")
    return str(doc["control_seed"]), file_digest(path)


def _part_host(
    runner: Runner, job: Job, run_machine: Mapping[str, Any], prover_side: bool
) -> dict[str, object]:
    """The host a part ran on (§10.5): its machine record (§4.6, the
    allowlisted fields only) and the lines of every profile check it does not meet, which are
    recorded, not refused. Refused: a prover-side part on a GPU other than the run's, whose
    proves would be another configuration's."""
    env = runner.env
    verifier_only = isinstance(env, VerifierEnvironment)
    shm_bytes = runner.containers.shm_bytes if isinstance(runner.containers, DockerRunner) else None
    record = machine_record(
        env.host(),
        results=job.staging,
        gpu_index=env.gpu(),
        cpus=bound_cpus(env),
        mems=_cpu_list(env.cpus(bound_roles(env)[0])[1]),
        provider=runner.provider,
        verifier_host="separate" if verifier_only else "same_as_prover",
        redact=runner.redact,
        gpu_indices=bound_gpus(env),
        shm_bytes=shm_bytes,
    )
    assert job.reference is not None
    lines: list[str] = []
    if verifier_only:
        found = job.reference.profiles.get("verifier-cpu")
        memory: dict[str, Any] = record.get("memory", {})  # type: ignore[assignment]
        usable = min(memory.get("available_bytes_at_start", 0),
                     memory.get("cgroup_limit_bytes", 2**63))  # fmt: skip
        if isinstance(found, VerifierProfile) and usable < found.host_memory_gib * 1024**3:
            lines.append(f"PC-MEM: {usable} B available or allowed < {found.host_memory_gib} GiB")
    else:
        profile = job.reference.profiles[job.spec.profile]
        if isinstance(profile, ProverProfile):
            nodes = [c.node for c in usable_topology(env.host()).cpus]
            on_node = fewest_on_gpu_nodes(record, nodes)
            lines = [f.line() for f in check_profile(record, profile, numa_node_cpus=on_node)]
        ran_on = (run_machine.get("gpu") or {}).get("model")
        here = (record.get("gpu") or {}).get("model")  # type: ignore[attr-defined]
        if prover_side and ran_on is not None and here != ran_on:
            raise IProofsError(
                ErrorKind.CONFIG,
                f"the run proved on {ran_on!r}; this host's GPU is {here!r}: prover-side "
                "controls prove on the run's GPU (§10.5)",
            )
    return {"machine": record, "nonconforming": lines}


def _stored_job(runner: Runner, run_dir: Path, doc: Mapping[str, Any], *, models: bool) -> Job:
    """A kept session as the job its controls run in (§6.2): its resolved inputs (the weights
    only when `models`), its manifest's records and its kept io (`_kept_io`)."""
    spec = JobSpec(doc["system"], doc["workload"]["id"], doc["workload"]["version"],
                   doc["profile"], doc["repetition"], True, str(run_dir.parent.parent.parent),
                   doc["release"])  # fmt: skip
    job = Job(spec, doc["run_id"], run_dir, log_prefix="controls-")
    runner._resolve_inputs(job, models=models)
    manifest = json.loads((run_dir / "manifest.json").read_text())
    job.image = manifest["system"]["image"]["ref"]
    job.session_identity = identity.of_run(manifest)
    job.level = manifest.get("level")
    job.optional_subcommands = tuple(manifest["system"].get("optional_subcommands", ()))
    job.mutate_reply_digest = manifest["system"].get("mutate_reply_digest")
    job.commitment_record = manifest["commitment"]  # digests rechecked before every verify
    job.proof_records = manifest["proofs"]  # proof digests rechecked before every control
    if not (run_dir / COMMITMENT_STORE).is_dir():
        raise IProofsError(ErrorKind.CONFIG, f"{run_dir} kept no commitment store")
    _kept_io(runner, job, run_dir / "io", manifest)
    job.releases = [(p["proof_id"], p["release_mono_ns"]) for p in doc["proofs"]]
    return job


def controls_for_run(
    runner: Runner,
    run_dir: Path,
    *,
    seed: str | None = None,
    only: Sequence[str] | None = None,
) -> Path:
    """`iproofs controls RUN_DIR`: the control suite against a completed run whose proof bytes
    were kept (`--keep-io`), on the verdicts that count for it (§6.4: a session's come from its
    re-verify). On a verifier host it adds `controls.json` to the run directory (append-only),
    once per run, whole or from parts. With `only` it runs those controls with the seed of the
    run's controls-seed.json (`seed`, if given, must be that one) and writes a part for
    `--merge` (§10.5); the whole suite (C1, C2, C3, P1) runs with `seed` (tests) or a fresh
    one, and is refused once a seed record exists. On a verifier host, P1 verifies the trials
    `p1_prove_for_run` proved on the session's hardware (§6.2); a CPU host proves and verifies
    them in place, for a run outside a level only. A host holding a GPU runs P1's prove trials
    and nothing else (§6.4)."""
    roles = bound_roles(runner.env)
    manifest = json.loads((run_dir / "manifest.json").read_text())
    session = (manifest.get("session") or {}).get("slot") is not None
    if "verifier" not in roles or (session and "prover" in roles):
        raise IProofsError(ErrorKind.CONFIG, "this host proves P1's trials only (iproofs controls "
                           "RUN_DIR --only P1 --prove); a session's controls and P1's verify run "
                           "on verifier-cpu-hosted (§6.4)")  # fmt: skip
    if (run_dir / "controls.json").exists():  # once per run
        raise IProofsError(ErrorKind.CONFIG, f"{run_dir} already has controls.json")
    io = run_dir / "io"
    if not (io / "proofs").is_dir() or not (io / "prove.out.json").is_file():
        raise IProofsError(ErrorKind.CONFIG, f"{run_dir} kept no proofs; rerun with --keep-io")
    doc = _completed_run(run_dir)
    verdicts = RunView.read(run_dir).verdicts()
    if not verdicts:
        raise IProofsError(ErrorKind.CONFIG, f"{run_dir} has no verdicts: verify it first with "
                           "iproofs reverify RUN_DIR (§6.4)")  # fmt: skip
    ids = parse_only(only, CONTROL_IDS) if only is not None else None
    part: dict[str, object] | None = None
    if ids is not None:
        recorded, seed_digest = read_seed(runner.registry, run_dir)
        if seed is not None and seed != recorded:
            raise IProofsError(
                ErrorKind.CONFIG,
                f"--seed {seed} is not the seed {recorded} of {run_dir / SEED_RECORD}",
            )
        seed = recorded
        target = run_dir / part_name(seed, ids)
        if target.exists():
            raise IProofsError(ErrorKind.CONFIG, f"{target} exists; it is never overwritten")
    elif (run_dir / SEED_RECORD).exists():
        raise IProofsError(
            ErrorKind.CONFIG,
            f"{run_dir} has {SEED_RECORD}: its suite runs in parts (--only) and --merge",
        )
    p1 = "P1" in (LEVEL_SUITE if ids is None else ids)
    in_place = p1 and "prover" in roles  # a CPU host proves P1's trials itself
    job = _stored_job(runner, run_dir, doc, models=in_place)
    _p1_ready(runner, job, prove=in_place, kept=None if in_place or not p1 else run_dir)
    if ids is not None:
        host = _part_host(runner, job, manifest.get("machine") or {}, in_place)
        part = {"seed_record_digest": seed_digest, "host": host}
    job.verdicts = verdicts
    progress = None if runner.progress is None else Progress(runner.progress, 1, 1, runner.redact)
    try:
        with (run_dir / "logs/harness.jsonl").open("a") as stream:
            log = JsonlLogger(stream, redactor=runner.redact, mono=runner.clock, on_record=progress)
            return runner._controls(job, log, seed=seed, only=ids, part=part)
    finally:
        for scratch in ("controls-io", VERIFIER_HOME):  # the verifier's home is the job's alone
            shutil.rmtree(run_dir / scratch, ignore_errors=True)


def _p1_ready(runner: Runner, job: Job, *, prove: bool, kept: Path | None) -> None:
    """Refuses, before any call, a P1 that cannot run here, so it never reads as `prover_failed`
    or `not_applicable` (§6.2, §10.5): a prove here (`prove`) of a GPU profile on a host
    without a GPU, or without W' in this host's cache; a verify of trials never proved (`kept`:
    the run's directory)."""
    if not (prove or kept):
        return
    assert job.reference is not None
    profile = job.reference.profiles[job.spec.profile]
    gpu_profile = isinstance(profile, ProverProfile) and profile.gpu is not None
    if prove and gpu_profile and not bound_gpus(runner.env):
        raise IProofsError(ErrorKind.CONFIG, f"P1 proves on a host of {job.spec.profile}: "
                           "give --only P1 --prove --gpu on such a host")  # fmt: skip
    perturbed = runner._no_perturb(job) or runner._perturbed(job)
    if isinstance(perturbed, str):
        return  # P1 does not apply; the suite records why
    if prove and perturbed_weights(perturbed) is None:
        raise IProofsError(ErrorKind.CONFIG, f"P1: the perturbed weights of "
                           f"{perturbed.model_digest} are not in this host's cache; prove P1 "
                           "where they are (§10.5)")  # fmt: skip
    if kept is not None and not (kept / CONTROLS_P1).is_dir():
        raise IProofsError(ErrorKind.CONFIG, f"P1's trials were not proved on the session's "
                           f"hardware: run iproofs controls {kept.name} --only P1 --prove there "
                           "first (§6.2, §6.4)")  # fmt: skip


def p1_prove_for_run(runner: Runner, run_dir: Path) -> Path:
    """`iproofs controls RUN_DIR --only P1 --prove`: P1's prove trials on the session's
    hardware, from its kept commit state, with W' from this host's cache (§6.2), and no verify
    (§6.4). Writes RUN_DIR/controls-p1/ once; `controls_for_run` on a verifier host verifies
    its trials. Refused before any call: a GPU profile without a GPU here, a GPU other than the
    session's, no W' or no W' in this host's cache."""
    if "prover" not in bound_roles(runner.env):
        raise IProofsError(ErrorKind.CONFIG, "a verifier host proves nothing: P1's trials prove "
                           "on a host of the session's profile (§6.2)")  # fmt: skip
    target = run_dir / CONTROLS_P1
    if target.exists():
        raise IProofsError(ErrorKind.CONFIG, f"{target} exists; P1's trials are proved once")
    io = run_dir / "io"
    if not (io / "proofs").is_dir() or not (io / "prove.out.json").is_file():
        raise IProofsError(ErrorKind.CONFIG, f"{run_dir} kept no proofs; rerun with --keep-io")
    doc = _completed_run(run_dir)
    setup = doc.get("setup")
    in_place = isinstance(setup, dict) and setup.get("archive_digest") is None
    if (in_place or is_in_place(io)) and runner.in_place is None:
        raise IProofsError(ErrorKind.CONFIG, f"{run_dir}'s state stayed in place and was deleted "
                           "with its job: P1 proves in that job, with --in-place ROOT (§6.2, "
                           "§10.5)")  # fmt: skip
    job = _stored_job(runner, run_dir, doc, models=True)
    perturbed = runner._no_perturb(job) or runner._perturbed(job)
    if isinstance(perturbed, str):
        raise IProofsError(ErrorKind.CONFIG, f"P1: {perturbed}")
    _p1_ready(runner, job, prove=True, kept=None)
    weights = perturbed_weights(perturbed)
    assert weights is not None  # _p1_ready
    manifest = json.loads((run_dir / "manifest.json").read_text())
    host = _part_host(runner, job, manifest.get("machine") or {}, True)
    staging = run_dir / f".{CONTROLS_P1}-staging"
    shutil.rmtree(staging, ignore_errors=True)
    progress = None if runner.progress is None else Progress(runner.progress, 1, 1, runner.redact)
    try:
        with (run_dir / "logs/harness.jsonl").open("a") as stream:
            log = JsonlLogger(stream, redactor=runner.redact, mono=runner.clock, on_record=progress)
            runner.p1_prove(job, perturbed, weights, staging, host, log)
        staging.rename(target)
    finally:
        for scratch in ("controls-io", VERIFIER_HOME):  # the verifier's home is the job's alone
            shutil.rmtree(run_dir / scratch, ignore_errors=True)
    return target


def _kept_io(runner: Runner, job: Job, io: Path, manifest: Mapping[str, Any]) -> None:
    """A kept run's prompts and its commit and prove outputs, read back from io/, which its
    prove could write: the prompts must have the manifest's digest, and the commitment is the
    manifest's, never one io/commit.out.json names (AGENTS.md rule 6)."""
    prompts = io / "prompts.jsonl"
    digest = manifest["workload"].get("prompt_set_digest")
    if prompts.is_symlink() or not prompts.is_file() or file_digest(prompts) != digest:
        raise IProofsError(ErrorKind.INTEGRITY, f"{prompts} does not have the manifest's prompt "
                           f"set digest {digest}")  # fmt: skip
    job.prompts = [json.loads(line) for line in prompts.read_text().splitlines()]
    job.start = recorded_start(manifest)  # §3.2: as the run proved them, not as system.yaml is
    job.ends = recorded_ends(manifest)  # §3.1: likewise
    for name, attr in (("commit", "commit"), ("prove", "proofs")):
        out = load(io / f"{name}.out.json", runner.registry)
        assert isinstance(out, AdapterOut)
        setattr(job, attr, out)
    recorded = (manifest.get("commitment") or {}).get("commitment_id")
    if job.commit is not None and job.commit.commitment_id != recorded:
        found = job.commit.commitment_id
        raise IProofsError(ErrorKind.INTEGRITY, f"io/commit.out.json names commitment {found}; "
                           f"the manifest records {recorded}")  # fmt: skip


def _reverify_job(
    runner: Runner,
    spec: JobSpec,
    doc: Mapping[str, Any],
    manifest: Mapping[str, Any],
    staging: Path,
) -> Job:
    """The stored run as a job a verify can run in (§6.4): its records, never its weights."""
    io = staging / "io"
    job = Job(spec, doc["run_id"], staging, log_prefix="reverify-")
    runner._resolve_inputs(job, models=False)
    assert job.workload is not None
    job.image = manifest["system"]["image"]["ref"]
    job.level = manifest["level"]
    job.optional_subcommands = tuple(manifest["system"].get("optional_subcommands", ()))
    job.commitment_record = manifest["commitment"]  # digests rechecked before every verify
    job.proof_records = manifest["proofs"]  # proof digests rechecked before every verify
    _kept_io(runner, job, io, manifest)
    # §6.4 (b): the weights were never fetched here; the trace is matched against the paths
    # they would have, and their absence is recorded
    job.models = default_cache() / "models" / job.workload.model.digest.removeprefix("sha256:")
    job.model_paths = model_paths(job.workload, job.models)
    return job


def reverify_part_name(ids: Sequence[str]) -> str:
    return "reverify-part-" + "-".join(ids)


def reverify_run(  # noqa: PLR0912, PLR0915 (one refusal per missing record)
    runner: Runner, run_dir: Path, only: Sequence[str] | None = None, *, again: bool = False
) -> Path:
    """`iproofs reverify RUN_DIR` (§6.4): the verify of a counted session, which never verifies
    in its own job. Every proof of a completed run whose proof bytes were kept, verified on
    verifier-cpu-hosted (no GPU), each call under the file-open trace, the weights never fetched
    on this host. Writes `reverify/` once: the traces (`reverify/verify-trace/`), the verdicts
    (`reverify/verifier/`) and `reverify.json`, which names the run by id and manifest digest,
    the profile, its identity (§11.1), the image and this host's machine record (each proof row
    names it too). Its verdicts are the session's (`RunView.verdicts`). With `only`, those
    proofs alone, into `reverify-part-<ids>/` laid out the same way, for `merge_reverify` (one
    job per proof). With `again`, a later re-verify of a run that has one, which a §11.3 row
    forces (another verifier build or environment): into the next `reverify-<k>/`, whose
    verdicts and times then count for the run (`RunView`); the earlier record stays."""
    if again and only is not None:
        raise IProofsError(ErrorKind.CONFIG, "a later re-verify verifies every proof")
    if again and not (run_dir / REVERIFY_DIR).exists():
        raise IProofsError(ErrorKind.CONFIG, f"{run_dir} has no re-verify to follow")
    # where the records end up (a part's are merged into reverify/), and where they are written
    made = next_reverify_dir(run_dir) if again else REVERIFY_DIR
    target = run_dir / (made if only is None else reverify_part_name(only))
    if target.exists():
        raise IProofsError(ErrorKind.CONFIG, f"{target} exists; a run is re-verified once, and "
                           "again only when a §11.3 row forces it (--again)")  # fmt: skip
    if not isinstance(runner.env, VerifierEnvironment):
        raise IProofsError(ErrorKind.CONFIG, "a re-verify runs on a verifier host with no GPU")
    io = run_dir / "io"
    if not (io / "proofs").is_dir() or not (io / "prove.out.json").is_file():
        raise IProofsError(ErrorKind.CONFIG, f"{run_dir} kept no proofs; rerun with --keep-io")
    if not (run_dir / COMMITMENT_STORE).is_dir():
        raise IProofsError(ErrorKind.CONFIG, f"{run_dir} kept no commitment store")
    doc = _completed_run(run_dir)
    manifest = json.loads((run_dir / "manifest.json").read_text())
    if not manifest.get("level"):
        raise IProofsError(ErrorKind.CONFIG, f"{run_dir} is not a level session (§6.4)")
    spec = JobSpec(doc["system"], doc["workload"]["id"], doc["workload"]["version"],
                   doc["profile"], doc["repetition"], True, str(run_dir.parent.parent.parent),
                   doc["release"])  # fmt: skip
    staging = run_dir / ".reverify-staging"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir()
    (staging / "io").symlink_to(io.resolve(), target_is_directory=True)
    (staging / COMMITMENT_STORE).symlink_to((run_dir / COMMITMENT_STORE).resolve(),
                                            target_is_directory=True)  # fmt: skip
    for sub in ("logs", "verifier", "verify"):
        (staging / sub).mkdir()
    try:
        job = _reverify_job(runner, spec, doc, manifest, staging)
        runner._require_limits(job, ("verify",))
        assert job.proofs is not None
        entries = {e.proof_id: e for e in job.proofs.proofs or ()}
        rows: list[dict[str, object]] = []
        known = [str(p["proof_id"]) for p in doc["proofs"]]
        unknown = sorted(set(only or ()) - set(known))
        if unknown:
            raise IProofsError(ErrorKind.CONFIG, f"{run_dir} has no proof {', '.join(unknown)}")
        host = _part_host(runner, job, manifest.get("machine") or {}, False)
        for p in doc["proofs"]:
            pid = str(p["proof_id"])
            if only is not None and pid not in only:
                continue
            if runner.progress is not None:  # one line per call: a stopped job says how far
                print(f"reverify {pid}: verify started", file=runner.progress, flush=True)
            seconds, verdict = runner._verify_one(job, pid, entries[pid], traced=True)
            if runner.progress is not None:
                print(f"reverify {pid}: {verdict} in {seconds:.0f} s", file=runner.progress,
                      flush=True)  # fmt: skip
            proof = next(r for r in manifest["proofs"] if r.get("proof_id") == pid)
            rows.append({"proof_id": pid, "verdict": verdict, "seconds": seconds,
                         "proof_digest": proof.get("digest"), "host": host,
                         "trace": f"{made}/{VERIFY_TRACE}/{pid}.json"})  # fmt: skip
        commit, dirty = git_state(runner.root)
        record = {"schema": "reverify/1", "run_id": doc["run_id"],
                  "run_manifest_digest": file_digest(run_dir / "manifest.json"),
                  "profile": VERIFIER_PROFILE,
                  "image": manifest["system"]["image"], "harness": {"git_commit": commit,
                  "git_dirty": dirty}, "host": host, "proofs": rows,
                  "identity": {"session": identity.of_run(manifest),
                               "verifier": runner._base(job)}}  # fmt: skip
        if job.verifier_setups:  # §6.4: the verifier's one-time work, outside each verify time
            record["verifier_setups"] = job.verifier_setups
        if job.raw:  # §4.3: under reverify/raw/
            record["raw"] = job.raw
        errors = runner.registry.errors("reverify/1", record)
        if errors:
            raise IProofsError(ErrorKind.INTERNAL, f"reverify.json fails reverify/1: {errors[0]}")
        out_dir = staging / "out"
        out_dir.mkdir()
        shutil.move(str(staging / VERIFY_TRACE), str(out_dir / VERIFY_TRACE))
        shutil.move(str(staging / "verifier"), str(out_dir / "verifier"))
        if job.raw:
            shutil.move(str(staging / RAW_DIR), str(out_dir / RAW_DIR))
        write_json(out_dir / REVERIFY_FILE, record)
        out_dir.rename(target)
    except BaseException:
        raise  # the staging dir stays for the job's logs; a new re-verify starts afresh
    shutil.rmtree(staging, ignore_errors=True)
    return target / REVERIFY_FILE


def merge_reverify(registry: SchemaRegistry, run_dir: Path, parts: Sequence[Path]) -> Path:
    """`iproofs reverify RUN_DIR --merge PART...` (§6.4): `reverify/` from the parts of one
    re-verify split by proof. Every part names this run (its run id and manifest digest) and
    the same identity: the session and the base whose verifier build ran (§11.1; a part made
    before STANDARD.md, the same image). The harness and image ref are recorded, never compared
    (§11.2). Their proofs are disjoint and together every proof of the run, each with the
    sha256 the manifest records. Rows keep the host that verified them; the record's own host
    is the first part's. Written once."""
    target = run_dir / REVERIFY_DIR
    if target.exists():
        raise IProofsError(ErrorKind.CONFIG, f"{target} exists; a run is re-verified once")
    run = json.loads((run_dir / "run.json").read_text())
    manifest = json.loads((run_dir / "manifest.json").read_text())
    digest = file_digest(run_dir / "manifest.json")
    recorded = {str(p["proof_id"]): p.get("digest") for p in manifest["proofs"]}
    docs = []
    for part in parts:
        doc = json.loads((part / REVERIFY_FILE).read_text())
        errors = registry.errors("reverify/1", doc)
        if errors:
            raise IProofsError(ErrorKind.CONFIG, f"{part} fails reverify/1: {errors[0]}")
        if (doc["run_id"], doc["run_manifest_digest"]) != (run["run_id"], digest):
            raise IProofsError(ErrorKind.CONFIG, f"{part} was not made against {run_dir}")
        docs.append(doc)
    made = [d.get("identity") or d["image"]["ref"] for d in docs]
    if any(m != made[0] for m in made):
        raise IProofsError(ErrorKind.CONFIG, "the parts differ in identity")
    rows = [r for d in docs for r in d["proofs"]]
    ids = [str(r["proof_id"]) for r in rows]
    if len(set(ids)) != len(ids) or sorted(ids) != sorted(recorded):
        raise IProofsError(ErrorKind.CONFIG, f"the parts cover {sorted(ids)}, not the run's "
                           f"proofs {sorted(recorded)} once each")  # fmt: skip
    if any(r["proof_digest"] != recorded[str(r["proof_id"])] for r in rows):
        raise IProofsError(ErrorKind.CONFIG, "a part verified other bytes than the manifest's")
    order = {pid: i for i, pid in enumerate(str(p["proof_id"]) for p in run["proofs"])}
    rows.sort(key=lambda r: order.get(str(r["proof_id"]), len(order)))
    merged = {**docs[0], "proofs": rows}
    staging = run_dir / ".reverify-merge"
    shutil.rmtree(staging, ignore_errors=True)
    for sub in (VERIFY_TRACE, "verifier"):
        (staging / sub).mkdir(parents=True)
        for part in parts:
            for f in sorted((part / sub).glob("*.json")):
                shutil.copyfile(f, staging / sub / f.name)
    _merge_raw(merged, docs, parts, staging)
    errors = registry.errors("reverify/1", merged)
    if errors:
        raise IProofsError(
            ErrorKind.INTERNAL, f"merged reverify.json fails reverify/1: {errors[0]}"
        )
    write_json(staging / REVERIFY_FILE, merged)
    staging.rename(target)
    return target / REVERIFY_FILE


def _merge_raw(merged: dict[str, Any], docs: Sequence[Mapping[str, Any]], parts: Sequence[Path],
               staging: Path) -> None:  # fmt: skip
    """The parts' raw output (§4.3) in the merged re-verify: their entries in part order, their
    files under one raw/. Each part's verify io dirs are its own proofs': no two share a path."""
    merged.pop("raw", None)
    if raw := [r for d in docs for r in d.get("raw", ())]:
        merged["raw"] = raw
    for part in parts:
        if (part / RAW_DIR).is_dir():
            shutil.copytree(part / RAW_DIR, staging / RAW_DIR, dirs_exist_ok=True)


def merge_controls(registry: SchemaRegistry, run_dir: Path, parts: Sequence[Path]) -> Path:
    """`iproofs controls RUN_DIR --merge PART...`: the `controls.json` of a suite run in parts
    (§10.5). RUN_DIR needs run.json, manifest.json and the controls-seed.json
    the parts ran with. Every part must be valid `controls-part/1` and made against this run
    (its run id, the digest of its manifest.json and of its seed record); `merge_parts` checks
    the rest. The document is checked against `controls/1` and written once, never over an
    existing one."""
    target = run_dir / "controls.json"
    if target.exists():
        raise IProofsError(ErrorKind.CONFIG, f"{target} exists; it is never overwritten")
    run_id = json.loads((run_dir / "run.json").read_text())["run_id"]
    manifest = file_digest(run_dir / "manifest.json")
    seed, seed_digest = read_seed(registry, run_dir)
    docs: dict[str, dict[str, object]] = {}
    for path in parts:
        if str(path) in docs:
            raise IProofsError(ErrorKind.CONFIG, f"{path} is given twice")
        doc = json.loads(path.read_text())
        errors = registry.errors("controls-part/1", doc)
        if errors:
            raise IProofsError(ErrorKind.CONFIG, f"{path} fails controls-part/1: {errors[0]}")
        made_for = (doc["run_id"], doc["run_manifest_digest"])
        if made_for != (run_id, manifest):
            raise IProofsError(ErrorKind.CONFIG, f"{path} was not made against {run_dir}")
        if (doc["control_seed"], doc["seed_record_digest"]) != (seed, seed_digest):
            raise IProofsError(ErrorKind.CONFIG, f"{path} did not run with {run_dir / SEED_RECORD}")
        docs[str(path)] = doc
    merged = merge_parts(docs)
    if raw := [r for doc in docs.values() for r in doc.get("raw", ())]:  # type: ignore[attr-defined]
        merged["raw"] = by_path(raw)
    errors = registry.errors("controls/1", merged)
    if errors:
        message = f"merged controls.json fails controls/1: {errors[0]}"
        raise IProofsError(ErrorKind.INTERNAL, message)
    write_json(target, merged)
    return target


def perturbed_made(record: PerturbedCommitmentRecord) -> dict[str, object]:
    """What ROOT/perturbed/made.json names: the perturbed commitment, by W''s digest and its
    commitment id."""
    return {"model_digest": record.model_digest,
            "commitment_id": str(record.commitment["commitment_id"])}  # fmt: skip


def perturbed_dir(results_root: Path, release: str, system: str, workload: str) -> Path:
    """Where a workload's perturbed commitment lives (§6.2)."""
    return results_root / release / system / "_controls" / workload


def failed_perturbed_dir(out: Path) -> Path:
    """Where a failed or stopped `--prepare-perturbed` keeps its evidence, beside `_controls/`
    and never in it, so no controls job reads it as a perturbed commitment."""
    return out.parent.parent / "_controls-failed" / out.name


def _stage(runner: Runner, what: str) -> None:
    """One progress line per stage of a long control step, with its UTC time: a stopped job's
    log says where its time went."""
    if runner.progress is not None:
        now = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
        print(f"{now} prepare-perturbed: {runner.redact(what)}", file=runner.progress, flush=True)


@contextlib.contextmanager
def _evidence_on_failure(runner: Runner, job: Job, dest: Path) -> Iterator[None]:
    """On any failure or stop (the job budget's SIGTERM, cli.main) the step's raw upstream
    output and the adapter's captured stdout and stderr, each redacted and bounded, are copied
    to `dest` before the staging folder is deleted (AGENTS.md rule 5). Nothing of W' or of the
    prover's state is copied."""
    try:
        yield
    except BaseException:
        with contextlib.suppress(OSError):
            shutil.rmtree(dest, ignore_errors=True)
            (dest / "logs").mkdir(parents=True)
            raw = job.raw_dir or job.staging / RAW_DIR
            if real_dir(raw):
                shutil.copytree(raw, dest / RAW_DIR, symlinks=True)
            for name, capture in sorted(job.logs.items()):
                if capture.total:
                    (dest / "logs" / name).write_text(runner.redact(capture.text()))
            print(f"prepare-perturbed: evidence kept in {dest}", file=sys.stderr, flush=True)
        raise


def _make_perturbed(runner: Runner, job: Job, cache: Path, change: str, out: Path) -> None:
    """The body of `prepare_perturbed` in its staging folder: W', its setup and commit as C3,
    and the record written to `out`."""
    spec = job.spec
    (job.staging / "logs").mkdir()
    (job.staging / "io").mkdir()
    if runner.in_place is not None:  # §10.5: W''s state stays here for P1, never moved
        link_state(job.staging / "io", runner._new_state(IN_PLACE_PERTURBED))
    runner._resolve_inputs(job)
    runner._image(job)
    runner._info(job)
    assert job.models is not None
    assert job.workload is not None
    _stage(runner, "W's digest")
    source = model_digest(job.models)
    # one system's W' never replaces another's made from the same weights
    weights = cache / "perturbed" / spec.system / source.removeprefix("sha256:")
    shutil.rmtree(weights, ignore_errors=True)
    _stage(runner, "perturb")
    perturbation = runner._perturb(job, change, weights)
    _stage(
        runner,
        f"perturb done, digest_w {perturbation.get('digest_w')} (the "
        "session's converted_digest must match it, §6.2); W''s digest",
    )
    control = {"id": "C3", "perturbation": perturbation}
    made = model_digest(weights)  # W' as made, before any container is given it
    assert job.system is not None
    if job.system.w_prime is not None and made != job.system.w_prime:
        raise IProofsError(ErrorKind.INTEGRITY, f"perturb made W' {made}; system.yaml "
                           f"records {job.system.w_prime} (§6.2)", step="perturb")  # fmt: skip
    job.models = weights
    _stage(runner, f"W' {made}; setup")
    runner._setup(job, control)
    _stage(runner, "commit")
    runner._commit(job, control)
    record: dict[str, Any] = {
        "schema": "perturbed-commitment/1",
        "release": spec.release,
        "system": spec.system,
        "workload": {"id": job.workload.id, "version": job.workload.version},
        "source_model_digest": source,
        "model_digest": made,
        "perturbation": perturbation,
        "commitment": job.commitment_record,
        "image": job.image,
        "harness_version": __version__,
        "change": change,
    }
    if job.raw:  # §4.3: perturb's, setup's and commit's raw output, beside the record
        record["raw"] = job.raw
    errors = runner.registry.errors("perturbed-commitment/1", record)
    if errors:
        raise IProofsError(ErrorKind.INTERNAL, "perturbed.json: " + "; ".join(errors))
    out.mkdir(parents=True)
    verifier = STORE_SIDES["verifier_files"]
    shutil.copytree(job.staging / COMMITMENT_STORE / verifier,
                    out / COMMITMENT_STORE / verifier)  # fmt: skip
    if job.raw:
        shutil.copytree(job.staging / RAW_DIR, out / RAW_DIR)
    write_json(out / "perturbed.json", record)
    if runner.in_place is not None:
        assert job.commitment_record is not None
        write_made(runner.in_place, IN_PLACE_PERTURBED,
                   {"model_digest": made,
                    "commitment_id": str(job.commitment_record["commitment_id"])})  # fmt: skip


def prepare_perturbed(runner: Runner, spec: JobSpec, cache: Path, change: str) -> Path:
    """`iproofs controls --prepare-perturbed WORKLOAD --level ID` (§6.2): W' from the adapter's
    own `perturb` subcommand with the level's model change (`systems.<id>.model_change`) into
    `<cache>/perturbed/<system>/<model digest>/`, refused when its `info` does not list it; the
    setup and commit of W' run as control C3 with that perturbation in their job, and the commit
    record and its verifier files are stored under
    `results/<release>/<system>/_controls/<workload>/`. Once per workload per release; W' stays
    in the cache on this host. Refused: a W' whose digest is not the one `system.yaml` `w_prime`
    records, when it records one. The record keeps the prover files' digests, not their bytes:
    C3 verifies with W''s verifier files and P1 proves with the session's own commitment, so
    nothing reads them, and a prover key can run to gigabytes (DeepProve's, about 8.5 GiB),
    which git never holds (§12)."""
    import tempfile  # noqa: PLC0415

    out = perturbed_dir(Path(spec.results_root), spec.release, spec.system, spec.workload)
    if (out / "perturbed.json").exists():
        raise IProofsError(ErrorKind.CONFIG, f"{out} already holds a perturbed commitment")
    with tempfile.TemporaryDirectory() as tmp:
        job = Job(spec, f"perturbed-{spec.workload}", Path(tmp))
        # a failed or stopped step keeps its evidence where the job uploads it (AGENTS.md rule 5)
        with _evidence_on_failure(runner, job, failed_perturbed_dir(out)):
            _make_perturbed(runner, job, cache, change, out)
    return out / "perturbed.json"


DECLARABLE = {"config": ErrorKind.CONFIG, "resource": ErrorKind.RESOURCE}


def _declared_failure(io: Path, job: Job) -> tuple[ErrorKind, str, list[str]] | None:
    """§5.1: a reference adapter that exits non-zero may declare
    why in `/io/failure.json` {kind, message, evidence}: `config` (an engine environment
    variable the image does not set, a GPU count other than the tensor-parallel size,
    §4.5) or `resource` (the engine's KV cache below the matched load, with the engine's own
    line as evidence, SRV-6). Anything else, or a proving system, stays an `adapter` failure."""
    path = io / "failure.json"
    if not _reference(job) or not os.path.lexists(path):
        return None
    try:
        doc = json.loads(read_untrusted(path, io, "/io/failure.json", "", MAX_FAILURE_BYTES))
    except (IProofsError, ValueError):  # a link, fifo or oversized file declares nothing
        return None
    kind = DECLARABLE.get(str(doc.get("kind"))) if isinstance(doc, dict) else None
    if kind is None:
        return None
    evidence = doc.get("evidence")
    lines = [str(x)[:1000] for x in evidence[:20]] if isinstance(evidence, list) else []
    return kind, str(doc.get("message", ""))[:1000], lines


def profile_gpu_count(profile: object, name: str) -> int | None:
    """INV-DERIVE-8: the GPUs a configuration on `profile` holds, `gpu.count`; None for
    a CPU-only test profile (`gpu: null`). A GPU profile without a positive count is `config`
    (the schema requires one; this holds for every profile class)."""
    gpu = getattr(profile, "gpu", None)
    if gpu is None:
        return None
    count = getattr(gpu, "count", None)
    if not isinstance(count, int) or count < 1:
        raise IProofsError(ErrorKind.CONFIG, f"profile {name} has GPU count {count!r}, not >= 1")
    return count


def _prompts_file(job: Job) -> str:
    """A prove job's `prompts_file`: the proved prompts of a system with a documented start
    token (§3.2), else the prompt set."""
    return f"/io/{PROVED_PROMPTS}" if job.start is not None else "/io/prompts.jsonl"


def _run_shape(job: Job) -> tuple[int, int]:
    """(batch size, batches): the workload's shape, or a production-serving run's (§4.5)."""
    assert job.workload is not None
    if job.run_shape is not None:
        return job.run_shape
    return job.workload.shape.batch_size, job.workload.shape.batches_per_session


def _serve(job: Job) -> bool:
    return (
        job.system is not None
        and job.system.kind == "reference"
        and (job.system.reference_role == "serve")
    )


def _serving_fields(job: Job) -> dict[str, object]:
    """job.json's load point and GPU count for a production-serving prove (§5.2)."""
    entry = job.serving_entry
    if entry is None:
        return {}
    gpus = {"gpus": entry.gpus} if entry.gpus is not None else {}
    return {"load_point": entry.load_point or "matched", **gpus, **(job.ladder or {})}


def _engine_args(job: Job) -> tuple[str, ...]:
    """The job's `engine_args` in system.yaml at the run's commit (§4.5): the serving
    entry's, else the workload's first reference entry."""
    assert job.system is not None
    if job.serving_entry is not None:
        return job.serving_entry.engine_args
    return next(
        (w.engine_args for w in job.system.workloads
         if isinstance(w, ReferenceWorkload) and w.id == job.spec.workload),
        (),
    )  # fmt: skip


def _json_object(line: str) -> dict[str, object] | None:
    """A kept command-log line as a JSON object; None for a line that is not one."""
    try:
        doc = json.loads(line)
    except ValueError:
        return None
    return doc if isinstance(doc, dict) else None


def _json_file(path: Path) -> dict[str, Any]:
    doc: dict[str, Any] = json.loads(path.read_text())
    return doc


def by_path(raw: Sequence[Mapping[str, object]]) -> list[Mapping[str, object]]:
    """Raw entries in path order: one suite's are the same list run whole or in parts."""
    return sorted(raw, key=lambda r: str(r["path"]))


def raw_names(lines: Sequence[str], step: str) -> list[str]:
    """The calls the command-log lines of one adapter call name under /io/raw (`raw`), each
    once (§4.3)."""
    names = [str(doc["raw"]) for doc in map(_json_object, lines) if doc and "raw" in doc]
    bad = [n for n in names if not RAW_NAME.fullmatch(n)]
    if bad or len(set(names)) != len(names):
        raise IProofsError(ErrorKind.ADAPTER, f"{step}: command-log `raw` names "
                           f"{sorted(bad) or 'a call twice'}: each names one call once, "
                           f"[A-Za-z0-9_.-]", step=step)  # fmt: skip
    return names


def store_raw(src: Path, dst: Path, redact: Callable[[str], str], step: str) -> tuple[int, str]:
    """An adapter's raw output file moved to `dst` whole, redacted line by line, never cut
    (§4.3, AGENTS.md rule 7). Returns the size and sha256 of the bytes as written upstream.
    Read without following a link, as every adapter-written file (`read_untrusted`)."""
    try:
        fd = os.open(src, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as e:
        raise IProofsError(ErrorKind.ADAPTER, f"/io/raw/{src.name} is not a regular file",
                           step=step) from e  # fmt: skip
    h, size = hashlib.sha256(), 0
    with os.fdopen(fd, "rb") as f, dst.open("wb") as out:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise IProofsError(ErrorKind.ADAPTER, f"/io/raw/{src.name} is not a regular file",
                               step=step)  # fmt: skip
        for line in f:
            h.update(line)
            size += len(line)
            text = line.decode("utf-8", "surrogateescape")
            out.write(redact(text).encode("utf-8", "surrogateescape"))
    src.unlink()
    return size, "sha256:" + h.hexdigest()


def _command_lines(io: Path, step: str = "prove") -> list[str]:
    """The lines of /io/commands.jsonl (§5.2), none when it is absent; a link,
    fifo or file over the cap is the adapter's error."""
    path = io / "commands.jsonl"
    if not os.path.lexists(path):
        return []
    data = read_untrusted(path, io, "/io/commands.jsonl", step, MAX_COMMANDS_BYTES)
    return data.decode(errors="replace").splitlines()


def _report_digest(io: Path, report: str) -> str:
    """The digest of a prove's binding report, read once under the report cap."""
    data = read_untrusted(IoDirs(io).host(report, "prove"), io, report, "prove", MAX_REPORT_BYTES)
    return "sha256:" + hashlib.sha256(data).hexdigest()


def engine_interface(io: Path) -> str | None:
    """§4.5: the interface the adapter built the engine in, from its recorded command:
    `vllm serve` for the OpenAI-compatible server, `LLM class` for the Python class."""
    for line in _command_lines(io):
        try:
            argv = json.loads(line).get("argv")
        except (ValueError, AttributeError):
            continue
        if isinstance(argv, list) and argv[:2] == ["vllm", "serve"]:
            return "vllm serve"
        if isinstance(argv, list) and argv[:1] == ["vllm.LLM"]:
            return "LLM class"
    return None


OBSERVED_KEYS = ("version", "build_commit", "max_num_batched_tokens")


def engine_observed(io: Path) -> dict[str, object] | None:
    """INV-DERIVE-2 (e): the engine the adapter saw run, from its recorded command
    (`engine_observed`: installed version, the image ENV's build commit, and the batched-token
    limit the engine logged); None when the adapter recorded none."""
    for line in _command_lines(io):
        try:
            seen = json.loads(line).get("engine_observed")
        except (ValueError, AttributeError):
            continue
        if isinstance(seen, dict):
            out = {k: seen.get(k) for k in OBSERVED_KEYS}
            ok = (all(isinstance(out[k], str | None) for k in OBSERVED_KEYS[:2])
                  and isinstance(out["max_num_batched_tokens"], int | None))  # fmt: skip
            return out if ok else None
    return None


def engine_command_problem(io: Path, args: Sequence[str], *, required: bool) -> str | None:
    """§4.5: the engine command a reference adapter records in /io/commands.jsonl
    (§5.2) ends with the job's `engine_args`, verbatim, as system.yaml at the
    run's commit lists them. The adapter reads its options from the system.yaml baked into its
    image, so an image built from another system.yaml would otherwise serve one configuration
    under another's manifest. None when it does, or when there is nothing to compare: no
    `engine_args`, or no engine command and not `required` (a step that failed before the
    engine started). Ported from branch ref-serve-gguf, commit 4cdc33f."""
    if not args:
        return None
    recorded: list[list[str]] = []
    for line in _command_lines(io):
        try:
            doc = json.loads(line)
        except ValueError:
            continue
        argv = doc.get("argv") if isinstance(doc, dict) else None
        if isinstance(argv, list) and all(isinstance(a, str) for a in argv):
            recorded.append(argv)
    if not recorded:
        return (
            f"no engine command in /io/commands.jsonl to check against system.yaml's "
            f"engine_args {list(args)}"
            if required
            else None
        )
    if any(argv[-len(args) :] == list(args) for argv in recorded if len(argv) >= len(args)):
        return None
    return (
        f"the engine command line does not end with system.yaml's engine_args {list(args)} "
        f"(the image's system.yaml differs from the run's commit); recorded: {recorded[-1]}"
    )


def _reference(job: Job) -> bool:
    return job.system is not None and job.system.kind == "reference"


def _recompute(job: Job) -> bool:
    return _reference(job) and job.system is not None and job.system.reference_role == "recompute"


def agreement(
    argmax: Sequence[int], claimed: Sequence[int], proof_id: str
) -> dict[str, int | None]:
    """§7.1: each claimed position against the teacher-forced argmax at that
    position; positions after a disagreement are still compared."""
    if len(argmax) != len(claimed):
        raise IProofsError(
            ErrorKind.ADAPTER,
            f"{proof_id}: {len(argmax)} argmax positions for {len(claimed)} claimed tokens",
            step="prove",
        )
    differ = [i for i, (a, c) in enumerate(zip(argmax, claimed, strict=True)) if a != c]
    return {"agree": len(claimed) - len(differ), "disagree": len(differ),
            "first_disagreement": differ[0] if differ else None}  # fmt: skip


def recorded_claims(run_dir: Path) -> list[list[int]]:
    """The claimed outputs of a completed run, by request index (§7.1)."""
    doc = json.loads((run_dir / "run.json").read_text())
    proofs = doc.get("proofs", [])
    replies = read_replies(run_dir, doc)  # from the entries, or the replies file by digest
    claims = {p.get("request_index"): replies.get(str(p.get("proof_id"))) for p in proofs}
    if not proofs or None in claims.values() or set(claims) != set(range(len(claims))):
        raise IProofsError(ErrorKind.CONFIG, f"{run_dir}: no claimed outputs in the source run")
    return [list(claims[i] or ()) for i in range(len(claims))]


def _cpu_list(spec: str) -> list[int]:
    """`0-3,8` -> [0, 1, 2, 3, 8] (a docker cpuset string)."""
    out: list[int] = []
    for part in filter(None, spec.split(",")):
        low, _, high = part.partition("-")
        out += range(int(low), int(high or low) + 1)
    return out


def _has_key(doc: object, key: str) -> bool:
    if isinstance(doc, dict):
        return key in doc or any(_has_key(v, key) for v in doc.values())
    return isinstance(doc, list) and any(_has_key(v, key) for v in doc)


def _max_anon(before: StepResources | None, now: StepResources) -> StepResources:
    """The verify readings with the largest anon peak of the calls so far (§4.6)."""
    if before is None or before.host_memory_peak_anon is None:
        return now
    if (
        now.host_memory_peak_anon is None
        or now.host_memory_peak_anon < before.host_memory_peak_anon
    ):
        return before
    return now


def _state_to(line: str) -> str | None:
    """The `to` state of one harness.jsonl line; None for a line the crash cut short."""
    try:
        record = json.loads(line)
    except ValueError:
        return None
    to = record.get("to") if isinstance(record, dict) else None
    return to if isinstance(to, str) else None


def _fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists, owned by another user
    return True


FETCH_BACKOFF_S = (2.0, 8.0, 32.0)
FETCH_ATTEMPTS = 3


def retry_fetch[T](
    op: Callable[[], T],
    what: str,
    *,
    log: JsonlLogger | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """§5.1: only fetches retry, up to 3 attempts, outside every timed scope.

    The wait before attempt n + 1 is FETCH_BACKOFF_S[n - 1]; with three attempts the waits are
    2 s and 8 s. Errors of any other kind are raised at once.
    """
    for attempt in range(1, FETCH_ATTEMPTS + 1):
        try:
            return op()
        except IProofsError as e:
            if e.kind is not ErrorKind.FETCH:
                raise
            if attempt == FETCH_ATTEMPTS:
                if log:
                    log.log(Event.FETCH_FAILED, what=what, attempts=attempt)
                raise
            backoff = FETCH_BACKOFF_S[attempt - 1]
            if log:
                log.log(Event.FETCH_ATTEMPT, what=what, attempt=attempt, backoff_s=backoff)
            sleep(backoff)
    raise AssertionError("unreachable")
