"""The FlashProve 2 adapter through the harness's Runner (STANDARD.md §10.1, §10.5): an in-place
setup run, then a session on its state, then a re-verify of the kept proofs on a verifier host,
with every upstream program the stub of flashprove_stub.py. The harness reads commit's files
under /io/state where they lie, leaves nothing beside it in io, verifies each proof after the
verifier made its own key once (§6.4), and records the figures it computes.

The rung's workload names 748 GiB of weights, which no CPU test holds, so this runs in a copy
of the tree whose system.yaml also lists a workload of the fake's toy model (the fake's own
corpus, 8 prompt ids and one reply token); everything else is the tree's."""

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from flashprove_fixtures import HERE, ROOT, SYSTEM

from iproofs.adapter import InProcessRunner
from iproofs.level import CONSTANT_GROUPS
from iproofs.provenance import Host
from iproofs.runner import (
    VERIFIER_HOME,
    JobSpec,
    LevelRun,
    Runner,
    VerifierEnvironment,
    reverify_run,
)
from iproofs.schema import SchemaRegistry
from iproofs.setups import ARCHIVE, load_setup

REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")
IMAGE = "local/in-process@sha256:" + "0" * 64
WORKLOAD = "flashprove-stub-ci"
COPY = ["schema", "systems/flashprove", "systems/fake", "workloads", "reference", "levels",
        "harness/tests/fixtures/prompts", "uv.lock", "pyproject.toml"]  # fmt: skip
CONSTANTS = {group: "sha256:" + str(i) * 64 for i, group in enumerate(CONSTANT_GROUPS)}
HOST = Host(ROOT / "harness/tests/fixtures/host", run=lambda _: None, hosted=True)
CI_LIMITS = {"info": 60, "setup": 60, "commit": 120, "prove": 120, "verify": 60,
             "verifier_setup": 120}  # fmt: skip


def stub_workload() -> dict[str, object]:
    """fake-tiny-ci's model, corpus and prompts, for flashprove: one batch of six, and a
    context of 8 + 1 + 1 positions (the start token, §3.2)."""
    doc = yaml.safe_load((ROOT / "workloads/fake-tiny-ci.yaml").read_text())
    doc["id"], doc["systems"] = WORKLOAD, ["flashprove"]
    doc["shape"] = {"prompt_tokens": 8, "output_tokens": 1, "batch_size": 6,
                    "batches_per_session": 1, "context_window": 10}  # fmt: skip
    return dict(doc)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    repo = tmp_path / "repo"
    for rel in COPY:
        src, dst = ROOT / rel, repo / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*-plan.yaml"))
        else:
            shutil.copy(src, dst)
    (repo / f"workloads/{WORKLOAD}.yaml").write_text(yaml.safe_dump(stub_workload()))
    system = repo / "systems/flashprove/system.yaml"
    pin = yaml.safe_load(system.read_text())
    pin["workloads"] = [*pin["workloads"], WORKLOAD]
    system.write_text(yaml.safe_dump(pin, sort_keys=False))
    plan = repo / "systems/flashprove/plan.yaml"
    tree = yaml.safe_load(plan.read_text())
    tree["time_limits_s"]["ci-cpu"] = CI_LIMITS
    tree["time_limits_s"]["verifier-cpu-hosted"] |= CI_LIMITS
    plan.write_text(yaml.safe_dump(tree, sort_keys=False))
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", "fixture", "--no-gpg-sign"], check=True)
    monkeypatch.chdir(repo)
    return repo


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


def lean_inputs(tmp_path: Path) -> Path:
    """The job's loaded inputs (iproofs inputs load): lean/MANIFEST and lean/programs/."""
    lean = tmp_path / "loaded/lean"
    (lean / "programs").mkdir(parents=True)
    (lean / "programs/klv").write_text("stub klv\n")
    (lean / "MANIFEST").write_text("0" * 64 + "  0644  klv\n")
    return tmp_path / "loaded"


def test_an_in_place_setup_a_session_and_a_reverify_through_the_runner(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("IPROOFS_CACHE", str(tmp_path / "cache"))
    root, inputs, env = tmp_path / "in-place", lean_inputs(tmp_path), adapter_env(tmp_path)
    containers = InProcessRunner(repo / "systems/flashprove/entrypoint", REGISTRY, env=env)
    spec = JobSpec("flashprove", WORKLOAD, 1, "ci-cpu", 1, False, str(tmp_path / "results"),
                   "v0.1")  # fmt: skip

    def runner(**kw: object) -> Runner:
        return Runner(
            containers,
            root=repo,
            registry=REGISTRY,
            image=IMAGE,
            in_place=root,
            inputs=inputs,
            **kw,
        )  # type: ignore[arg-type]

    made = runner().make_setup(spec)
    record = json.loads((made / "setup.json").read_text())
    assert record["status"] == "completed", record.get("failure")
    assert REGISTRY.errors("setup/1", record) == []
    assert (record["in_place"], record["archive"]) == (True, None)
    assert not (made / ARCHIVE).exists()
    site = root / "setup/state"
    assert (site / "site/private/weights").is_file()  # the site stays where commit made it
    assert sorted(p.name for p in (made / "commitment/verifier").iterdir()) == [
        "commitments.json", "public.tar", "text.tar"]  # fmt: skip

    setup = load_setup(made, REGISTRY)
    plain = runner(setup=setup).run(spec)  # a plain run verifies in its own job
    doc = json.loads((plain / "run.json").read_text())
    assert doc["status"] == "completed", doc["failure"]
    assert {p["verdict"] for p in doc["proofs"]} == {"accept"}
    assert not (plain / VERIFIER_HOME).exists()  # the verifier's home is the job's alone

    session = LevelRun("L1", "sha256:" + "b" * 64, CONSTANTS, "stub-rung", 1, 3, 6, 8, 1)
    run = runner(setup=setup, level=session, keep_io=True).run(spec)
    doc = json.loads((run / "run.json").read_text())
    assert doc["status"] == "completed", doc["failure"]
    manifest = json.loads((run / "manifest.json").read_text())
    assert REGISTRY.errors("manifest/1", manifest) == []
    assert {p["verdict"] for p in doc["proofs"]} == {None}  # §6.4: verified in another job
    assert doc["metrics"]["tokens_covered_total"]["value"] == 6 * (
        1 + 8 + 1
    )  # start, prompt, reply
    assert doc["metrics"]["proof_bytes_per_request"]["value"] > 0

    (run / "io/state").unlink()  # the kept run, as a verify job downloads it
    traced = {**env, "PATH": f"{fake_strace(tmp_path / 'bin')}{os.pathsep}{os.environ['PATH']}"}
    verifier = Runner(InProcessRunner(repo / "systems/flashprove/entrypoint", REGISTRY,
                                      env=traced),
                      root=repo, registry=REGISTRY, image=IMAGE, inputs=inputs,
                      env=VerifierEnvironment(HOST, 3))  # fmt: skip
    again = json.loads(reverify_run(verifier, run).read_text())
    assert REGISTRY.errors("reverify/1", again) == []
    assert {p["verdict"] for p in again["proofs"]} == {"accept"}
    # §6.4: the verifier's key, made once in the job for its six checks, timed apart
    (once,) = again["verifier_setups"]
    assert once["commitment_id"] == manifest["commitment"]["commitment_id"]
    assert once["seconds"] > 0
    assert not (run / VERIFIER_HOME).exists()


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
