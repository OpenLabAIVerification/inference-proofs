"""The toy trial (workload flashprove-toy): upstream's toy of fastest through the same
subcommands, no source change and no flag of its own. commit makes it with `run/toy.py make OUT
--fastest` and sets it up as U/run/toy.py L7 does, reading nothing of /models; no Lean is needed;
its key takes --toy, which no call may pass, so verifier_setup makes nothing and verify has no
verdict."""

import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from flashprove_fixtures import commands, load, run_step, scripts

TOY = {"id": "flashprove-toy", "version": 1}
SHAPE = {"prompt_tokens": 15, "output_tokens": 8, "batch_size": 2, "batches_per_session": 1,
         "context_window": 24}  # fmt: skip
# a prompt of 16 tokens fits the toys (U/run/toy.py L9), the made-up start token first
PROMPTS = [[5, *[(7 * i + k) % 400 + 10 for k in range(15)]] for i in range(2)]


@pytest.fixture
def adapter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    module = load(tmp_path, monkeypatch, lean=False)
    monkeypatch.setenv("IPROOFS_MODELS", str(tmp_path / "no-models"))  # the toy reads none
    return module


def step(adapter: ModuleType, sub: str, **fields: Any) -> dict[str, Any]:
    return run_step(adapter, sub, per_batch=2, workload=TOY, shape=SHAPE, **fields)


def trial(adapter: ModuleType) -> dict[str, Any]:
    step(adapter, "setup")
    c = step(adapter, "commit", model_dir="/models")
    adapter.host("/io/proved-prompts.jsonl").write_text("".join(json.dumps(p) + "\n"
                                                                for p in PROMPTS))  # fmt: skip
    p = step(adapter, "prove", commitment_id=c["commitment_id"], model_dir="/models",
             prover_files=c["prover_files"], prompts_file="/io/proved-prompts.jsonl",
             batch_size=2, batches=1)  # fmt: skip
    return {"commit": c, "prove": p}


def test_the_toy_is_made_and_set_up_as_upstream_runs_it(adapter: ModuleType) -> None:
    done = trial(adapter)
    s, py = "/io/state", "/opt/venv/bin/python3"
    assert commands(adapter)[:2] == [
        [py, "/src/run/toy.py", "make", f"{s}/toy", "--fastest"],
        [py, "/src/run/setup.py", f"{s}/toy/maverick", f"{s}/toy/plan", f"{s}/site",
         "--safeguards", f"{s}/toy/guard", "--cards"],
    ]  # fmt: skip
    assert scripts(adapter)[2:] == ["run/reply.py", "run/prove.py"]
    assert done["commit"]["warnings"] == [adapter.TOY_TRIAL]
    assert len(done["prove"]["proofs"]) == 2


def test_a_second_toy_commit_finds_the_site(adapter: ModuleType) -> None:
    made = trial(adapter)["commit"]
    before = len(commands(adapter))
    again = step(adapter, "commit", model_dir="/models",
                 setup_state={"commitment_id": made["commitment_id"]})  # fmt: skip
    assert len(commands(adapter)) == before
    assert again["commitment_id"] == made["commitment_id"]


def test_the_toys_checks_have_no_verdict_without_toy(adapter: ModuleType) -> None:
    done = trial(adapter)
    c = done["commit"]
    adapter.host("/io/verifier-home").mkdir()
    before = len(commands(adapter))
    made = step(adapter, "verifier_setup", commitment_id=c["commitment_id"],
                verifier_files=c["verifier_files"], verifier_home="/io/verifier-home")  # fmt: skip
    assert (made["ready"], len(made["warnings"]), len(commands(adapter))) == (True, 1, before)
    out = step(adapter, "verify", commitment_id=c["commitment_id"],
               verifier_files=c["verifier_files"], request=PROMPTS[0],
               claimed_output=done["prove"]["proofs"][0]["claimed_output"],
               proof_dir="/io/proofs/req-0", verifier_home="/io/verifier-home")  # fmt: skip
    assert (out["verdict"], out["raw_exit_code"]) == ("no_verdict", 3)
    check = commands(adapter)[-1]
    assert check[3] == "/io/verifier-home/public/kit.txz"
    assert "--toy" not in check
