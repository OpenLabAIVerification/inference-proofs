"""STANDARD.md §10.1: a stub session of the FlashProve 2 adapter reaches the board on CPU.

The campaign's in-place setup and three counted sessions run through the harness's Runner (what
`iproofs run --hosted --in-place` drives) on a host of `prover-h200x8-hosted` as tests lay one: a
fixture tree of 32 CPUs on two NUMA nodes and eight H200, whose NVML and cgroup readings are the
test doubles below. Lean's programs are a stand-in of lean-build.sh's output, stored and loaded by
`iproofs inputs`. Each session's kept proofs are verified again on `verifier-cpu-hosted` (§6.4),
where C1 and C2 run on them (C3 and P1, on W''s own job, are test_flashprove_chain.py's), and its
proofs are published
(§5.1); then it is imported, `iproofs validate` passes on the row's records and `iproofs release
board` writes a board whose FlashProve row lacks no figure of §4.2. Every upstream program is
flashprove_stub.py, which replays the shape of upstream's documented output.

The rung's workload names 748 GiB of weights and the level's 512 + 512 tokens, which no CPU test
holds, so this runs in a copy of the tree under a level file of the same constants but for the
request (8 prompt ids and a 4-token reply) and the corpus (the fake's), with one rung, Maverick's,
of 6 requests a session, on the fake's toy model. The rung's other records are laid as their own
jobs store them, by hand: a serving run of the rung, whose full load is a test double (as in
harness/tests/unit/test_board.py), and the fidelity run and top-token scores of §7, whose reference
agrees with each proved reply at all of its tokens but the first. They are another row's and
another job's records, so `validate` is run on the row's own. Each session's first reply ends
early at the site's first stop, as upstream's writer ends one (§3.1, system.yaml `end_tokens`)."""

import json
import os
import shutil
import stat
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from flashprove_fixtures import HERE, ROOT, SYSTEM

from fixtures.serving_baseline import full_load_of, serving_baseline_run
from iproofs import cli
from iproofs.adapter import InProcessRunner
from iproofs.commands.results import import_run
from iproofs.identity import of_run
from iproofs.inputs import load, pack
from iproofs.level import load_level, record_level
from iproofs.provenance import Host
from iproofs.published import plan, record, write_record
from iproofs.runner import (
    JobSpec,
    LevelRun,
    Runner,
    ServingEnvironment,
    VerifierEnvironment,
    controls_for_run,
    draw_seed,
    level_run,
    merge_controls,
    reverify_run,
)
from iproofs.schema import SchemaRegistry
from iproofs.setups import SETUPS, load_setup
from iproofs.top_token import identity_digest, score_key, top_token_dir

REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")
IMAGE = "local/in-process@sha256:" + "0" * 64
RELEASE = "v1.0"  # levels/L1.yaml `release`
RUNG = "llama-4-maverick"
WORKLOAD = "flashprove-stub-board"
PROFILE = "prover-h200x8-hosted"
GPUS = 8  # the profile's gpu.count (reference/v1.0.yaml)
PROVER_CPUS = 15  # its cpu.logical_cpus_on_gpu_numa_node
VERIFIER_CPUS = 16  # verifier-cpu-hosted's cpu.logical_cpus
PROMPT, OUTPUT, N = 8, 4, 6  # the stub level's request and the rung's requests a session
SLOTS = 3
START = 200000  # system.yaml start_token
SHORT = 3  # the first reply of each session: the stub's END_AT tokens, then the stop 200001
COPY = ["schema", "systems/flashprove", "systems/fake", "workloads", "reference", "levels",
        "harness/tests/fixtures/prompts", "uv.lock", "pyproject.toml"]  # fmt: skip
LIMITS = {"info": 60, "setup": 60, "commit": 120, "prove": 120, "verify": 60,
          "verifier_setup": 120, "mutate_reply": 60, "perturb": 60}  # fmt: skip
DATASET = "https://huggingface.co/datasets/example-org/proofs"  # the publication's stand-in
STANDARD = "f" * 40  # the commit of STANDARD.md the board names
CARD = yaml.safe_load((SYSTEM / "claim.yaml").read_text())
# §6.2's model change as the adapter's perturb makes W' (entrypoint `perturb`, PERTURBED)
MODEL_CHANGE = ("one integer of layer0/o, block 0's attention output weights in fastest's ten "
                "conversion, moved one step toward zero")  # fmt: skip
PROMPTS_DIGEST = "sha256:" + "0" * 64  # the rung's prompt set, as its fidelity run names it
VLLM = {"engine": "vllm", "commit": "c" * 40}  # the top-token run's reference identity


def read(path: Path) -> dict[str, Any]:
    doc: dict[str, Any] = json.loads(path.read_text())
    return doc


# ---------------------------------------------------------------- the tree


def toy_corpus() -> str:
    """The corpus digest of fake-tiny-ci (harness/tests/fixtures/prompts)."""
    doc = yaml.safe_load((ROOT / "workloads/fake-tiny-ci.yaml").read_text())
    return str(doc["prompts"]["corpus_digest"])


def stub_level() -> dict[str, Any]:
    """levels/L1.yaml with an 8 + 4 token request over the toy corpus, one rung, Maverick's,
    whose FlashProve workload is the stub's and whose session is N requests, and FlashProve's
    model change as its adapter's perturb makes it (levels/L1.yaml does not settle one yet)."""
    level: dict[str, Any] = yaml.safe_load((ROOT / "levels/L1.yaml").read_text())
    level["request"] |= {"prompt_tokens": PROMPT, "output_tokens": OUTPUT}
    level["prompts"]["corpus_digest"] = toy_corpus()
    (rung,) = [r for r in level["rungs"] if r["id"] == RUNG]
    level["rungs"] = [rung | {"requests_per_session": N, "workloads": {"flashprove": WORKLOAD}}]
    level["systems"] = {"flashprove": {"model_change": MODEL_CHANGE}}
    return level


def stub_workload() -> dict[str, object]:
    """fake-tiny-ci's model and corpus for flashprove, drawn from the level's beacon: one batch
    of N, and a context of 1 + 8 + 4 positions (the start token, §3.2)."""
    doc = yaml.safe_load((ROOT / "workloads/fake-tiny-ci.yaml").read_text())
    doc["id"], doc["systems"] = WORKLOAD, ["flashprove"]
    doc["prompts"] |= {"generator": "beacon-window/1", "count": N}
    doc["shape"] = {"prompt_tokens": PROMPT, "output_tokens": OUTPUT, "batch_size": N,
                    "batches_per_session": 1, "context_window": 1 + PROMPT + OUTPUT}  # fmt: skip
    return dict(doc)


def edit_yaml(path: Path, edit: Callable[[dict[str, Any]], None]) -> None:
    doc: dict[str, Any] = yaml.safe_load(path.read_text())
    edit(doc)
    path.write_text(yaml.safe_dump(doc, sort_keys=False))


def commit_tree(repo: Path) -> None:
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", "fixture", "--no-gpg-sign", "--allow-empty"],
                   check=True)  # fmt: skip


def make_repo(repo: Path) -> Path:
    """A copy of the tree (every system.yaml, as the level's checks read them) under the stub
    level, flashprove listing the stub workload and the plan's limits of its two profiles at
    CPU-test values; committed, as the runner records the commit."""
    named = [p.relative_to(ROOT).as_posix() for p in ROOT.glob("systems/*/system.yaml")]
    for rel in [*COPY, *named]:
        src, dst = ROOT / rel, repo / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*-plan.yaml"))
        else:
            shutil.copy(src, dst)
    (repo / "levels/L1.yaml").write_text(yaml.safe_dump(stub_level(), sort_keys=False))
    (repo / f"workloads/{WORKLOAD}.yaml").write_text(yaml.safe_dump(stub_workload()))
    flashprove = repo / "systems/flashprove"
    edit_yaml(flashprove / "system.yaml", lambda d: d.update(workloads=[*d["workloads"], WORKLOAD]))
    # the W' digest system.yaml records is the real w-prime job's; the stub's perturb makes its own
    edit_yaml(flashprove / "system.yaml", lambda d: d.pop("w_prime", None))
    # CPU-test values for the calls the plan names on each profile, and no other: a call the
    # plan leaves out on the prover profile (verify) stays out, as in the real campaign
    edit_yaml(flashprove / "plan.yaml", lambda d: d["time_limits_s"].update(
        {PROFILE: {k: LIMITS[k] for k in d["time_limits_s"]["prover-h200x8-hosted"]},
         "verifier-cpu-hosted": dict(LIMITS)}))  # fmt: skip
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    commit_tree(repo)
    return repo


def pin_identity(repo: Path, run_dir: Path) -> None:
    """system.yaml `identity.session`: the identity of the row's first counted session, as the
    maintainers pin it (`iproofs identity RUN_DIR`, §11.1)."""
    identity = of_run(read(run_dir / "manifest.json"))
    edit_yaml(repo / "systems/flashprove/system.yaml",
              lambda d: d.update(identity={"session": identity}))  # fmt: skip
    commit_tree(repo)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    repo = make_repo(tmp_path / "repo")
    monkeypatch.chdir(repo)
    monkeypatch.setenv("IPROOFS_CACHE", str(tmp_path / "cache"))
    return repo


# ---------------------------------------------------------------- the hosts


def host_tree(root: Path) -> Path:
    """A host of prover-h200x8-hosted's shape: 32 CPUs, 16 on each of two NUMA nodes, eight GPUs
    (0 to 3 on node 0, 4 to 7 on node 1) and 2 TiB of memory. The values are invented."""
    shutil.copytree(ROOT / "harness/tests/fixtures/host", root)
    for cpu in range(32):
        topology = root / f"sys/devices/system/cpu/cpu{cpu}/topology"
        topology.mkdir(parents=True, exist_ok=True)
        (topology / "physical_package_id").write_text(f"{cpu // 16}\n")
        (topology / "core_id").write_text(f"{cpu % 16}\n")
    for node in (0, 1):
        cpus = root / f"sys/devices/system/node/node{node}/cpulist"
        cpus.write_text(f"{16 * node}-{16 * node + 15}\n")
    for gpu in range(GPUS):
        bus = root / f"sys/bus/pci/devices/0000:{0x17 + gpu:02x}:00.0"
        bus.mkdir(parents=True, exist_ok=True)
        (bus / "numa_node").write_text(f"{gpu // 4}\n")
    (root / "sys/devices/system/cpu/smt/active").write_text("0\n")
    (root / "proc/meminfo").write_text("MemTotal:       2147483648 kB\nMemFree:        2000000000 "
                                       "kB\nMemAvailable:   2100000000 kB\n")  # fmt: skip
    return root


def nvml(index: int) -> dict[str, object]:
    """NVML's fields of GPU `index` of the host tree."""
    return {"pci_bus_id": f"00000000:{0x17 + index:02X}:00.0", "model": "NVIDIA H200",
            "count_visible": GPUS, "memory_total_mib": 143771}  # fmt: skip


class Gpus:
    """The bound GPUs as the sampler reads them (iproofs.measure.GpuBackend): 80 % busy with
    1,000 MiB in use, no other process."""

    def memory_used_mib(self) -> float:
        return 1000.0

    def util_pct(self) -> int:
        return 80

    def energy_mj(self) -> int | None:
        return None

    def compute_processes(self) -> int:
        return 0


class Cgroup:
    """The container's cgroup as the runner reads it (iproofs.measure.CgroupReader): 2 GiB of
    anonymous memory, and one CPU-second more at every reading of the CPU counter."""

    def __init__(self) -> None:
        self.usec = 0

    def memory_peak(self) -> int | None:
        return 3 * 2**30

    def memory_anon(self) -> int | None:
        return 2 * 2**30

    def cpu_usage_usec(self) -> int | None:
        self.usec += 1_000_000
        return self.usec

    def oom_kills(self) -> int | None:
        return 0


def gpu_host(monkeypatch: pytest.MonkeyPatch, tree: Path) -> Host:
    """The prover's host: the tree's probes, NVML's fields, and the sampler's and the cgroup's
    readings as the classes above give them."""
    monkeypatch.setattr("iproofs.measure.gpu_backend", lambda gpus: Gpus())
    monkeypatch.setattr("iproofs.runner.select_readers", lambda **kw: Cgroup())
    idle: dict[str, object] = {"compute_processes": 0, "memory_used_mib": 0, "util_percent": 0.0,
            "nvlink_active_links": 18}  # fmt: skip
    return Host(tree, run=lambda _: None, nvml=nvml, usage=lambda i: idle, hosted=True)


def fake_strace(directory: Path) -> Path:
    """A `strace` on PATH that writes a captured-style trace, then runs the traced command."""
    directory.mkdir(parents=True, exist_ok=True)
    script = directory / "strace"
    script.write_text(
        f"#!{sys.executable}\n"
        + """import os, sys
args = sys.argv[1:]
out = args[args.index("-o") + 1]
command = args[args.index("-o") + 2:]
with open(out, "w") as f:
    f.write(f'{os.getpid()}  openat(AT_FDCWD, "/etc/ld.so.cache", O_RDONLY|O_CLOEXEC) = 3\\n')
os.execv(command[0], command)
"""
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return directory


# ---------------------------------------------------------------- the adapter and its inputs


def adapter_env(tmp_path: Path) -> dict[str, str]:
    """The image's paths and toolchain record as the tests map them (flashprove_fixtures)."""
    src = tmp_path / "src"
    src.mkdir(exist_ok=True)
    inputs = tmp_path / "inputs.json"
    sums = f"sums=x86_64/road x86_64/verifier {os.uname().machine}/fv"
    subprocess.run([sys.executable, str(SYSTEM.parent / "fake/write_inputs.py"),
                    str(SYSTEM / "inputs.lock"), str(inputs), sums], check=True)  # fmt: skip
    stub = HERE / "flashprove_stub.py"
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    return {"IPROOFS_FLASHPROVE_EXEC": str(stub), "IPROOFS_FLASHPROVE_SRC": str(src),
            "IPROOFS_INPUTS": str(inputs)}  # fmt: skip


def lean_build_output(out: Path) -> Path:
    """OUT/programs as lean-build.sh leaves it (systems/flashprove/lean_build.py): the programs
    (0755), the certificates (0644) and the file of upstream's tree the keep lowers with. Stand-in
    bytes: no Lean runs here."""
    programs = out / "programs"
    for name in ("klv", "klq", "klb", "klt", "klo", "klr", "kle", "kld", "emit"):
        path = programs / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"stub {name}\n")
        path.chmod(0o755)
    (programs / "certificates").write_text("stub certificates\n")
    lower = programs / "tree/proved/out/lower"
    lower.parent.mkdir(parents=True)
    lower.write_text("stub lower\n")
    (programs / "lean-build.json").write_text('{"stub": true}\n')
    return programs


def load_lean(stored: Path, work: Path) -> Path:
    """A job's `iproofs inputs load` of the stored programs into WORK/inputs/lean; returns
    WORK/inputs, which the job passes as `--inputs` (docs/runbooks/hf-job.sh)."""
    work.mkdir(parents=True)
    load(stored, work / "lean")
    return work


class Campaign:
    """The campaign's jobs on their hosts (§10.1 last bullet, §10.5): the prover's h200x8 job and
    the CPU jobs on verifier-cpu-hosted, each a Runner as `iproofs` builds it."""

    def __init__(self, repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.repo, self.tmp = repo, tmp_path
        self.tree = host_tree(tmp_path / "host")
        self.host = gpu_host(monkeypatch, self.tree)
        self.env = adapter_env(tmp_path)
        self.in_place = tmp_path / "in-place"

    def containers(self, env: dict[str, str]) -> InProcessRunner:
        return InProcessRunner(self.repo / "systems/flashprove/entrypoint", REGISTRY, env=env)

    def level(self, slot: int | None) -> LevelRun:
        """`--level L1 --session K`; slot None for the setup run (§10.5)."""
        return level_run(self.repo, REGISTRY, "L1", "flashprove", WORKLOAD, slot)

    def prover(self, inputs: Path, in_place: Path | None = None, **kw: Any) -> Runner:
        """An h200x8 job: eight GPUs bound (`--gpus 0,...,7`), hosted, its state in place (by
        default the campaign's)."""
        env = ServingEnvironment(list(range(GPUS)), self.host, PROVER_CPUS)
        return Runner(self.containers(self.env), root=self.repo, registry=REGISTRY, image=IMAGE,
                      env=env, hosted=True, in_place=in_place or self.in_place, inputs=inputs,
                      **kw)  # fmt: skip

    def verifier(self, inputs: Path) -> Runner:
        """A CPU job on verifier-cpu-hosted: no GPU, the profile's CPUs, strace on PATH (§6.4)."""
        traced = {**self.env, "PATH": f"{fake_strace(self.tmp / 'bin')}{os.pathsep}"
                                      f"{os.environ['PATH']}"}  # fmt: skip
        host = VerifierEnvironment(Host(self.tree, run=lambda _: None, hosted=True), VERIFIER_CPUS)
        return Runner(self.containers(traced), root=self.repo, registry=REGISTRY, image=IMAGE,
                      env=host, inputs=inputs)  # fmt: skip

    def spec(self, results: Path) -> JobSpec:
        return JobSpec("flashprove", WORKLOAD, 1, PROFILE, 1, False, str(results), RELEASE)

    def setup(self, results: Path, inputs: Path) -> Path:
        """`iproofs run --make-setup --in-place`: the site set up once, its state left in place."""
        made = self.prover(inputs, level=self.level(None)).make_setup(self.spec(results))
        doc = read(made / "setup.json")
        assert doc["status"] == "completed", doc.get("failure")
        assert (doc["in_place"], doc["archive"]) == (True, None)
        return made

    def session(self, made: Path, slot: int, results: Path, inputs: Path) -> Path:
        """`iproofs run --session K --setup DIR --in-place --keep-io`: one counted session on the
        setup's state, completed with a schema-valid manifest."""
        setup = load_setup(made, REGISTRY)
        runner = self.prover(inputs, level=self.level(slot), setup=setup, keep_io=True)
        run = runner.run(self.spec(results))
        doc = read(run / "run.json")
        assert doc["status"] == "completed", doc["failure"]
        assert REGISTRY.errors("manifest/1", read(run / "manifest.json")) == []
        return run

    def verify(self, run: Path, inputs: Path) -> None:
        """The CPU jobs of one kept session (§6.4, §10.5): its re-verify, the suite's seed, the
        C1 and C2 part and the merge, each where the plan runs it; their records go in RUN."""
        reverify_run(self.verifier(inputs), run)
        draw_seed(REGISTRY, run)
        part = controls_for_run(self.verifier(inputs), run, only=["C1,C2"])
        merge_controls(REGISTRY, run, [part])


def publish(run: Path) -> Path:
    """`hf-job.sh publish` of a session (docs/runbooks/publish-proofs.py): its proofs and verifier
    files found by content among the kept files, and `published.json` naming where they went;
    the dataset upload itself is the test double (no network)."""
    scratch = run.parent / f".publish-{run.name}"
    scratch.mkdir()
    found = plan(run, [run / "io/proofs", run / "commitment/verifier"], scratch)
    assert found.not_kept == []  # every proof of the session, by content
    doc = record(run, found, DATASET, "0" * 40, f"flashprove/{run.name}")
    shutil.rmtree(scratch)
    return write_record(run, doc, REGISTRY)


# ---------------------------------------------------------------- the rung's other records


def claimed_replies(runs: list[Path]) -> list[list[int]]:
    """The row's claimed replies in prompt order: slot k answers prompts (k - 1) N to k N - 1."""
    out: list[list[int]] = []
    for run in runs:
        proofs = sorted(read(run / "run.json")["proofs"], key=lambda p: p["request_index"])
        out += [list(p["claimed_output"]) for p in proofs]
    return out


def store_setup(repo: Path, made: Path) -> None:
    """The setup record beside the row's sessions, where §4.2 #7 reads it
    (`results/<release>/<system>/_setups/<id>/setup.json`, iproofs.board)."""
    shutil.copytree(made, repo / "results" / RELEASE / "flashprove" / SETUPS / made.name)


def store_baseline(repo: Path, monkeypatch: pytest.MonkeyPatch, seconds: float) -> None:
    """The rung's serving run (§4.5), its full load `seconds` GPU-seconds a reply (a test double
    for `iproofs.baseline.full_load`'s reading of its ladder)."""
    level = load_level(repo, "L1", registry=REGISTRY)
    run = repo / "results" / RELEASE / "ref-serve" / "2026-12-18-ref-serve-stub-serving-1"
    serving_baseline_run(repo, run, level.rung(RUNG).serving, record_level(repo, level, RUNG))
    load = full_load_of(seconds, "serving-h200x4-hosted")
    monkeypatch.setattr("iproofs.baseline.full_load", lambda run_dir, level: load)


def store_top_tokens(repo: Path, replies: list[list[int]]) -> None:
    """The rung's fidelity run record and reference replies (§7.1), and its top-token scores
    (§7.4) as `iproofs top-token` stores them: at each of the 3·N prompts, proved after the start
    token, the reference's top token is the row's own at every position but the first."""
    level = load_level(repo, "L1", registry=REGISTRY)
    fidelity = repo / "results" / RELEASE / "fidelity" / RUNG
    fidelity.mkdir(parents=True)
    (fidelity / "reference.jsonl").write_text("".join(json.dumps([7] * OUTPUT) + "\n"
                                                      for _ in replies))  # fmt: skip
    (fidelity / "fidelity-run.json").write_text(json.dumps({
        "schema": "fidelity-run/1", "release": RELEASE, "rung": RUNG,
        "level": record_level(repo, level, RUNG), "prompts_digest": PROMPTS_DIGEST,
        "engine": {"tool": "vllm", "repo": "vllm-project/vllm", "commit": "c" * 40},
        "slots": 1, "not_run": {}}))  # fmt: skip
    folder = top_token_dir(repo / "results", RELEASE, RUNG)
    folder.mkdir(parents=True)
    ident = identity_digest(VLLM)
    (folder / "run-vllm-1.json").write_text(json.dumps({
        "identity": VLLM, "identity_digest": ident, "prompts_digest": PROMPTS_DIGEST,
        "started": "2026-12-18T00:00:00Z"}))  # fmt: skip
    lines = [{"key": score_key(ident, PROMPTS_DIGEST, i, reply, START),
              "top": [reply[0] + 1, *reply[1:]]} for i, reply in enumerate(replies)]  # fmt: skip
    (folder / "scores-vllm-1.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))


def board_row(repo: Path) -> dict[str, Any]:
    """`iproofs validate` on the row's own records, then `iproofs release board`: the row, with
    its rung's baseline block."""
    rows = [f"results/{RELEASE}/flashprove", "systems/flashprove", f"workloads/{WORKLOAD}.yaml",
            "levels/L1.yaml"]  # fmt: skip
    assert cli.main(["validate", "--no-cache", *rows]) == 0
    assert cli.main(["release", "board", RELEASE, "--standard", STANDARD]) == 0
    board = read(repo / "releases" / RELEASE / "board.json")
    assert REGISTRY.errors("board/2", board) == []
    (rung,) = board["rungs"]
    (row,) = rung["rows"]
    return {**row, "baseline": rung["baseline"]}


def value(q: dict[str, Any]) -> Any:
    return q["value"]


# ---------------------------------------------------------------- the test


def test_a_stub_campaign_reaches_the_board_with_every_figure(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Three sessions of N = 6 on eight GPUs, each verified on verifier-cpu-hosted, published
    and imported: the row lacks no figure. By hand, from the test doubles: the setup is the
    row's one-time work, every session held 8 GPUs and its generation is read from the marks;
    the proving batch is the workload's 6; the GPUs are 80 % busy with 1,000 MiB in use and the
    cgroup holds 2 GiB (#12); the baseline serves a reply in 0.5 GPU-seconds, so 4 tokens in
    8 tokens a GPU-second (#9, #11); each session's first reply ended at the stop 200001 after 2
    tokens (§3.1): 3 replies ended early, 5 x 4 + 3 = 23 reply tokens proved a session, 69 in
    all; the reference agrees with each reply at all its fresh positions but the first, 15 x 3 +
    3 x 2 = 51 of 15 x 4 + 3 x 3 = 69 over 18 replies (#16); the claim card states 10 bits and
    its security level (#19, #20); C1 at its three positions (the interior one of a 3-token
    reply, position 1) and C2 refused every trial."""
    monkeypatch.setenv("IPROOFS_FLASHPROVE_STUB_END", "1")
    c = Campaign(repo, tmp_path, monkeypatch)
    job = tmp_path / "job/results"  # the campaign job's results root
    monkeypatch.setattr("iproofs.commands.results.JOB_ROOT", f"{job}/")
    stored = tmp_path / "stored"
    stored.mkdir()
    inputs = load_lean(stored / pack(lean_build_output(tmp_path / "lean-build"), stored)
                       .removeprefix("sha256:"), tmp_path / "work")  # fmt: skip
    made = c.setup(job, inputs)
    sessions = [c.session(made, slot, job, inputs) for slot in range(1, SLOTS + 1)]
    for run in sessions:
        (run / "io/state").unlink()  # the kept run, as the verify jobs read it
        c.verify(run, inputs)
        publish(run)
    imported = [import_run(run, repo / "results", RELEASE) for run in sessions]
    store_setup(repo, made)
    pin_identity(repo, imported[0])
    store_baseline(repo, monkeypatch, 0.5)
    store_top_tokens(repo, claimed_replies(imported))
    commit_tree(repo)

    row = board_row(repo)
    assert row["incomplete"] == [], row["incomplete"]
    assert [(s["slot"], s["units"]) for s in row["sessions"]] == [(k, GPUS) for k in (1, 2, 3)]
    assert row["split"]["source"] == "marks"
    assert [s["id"] for s in row["one_time_setups"]] == [made.name]
    assert row["proving_batch"]["replies"] == N
    device = row["device"]
    assert (value(device["gpu_util_mean"]), value(device["gpu_memory_peak"]),
            value(device["host_memory_peak"])) == (80.0, 1000.0, 2.0)  # fmt: skip
    assert value(row["baseline"]["seconds_per_reply"]) == 0.5
    assert value(row["baseline"]["served_tokens_per_second"]) == OUTPUT / 0.5
    top = row["top_token"]
    assert (top["n"], top["fresh_matches"], top["fresh_positions"]) == (SLOTS * N, 51, 69)
    assert top["percent"] == 51 / 69 * 100
    ended = row["details"]["ended_early"]
    assert ended["end_tokens"] == [200001, 200007, 200008]
    assert (value(ended["replies"]), ended["replies"]["stats"]["min"],
            ended["replies"]["stats"]["max"]) == (3, 1, 1)  # fmt: skip
    assert (value(ended["tokens_proved"]), ended["tokens_proved"]["stats"]["n"],
            ended["tokens_proved"]["stats"]["min"]) == (69, 3, 23)  # fmt: skip
    assert sorted({len(r) for r in claimed_replies(imported)}) == [SHORT, OUTPUT]
    assert row["proved_precision"]["bits"] == CARD["precision"]["bits"]
    assert row["security"]["words"] == CARD["security"]["level"]
    checks = row["checks"]
    assert [checks[k]["state"] for k in ("run", "prompt", "reply")] == ["held"] * 3
    assert {(t["control"], t["position"]): (t["refused"], t["trials"])
            for k in ("prompt", "reply") for t in checks[k]["trials"]} == {
        ("C2", None): (9, 9), ("C1", "first"): (9, 9), ("C1", "last"): (9, 9),
        ("C1", "interior"): (9, 9)}  # fmt: skip
