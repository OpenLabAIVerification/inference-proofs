"""ref-fidelity's top-token call (STANDARD.md §7.4) on CPU against a scripted llama-server: one
keyed line per request, the converted file's digest, and a conversion other than the one earlier
runs of the identity recorded."""

import hashlib
import json
from pathlib import Path
from types import ModuleType
from typing import Any, ClassVar

import pytest
import test_ref_fidelity as shared
from test_ref_fidelity import REGISTRY, fake_tools

adapter = shared.adapter  # the fixture, under its name

V = 8
PROMPTS = [[i] * 512 for i in range(1, 4)]
# each reply continues its prompt by adding 1 modulo 8, the scripted reference's own top token
REPLIES = [[(p[0] + 1 + t) % V for t in range(512)] for p in PROMPTS]


class Forced:
    """`/completion` for a prompt of token ids: the top token after the last id is that id
    plus 1 modulo 8."""

    requests: ClassVar[list[dict[str, Any]]] = []

    def __init__(self, model: Path, slots: int, ctx: int, log: Path) -> None:
        assert ctx == 512 + 512 + 64

    def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        assert path == "/completion"
        Forced.requests.append(body)
        prefix = body["prompt"]
        assert isinstance(prefix, list)
        assert all(isinstance(t, int) for t in prefix)
        return {"tokens": [(prefix[-1] + 1) % V], "stop_type": "limit"}

    def stop(self) -> None:
        pass


# the converter of fake_tools writes this file: its sha256 is the converted reference's
CONVERTED = "sha256:" + hashlib.sha256(b"model reference").hexdigest()


def job(io: Path, replies: list[list[int]], **more: object) -> dict[str, object]:
    requests = [{"key": f"sha256:{i:064x}", "prompt": p, "reply": r}
                for i, (p, r) in enumerate(zip(PROMPTS, replies, strict=True))]  # fmt: skip
    (io / "requests.jsonl").write_text("".join(json.dumps(r) + "\n" for r in requests))
    return {"subcommand": "prove", "call": "top-token", "rung": "llama-3.1-8b",
            "model_dir": "/models", "dtype": "bf16", "requests_file": "/io/requests.jsonl",
            "slots": 2, **more}  # fmt: skip


def scores(io: Path) -> dict[str, list[int]]:
    lines = (io / "top-token/scores.jsonl").read_text().splitlines()
    return {d["key"]: d["top"] for d in map(json.loads, lines)}


def test_each_request_gives_one_keyed_line_of_top_tokens(
    adapter: ModuleType, tmp_path: Path
) -> None:
    io = tmp_path / "io"
    fake_tools(adapter, fail=set())
    Forced.requests = []
    setattr(adapter, "make_server", Forced)  # noqa: B010
    # the second reply is the reference's own; the others leave it at token 0
    replies = [[0] * 512, REPLIES[1], [0] * 512]
    out = adapter.prove(job(io, replies))
    assert REGISTRY.errors("adapter-out/1", out) == []
    assert [p["name"] for p in out["phases"]] == ["convert", "top_token"]
    found = scores(io)
    assert sorted(found) == [f"sha256:{i:064x}" for i in range(3)]
    # the scripted model's top token is the last id plus 1 modulo 8, conditioned on the reply
    assert found[f"sha256:{1:064x}"] == REPLIES[1]
    assert found[f"sha256:{0:064x}"] == [2] + [1] * 511
    status = json.loads((io / "top-token/status.json").read_text())
    assert status == {"reference_gguf": CONVERTED}
    assert not (io / "work/reference.gguf").exists()
    # greedy, token ids, no list: one request per position
    assert {r["n_probs"] for r in Forced.requests} == {0}
    assert {tuple(r["samplers"]) for r in Forced.requests} == {("temperature",)}
    assert len(Forced.requests) == 3 * 512


def test_another_conversion_of_the_identity_stops_the_call(
    adapter: ModuleType, tmp_path: Path
) -> None:
    io = tmp_path / "io"
    fake_tools(adapter, fail=set())
    Forced.requests = []
    setattr(adapter, "make_server", Forced)  # noqa: B010
    with pytest.raises(SystemExit, match="earlier runs of this reference identity converted"):
        adapter.prove(job(io, REPLIES, expect_reference_gguf="sha256:" + "0" * 64))
    assert Forced.requests == []
    assert not (io / "top-token/scores.jsonl").exists()
    assert json.loads((io / "top-token/status.json").read_text())["reference_gguf"] == CONVERTED
    # the same conversion goes on
    adapter.prove(job(io, REPLIES, expect_reference_gguf=CONVERTED))
    assert len(scores(io)) == 3
