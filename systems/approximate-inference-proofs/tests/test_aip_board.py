"""STANDARD.md §10.1: a stub session of the adapter reaches the board on CPU.

Three sessions run through the harness's Runner (what `iproofs run --hosted` drives) on a host of
`prover-h200-hosted` as tests lay one: a fixture tree of 32 CPUs and one H200, whose NVML and cgroup
readings are the test doubles below. Each session's kept proofs are verified again on
`verifier-cpu-hosted` (§6.4), where C1 and C2 run on them, and published (§5.1); then it is
imported, `iproofs validate` passes on the row's records and `iproofs release board` writes a board
whose row lacks no figure of §4.2. Every upstream program is aip_stub.py. The doubles and the
rung's other records follow systems/flashprove/tests/test_flashprove_board.py.

No CPU test holds GPT-2 or a corpus of 512-token windows, so this runs in a copy of the tree with
the fake's corpus, a tiny model and a level whose request is 8 + 8 tokens."""

import hashlib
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
from aip_fixtures import HERE, ROOT, SYSTEM, model_bytes

from fixtures.serving_baseline import full_load_of, serving_baseline_run
from iproofs import cli
from iproofs.adapter import InProcessRunner
from iproofs.commands.results import import_run
from iproofs.identity import of_run
from iproofs.level import load_level, record_level
from iproofs.provenance import Host, listing_digest
from iproofs.published import plan, record, write_record
from iproofs.runner import (
    GpuEnvironment,
    JobSpec,
    Runner,
    VerifierEnvironment,
    controls_for_run,
    draw_seed,
    level_run,
    merge_controls,
    reverify_run,
)
from iproofs.schema import SchemaRegistry
from iproofs.top_token import identity_digest, score_key, top_token_dir

NAME = "approximate-inference-proofs"
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")
IMAGE = "local/in-process@sha256:" + "0" * 64
RELEASE = str(yaml.safe_load((ROOT / "levels/L1.yaml").read_text())["release"])
RUNG = "gpt-2"
WORKLOAD = "approximate-inference-proofs-stub-board"
PROFILE = "prover-h200-hosted"
PROVER_CPUS, VERIFIER_CPUS = 15, 16  # the two profiles' CPUs
PROMPT, OUTPUT, N, SLOTS = 8, 8, 5, 3  # upstream takes a power of two in all
TOY = "systems/approximate-inference-proofs/model"  # in the copy of the tree only
COPY = ["schema", "systems/approximate-inference-proofs", "systems/fake", "workloads", "reference",
        "levels", "harness/tests/fixtures/prompts", "uv.lock", "pyproject.toml"]  # fmt: skip
LIMITS = {"info": 60, "setup": 60, "commit": 120, "prove": 120, "verify": 60, "mutate_reply": 60,
          "perturb": 60}  # fmt: skip
DATASET = "https://huggingface.co/datasets/example-org/proofs"  # the publication's stand-in
STANDARD = "f" * 40  # the commit of STANDARD.md the board names
CARD = yaml.safe_load((SYSTEM / "claim.yaml").read_text())
PROMPTS_DIGEST = "sha256:" + "0" * 64  # the rung's prompt set, as its fidelity run names it
VLLM = {"engine": "vllm", "commit": "c" * 40}  # the top-token run's reference identity


def read(path: Path) -> dict[str, Any]:
    doc: dict[str, Any] = json.loads(path.read_text())
    return doc


# ---------------------------------------------------------------- the tree


def stub_level() -> dict[str, Any]:
    """levels/L1.yaml with an 8 + 8 token request over the toy corpus and one rung, GPT-2's, whose
    one workload is the stub's; the model change is the level's own."""
    level: dict[str, Any] = yaml.safe_load((ROOT / "levels/L1.yaml").read_text())
    toy = yaml.safe_load((ROOT / "workloads/fake-tiny-ci.yaml").read_text())
    level["request"] |= {"prompt_tokens": PROMPT, "output_tokens": OUTPUT}
    level["prompts"]["corpus_digest"] = toy["prompts"]["corpus_digest"]
    (rung,) = [r for r in level["rungs"] if r["id"] == RUNG]
    level["rungs"] = [rung | {"requests_per_session": N, "workloads": {NAME: WORKLOAD}}]
    level["systems"] = {NAME: level["systems"][NAME]}
    return level


def stub_workload(model: Path) -> dict[str, Any]:
    """fake-tiny-ci's corpus and tokenizer, the tiny model's files, five requests of one."""
    doc: dict[str, Any] = yaml.safe_load((ROOT / "workloads/fake-tiny-ci.yaml").read_text())
    data = {p.name: p.read_bytes() for p in sorted(model.iterdir())}
    hexes = {name: hashlib.sha256(b).hexdigest() for name, b in data.items()}
    doc["id"], doc["systems"] = WORKLOAD, [NAME]
    doc["model"]["source"]["path"] = TOY
    doc["model"]["files"] = [{"path": n, "sha256": hexes[n], "bytes": len(data[n])} for n in data]
    doc["model"]["digest"] = listing_digest(hexes)
    doc["precision"].pop("weight_bits")
    doc["prompts"] |= {"generator": "beacon-window/1", "count": N}
    doc["shape"] = {"prompt_tokens": PROMPT, "output_tokens": OUTPUT, "batch_size": 1,
                    "batches_per_session": N, "context_window": PROMPT + OUTPUT}  # fmt: skip
    doc["phase"] = "both"
    return doc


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
    named = [p.relative_to(ROOT).as_posix() for p in ROOT.glob("systems/*/system.yaml")]
    for rel in [*COPY, *named]:
        src, dst = ROOT / rel, repo / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*-plan.yaml"),
                            dirs_exist_ok=True)  # fmt: skip
        else:
            shutil.copy(src, dst)
    model = repo / TOY
    model.mkdir()
    (model / "model.safetensors").write_bytes(model_bytes())
    (model / "config.json").write_text("{}")
    shutil.copy(ROOT / "systems/fake/model/tokenizer.json", model / "tokenizer.json")
    system = repo / "systems" / NAME
    (repo / "levels/L1.yaml").write_text(yaml.safe_dump(stub_level(), sort_keys=False))
    (repo / f"workloads/{WORKLOAD}.yaml").write_text(yaml.safe_dump(stub_workload(model)))
    edit_yaml(system / "system.yaml", lambda d: d.update(workloads=[*d["workloads"], WORKLOAD]))
    edit_yaml(system / "system.yaml", lambda d: d.pop("w_prime", None))  # the real W''s digest
    # a session counts only over a published base image: a stand-in, until system.yaml has one
    base = {"repository": "ghcr.io/example-org/stub", "digest": "sha256:" + "1" * 64}
    edit_yaml(system / "system.yaml", lambda d: d.setdefault("base", base))
    edit_yaml(system / "plan.yaml", lambda d: d["time_limits_s"].update(
        {PROFILE: dict(LIMITS), "verifier-cpu-hosted": dict(LIMITS)}))  # fmt: skip
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    commit_tree(repo)
    return repo


def pin_identity(repo: Path, run_dir: Path) -> None:
    """system.yaml `identity.session`: the identity of the row's first counted session, as the
    maintainers pin it (`iproofs identity RUN_DIR`, §11.1)."""
    identity = of_run(read(run_dir / "manifest.json"))
    edit_yaml(repo / "systems/approximate-inference-proofs/system.yaml",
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
    """A host of prover-h200-hosted's shape: 32 CPUs on one NUMA node, one GPU and 256 GiB of
    memory. The values are invented."""
    shutil.copytree(ROOT / "harness/tests/fixtures/host", root)
    for cpu in range(32):
        topology = root / f"sys/devices/system/cpu/cpu{cpu}/topology"
        topology.mkdir(parents=True, exist_ok=True)
        (topology / "physical_package_id").write_text("0\n")
        (topology / "core_id").write_text(f"{cpu}\n")
    for node in (root / "sys/devices/system/node").glob("node*"):
        (node / "cpulist").write_text("0-31\n" if node.name == "node0" else "\n")
    bus = root / "sys/bus/pci/devices/0000:17:00.0"
    bus.mkdir(parents=True, exist_ok=True)
    (bus / "numa_node").write_text("0\n")
    (root / "sys/devices/system/cpu/smt/active").write_text("0\n")
    (root / "proc/meminfo").write_text("MemTotal:       268435456 kB\nMemFree:        200000000 "
                                       "kB\nMemAvailable:   250000000 kB\n")  # fmt: skip
    return root


def nvml(index: int) -> dict[str, object]:
    return {"pci_bus_id": "00000000:17:00.0", "model": "NVIDIA H200", "count_visible": 1,
            "memory_total_mib": 143771}  # fmt: skip


class Gpus:
    """The bound GPU as the sampler reads it (iproofs.measure.GpuBackend): 80 % busy with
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
    idle: dict[str, object] = {"compute_processes": 0, "memory_used_mib": 0, "util_percent": 0.0}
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


# ---------------------------------------------------------------- the campaign


class Campaign:
    """The campaign's jobs on their hosts (§10.5): the h200 sessions and the CPU verify jobs, each a
    Runner as `iproofs` builds it."""

    def __init__(self, repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.repo, self.tmp = repo, tmp_path
        self.tree = host_tree(tmp_path / "host")
        self.host = gpu_host(monkeypatch, self.tree)
        stub = HERE / "aip_stub.py"
        stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
        inputs = tmp_path / "inputs.json"
        subprocess.run([sys.executable, str(SYSTEM.parent / "fake/write_inputs.py"),
                        str(SYSTEM / "inputs.lock"), str(inputs)], check=True)  # fmt: skip
        source = tmp_path / "src"
        (source / "circuit").mkdir(parents=True)
        self.env = {"IPROOFS_AIP_EXEC": str(stub), "IPROOFS_INPUTS": str(inputs),
                    "IPROOFS_AIP_SRC": str(source),
                    "IPROOFS_AIP_PYTHON": "/opt/python"}  # fmt: skip

    def runner(self, variables: dict[str, str], **kw: Any) -> Runner:
        containers = InProcessRunner(self.repo / "systems" / NAME / "entrypoint", REGISTRY,
                                     env=variables)  # fmt: skip
        return Runner(containers, root=self.repo, registry=REGISTRY, image=IMAGE, **kw)

    def verifier(self) -> Runner:
        """A CPU job on verifier-cpu-hosted: no GPU, the profile's CPUs, strace on PATH (§6.4)."""
        traced = {**self.env, "PATH": f"{fake_strace(self.tmp / 'bin')}{os.pathsep}"
                                      f"{os.environ['PATH']}"}  # fmt: skip
        host = VerifierEnvironment(Host(self.tree, run=lambda _: None, hosted=True), VERIFIER_CPUS)
        return self.runner(traced, env=host)

    def session(self, slot: int, results: Path) -> Path:
        """`iproofs run --session K --keep-io`: one counted session, its commit inside it."""
        level = level_run(self.repo, REGISTRY, "L1", NAME, WORKLOAD, slot)
        runner = self.runner(self.env, env=GpuEnvironment(0, self.host, PROVER_CPUS), hosted=True,
                             level=level, keep_io=True)  # fmt: skip
        spec = JobSpec(NAME, WORKLOAD, 1, PROFILE, 1, False, str(results), RELEASE)
        run = runner.run(spec)
        doc = read(run / "run.json")
        assert doc["status"] == "completed", doc["failure"]
        assert REGISTRY.errors("manifest/1", read(run / "manifest.json")) == []
        return run

    def verify(self, run: Path) -> None:
        """The CPU jobs of one kept session: its re-verify, the suite's seed, the C1 and C2 part and
        the merge."""
        reverify_run(self.verifier(), run)
        draw_seed(REGISTRY, run)
        part = controls_for_run(self.verifier(), run, only=["C1,C2"])
        merge_controls(REGISTRY, run, [part])


def publish(run: Path) -> Path:
    """`hf-job.sh publish` of a session (docs/runbooks/publish-proofs.py): its proofs and verifier
    files found by content among the kept files, and `published.json` naming where they went;
    the dataset upload itself is the test double (no network)."""
    scratch = run.parent / f".publish-{run.name}"
    scratch.mkdir()
    found = plan(run, [run / "io/proofs", run / "commitment/verifier"], scratch)
    assert found.not_kept == []  # every proof of the session, by content
    doc = record(run, found, DATASET, "0" * 40, f"{NAME}/{run.name}")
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


def store_baseline(repo: Path, monkeypatch: pytest.MonkeyPatch, seconds: float) -> None:
    """The rung's serving run (§4.5), its full load `seconds` GPU-seconds a reply (a test double
    for `iproofs.baseline.full_load`'s reading of its ladder)."""
    level = load_level(repo, "L1", registry=REGISTRY)
    run = repo / "results" / RELEASE / "ref-serve" / "2026-12-18-ref-serve-stub-serving-1"
    serving_baseline_run(repo, run, level.rung(RUNG).serving, record_level(repo, level, RUNG))
    load = full_load_of(seconds, "serving-h200x1-hosted")
    monkeypatch.setattr("iproofs.baseline.full_load", lambda run_dir, level: load)


def store_top_tokens(repo: Path, replies: list[list[int]]) -> None:
    """The rung's fidelity run record and reference replies (§7.1), and its top-token scores
    (§7.4) as `iproofs top-token` stores them: at each of the 3·N
    prompts, the reference's top token is the row's own at every position but the first."""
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
    lines = [{"key": score_key(ident, PROMPTS_DIGEST, i, reply),
              "top": [reply[0] + 1, *reply[1:]]} for i, reply in enumerate(replies)]  # fmt: skip
    (folder / "scores-vllm-1.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))


def board_row(repo: Path) -> dict[str, Any]:
    """`iproofs validate` on the row's own records, then `iproofs release board`: the row, with
    its rung's baseline block."""
    rows = [f"results/{RELEASE}/{NAME}", f"systems/{NAME}", f"workloads/{WORKLOAD}.yaml",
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
    """Three sessions of five, each verified on verifier-cpu-hosted, published and imported: the row
    lacks no figure. By hand, from the test doubles: the split is read from the marks; the GPU is
    80 % busy with 1,000 MiB in use and the cgroup holds 2 GiB (#12); the baseline serves a reply in
    0.5 GPU-seconds (#9); the reference agrees with each of the 15 replies at 7 of its 8 positions
    (#16); C1 at its three positions and C2 refused every trial."""
    c = Campaign(repo, tmp_path, monkeypatch)
    results = tmp_path / "job/results"
    monkeypatch.setattr("iproofs.commands.results.JOB_ROOT", f"{results}/")
    sessions = [c.session(slot, results) for slot in range(1, SLOTS + 1)]
    for run in sessions:
        c.verify(run)
        publish(run)
    imported = [import_run(run, repo / "results", RELEASE) for run in sessions]
    pin_identity(repo, imported[0])
    store_baseline(repo, monkeypatch, 0.5)
    store_top_tokens(repo, claimed_replies(imported))
    commit_tree(repo)

    row = board_row(repo)
    assert row["incomplete"] == [], row["incomplete"]
    assert [(s["slot"], s["units"]) for s in row["sessions"]] == [(k, 1) for k in (1, 2, 3)]
    assert row["split"]["source"] == "marks"
    device = row["device"]
    assert (value(device["gpu_util_mean"]), value(device["gpu_memory_peak"]),
            value(device["host_memory_peak"])) == (80.0, 1000.0, 2.0)  # fmt: skip
    assert value(row["baseline"]["seconds_per_reply"]) == 0.5
    top = row["top_token"]
    assert top["n"] == SLOTS * N
    assert row["security"]["words"] == CARD["security"]["level"]
    checks = row["checks"]
    assert [checks[k]["state"] for k in ("run", "prompt", "reply")] == ["held"] * 3
    assert {(t["control"], t["position"]): (t["refused"], t["trials"])
            for k in ("prompt", "reply") for t in checks[k]["trials"]} == {
        ("C2", None): (9, 9), ("C1", "first"): (9, 9), ("C1", "last"): (9, 9),
        ("C1", "interior"): (9, 9)}  # fmt: skip
