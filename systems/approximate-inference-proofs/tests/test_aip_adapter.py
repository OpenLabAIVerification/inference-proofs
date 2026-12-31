"""The adapter against a stand-in for upstream's programs."""

import json
import struct
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from aip_fixtures import (
    PROMPTS,
    REAL_STATEMENT,
    SHAPE,
    SYSTEM,
    load,
    model_bytes,
    recorded,
    write_prompts,
)

from iproofs.schema import SchemaRegistry

RUN_ID = "2026-12-30-approximate-inference-proofs-l1-gpt2-p512-o512-prover-h200-hosted-1"
PERTURBATION = {"tensor": "wte.weight", "index": 0, "old": 1, "new": 2, "unit": "code",
                "digest_w": "w", "digest_w_prime": "w2", "digest_tool": None}  # fmt: skip
REGISTRY = SchemaRegistry.from_tree(SYSTEM.parents[1] / "schema")


@pytest.fixture
def adapter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    return load(tmp_path, monkeypatch)


def step(adapter: ModuleType, sub: str, **fields: Any) -> dict[str, Any]:
    job = {"schema": "adapter-job/1", "contract": "adapter/1", "subcommand": sub, "control": False,
           "run_id": RUN_ID,
           "workload": {"id": "l1-gpt2-p512-o512", "version": 1},
           "shape": SHAPE, **fields}  # fmt: skip
    assert REGISTRY.errors("adapter-job/1", job) == []
    adapter.host("/io/job.json").write_text(json.dumps(job))
    adapter.sys.argv = ["entrypoint", sub, "/io/job.json", "/io/out.json"]
    assert adapter.main() == 0
    out: dict[str, Any] = json.loads(adapter.host("/io/out.json").read_text())
    assert REGISTRY.errors("adapter-out/1", out) == []
    return out


def prove(adapter: ModuleType, c: dict[str, Any], n: int = 5, **over: Any) -> dict[str, Any]:
    return step(adapter, "prove", commitment_id=c["commitment_id"], prover_files=c["prover_files"],
                model_dir="/models", prompts_file=write_prompts(adapter, PROMPTS[:n]), batch_size=1,
                batches=n, **over)  # fmt: skip


def verify(adapter: ModuleType, c: dict[str, Any], proof: dict[str, Any], **over: Any) -> str:
    i = proof["request_index"]
    fields = {"commitment_id": c["commitment_id"], "verifier_files": recorded(adapter, c),
              "proof_dir": f"/io/proofs/{proof['proof_id']}", "request": PROMPTS[i],
              "claimed_output": proof["claimed_output"], **over}  # fmt: skip
    return str(step(adapter, "verify", **fields)["verdict"])


def changed(ids: list[int], at: int) -> list[int]:
    return [*ids[:at], (ids[at] + 1) % 50257, *ids[at + 1 :]]


def test_info(adapter: ModuleType) -> None:
    assert step(adapter, "info")["system"] == "approximate-inference-proofs"


def test_a_session_is_accepted_and_every_change_refused(adapter: ModuleType) -> None:
    c = step(adapter, "commit", model_dir="/models")
    out = prove(adapter, c)
    assert [p["proof_id"] for p in out["proofs"]] == [f"req-{i}" for i in range(5)]
    assert all(len(p["claimed_output"]) == 512 for p in out["proofs"])
    assert {p["name"] for p in out["phases"]} >= {"generation", "instance", "witness", "proof"}
    assert all(verify(adapter, c, p) == "accept" for p in out["proofs"])
    p = out["proofs"][0]
    for at in (0, 255, 511):
        assert verify(adapter, c, p, claimed_output=changed(p["claimed_output"], at)) == "reject"
        assert verify(adapter, c, p, request=changed(PROMPTS[0], at)) == "reject"


def test_only_the_proof_is_released(adapter: ModuleType) -> None:
    """The verifier must not be handed the prover's own account of the request."""
    prove(adapter, step(adapter, "commit", model_dir="/models"), 1)
    assert [f.name for f in adapter.host("/io/proofs/req-0").iterdir()] == ["proof.bin"]


def test_the_statement_is_upstreams_format(adapter: ModuleType) -> None:
    real = REAL_STATEMENT.read_bytes()
    assert len(real) == 44 + 2 * (4 + 512 * 8)
    prompt = list(struct.unpack_from("<512Q", real, 48))
    reply = list(struct.unpack_from("<512Q", real, 48 + 4096 + 4))
    assert prompt[:3] == [464, 26450, 1364]
    assert adapter.statement(prompt, reply) == real


def test_another_models_proof_is_refused(adapter: ModuleType) -> None:
    c = step(adapter, "commit", model_dir="/models")
    adapter.host("/models/model.safetensors").write_bytes(model_bytes(change=9))
    with pytest.raises(SystemExit, match="not the one commit read"):
        prove(adapter, c, 1)
    control = {"id": "P1", "perturbation": PERTURBATION}
    out = prove(adapter, c, 1, control=control)
    assert verify(adapter, c, out["proofs"][0]) == "reject"


def test_a_missing_proof_is_an_invalid_call(adapter: ModuleType) -> None:
    c = step(adapter, "commit", model_dir="/models")
    p = prove(adapter, c, 1)["proofs"][0]
    assert verify(adapter, c, p, proof_dir="/io/proofs/none") == "invalid_call"


def test_a_near_tie_names_the_refusal(adapter: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    c = step(adapter, "commit", model_dir="/models")
    monkeypatch.setenv("IPROOFS_AIP_STUB", "tie")
    with pytest.raises(SystemExit, match="refused the reply"):
        prove(adapter, c, 1)


@pytest.mark.parametrize(
    ("code", "report", "want"),
    [(0, {"verdict": "accept"}, "accept"),
     (1, {"verdict": "reject", "reason": "sum-check"}, "reject"),
     (101, {}, "no_verdict"), (0, {}, None), (1, {}, None), (2, {}, None), (-9, {}, None),
     (1, {"verdict": "accept"}, None), (0, {"verdict": "reject"}, None),
     (1, {"verdict": "reject", "reason": "instance: bad"}, None)],
)  # fmt: skip
def test_verdicts(adapter: ModuleType, code: int, report: dict[str, Any], want: str | None) -> None:
    assert adapter.verdict_of(code, report) == want


@pytest.mark.parametrize("knob", ["silent", "bad-instance"])
def test_an_outcome_nobody_documents_is_no_verdict(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch, knob: str
) -> None:
    c = step(adapter, "commit", model_dir="/models")
    p = prove(adapter, c, 1)["proofs"][0]
    monkeypatch.setenv("IPROOFS_AIP_STUB", knob)
    with pytest.raises(SystemExit, match="does not map"):
        verify(adapter, c, p)
