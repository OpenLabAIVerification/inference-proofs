"""The prover identity (STANDARD.md §11.1): what changes its digest and what does not, on hand
lines and on two runs of the fake; the key of records made before STANDARD.md (§11.4)."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from test_prover_side import ENV, commit, repo

from iproofs import identity
from iproofs.adapter import InProcessRunner
from iproofs.runner import JobSpec, Runner
from iproofs.schema import SchemaRegistry

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")
RUN = "2026-12-09-fake-fake-tiny-ci-ci-cpu-1"
FIXED = {
    "upstream_commit": "a" * 40,
    "base": "ghcr.io/example/prover@sha256:" + "b" * 64,
    "model_digest": "sha256:" + "c" * 64,
    "shape": {"batch_size": 2, "batches": 3},
}


def line(**changes: Any) -> dict[str, Any]:
    """One command-log line of a prove call, as the runner keeps it."""
    doc: dict[str, Any] = {
        "sub": "prove",
        "argv": ["prover", "--threads", "8", "--prompt", "hello", f"/io/.staging-{RUN}/out"],
        "request_args": [4],
        "cwd": "/io",
        "env": {"OMP_NUM_THREADS": "8", "CUDA_VISIBLE_DEVICES": "0,1", "HF_TOKEN": "t"},
        "devices": 2,
        "inputs": {"weights.bin": "sha256:" + "d" * 64},
    }
    return doc | changes


def digest(*lines: dict[str, Any], fixed: dict[str, Any] = FIXED, run_id: str = RUN) -> object:
    return identity.key(fixed, lines, identity.SESSION_CALLS, run_id)["digest"]


def test_the_key_holds_the_fixed_fields_and_the_reduced_calls() -> None:
    key = identity.key(FIXED, [line()], identity.SESSION_CALLS, RUN)
    assert {k: key[k] for k in identity.FIXED} == FIXED
    assert key["calls"] == {"commit": [], "prove": [{
        "argv": ["prover", "--threads", "8", "--prompt", "<request>", "<run>"], "cwd": "/io",
        "env": {"OMP_NUM_THREADS": "8", "CUDA_VISIBLE_DEVICES": 2}, "devices": 2,
        "inputs": {"weights.bin": "sha256:" + "d" * 64}}]}  # fmt: skip


@pytest.mark.parametrize(
    "same",
    [
        lambda: digest(line(argv=["prover", "--threads", "8", "--prompt", "other",
                                  f"/io/.staging-{RUN}/out"])),  # a request argument
        lambda: digest(line(argv=["prover", "--threads", "8", "--prompt", "hello",
                                  "/io/.staging-2026-12-10-fake-fake-tiny-ci-ci-cpu-2/out"]),
                       run_id="2026-12-10-fake-fake-tiny-ci-ci-cpu-2"),  # another run id
        lambda: digest(line(env={"OMP_NUM_THREADS": "8", "CUDA_VISIBLE_DEVICES": "2,3",
                                 "HF_TOKEN": "other"})),  # other devices of one count, a secret
        lambda: digest(line(), line(sub="verify")),  # a call the session does not key on
    ],
)  # fmt: skip
def test_what_does_not_change_the_digest(same: Callable[[], object]) -> None:
    assert same() == digest(line())


@pytest.mark.parametrize(
    "other",
    [
        lambda: digest(line(argv=["prover", "--threads", "8", "--fast", "--prompt", "hello",
                                  f"/io/.staging-{RUN}/out"], request_args=[5])),  # a flag
        lambda: digest(line(argv=["prover", "--threads", "16", "--prompt", "hello",
                                  f"/io/.staging-{RUN}/out"])),  # a thread count
        lambda: digest(line(env={"OMP_NUM_THREADS": "16", "CUDA_VISIBLE_DEVICES": "0,1"})),
        lambda: digest(line(devices=1)),  # the GPUs the harness gave the call
        lambda: digest(line(inputs={"weights.bin": "sha256:" + "e" * 64})),  # an input
        lambda: digest(line(), line(sub="commit")),  # one more keyed call
        lambda: digest(line(), fixed={**FIXED, "base": "ghcr.io/example/other@sha256:" + "b" * 64}),
        lambda: digest(line(), fixed={**FIXED, "upstream_commit": "f" * 40}),
        lambda: digest(line(), fixed={**FIXED, "model_digest": "sha256:" + "0" * 64}),
        lambda: digest(line(), fixed={**FIXED, "shape": {"batch_size": 1, "batches": 6}}),
    ],
)  # fmt: skip
def test_what_changes_the_digest(other: Callable[[], object]) -> None:
    assert other() != digest(line())


def test_a_stored_setup_keys_a_session_that_loaded_it() -> None:
    plain = identity.key(FIXED, [line()], identity.SESSION_CALLS, RUN)
    loaded = identity.key(FIXED, [line()], identity.SESSION_CALLS, RUN, setup="sha256:" + "1" * 64)
    assert plain["digest"] != loaded["digest"]


def test_sash_sessions_and_their_setup_share_one_legacy_key() -> None:
    """§11.4: SASH's 2026-11-27 sessions and the setup they loaded predate the identity block;
    keyed the old way they are one prover, the one system.yaml names."""
    preview = ROOT / "preview/sash"
    setup = json.loads((preview / "setup/setup.json").read_text())
    sessions = [json.loads(p.read_text()) for p in sorted(preview.glob("slot-*/manifest.json"))]
    assert sessions
    named = yaml.safe_load((ROOT / "systems/sash/system.yaml").read_text())["identity"]["session"]
    assert {identity.of_run(s) for s in sessions} == {identity.legacy_digest(setup)} == {named}
    assert named.startswith(identity.LEGACY)


def pin_base(r: Path) -> None:
    path = r / "systems/fake/system.yaml"
    base = {"repository": "ghcr.io/example/fake", "digest": "sha256:" + "b" * 64}
    path.write_text(yaml.safe_dump({**yaml.safe_load(path.read_text()), "base": base}))
    commit(r, "base")


def manifest(r: Path, image: str, repetition: int) -> dict[str, Any]:
    containers = InProcessRunner(r / "systems/fake/entrypoint", REGISTRY, env=ENV)
    runner = Runner(containers, root=r, registry=REGISTRY, image=image)
    spec = JobSpec("fake", "fake-tiny-ci", 1, "ci-cpu", repetition, False, str(r / "results"),
                   "v0.1")  # fmt: skip
    doc: dict[str, Any] = json.loads((runner.run(spec) / "manifest.json").read_text())
    return doc


def test_two_runs_over_one_base_in_two_images_are_one_prover(tmp_path: Path) -> None:
    """§11.2: the image ref, the run id and the harness commit are recorded, never keyed; the
    prompts each prove line carries are arguments the adapter marks (`request_args`), so two
    runs on other prompts are one prover too (§11.1)."""
    r = repo(tmp_path)
    pin_base(r)
    first = manifest(r, "local/one@sha256:" + "1" * 64, 1)
    (r / "harness/NOTE").write_text("another harness commit\n")
    commit(r, "harness")
    second = manifest(r, "local/two@sha256:" + "2" * 64, 2)
    assert first["system"]["image"]["ref"] != second["system"]["image"]["ref"]
    assert first["harness"]["git_commit"] != second["harness"]["git_commit"]
    assert first["identity"]["base"] == "ghcr.io/example/fake@sha256:" + "b" * 64
    assert first["workload"]["prompt_set_digest"] != second["workload"]["prompt_set_digest"]
    assert identity.of_run(first) == identity.of_run(second)
    prove = first["identity"]["calls"]["prove"]  # the fake's own prove lines are keyed
    assert prove[0]["argv"] == ["fake-prover", "prove", "--request", "<request>", "--prompt",
                                "<request>"]  # fmt: skip
