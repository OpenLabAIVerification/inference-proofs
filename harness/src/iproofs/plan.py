"""Plans (STANDARD.md §10): `systems/<name>/plan.yaml` (`plan/1`) says where each figure of §4.2
and each check of §6 comes from, the time limit of every call per profile, and every paid job;
`reference/<release>-plan.yaml` (`rung-plan/1`) holds a release's rung jobs.

An entry not known yet is null. `iproofs validate` checks every plan's limits against the
slowest stored call of their profile (§10.2); `iproofs plan check --job ID` refuses a job while
any entry it rests on is empty (§10, §13), and `iproofs plan command` gives the `hf jobs run`
argv `docs/runbooks/hf-job.sh launch` starts. Costs and slowest calls are computed from stored
records and the flavors' list rates, never typed (AGENTS.md rule 3).
"""

import ast
import json
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from iproofs.errors import ErrorKind, IProofsError
from iproofs.runview import REVERIFY_FILE, reverify_dirs
from iproofs.schema import SchemaRegistry, load_document

PLAN_SCHEMA = "plan/1"
RUNG_PLAN_SCHEMA = "rung-plan/1"
PLAN_FILE = "plan.yaml"
GUARD = 3  # §10.2: a limit is at least 3 times the slowest measured call on its machine class
VERIFIER_PROFILE = "verifier-cpu-hosted"  # §6.4: where every verify of a stored proof runs
IMAGE_PULL_S = 600  # the job's billed time before hf-job.sh starts (the image pull)
SECTION = "STANDARD.md §10.2"
FLAVORS = "docs/runbooks/hf-jobs.md"  # §10.2: the platform's list rate of each flavor
REPOSITORY = "https://github.com/OpenLabAIVerification/inference-proofs"
# The job's command: clone this repository at IPROOFS_COMMIT and run hf-job.sh from it. The
# work directory is /work as root, else /tmp/iproofs (the images' user 10001 has no home).
BOOT = (
    'set -eu; if [ "$(id -u)" = 0 ]; then W=/work; else W=/tmp/iproofs; fi; mkdir -p "$W"; '
    f'git clone -q {REPOSITORY} "$W/inference-proofs"; '
    'cd "$W/inference-proofs"; git checkout -q "$IPROOFS_COMMIT"; '
    'exec bash docs/runbooks/hf-job.sh "$@"'
)
# An engine image (IPROOFS_DEV_IMAGE) may have no git: it is installed first.
BOOT_ENGINE = (
    "set -eu; command -v git >/dev/null || { apt-get update -qq && "
    "DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends git "
    "ca-certificates >/dev/null; }; " + BOOT
)
LAUNCH_ENV = frozenset(
    {"IPROOFS_COMMIT", "IPROOFS_JOB_BUDGET_S", "IPROOFS_LABEL", "IPROOFS_PROFILE",
     "IPROOFS_RELEASE", "IPROOFS_UPLOAD_DIR", "IPROOFS_UPLOAD_BUCKET", "IPROOFS_UPLOAD",
     "IPROOFS_CALL_LIMIT_S", "IPROOFS_RATE_LOAD_S", "IPROOFS_RATE_UNIT_S"}
)  # fmt: skip
RATE_KINDS = ("top-token",)  # §10: the rung jobs whose run holds them to their rate_check
SYSTEM_MODES = ("run", "setup", "campaign", "w-prime", "lean-build", "upstream-toy", "seed",
                "controls", "merge", "reverify")  # fmt: skip
# Jobs that run a repository script in the prover base image and no adapter call: their image is
# system.yaml's `base` (§11.1), which exists before any adapter image is built over it.
BASE_MODES = ("lean-build", "upstream-toy")


@dataclass(frozen=True, slots=True)
class Plan:
    path: str  # repository-relative
    tree: Mapping[str, Any]

    @property
    def rung(self) -> bool:
        return bool(self.tree["schema"] == RUNG_PLAN_SCHEMA)

    @property
    def system(self) -> str | None:
        """The system of a system plan; None for a rung plan."""
        return None if self.rung else str(self.tree["system"])

    @property
    def campaign(self) -> Mapping[str, Any]:
        return self.tree.get("campaign") or {}

    @property
    def release(self) -> str | None:
        found = self.tree["release"] if self.rung else self.campaign.get("release")
        return None if found is None else str(found)

    def jobs(self) -> list[Mapping[str, Any]]:
        return list(self.tree.get("jobs") or [])

    def job(self, job_id: str) -> Mapping[str, Any]:
        for job in self.jobs():
            if job["id"] == job_id:
                return job
        raise IProofsError(ErrorKind.CONFIG, f"{self.path} has no job {job_id!r}")


@dataclass(frozen=True, slots=True)
class Measured:
    """The slowest stored call of one profile, and the record it is read from."""

    seconds: float
    run: str


@dataclass(frozen=True, slots=True)
class JobCost:
    """§10.2: a job's seconds times its flavor's list rate, a planning number, or why there is
    none."""

    job: str
    flavor: str
    seconds: float | None
    usd_per_hour: float | None
    usd: float | None
    reason: str | None


# ---------------------------------------------------------------- loading


def plan_path(system: str) -> str:
    return f"systems/{system}/{PLAN_FILE}"


def load_plan_file(root: Path, rel: str, registry: SchemaRegistry) -> Plan:
    """A plan file by its repository-relative path, validated against its schema."""
    path = root / rel
    if not path.is_file():
        raise IProofsError(ErrorKind.CONFIG, f"{rel} is missing: every time limit and every "
                           f"paid job comes from a plan ({SECTION})")  # fmt: skip
    schema_id, tree = load_document(path, registry)
    if schema_id not in (PLAN_SCHEMA, RUNG_PLAN_SCHEMA):
        raise IProofsError(ErrorKind.CONFIG, f"{rel} is {schema_id}, not a plan")
    return Plan(rel, tree)


def load_plan(root: Path, system: str, registry: SchemaRegistry) -> Plan:
    plan = load_plan_file(root, plan_path(system), registry)
    if plan.system != system:
        raise IProofsError(ErrorKind.CONFIG, f"{plan.path} is the plan of {plan.system}")
    return plan


def call_limit(plan: Plan, profile: str, call: str) -> float:
    """The wall limit of `call` on `profile`, in seconds; refused when the plan names none: the
    harness has no default (§10.2)."""
    limit = ((plan.tree.get("time_limits_s") or {}).get(profile) or {}).get(call)
    if limit is None:
        raise IProofsError(ErrorKind.CONFIG, f"{plan.path} names no limit for {call} on "
                           f"{profile} ({SECTION})")  # fmt: skip
    return float(limit)


# ---------------------------------------------------------------- stored calls


def _record(path: Path) -> dict[str, Any]:
    doc = json.loads(path.read_bytes())
    return doc if isinstance(doc, dict) else {}


def _slowest(
    found: dict[str, dict[str, dict[str, Measured]]],
    system: str,
    profile: str,
    call: str,
    seconds: float,
    run: str,
) -> None:
    calls = found.setdefault(system, {}).setdefault(profile, {})
    if call not in calls or seconds > calls[call].seconds:
        calls[call] = Measured(seconds, run)


def measured_calls(root: Path) -> dict[str, dict[str, dict[str, Measured]]]:
    """system -> profile -> call -> the slowest stored call (§10.2), from every record under
    `results/` and `preview/`: a run's `<call>.start`/`.end` events and its verifier records,
    a setup's steps, and each proof of a re-verify, which ran on the verifier profile."""
    found: dict[str, dict[str, dict[str, Measured]]] = {}
    for base in ("results", "preview"):
        for path in sorted((root / base).glob("**/run.json")):
            _run_calls(path, found)
        for path in sorted((root / base).glob("**/setup.json")):
            _setup_calls(path, found)
    return found


def _run_calls(path: Path, found: dict[str, dict[str, dict[str, Measured]]]) -> None:
    doc = _record(path)
    system, profile, run = doc.get("system"), doc.get("profile"), doc.get("run_id")
    if not (isinstance(system, str) and isinstance(profile, str) and isinstance(run, str)):
        return
    started: dict[str, list[int]] = {}
    for event in doc.get("events") or []:
        name, mono = str(event.get("event", "")), event.get("mono_ns")
        if not isinstance(mono, int):
            continue
        if name.endswith(".start"):
            started.setdefault(name.removesuffix(".start"), []).append(mono)
        elif name.endswith(".end") and started.get(call := name.removesuffix(".end")):
            _slowest(found, system, profile, call, (mono - started[call].pop(0)) / 1e9, run)
    for verifier in sorted((path.parent / "verifier").glob("*.json")):
        if isinstance(took := _record(verifier).get("seconds"), int | float):
            _slowest(found, system, profile, "verify", float(took), run)
    for made in reverify_dirs(path.parent):
        for proof in _record(path.parent / made / REVERIFY_FILE).get("proofs") or []:
            if isinstance(took := proof.get("seconds"), int | float):
                _slowest(found, system, VERIFIER_PROFILE, "verify", float(took), run)


def _setup_calls(path: Path, found: dict[str, dict[str, dict[str, Measured]]]) -> None:
    doc = _record(path)
    system = (doc.get("system") or {}).get("name")
    profile = (doc.get("profile") or {}).get("prover")
    setup = doc.get("setup_id")
    if not (isinstance(system, str) and isinstance(profile, str) and isinstance(setup, str)):
        return
    for call, quantity in (doc.get("steps") or {}).items():
        if isinstance(took := (quantity or {}).get("value"), int | float):
            _slowest(found, system, profile, call, float(took), setup)


def fidelity_calls(root: Path) -> dict[str, Measured]:
    """rung -> the slowest stored call of `iproofs fidelity run` on it (§10.2): every call of the
    rung's fidelity and teacher-forced run records under `results/` and `preview/`."""
    found: dict[str, Measured] = {}
    for base in ("results", "preview"):
        paths = [*(root / base).glob("**/fidelity/*/fidelity-run*.json"),
                 *(root / base).glob("**/teacher-forced/*/run-*.json")]  # fmt: skip
        for path in sorted(paths):
            rung, record = path.parent.name, path.relative_to(root).as_posix()
            for call in _record(path).get("calls") or []:
                took = call.get("seconds")
                if isinstance(took, int | float) and (rung not in found
                                                      or took > found[rung].seconds):  # fmt: skip
                    found[rung] = Measured(float(took), record)
    return found


def stored_ids(root: Path) -> set[str]:
    """Every run and setup id stored under `results/` and `preview/` (evidence by run)."""
    ids: set[str] = set()
    for base in ("results", "preview"):
        for name, key in (("run.json", "run_id"), ("setup.json", "setup_id")):
            for path in (root / base).glob(f"**/{name}"):
                if isinstance(found := _record(path).get(key), str):
                    ids.add(found)
    return ids


def _test_exists(root: Path, node: str) -> bool:
    """A pytest node id `<file>::<name>` names a test function defined in that file."""
    file, _, name = node.partition("::")
    path = root / file
    if not path.is_file():
        return False
    tree = ast.parse(path.read_text(), filename=file)
    names = {n.name for n in tree.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)}
    return name.split("[", 1)[0] in names


# ---------------------------------------------------------------- problems


def _empty(value: object, where: str) -> list[str]:
    """Each null under `value`, by its path: an entry not known yet (§10)."""
    if value is None:
        return [f"{where} is empty"]
    if isinstance(value, Mapping):
        return [p for k, v in value.items() for p in _empty(v, f"{where}.{k}")]
    if isinstance(value, list):
        found = [p for i, v in enumerate(value) for p in _empty(v, f"{where}[{i}]")]
        return found if value else [f"{where} is empty"]
    return []


def _steps(job: Mapping[str, Any]) -> list[tuple[str, list[str]]]:
    """(workload, options) of each step of a run, setup, campaign or W' job:
    WORKLOAD[:REPETITIONS][:OPT...], with no REPETITIONS in a setup, a campaign or a W' job."""
    found = []
    for step in list(job["args"])[1:]:
        parts = str(step).split(":")
        options = parts[1:] if job["mode"] in ("setup", "campaign", "w-prime") else parts[2:]
        found.append((parts[0], options))
    return found


def job_calls(
    job: Mapping[str, Any], kind: str, gpu: bool, verifier_setup: bool = False
) -> tuple[str, ...]:
    """The calls a job of hf-job.sh makes, whose limits the plan must name (§13).
    `verifier_setup`: the system's verifier does one-time work before its checks (§6.4), which
    a plan says by naming that call on the verifier profile."""
    mode = job["mode"]
    once = ("verifier_setup",) if verifier_setup else ()
    fixed = {"setup": ("info", "setup", "commit"),
             # §10.5: W' set up in place on its own machine, then P1's proves
             "w-prime": ("info", "setup", "commit", "perturb", "prove")}  # fmt: skip
    if mode in fixed:
        return fixed[mode]
    if mode == "campaign":  # §10.5: setup in place, then its sessions, then W' and P1's proves
        perturbed = any("perturbed" in opts for _, opts in _steps(job))
        return ("info", "setup", "commit", "prove", *(["perturb"] if perturbed else []))
    if mode == "reverify":
        return (*once, "verify")
    if mode == "controls":
        ids = str(job["args"][2]).split(",") if len(job["args"]) > 2 else []
        calls = ["commit", "prove", "verify"] if gpu else [*once, "verify"]
        calls += ["mutate_reply"] if "C1" in ids else []
        calls += ["perturb"] if gpu and {"C3", "P1"} & set(ids) else []
        return tuple(calls)
    if mode != "run":
        return ()
    calls = ["info", "setup", "prove"] if kind == "reference" else ["info", "setup", "commit",
                                                                     "prove", "verify"]  # fmt: skip
    options = {o for _, opts in _steps(job) for o in opts}
    calls += ["perturb"] if "perturbed" in options or "controls" in options else []
    calls += ["mutate_reply"] if "controls" in options else []
    return tuple(dict.fromkeys(calls))


def _limit_problems(plan: Plan, measured: Mapping[str, Mapping[str, Measured]]) -> list[str]:
    found = []
    for profile, calls in sorted((plan.tree.get("time_limits_s") or {}).items()):
        for call, limit in sorted(calls.items()):
            slowest = measured.get(profile, {}).get(call)
            if limit is not None and slowest is not None and limit < GUARD * slowest.seconds:
                found.append(f"time_limits_s.{profile}.{call} is {limit:g} s, below {GUARD} x "
                             f"the slowest stored {call} on {profile}, {slowest.seconds:.1f} s "
                             f"({slowest.run}) ({SECTION})")  # fmt: skip
    return found


def plan_problems(
    plan: Plan,
    root: Path,
    registry: SchemaRegistry,
    *,
    measured: Mapping[str, Mapping[str, Mapping[str, Measured]]] | None = None,
) -> list[str]:
    """What `iproofs validate` refuses in a plan: a system plan in another system's directory or
    of another kind than its system, a limit below 3 times the slowest stored call of its
    profile, two jobs of one id, a rung job whose system has no plan."""
    from iproofs.model import System, load  # noqa: PLC0415

    measured = measured_calls(root) if measured is None else measured
    found: list[str] = []
    ids = [str(j["id"]) for j in plan.jobs()]
    found += [f"two jobs are named {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
    if plan.rung:
        slowest = fidelity_calls(root)
        for job in plan.jobs():
            if not (root / plan_path(job["system"])).is_file():
                found.append(f"job {job['id']}: {plan_path(job['system'])} is missing")
            limit, seen = job["call_limit_s"], slowest.get(job["rung"])
            if limit is not None and seen is not None and limit < GUARD * seen.seconds:
                found.append(f"job {job['id']}: call_limit_s is {limit:g} s, below {GUARD} x "
                             f"the slowest stored fidelity call of {job['rung']}, "
                             f"{seen.seconds:.1f} s ({seen.run}) ({SECTION})")  # fmt: skip
        return found
    system = str(plan.system)
    if plan.path != plan_path(system):
        found.append(f"the plan of {system} is {plan_path(system)}, not {plan.path}")
    path = root / "systems" / system / "system.yaml"
    loaded = load(path, registry) if path.is_file() else None
    if not isinstance(loaded, System):
        found.append(f"systems/{system}/system.yaml is missing")
    elif loaded.kind != plan.tree["kind"]:
        found.append(f"kind is {plan.tree['kind']}; system.yaml says {loaded.kind}")
    if isinstance(loaded, System) and loaded.fixed_phases:
        found += _fixed_named(plan.tree, loaded.fixed_phases)
    return found + _limit_problems(plan, measured.get(system, {}))


def _fixed_named(tree: Mapping[str, Any], phases: Sequence[str]) -> list[str]:
    """§4.3, §10: where system.yaml names the fixed work of the prover's start, it moves from
    figure 1 to figure 7, so each of the two entries names the prove phases it is read from."""
    found: list[str] = []
    figures = tree.get("figures") or {}
    for key in ("1", "7"):
        entry = figures.get(key) or {}
        if "missing" in entry:  # the row is incomplete (§4.1); the plan says so
            continue
        field = str(entry.get("field") or "")
        absent = [p for p in phases if not re.search(rf"\b{re.escape(p)}\b", field)]
        if "run.json#/adapter_phases/prove/" not in field or absent:
            found.append(f"figures.{key}: field names no run.json#/adapter_phases/prove/ "
                         f"{', '.join(absent or phases)}, the fixed phases of system.yaml "
                         "(§4.3)")  # fmt: skip
    return found


@dataclass(frozen=True, slots=True)
class _Context:
    root: Path
    registry: SchemaRegistry
    measured: Mapping[str, Mapping[str, Mapping[str, Measured]]]


def job_problems(plan: Plan, root: Path, registry: SchemaRegistry, job_id: str) -> list[str]:
    """§10, §13: what keeps job `job_id` from launching. Every entry the job rests on is set
    (the probe needs only its own entries, the campaign's and its limits); the job's image is
    its system's pin; each call it makes has a limit on its profile; its timeout is at least 3
    times its estimate, or the platform's maximum where it cannot save partial results, or, in a
    plan with a stop factor, at most that many times its estimate; a counted session keeps its
    proofs and commits W' (in its job or in a W' job of the plan); its cost can be computed."""
    measured = measured_calls(root)
    ctx = _Context(root, registry, measured)
    found = plan_problems(plan, root, registry, measured=measured)
    job = plan.job(job_id)
    system = str(job["system"] if plan.rung else plan.system)
    found += [p.replace("$", f"job {job_id}") for p in _empty(_job_fields(plan, job), "$")]
    found += _empty(plan.campaign, "campaign")
    if not plan.rung and plan.tree["kind"] == "prover" and not job["probe"]:
        found += _whole_plan(plan, ctx)
    found += _job_system(job, system, plan)
    found += _w_prime_campaign(plan, job)
    found += _image(job, system, ctx)
    found += _job_limits(plan, job, system, ctx)
    found += _timeout(plan, job)
    found += _counted(plan, job)
    cost = next(c for c in plan_cost(plan, root) if c.job == job_id)
    if cost.usd is None:
        found.append(f"job {job_id}: no cost: {cost.reason}")
    return found


def _job_fields(plan: Plan, job: Mapping[str, Any]) -> dict[str, object]:
    keys = ["computes", "args", "flavor", "image", "timeout_s", "estimate_s", "saves_partial",
            "expected_bytes", "repeats"]  # fmt: skip
    fields = {k: job[k] for k in keys}
    if "env" in job:  # a stored input's path is not known before the job that stores it
        fields["env"] = job["env"]
    if plan.rung and job["mode"] == "fidelity":
        fields["call_limit_s"] = job["call_limit_s"]
    if plan.rung and job["kind"] in RATE_KINDS:
        fields["rate_check"] = job["rate_check"]
    return fields


def _whole_plan(plan: Plan, ctx: _Context) -> list[str]:
    """Every entry of a prover's plan, and the evidence each names (§10)."""
    tree = plan.tree
    found: list[str] = []
    for key in ("standard", "identity", "setup_deterministic", "voids", "profiles"):
        found += _empty(tree[key], key)
    generation = tree["generation"]
    found += _empty(generation["how"], "generation.how")
    if generation["how"] == "phase":
        found += _empty({k: generation[k] for k in ("phase", "upstream_line")}, "generation")
    runs = stored_ids(ctx.root)
    for group in ("figures", "checks"):
        for key, entry in tree[group].items():
            if "missing" in entry:  # the row is incomplete (§4.1); the plan says so
                continue
            found += _empty(entry, f"{group}.{key}")
            evidence = entry.get("evidence") or {}
            if "test" in evidence and not _test_exists(ctx.root, evidence["test"]):
                found.append(f"{group}.{key}: no test {evidence['test']}")
            if "run" in evidence and evidence["run"] not in runs:
                found.append(f"{group}.{key}: no stored run {evidence['run']}")
    return found


def _job_system(job: Mapping[str, Any], system: str, plan: Plan) -> list[str]:
    mode, args = job["mode"], list(job["args"])
    if mode == "fidelity" and not plan.rung:
        return [f"job {job['id']}: a fidelity job is a rung job (reference/<release>-plan.yaml)"]
    if mode in SYSTEM_MODES and (not args or args[0] != system):
        return [f"job {job['id']}: hf-job.sh {mode} names {args[0] if args else 'no system'}, "
                f"not {system}"]  # fmt: skip
    return []


def _w_prime_campaign(plan: Plan, job: Mapping[str, Any]) -> list[str]:
    """A W' job names, by `campaign=ID`, a campaign job of its plan on the same workload: the
    one whose session its P1 trials prove on (§10.5)."""
    if job["mode"] != "w-prime":
        return []
    steps = _steps(job)
    named = [o.removeprefix("campaign=") for _, opts in steps for o in opts
             if o.startswith("campaign=")]  # fmt: skip
    campaigns = {str(j["id"]): j for j in plan.jobs() if j["mode"] == "campaign"}
    if len(steps) != 1 or len(named) != 1 or named[0] not in campaigns:
        return [f"job {job['id']}: a W' job is one step naming a campaign job of this plan "
                "(campaign=ID)"]  # fmt: skip
    theirs = [w for w, _ in _steps(campaigns[named[0]])]
    if theirs != [steps[0][0]]:
        return [f"job {job['id']}: W' of {steps[0][0]}, but campaign {named[0]} runs {theirs}"]
    return []


def _image(job: Mapping[str, Any], system: str, ctx: _Context) -> list[str]:
    """The job starts from its system's pinned image; from the engine image when it installs
    the adapter there (IPROOFS_DEV_IMAGE); from a scoring image it names (IPROOFS_IMAGE); from the
    prover base when it runs no adapter call (BASE_MODES)."""
    from iproofs.model import System, load  # noqa: PLC0415

    path = ctx.root / "systems" / system / "system.yaml"
    loaded = load(path, ctx.registry) if path.is_file() else None
    if not isinstance(loaded, System) or job["image"] is None:
        return []
    env = job.get("env") or {}
    if "IPROOFS_DEV_IMAGE" in env:
        want = loaded.engine.image if loaded.engine else None
        what = f"systems/{system}/system.yaml's engine image"
    elif "IPROOFS_IMAGE" in env:
        want, what = env["IPROOFS_IMAGE"], "IPROOFS_IMAGE"
    else:
        want = f"{loaded.image.repository}@{loaded.image.digest}" if loaded.image else None
        what = f"systems/{system}/system.yaml's image"
        if job["mode"] in BASE_MODES and loaded.base_ref is not None:  # no adapter call
            want, what = loaded.base_ref, f"systems/{system}/system.yaml's base"
    if job["image"] != want or ("IPROOFS_DEV_IMAGE" in env and env["IPROOFS_DEV_IMAGE"] != want):
        return [f"job {job['id']}: image {job['image']} is not {what} ({want})"]
    return []


def _reference(ctx: _Context, release: str) -> Any:
    from iproofs.model import load_reference  # noqa: PLC0415

    try:
        return load_reference(release, ctx.root, ctx.registry)
    except IProofsError:
        return None


def _job_limits(plan: Plan, job: Mapping[str, Any], system: str, ctx: _Context) -> list[str]:
    from iproofs.model import System, load  # noqa: PLC0415

    if plan.rung and job["mode"] == "fidelity":
        return []  # its calls take call_limit_s, checked with the job's fields
    owner = plan if not plan.rung else _system_plan(ctx, system)
    if owner is None:
        return [f"job {job['id']}: {plan_path(system)} is missing"]
    path = ctx.root / "systems" / system / "system.yaml"
    loaded = load(path, ctx.registry) if path.is_file() else None
    kind = loaded.kind if isinstance(loaded, System) else "prover"
    reference = _reference(ctx, plan.release) if plan.release else None
    profile = reference.profiles.get(job["profile"]) if reference else None
    gpu = getattr(profile, "gpu", None) is not None
    limits = (owner.tree.get("time_limits_s") or {}).get(VERIFIER_PROFILE) or {}
    found = []
    for call in job_calls(job, kind, gpu, "verifier_setup" in limits):
        try:
            call_limit(owner, job["profile"], call)
        except IProofsError as e:
            found.append(f"job {job['id']}: {e.message}")
    return found


def _system_plan(ctx: _Context, system: str) -> Plan | None:
    try:
        return load_plan(ctx.root, system, ctx.registry)
    except IProofsError:
        return None


def _timeout(plan: Plan, job: Mapping[str, Any]) -> list[str]:
    """§10.2: a job's timeout is a hang guard of at least 3 times its estimate, the platform's
    maximum for a job that saves no partial result. A plan whose campaign names a stop factor
    holds every job to its estimate instead: the platform stops the job at most that many times
    its estimate, so its spend has a bound (STANDARD.md §10.2), and never before the estimate."""
    timeout, estimate = job["timeout_s"], job["estimate_s"]
    stop = plan.campaign.get("stop_factor")
    if stop is not None:
        return _stopped(job, float(stop))
    maximum = plan.campaign.get("platform_max_timeout_s")
    found = []
    if timeout is not None and estimate is not None and timeout < GUARD * estimate:
        found.append(f"job {job['id']}: timeout_s {timeout} s is below {GUARD} x its estimate "
                     f"{estimate:g} s ({SECTION})")  # fmt: skip
    if job["saves_partial"] is False and maximum is not None and timeout != maximum:
        found.append(f"job {job['id']}: it saves no partial results, so its timeout is the "
                     f"platform's maximum {maximum} s, not {timeout} s ({SECTION})")  # fmt: skip
    if timeout is not None and timeout <= IMAGE_PULL_S:
        found.append(f"job {job['id']}: timeout_s {timeout} s leaves nothing after the image "
                     f"pull ({IMAGE_PULL_S} s)")  # fmt: skip
    return found


def _stopped(job: Mapping[str, Any], stop: float) -> list[str]:
    """A plan's stop factor: estimate <= timeout <= stop x estimate, and room after the image
    pull."""
    timeout, estimate = job["timeout_s"], job["estimate_s"]
    if timeout is None or estimate is None:
        return []  # an empty entry, reported as such
    found = []
    if not estimate <= timeout <= stop * estimate:
        found.append(f"job {job['id']}: timeout_s {timeout} s is not between its estimate "
                     f"{estimate:g} s and {stop:g} x it, {stop * estimate:g} s (the plan's "
                     f"stop factor, {SECTION})")  # fmt: skip
    if timeout <= IMAGE_PULL_S:
        found.append(f"job {job['id']}: timeout_s {timeout} s leaves nothing after the image "
                     f"pull ({IMAGE_PULL_S} s)")  # fmt: skip
    return found


def _w_prime_jobs(plan: Plan, job_id: str) -> list[str]:
    """The plan's W' jobs (hf-job.sh w-prime) whose step names the campaign `job_id`
    (`campaign=ID`): W' set up on its own machine, P1 proved on that campaign's session."""
    return [str(j["id"]) for j in plan.jobs() if j["mode"] == "w-prime"
            and any(f"campaign={job_id}" in opts for _, opts in _steps(j))]  # fmt: skip


def _counted(plan: Plan, job: Mapping[str, Any]) -> list[str]:
    """§10.5: counted sessions keep their proofs (keep-proofs, or keep-io where hf-job.sh allows
    it; a campaign always keeps them) and commit W' for P1 (§6.2): in the session's job
    (perturbed), or, for a campaign, in a W' job of the plan that names it."""
    if not job["counted"]:
        return []
    steps = _steps(job) if job["mode"] in ("run", "campaign") else []
    if not steps:
        return [f"job {job['id']}: a counted session is a run or campaign job"]
    found = []
    for workload, options in steps:
        if job["mode"] == "run" and not {"keep-proofs", "keep-io"} & set(options):
            found.append(f"job {job['id']}: {workload}: a counted session keeps its proofs "
                         "(keep-proofs) (§10.5)")  # fmt: skip
        if "perturbed" not in options and not (
            job["mode"] == "campaign" and _w_prime_jobs(plan, str(job["id"]))
        ):
            found.append(f"job {job['id']}: {workload}: a counted session commits W' (perturbed) "
                         "for P1 (§6.2)")  # fmt: skip
    return found


# ---------------------------------------------------------------- cost and command


def flavor_rates(root: Path) -> dict[str, float]:
    """§10.2: each flavor's list price per hour, from the table under `## Flavors` of
    `docs/runbooks/hf-jobs.md`, read as the platform states it."""
    path = root / FLAVORS
    if not path.is_file():
        raise IProofsError(ErrorKind.CONFIG, f"no {FLAVORS}: no flavor has a rate (§10.2)")
    rows = [[c.strip() for c in line.strip().strip("|").split("|")]
            for line in path.read_text().split("## Flavors", 1)[-1].split("\n## ", 1)[0]
            .splitlines() if line.startswith("|")]  # fmt: skip
    if not rows or "USD per hour" not in rows[0]:
        raise IProofsError(ErrorKind.CONFIG, f"{FLAVORS} has no flavor table with a "
                           "`USD per hour` column (§10.2)")  # fmt: skip
    at = rows[0].index("USD per hour")
    return {r[0].strip("`"): float(r[at]) for r in rows[2:] if r[0].startswith("`")}


def plan_cost(plan: Plan, root: Path) -> list[JobCost]:
    """§10.2: each job's estimate times its flavor's list rate (`flavor_rates`); a planning
    number, computed, never stored, never a figure."""
    rates = flavor_rates(root)
    found = []
    for job in plan.jobs():
        flavor, seconds = str(job["flavor"]), job["estimate_s"]
        rate = rates.get(flavor)
        reason = None
        if rate is None:
            reason = f"{FLAVORS} lists no flavor {flavor}"
        elif seconds is None:
            reason = "estimate_s is empty"
        usd = None if reason is not None else seconds / 3600 * rate
        found.append(JobCost(job["id"], flavor, seconds, rate, usd, reason))
    return found


def room_problem(plan: Plan, job: Mapping[str, Any], used_bytes: int) -> str | None:
    """§10.5: the bucket's quota covers what it holds and the job's expected bytes times the
    jobs in flight."""
    quota, flight = plan.campaign.get("bucket_quota_bytes"), plan.campaign.get("in_flight")
    expected = job["expected_bytes"]
    if quota is None or flight is None or expected is None:
        return "the plan gives no bucket quota, jobs in flight or expected bytes"
    if used_bytes + flight * expected > quota:
        return (
            f"the bucket holds {used_bytes} of {quota} bytes; {flight} jobs in flight of "
            f"{expected} bytes do not fit (§10.5)"
        )
    return None


def job_command(
    plan: Plan,
    job_id: str,
    *,
    commit: str,
    bucket: str,
    secrets: str,
    used_bytes: int,
) -> list[str]:
    """The `hf jobs run` argv of a job: its flavor, timeout and image from the plan, the job
    budget its timeout less the image pull, the bucket for its upload and its stored runs."""
    job = plan.job(job_id)
    if (problem := room_problem(plan, job, used_bytes)) is not None:
        raise IProofsError(ErrorKind.CONFIG, f"job {job_id}: {problem}")
    env = dict(job.get("env") or {})
    if clash := sorted(LAUNCH_ENV & set(env)):
        raise IProofsError(ErrorKind.CONFIG, f"job {job_id}: env sets {', '.join(clash)}, which "
                           "launch sets")  # fmt: skip
    owner = job["system"] if plan.rung else plan.system
    label = f"{owner}-{job_id}"
    timeout = int(job["timeout_s"])
    fixed = {
        "IPROOFS_UPLOAD_DIR": "/upload",
        "IPROOFS_UPLOAD_BUCKET": bucket,
        "IPROOFS_COMMIT": commit,
        "IPROOFS_JOB_BUDGET_S": str(timeout - IMAGE_PULL_S),
        "IPROOFS_LABEL": label,
        "IPROOFS_PROFILE": str(job["profile"]),
        **({"IPROOFS_RELEASE": plan.release} if plan.release else {}),
        **({"IPROOFS_CALL_LIMIT_S": f"{math.ceil(job['call_limit_s'])}"}
           if plan.rung and job["call_limit_s"] is not None else {}),
        **(_rate_env(job) if plan.rung else {}),
    }  # fmt: skip
    argv = ["hf", "jobs", "run", "--detach", "--flavor", str(job["flavor"]),
            "--timeout", str(timeout), "--name", f"iproofs-{label}", "--label",
            f"iproofs={label}", "-v", f"hf://buckets/{bucket}:/upload", "--secrets-file",
            secrets]  # fmt: skip
    for key, value in [*fixed.items(), *sorted(env.items())]:
        argv += ["-e", f"{key}={value}"]
    boot = BOOT_ENGINE if "IPROOFS_DEV_IMAGE" in env else BOOT
    return [*argv, str(job["image"]), "--", "bash", "-c", boot, "hf-job", str(job["mode"]),
            *map(str, job["args"])]  # fmt: skip


def _rate_env(job: Mapping[str, Any]) -> dict[str, str]:
    """§10: the rate check a rung job's run is held to (hf-job.sh passes it on), when set."""
    rate = job.get("rate_check") or {}
    if rate.get("load_s") is None or rate.get("unit_s") is None:
        return {}
    return {"IPROOFS_RATE_LOAD_S": f"{rate['load_s']:g}",
            "IPROOFS_RATE_UNIT_S": f"{rate['unit_s']:g}"}  # fmt: skip


def describe_limits(plan: Plan, measured: Mapping[str, Mapping[str, Measured]]) -> list[str]:
    """One line per limit, with the slowest stored call it guards."""
    lines = []
    for profile, calls in sorted((plan.tree.get("time_limits_s") or {}).items()):
        for call, limit in sorted(calls.items()):
            slowest = measured.get(profile, {}).get(call)
            seen = f"slowest stored {slowest.seconds:.1f} s ({slowest.run})" if slowest else (
                "none stored")  # fmt: skip
            shown = "empty" if limit is None else f"{limit:g} s"
            lines.append(f"limit {profile} {call}: {shown}; {seen}")
    return lines


def total_usd(costs: Iterable[JobCost]) -> tuple[float, int]:
    """The sum of the priced jobs' costs, and how many jobs have none."""
    costs = list(costs)
    return sum(c.usd for c in costs if c.usd is not None), sum(c.usd is None for c in costs)


def require(problems: Sequence[str], what: str) -> None:
    if problems:
        raise IProofsError(ErrorKind.CONFIG, f"{what}:\n" + "\n".join(f"  {p}" for p in problems))
