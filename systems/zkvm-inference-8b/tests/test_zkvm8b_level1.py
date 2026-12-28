"""Level 1 (STANDARD.md §3) on CPU for Llama 3.1 8B Instruct: a session of five requests with one
proof released per request, the end token kept in the reply, the commit and verify wiring (a reused
setup included), the model's description and the session's settings on each `tensor` call, the
verdict of each documented signal of the verifier (INV-ADAPTER-9), the controls C1 to C5 and P1's
path (C8 needs a proof of two parts or more), and perturb (§6.2) with W''s commit held to the
one-time check, for build B (`tensor`, `tensor-model-verify`). Every upstream process is
zkvm8b_stub.py."""

import hashlib
import json
import os
import shutil
import struct
import subprocess
import time
from fractions import Fraction
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml
import zkvm8b_stub as stub
from zkvm8b_fixtures import (
    INDEX,
    ROOT,
    ROW0,
    SHARDS,
    SYSTEM,
    TENSOR,
    bf16_bits,
    commands,
    load,
    logged,
    run_step,
    write_model,
)

from iproofs.adapter import check_requests
from iproofs.derive import whole_phases
from iproofs.errors import IProofsError
from iproofs.model import AdapterOut

PROMPTS = [[(i * 131 + k * 17) % stub.VOCAB for k in range(512)] for i in range(5)]
CHANGE = (f"one BF16 weight of {TENSOR}, moved by the fewest BF16 steps that change its int8 code "
          "by one and not its row's scale")  # fmt: skip
WEIGHTS = "/io/state/llama3-8b-instruct-int.bin"
DESCRIPTION = "/src/descriptions/llama-3.1-8b-instruct.txt"
# the session's settings of the model's section (INTEGRATION.md L195-L196 at the pin)
SETTINGS = {"CARD_TREES": "card", "CARD_WITNESS": "card", "CARD_MEMORY": "21",
            "CARD_SP1": "overlap"}  # fmt: skip
# tensor-model-verify's refusal words at the pin (crates/tensor-model-verifier/src/lib.rs, `word`)
WORDS = ("file", "version", "kind", "shape", "program", "exit-code", "public-values", "proof",
         "not-a-claim", "claim-version", "claim-mode", "claim-root", "claim-semantics",
         "claim-requests", "claim-prompt", "claim-reply", "description")  # fmt: skip


@pytest.fixture
def adapter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    return load(tmp_path, monkeypatch)


def session(adapter: ModuleType, prompts: list[list[int]] = PROMPTS) -> dict[str, Any]:
    adapter.host("/io/prompts.jsonl").write_text("".join(json.dumps(p) + "\n" for p in prompts))
    s = run_step(adapter, "setup")
    c = run_step(adapter, "commit", model_dir="/models")
    p = run_step(adapter, "prove", commitment_id=c["commitment_id"], model_dir="/models",
                 prover_files=c["prover_files"], prompts_file="/io/prompts.jsonl",
                 batch_size=1, batches=len(prompts))  # fmt: skip
    return {"setup": s, "commit": c, "prove": p}


def verify(adapter: ModuleType, c: dict[str, Any], i: int, reply: list[int],
           **over: Any) -> dict[str, Any]:  # fmt: skip
    fields = {"commitment_id": c["commitment_id"], "verifier_files": c["verifier_files"],
              "request": PROMPTS[i], "claimed_output": reply, "proof_dir": f"/io/proofs/req-{i}",
              **over}  # fmt: skip
    return run_step(adapter, "verify", **fields)


def description_file(adapter: ModuleType) -> Path:
    """The file DESCRIPTION names, where the tests map the image's descriptions."""
    return Path(adapter.mapped(adapter.DESCRIPTION))


# ------------------------------------------------------------------ session


def test_setup_makes_nothing_and_commit_converts(adapter: ModuleType) -> None:
    """A session that reuses a setup restores /io/state after the setup step and refuses one that
    holds files (the harness's iproofs.setups), so setup writes nothing and commit converts, with
    upstream's Llama 3 converter as scripts/m30-setup.sh L244-L245 calls it."""
    out = run_step(adapter, "setup")
    assert (out["ready"], out["warnings"]) == (True, [])
    assert commands(adapter) == []
    assert not adapter.host("/io/state").exists()
    c = run_step(adapter, "commit", model_dir="/models")
    record = json.loads(adapter.host("/io/state/converted.json").read_text())
    assert sorted(record["model_files"]) == sorted([INDEX, *SHARDS, "config.json"])
    assert adapter.host(WEIGHTS).read_bytes().startswith(stub.MAGIC)
    convert, root = logged(adapter)
    assert convert["argv"] == [
        "/opt/zkvm-inference/python3", "-m", "intgpt2.llama3.convert",
        "--model", "/models/model.safetensors.index.json", "--config", "/models/config.json",
        "--calibration", "/opt/zkvm-inference/convert/calibration/llama3.calibration.tokens.txt",
        "--n-ctx", "1024", "--out", WEIGHTS,
        "--report", "/io/state/llama3-8b-instruct-int.report.json"]  # fmt: skip
    assert (convert["cwd"], convert["env"]) == ("/opt/zkvm-inference/convert", {})
    assert adapter.host("/io/state/llama3-8b-instruct-int.report.json").is_file()
    assert root["argv"] == ["/usr/local/bin/tensor", "model-root", WEIGHTS]
    assert root["env"] == {"DESCRIPTION": DESCRIPTION}
    assert [p["name"] for p in c["phases"]] == ["convert", "model_root"]


def test_commit_over_a_restored_setup_converts_nothing(adapter: ModuleType, tmp_path: Path) -> None:
    """`iproofs run --setup DIR`: /io/state as a setup run's commit left it, restored before
    commit, which gets `setup_state` and only runs `tensor model-root` again."""
    made = run_step(adapter, "commit", model_dir="/models")
    kept = tmp_path / "state.tar-contents"
    shutil.copytree(adapter.host("/io/state"), kept)
    shutil.rmtree(adapter.host("/io"))
    adapter.host("/io").mkdir()
    run_step(adapter, "setup")
    shutil.copytree(kept, adapter.host("/io/state"))  # the harness restores it after setup
    c = run_step(adapter, "commit", model_dir="/models",
                 setup_state={"commitment_id": made["commitment_id"]})  # fmt: skip
    assert c["commitment_id"] == made["commitment_id"]
    assert [a[1] for a in commands(adapter)] == ["model-root"]  # nothing converted
    adapter.host("/io/prompts.jsonl").write_text(json.dumps(PROMPTS[0]) + "\n")
    p = run_step(adapter, "prove", commitment_id=c["commitment_id"], model_dir="/models",
                 prover_files=c["prover_files"], prompts_file="/io/prompts.jsonl",
                 batch_size=1, batches=1)  # fmt: skip
    assert p["warnings"] == []  # the restored file is the one proved with
    assert verify(adapter, c, 0, p["proofs"][0]["claimed_output"])["verdict"] == "accept"


def test_commit_refuses_a_restored_setup_it_cannot_use(adapter: ModuleType) -> None:
    made = run_step(adapter, "commit", model_dir="/models")
    with pytest.raises(SystemExit, match="not the setup's commitment"):
        run_step(adapter, "commit", model_dir="/models", setup_state={"commitment_id": "0" * 64})
    adapter.host("/models/config.json").write_text('{"num_hidden_layers": 31}\n')  # other files
    with pytest.raises(SystemExit, match="other model files"):
        run_step(adapter, "commit", model_dir="/models",
                 setup_state={"commitment_id": made["commitment_id"]})  # fmt: skip
    shutil.rmtree(adapter.host("/io/state"))
    with pytest.raises(SystemExit, match="holds no converted weights"):
        run_step(adapter, "commit", model_dir="/models",
                 setup_state={"commitment_id": made["commitment_id"]})  # fmt: skip


def test_commit_is_r_the_root_model_root_prints(adapter: ModuleType) -> None:
    """INTEGRATION.md L57-L66, L193: build B's claim names the model by `R`; `tensor model-root`,
    with DESCRIPTION naming the Instruct model's description, prints `R` and the file's SHA-256 `H`,
    and saves `R`'s tree beside the file. The record names that description's SHA-256."""
    run_step(adapter, "setup")
    c = run_step(adapter, "commit", model_dir="/models")
    weights = adapter.host(WEIGHTS)
    assert c["commitment_id"] == stub.root(weights)
    assert c["verifier_files"] == ["/io/state/commitment.txt"]
    assert c["prover_files"] == [WEIGHTS, WEIGHTS + ".r"]
    record = adapter.host("/io/state/commitment.txt").read_text().split()
    assert record == ["root", c["commitment_id"], "sha256", stub.sha(weights), "semantics",
                      "intllama3-v1", "description_sha256", adapter.DESCRIPTION_SHA256]  # fmt: skip
    saved = json.loads(adapter.host(WEIGHTS + ".r").read_text())
    assert saved["description_sha256"] == adapter.DESCRIPTION_SHA256
    assert commands(adapter)[-1] == ["/usr/local/bin/tensor", "model-root", WEIGHTS]


def test_model_root_of_another_description_stops_commit(adapter: ModuleType) -> None:
    """The adapter proves Llama 3.1 8B Instruct's description only. The base model's has the same
    fields but its own name (INTEGRATION.md L206-L208): `tensor model-root` takes the weights under
    it and prints its SHA-256, which stops commit."""
    file = description_file(adapter)
    file.write_text(file.read_text().replace("model llama-3.1-8b-instruct", "model llama-3.1-8b"))
    with pytest.raises(SystemExit, match=r"not Llama 3\.1 8B Instruct's"):
        run_step(adapter, "commit", model_dir="/models")
    assert not adapter.host("/io/state/commitment.txt").exists()


def test_commit_without_setup_converts_first(adapter: ModuleType) -> None:
    c = run_step(adapter, "commit", model_dir="/models")
    steps = [a[2] if a[1] == "-m" else a[1] for a in commands(adapter)]
    assert steps == ["intgpt2.llama3.convert", "model-root"]
    assert c["commitment_id"] == stub.root(adapter.host(WEIGHTS))


def test_one_commit_five_proofs_each_with_its_reply(adapter: ModuleType) -> None:
    done = session(adapter)
    proofs = done["prove"]["proofs"]
    assert [p["proof_id"] for p in proofs] == [f"req-{i}" for i in range(5)]
    for i, p in enumerate(proofs):
        assert p["request_index"] == i
        assert p["parts"] == ["full.sp1"]
        assert len(p["claimed_output"]) == 512
        assert adapter.host(f"/io/proofs/req-{i}/full.sp1").is_file()
    assert done["prove"]["warnings"] == []  # the session read the saved R (R_from=saved)
    assert not list(adapter.host("/io/proofs").glob(".tmp-*"))
    # the tensor proofs and claims stay with the prover, and are not kept
    assert sorted(p.name for p in adapter.host("/io/work/session").iterdir()) == []
    check_requests(AdapterOut.from_tree(done["prove"]), 512)  # INV-REQ-2, STANDARD.md §6.1
    phases = [p["name"] for p in done["prove"]["phases"]]
    assert phases == ["weights", "generation", "session_setup", "session_requests",
                      "session_requests__tensor_proof", "session_requests__sp1_proof",
                      "session_other"]  # fmt: skip
    assert all(p["seconds"] >= 0 for p in done["prove"]["phases"])


def test_the_prove_phases_sum_to_the_call(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """STANDARD.md §4.3: the whole phases of prove (a name with `__` is a part of another, which the
    board's sum leaves out: iproofs.derive.whole_phases) sum to the call, less the adapter's own
    steps between them. Under CARD_SP1=overlap one request's SP1 proof runs beside the next one's
    tensor proof (INTEGRATION.md L195-L196; crates/tensor-host/src/card.rs, overlap_on), so the
    requests' tensor and SP1 seconds overlap: they are parts of the requests' phase, and the
    session's set-up, requests and rest sum to its call. The stub's proofs take 0.05 s each here."""
    monkeypatch.setenv("IPROOFS_ZKVM_STUB_SECONDS", "0.05")
    real_run, real_main = adapter.run, adapter.main
    calls: list[tuple[str, float]] = []
    mains: list[float] = []

    def run(argv: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        t = time.monotonic()
        try:
            return real_run(argv, **kw)
        finally:
            calls.append((argv[1], time.monotonic() - t))

    def main() -> int:
        t = time.monotonic()
        try:
            return real_main()
        finally:
            mains.append(time.monotonic() - t)

    monkeypatch.setattr(adapter, "run", run)
    monkeypatch.setattr(adapter, "main", main)
    done = session(adapter)
    phases = {p["name"]: p["seconds"] for p in done["prove"]["phases"]}
    whole = whole_phases(phases)
    assert sorted(set(phases) - set(whole)) == ["session_requests__sp1_proof",
                                                "session_requests__tensor_proof"]  # fmt: skip
    (card_session,) = [seconds for step, seconds in calls if step == "card-session"]
    assert phases["session_setup"] + phases["session_requests"] + phases["session_other"] == (
        pytest.approx(card_session, abs=1e-3)
    )
    prove = mains[-1]
    assert 0 <= prove - sum(whole.values()) < 0.05
    parts = phases["session_requests__tensor_proof"] + phases["session_requests__sp1_proof"]
    assert parts > phases["session_requests"] + 0.1  # four SP1 proofs ran beside tensor proofs


def test_the_argv_of_each_request(adapter: ModuleType) -> None:
    """INTEGRATION.md L190-L198, at the pin: `tensor model-request` for each reply, then one `tensor
    card-session`; nothing else. Each `tensor` call gets DESCRIPTION, the Instruct model's
    description (L192), and the session the settings of the model's section (L195-L196)."""
    session(adapter, PROMPTS[:2])
    argv = commands(adapter)
    make0, make1 = sorted(argv[-3:-1], key=lambda a: a[4])  # logged as each ends
    card = argv[-1]
    assert make0 == ["/usr/local/bin/tensor", "model-request", WEIGHTS, "/io/work/prompt-0.txt",
                     "r0", "512", "512"]  # fmt: skip
    assert make1[4] == "r1"
    assert card == ["/usr/local/bin/tensor", "card-session", WEIGHTS, "28", "/io/work/session",
                    "cuda", "/io/work/request-0.txt", "/io/work/request-1.txt"]  # fmt: skip
    for forbidden in ("--any-program", "--unchecked", "host", "profile", "single", "cpu", "mock"):
        assert all(forbidden not in a for a in argv)  # forbidden_flags; card-prove's options
    # §4.3, §5.2, §11.1: each line names its raw output, there whole; the request's files, id
    # and proof path are marked as the arguments that carry it, no other
    lines = logged(adapter)
    raw = adapter.host("/io/raw")
    assert sorted(p.name for p in raw.iterdir()) == sorted(
        f"{c['raw']}{s}" for c in lines for s in (".out", ".err"))  # fmt: skip
    assert all({"env", "inputs", "request_args"} <= set(c) for c in lines)
    marked = sorted([c["argv"][i] for i in c["request_args"]] for c in lines[-3:])
    assert marked == [["/io/work/prompt-0.txt", "r0"], ["/io/work/prompt-1.txt", "r1"],
                      ["/io/work/request-0.txt", "/io/work/request-1.txt"]]  # fmt: skip
    # the converter, model-root, the two replies, the session; SP1's defaults otherwise (§4.7)
    described = {"DESCRIPTION": DESCRIPTION}
    assert [c["env"] for c in lines] == [
        {}, described, described, described,
        {"TMPDIR": "/io/work/tmp", "DESCRIPTION": DESCRIPTION, **SETTINGS}]  # fmt: skip
    # the replies' calls are named in the requests' order, whichever ends first
    names = {c["argv"][4] if c["argv"][1] == "model-request" else "session": c["raw"]
             for c in lines[-3:]}  # fmt: skip
    first = len(lines) - 3
    assert names == {"r0": f"prove-{first:03d}-tensor", "r1": f"prove-{first + 1:03d}-tensor",
                     "session": f"prove-{first + 2:03d}-tensor"}  # fmt: skip
    line = adapter.host("/io/work/prompt-0.txt").read_text().splitlines()[1]
    assert line.split()[0] == "r0"
    assert [int(x) for x in line.split()[1:]] == PROMPTS[0]


def test_every_reply_is_made_before_the_first_proof_between_the_marks(adapter: ModuleType) -> None:
    """STANDARD.md §4.3: generation is a phase of its own, so the harness times it by the two marks,
    and each release after them is one request's two proofs."""
    session(adapter)
    steps = [a[1] for a in commands(adapter)
             if a[1] in ("model-request", "card-prove", "card-sp1-prove",
                         "card-session")]  # fmt: skip
    assert steps == ["model-request"] * 5 + ["card-session"]
    marks = adapter.host("/io/marks")
    assert sorted(f.name for f in marks.iterdir()) == ["generation.end", "generation.start"]
    assert all(f.stat().st_size == 0 for f in marks.iterdir())
    start, end = (marks / "generation.start").stat(), (marks / "generation.end").stat()
    first_proof = adapter.host("/io/proofs/req-0/full.sp1").stat()
    assert start.st_mtime_ns <= end.st_mtime_ns <= first_proof.st_mtime_ns


def test_an_end_token_stays_in_the_reply_and_the_reply_goes_on(adapter: ModuleType) -> None:
    """STANDARD.md §2, Request: upstream's model-request writes all of its tokens and does not stop
    at an end token (crates/llama3/src/forward.rs, `greedy`); the stub writes 128009, the copy's
    eos_token_id, at position 100, as a model would choose it."""
    (proof,) = session(adapter, PROMPTS[:1])["prove"]["proofs"]
    assert proof["claimed_output"][100] == stub.EOS
    assert len(proof["claimed_output"]) == 512


def test_batch_size_above_one_refused_before_any_process(adapter: ModuleType) -> None:
    adapter.host("/io/prompts.jsonl").write_text(json.dumps(PROMPTS[0]) + "\n")
    with pytest.raises(SystemExit, match="batch_size must be 1"):
        run_step(adapter, "prove", commitment_id="x" * 64, model_dir="/models", prover_files=[],
                 prompts_file="/io/prompts.jsonl", batch_size=2, batches=1)  # fmt: skip
    assert commands(adapter) == []


def test_a_failed_prove_stops_with_its_lines_and_releases_nothing(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("IPROOFS_ZKVM_STUB_FAIL", "prove")
    with pytest.raises(SystemExit, match="tensor card-session exited 1") as e:
        session(adapter, PROMPTS[:2])
    assert "SP1's prover stopped" in str(e.value)
    assert not list(adapter.host("/io/proofs").iterdir())


def test_a_session_that_stops_keeps_the_proofs_released_before(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each proof is released as the session's line for it arrives: when request 1's SP1 proof
    fails, request 0's proof is already in /io/proofs, and request 1's is not."""
    monkeypatch.setenv("IPROOFS_ZKVM_STUB_FAIL", "prove-1")
    with pytest.raises(SystemExit, match="tensor card-session exited 1"):
        session(adapter, PROMPTS[:3])
    assert adapter.host("/io/proofs/req-0/full.sp1").is_file()
    assert not adapter.host("/io/proofs/req-1").exists()
    assert not list(adapter.host("/io/proofs").glob(".tmp-*"))


def test_each_proof_is_released_before_the_session_ends(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The release follows the line `card_session_request` while the process still runs: the
    raw output, written as it arrives, holds request 0's line when req-0 appears."""
    seen: list[bool] = []
    real = adapter.os.rename

    def rename(src: Any, dst: Any) -> None:
        real(src, dst)
        if str(dst).endswith("/io/proofs/req-0"):
            raw = sorted(adapter.host("/io/raw").glob("prove-*-tensor.out"))[-1].read_text()
            seen.append("card_session_request index=0" in raw and "index=1" not in raw.split(
                "card_session_request index=0", 1)[1])  # fmt: skip

    monkeypatch.setattr(adapter.os, "rename", rename)
    session(adapter, PROMPTS[:2])
    assert seen == [True]


def test_each_proof_is_released_on_its_own_line_in_the_overlap_order(adapter: ModuleType) -> None:
    """INTEGRATION.md L195-L196, CARD_SP1=overlap (crates/tensor-host/src/card.rs, overlap_on):
    request K's SP1 proof is made beside request K + 1's tensor proof, so K + 1's tensor proof is
    made before K's line `card_session_request`. Each proof is still released on its own line, as
    req-K, with request K's claim."""
    done = session(adapter, PROMPTS[:3])
    raw = sorted(adapter.host("/io/raw").glob("prove-*-tensor.out"))[-1].read_text()
    kinds = [line.split()[1] for line in raw.splitlines() if line.startswith("RESULT ")]
    second_tensor_proof = [i for i, kind in enumerate(kinds) if kind == "card_prove"][1]
    assert kinds.index("card_session_request") > second_tensor_proof
    for i, p in enumerate(done["prove"]["proofs"]):
        claim = json.loads(adapter.host(f"/io/proofs/req-{i}/full.sp1").read_text())["stub-proof"]
        assert [int(t) for t in claim["prompt"]] == PROMPTS[i]
        assert [int(t) for t in claim["reply"]] == p["claimed_output"]


def test_public_values_other_than_the_claim_stop_prove(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """card-session prints whether each proof's public values are the claim, C and the
    description, `yes` or `no` (crates/tensor-host/src/card.rs, sp1_one): on `no`, nothing is
    released."""
    monkeypatch.setenv("IPROOFS_ZKVM_STUB_FAIL", "public-values")
    with pytest.raises(SystemExit, match="description=no, not yes"):
        session(adapter, PROMPTS[:2])
    assert not adapter.host("/io/proofs/req-0").exists()
    line = logged(adapter)[-1]
    assert line["argv"][1] == "card-session"  # the stopped call still has its line


def test_a_request_without_the_saved_root_is_a_warning(adapter: ModuleType) -> None:
    """INTEGRATION.md L64-L66, L193: the session reads back the `R` commit saved; a session that
    made it again (R_from=made) is said."""
    adapter.host("/io/prompts.jsonl").write_text(json.dumps(PROMPTS[0]) + "\n")
    c = run_step(adapter, "commit", model_dir="/models")
    adapter.host(WEIGHTS + ".r").unlink()
    p = run_step(adapter, "prove", commitment_id=c["commitment_id"], model_dir="/models",
                 prover_files=c["prover_files"], prompts_file="/io/prompts.jsonl",
                 batch_size=1, batches=1)  # fmt: skip
    assert p["warnings"] == ["card-session made R again (R_from=made), not read from the tree "
                             "commit saved"]  # fmt: skip


@pytest.mark.parametrize(("flags", "build"), [
    ("fpu sse2 avx2 avx512f avx512dq avx512cd avx512bw avx512vl", "tensor-v4"),
    ("fpu sse2 avx2 avx512f", "tensor"),
    ("fpu sse2 avx2", "tensor"),
    (None, "tensor"),
])  # fmt: skip
def test_the_cpu_build_follows_the_cpu(
    adapter: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    flags: str | None,
    build: str,
) -> None:
    """S1: the x86-64-v4 build runs when the first CPU has every AVX-512 flag of that level, the
    x86-64-v3 build otherwise (or when there is no /proc/cpuinfo); commit and prove run the same
    one, and the command log names it."""
    cpuinfo = tmp_path / "cpuinfo"
    if flags is not None:
        cpuinfo.write_text(f"processor\t: 0\nflags\t\t: {flags}\n\nprocessor\t: 1\n"
                           "flags\t\t: fpu\n")  # fmt: skip
    monkeypatch.setattr(adapter, "CPUINFO", str(cpuinfo))
    session(adapter, PROMPTS[:1])
    tensors = [a[0] for a in commands(adapter) if a[1] in ("model-root", "model-request",
                                                           "card-session")]  # fmt: skip
    assert tensors == [f"/usr/local/bin/{build}"] * 3


def test_sp1_gets_a_temporary_folder_under_io(adapter: ModuleType) -> None:
    """SP1 6.10.0 writes its native executor into TMPDIR and runs it from there, and the harness's
    Docker runner mounts /tmp without exec, so prove points TMPDIR at /io/work/tmp, as the
    deepprove and flashprove adapters do. The stub writes there as SP1 would."""
    session(adapter, PROMPTS[:1])
    assert adapter.host("/io/work/tmp/sp1-native-runner-bin-stub").is_file()


def test_a_bound_gpu_other_than_0_is_refused_before_any_process(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SP1 6.10.0 starts its GPU server with CUDA_VISIBLE_DEVICES=0 whatever it inherits (sp1-cuda
    server.rs L38): with another GPU bound, the proof would run on GPU 0 and the harness would
    measure the bound one."""
    adapter.host("/io/prompts.jsonl").write_text(json.dumps(PROMPTS[0]) + "\n")
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "1")
    with pytest.raises(SystemExit, match="bind GPU 0"):
        run_step(adapter, "prove", commitment_id="x" * 64, model_dir="/models", prover_files=[],
                 prompts_file="/io/prompts.jsonl", batch_size=1, batches=1)  # fmt: skip
    assert commands(adapter) == []
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "0")
    assert len(session(adapter, PROMPTS[:1])["prove"]["proofs"]) == 1


def test_a_forbidden_flag_is_refused_before_its_process(adapter: ModuleType) -> None:
    """STANDARD.md §13, weakening flags: no call carries a prefix of system.yaml's
    forbidden_flags, which are the adapter's own list and the claim card's."""
    listed = yaml.safe_load((SYSTEM / "system.yaml").read_text())["forbidden_flags"]
    assert listed == adapter.FORBIDDEN_FLAGS
    assert yaml.safe_load((SYSTEM / "claim.yaml").read_text())["forbidden_flags"] == listed
    for flag in listed:
        with pytest.raises(SystemExit, match="forbidden_flags"):
            adapter.run(["/usr/local/bin/tensor", flag])
    assert commands(adapter) == []


# ------------------------------------------------------------------ verify and the controls


def test_verify_accepts_the_honest_proof(adapter: ModuleType) -> None:
    done = session(adapter, PROMPTS[:1])
    reply = done["prove"]["proofs"][0]["claimed_output"]
    out = verify(adapter, done["commit"], 0, reply)
    assert (out["verdict"], out["raw_exit_code"], out["raw_last_line"]) == ("accept", 0, "VERIFIED")
    request = adapter.host("/io/verify/request.txt").read_text().splitlines()
    weights = adapter.host(WEIGHTS)
    # H, which the verifier prints and does not compare (tensor-model-verifier's main.rs L13)
    assert request[:2] == [f"commitment {stub.sha(weights)}", "semantics intllama3-v1"]
    line = logged(adapter)[-1]
    assert line["argv"] == [
        "/usr/local/bin/tensor-model-verify", "--proof", "/io/proofs/req-0/full.sp1",
        "--request", "/io/verify/request.txt", "--root", done["commit"]["commitment_id"],
        "--description", DESCRIPTION]  # fmt: skip
    assert (line["env"], line["request_args"]) == ({}, [2, 4])


@pytest.mark.parametrize("position", [0, 511, 200])  # C1: first, last, interior
def test_c1_a_changed_reply_token_is_refused(adapter: ModuleType, position: int) -> None:
    done = session(adapter, PROMPTS[:1])
    reply = list(done["prove"]["proofs"][0]["claimed_output"])
    reply[position] = (reply[position] + 1) % stub.VOCAB
    out = verify(adapter, done["commit"], 0, reply)
    assert out["verdict"] == "reject"
    assert out["raw_last_line"].startswith("REFUSED claim-reply")


def test_c2_a_changed_prompt_token_is_refused(adapter: ModuleType) -> None:
    done = session(adapter, PROMPTS[:1])
    reply = done["prove"]["proofs"][0]["claimed_output"]
    prompt = list(PROMPTS[0])
    prompt[300] = (prompt[300] + 1) % stub.VOCAB
    out = verify(adapter, done["commit"], 0, reply, request=prompt)
    assert out["verdict"] == "reject"
    assert out["raw_last_line"].startswith("REFUSED claim-prompt")


def test_c4_a_proof_replayed_for_another_request_is_refused(adapter: ModuleType) -> None:
    done = session(adapter, PROMPTS[:2])
    reply = done["prove"]["proofs"][1]["claimed_output"]
    out = verify(adapter, done["commit"], 0, reply, proof_dir="/io/proofs/req-1")
    assert out["verdict"] == "reject"


def test_c5_a_cut_proof_and_a_missing_proof_file(adapter: ModuleType) -> None:
    """C5 cuts the one part. A missing part is no control here (C8 drops one part of a proof of
    two or more): the verifier cannot start."""
    done = session(adapter, PROMPTS[:1])
    reply = done["prove"]["proofs"][0]["claimed_output"]
    part = adapter.host("/io/proofs/req-0/full.sp1")
    part.write_bytes(part.read_bytes()[:20])
    assert verify(adapter, done["commit"], 0, reply)["verdict"] == "reject"  # C5
    part.unlink()
    out = verify(adapter, done["commit"], 0, reply)
    assert (out["verdict"], out["raw_exit_code"]) == ("invalid_call", 2)


def test_a_proof_checked_against_another_description_is_refused(adapter: ModuleType) -> None:
    """tensor-model-verify holds the proof's last public value to the SHA-256 of the description
    --description names (crates/tensor-model-verifier/src/main.rs L16-L18): against the base
    model's description, which has the same fields but its own name, the Instruct model's proof is
    refused (`description`)."""
    done = session(adapter, PROMPTS[:1])
    file = description_file(adapter)
    file.write_text(file.read_text().replace("model llama-3.1-8b-instruct", "model llama-3.1-8b"))
    out = verify(adapter, done["commit"], 0, done["prove"]["proofs"][0]["claimed_output"])
    assert out["verdict"] == "reject"
    assert out["raw_last_line"].startswith("REFUSED description")


def test_verify_checks_the_record_first(adapter: ModuleType) -> None:
    done = session(adapter, PROMPTS[:1])
    reply = done["prove"]["proofs"][0]["claimed_output"]
    with pytest.raises(SystemExit, match="do not match commitment_id"):
        verify(adapter, done["commit"], 0, reply, commitment_id="0" * 64)
    with pytest.raises(SystemExit, match="are not commit's"):
        verify(adapter, done["commit"], 0, reply, verifier_files=["/io/state/other.txt"])


def perturbed(adapter: ModuleType, change: str = CHANGE) -> dict[str, Any]:
    out = run_step(adapter, "perturb", change=change, model_dir="/models", out_dir="/io/perturbed")
    return dict(out["perturbation"])


def w_prime_of(adapter: ModuleType, tmp_path: Path) -> tuple[Path, dict[str, Any]]:
    """W', as the harness keeps it for P1 and C3 (out of /io), and perturb's record."""
    p = perturbed(adapter)
    w_prime = tmp_path / "w-prime"
    shutil.move(adapter.host("/io/perturbed"), w_prime)
    return w_prime, p


def commit_apart(adapter: ModuleType, monkeypatch: pytest.MonkeyPatch, io: Path, models: Path,
                 control: dict[str, Any]) -> tuple[dict[str, Any], str]:  # fmt: skip
    """setup and commit in a job of their own, as the harness runs W''s for C3: /io is `io`,
    /models is `models`, `control` in both jobs. Returns commit's out and its record; /io and
    /models are given back."""
    given = {var: os.environ[var] for var in ("IPROOFS_IO", "IPROOFS_MODELS")}
    io.mkdir()
    monkeypatch.setenv("IPROOFS_IO", str(io))
    monkeypatch.setenv("IPROOFS_MODELS", str(models))
    try:
        run_step(adapter, "setup", control=control)
        out = run_step(adapter, "commit", model_dir="/models", control=control)
        return out, adapter.host("/io/state/commitment.txt").read_text()
    finally:
        for var, value in given.items():
            monkeypatch.setenv(var, value)


def test_p1_proving_with_other_weights_gives_no_proof_that_verifies(
    adapter: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§6.2 P1: commit W, prove with W' (the harness hands /models = W' with the honest state, and
    perturb's record in the job). prove converts W' again, the proofs claim the weights given, W''s
    root, and verify against W's refuses them (claim-root)."""
    done = session(adapter, PROMPTS[:1])
    w_prime, p = w_prime_of(adapter, tmp_path)
    for d in ("/io/proofs", "/io/work"):
        shutil.rmtree(adapter.host(d))
    monkeypatch.setenv("IPROOFS_MODELS", str(w_prime))
    p1 = run_step(adapter, "prove", commitment_id=done["commit"]["commitment_id"],
                  model_dir="/models", prover_files=done["commit"]["prover_files"],
                  prompts_file="/io/prompts.jsonl", batch_size=1, batches=1,
                  control={"id": "P1", "perturbation": p})  # fmt: skip
    assert "converted again" in p1["warnings"][0]
    assert "not the ones whose root is commitment_id" in p1["warnings"][1]
    assert len(p1["warnings"]) == 2  # the session makes W''s R: no warning for weights not commit's
    other = "/io/work/other-llama3-int.bin"
    assert [a[2] for a in commands(adapter)[-2:]] == [other, other]  # model-request, card-session
    out = verify(adapter, done["commit"], 0, p1["proofs"][0]["claimed_output"])
    assert out["verdict"] == "reject"
    assert out["raw_last_line"].startswith("REFUSED claim-root")


def test_c3_the_honest_proof_against_the_commitment_of_other_weights(
    adapter: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§6.2 C3: the harness commits W' in a job of its own (/models = W', perturb's record in the
    job), and verifies the honest proof against W''s root and W''s record: refused (claim-root)."""
    done = session(adapter, PROMPTS[:1])
    w_prime, p = w_prime_of(adapter, tmp_path)
    other, record = commit_apart(adapter, monkeypatch, tmp_path / "io-w-prime", w_prime,
                                 {"id": "C3", "perturbation": p})  # fmt: skip
    assert other["commitment_id"] != done["commit"]["commitment_id"]
    adapter.host("/io/state/w-prime").mkdir()
    adapter.host("/io/state/w-prime/commitment.txt").write_text(record)
    out = verify(adapter, done["commit"], 0, done["prove"]["proofs"][0]["claimed_output"],
                 commitment_id=other["commitment_id"],
                 verifier_files=["/io/state/w-prime/commitment.txt"])  # fmt: skip
    assert out["verdict"] == "reject"
    assert out["raw_last_line"].startswith("REFUSED claim-root")


# ------------------------------------------------------------------ the verifier's signals


@pytest.mark.parametrize("word", WORDS)
def test_each_refusal_word_is_a_rejection(adapter: ModuleType, word: str) -> None:
    """INV-ADAPTER-9: exit 1 and a line `REFUSED <word>: ...`, for each word upstream's verifier
    documents (crates/tensor-model-verifier/src/lib.rs L136-L160), is a rejection, and the
    adapter's words are those."""
    assert set(adapter.REJECT_WORDS) == set(WORDS)
    stdout = (f"expected description: the file {DESCRIPTION}, sha256 {'a' * 64}\n"
              f"REFUSED {word}: the reason\n")  # fmt: skip
    assert adapter.verdict_of(1, adapter.verdict_line(stdout, "")) == "reject"


def test_verified_is_accept_and_exit_2_is_an_invalid_call(adapter: ModuleType) -> None:
    """crates/tensor-model-verifier/src/main.rs L22-L24: exit 0 for VERIFIED, 2 when the command
    could not start (an unknown argument, a file that cannot be read), whatever it printed."""
    assert adapter.verdict_of(0, adapter.verdict_line("check: ...\nVERIFIED\n", "")) == "accept"
    stderr = "full.sp1: No such file or directory (os error 2)\n"
    assert adapter.verdict_of(2, adapter.verdict_line("", stderr)) == "invalid_call"


def test_the_verdict_is_the_first_verdict_line_not_the_last_line(adapter: ModuleType) -> None:
    """A refusal's reason can quote the proof file (SP1 names a chip from it), so it can run over
    several lines: the verdict is the first line that is VERIFIED or starts with `REFUSED `."""
    stdout = ("proof file: 1024 bytes, sha256 " + "b" * 64 + "\n"
              "REFUSED proof: SP1's verifier rejects the proof: no chip "
              "\"Cpu\nst)\"\n")  # fmt: skip
    assert adapter.last_line(stdout, "") == 'st)"'
    assert adapter.verdict_line(stdout, "").startswith("REFUSED proof: SP1's verifier rejects")
    assert adapter.verdict_of(1, adapter.verdict_line(stdout, "")) == "reject"


def test_a_long_last_line_is_cut_to_the_schemas_limit(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """adapter-out/1 caps raw_last_line at 4,096 characters, and upstream quotes a proof file's
    version string whole (`Refusal::Version`): a file can make it any length."""
    done = session(adapter, PROMPTS[:1])
    line = ('REFUSED version: the file names SP1 circuit version "v' + "9" * 5000
            + '", expected "v6.1.0"')  # fmt: skip
    real = adapter.run

    def verifier(argv: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        if argv[0].endswith("tensor-model-verify"):
            return subprocess.CompletedProcess(argv, 1, stdout=line + "\n", stderr="")
        return real(argv, **kw)

    monkeypatch.setattr(adapter, "run", verifier)
    out = verify(adapter, done["commit"], 0, done["prove"]["proofs"][0]["claimed_output"])
    assert (out["verdict"], out["raw_last_line"]) == ("reject", line[:4096])


def test_an_undocumented_signal_stops_the_adapter(adapter: ModuleType) -> None:
    with pytest.raises(SystemExit, match="no documented signal"):
        adapter.verdict_of(1, "REFUSED something-new: a word upstream does not document")
    with pytest.raises(SystemExit, match="no documented signal"):
        adapter.verdict_of(0, "check: the proof file reads")  # exit 0 without VERIFIED
    with pytest.raises(SystemExit, match="no documented signal"):  # the first design's word only
        adapter.verdict_of(1, "REFUSED request: the request file names another commitment")
    with pytest.raises(SystemExit, match="no documented signal"):
        adapter.verdict_of(101, "thread 'main' panicked")


def test_a_short_reply_fails_the_harness_coverage_check(adapter: ModuleType) -> None:
    """INV-REQ-2 (§6.1) as the harness checks it: a proof that claimed fewer than 512 tokens."""
    done = session(adapter, PROMPTS[:2])
    first = done["prove"]["proofs"][0]
    short = {
        **done["prove"],
        "proofs": [{**first, "claimed_output": first["claimed_output"][:100]}],
    }
    out = AdapterOut.from_tree(short)
    with pytest.raises(IProofsError, match="INV-REQ-2"):
        check_requests(out, 512)


# ------------------------------------------------------------------ perturb (§6.2)


def offset(shard: bytes, name: str) -> int:
    """The byte offset of a tensor's first element in a safetensors file."""
    size = int.from_bytes(shard[:8], "little")
    return 8 + size + int(json.loads(shard[8 : 8 + size])[name]["data_offsets"][0])


def expected_change(row: tuple[float, ...]) -> tuple[int, int, int, int]:
    """(entry, steps, old bits, new bits) of row 0's change, worked out apart from the adapter: in
    exact arithmetic, each entry but a largest one walked toward zero one bfloat16 pattern at a
    time until its code (the entry over the scale, rounded half to even) moves; the fewest steps,
    the first entry of those."""
    largest = max(abs(Fraction(v)) for v in row)
    scale = largest / 127

    def code(x: Fraction) -> int:
        return max(-127, min(127, round(x / scale)))

    def value(bits: int) -> Fraction:
        return Fraction(struct.unpack(">f", struct.pack(">H", bits) + b"\0\0")[0])

    best: tuple[int, int, int, int] | None = None
    for j, v in enumerate(row):
        old = new = bf16_bits(v)
        if abs(Fraction(v)) == largest or code(Fraction(v)) == 0:
            continue
        while code(value(new)) == code(Fraction(v)):
            new -= 1  # the magnitude's bits less one, the sign kept: one pattern toward zero
        if best is None or old - new < best[1]:
            best = (j, old - new, old, new)
    assert best is not None
    return best


def test_perturb_moves_one_bf16_weight_of_row_0(adapter: ModuleType) -> None:
    """§6.2 W': perturb copies the model and changes one BF16 weight in row 0 of block 0's output
    projection, in the shard the index puts it in, toward zero by the fewest bfloat16 steps that
    move its int8 code by one under upstream's rounding, never a largest entry. By hand on ROW0
    (scale 2^-6, a code is 64 times its entry): 0.5 (code 32) needs 5 steps of 2^-9, since 4 make
    31.5, which rounds to the even 32, and 5 make 31.375, code 31; 0.1875 and 0.25 need 9,
    -0.140625 needs 8; a largest entry would need 1 (126.5 rounds to the even 126) but sets the
    scale; 2^-7 has code 0. So entry 3 moves from 0x3F00 to 0x3EFB, both of its bytes change, and
    nothing else of the model does. Nothing is converted."""
    p = perturbed(adapter)
    entry, steps, old, new = expected_change(ROW0)
    assert (entry, steps, old, new) == (3, 5, 0x3F00, 0x3EFB)
    assert (p["tensor"], p["index"]) == (TENSOR, entry)
    assert (p["old"], p["new"]) == (struct.pack("<H", old).hex(), struct.pack("<H", new).hex())
    assert adapter.cheapest_change([bf16_bits(v) for v in ROW0])[:3] == (entry, steps, new)
    assert commands(adapter) == []  # no upstream program: W''s commit converts W'
    models, made = adapter.host("/models"), adapter.host("/io/perturbed")
    assert sorted(f.name for f in made.iterdir()) == sorted(f.name for f in models.iterdir())
    for f in models.iterdir():
        if f.name != SHARDS[0]:
            assert (made / f.name).read_bytes() == f.read_bytes()
    before, after = (models / SHARDS[0]).read_bytes(), (made / SHARDS[0]).read_bytes()
    start = offset(before, TENSOR)
    assert len(before) == len(after)
    changed = [k for k in range(len(before)) if before[k] != after[k]]
    assert changed == [start + 2 * entry, start + 2 * entry + 1]
    assert p["digest_w"] == "sha256:" + hashlib.sha256(before).hexdigest()
    assert p["digest_w_prime"] == "sha256:" + hashlib.sha256(after).hexdigest()
    assert (p["digest_w"], p["digest_w_prime"]) != (adapter.SHARD_W, adapter.SHARD_W_PRIME)


def test_cheapest_change_hand_case(adapter: ModuleType) -> None:
    """Row [127/64, 51/64, -0.75, 0]: scale 2^-6, a code 64 times its entry. Between 0.5 and 1 a
    bfloat16 step is 2^-8, a quarter of a code: 51/64 (code 51) becomes 50 after 2 steps (50.5
    rounds to the even 50); -0.75 (code -48) after 3 (47.5 rounds to the even 48, 47.25 to 47).
    127/64 is the largest (never moved) and 0 has code 0. So entry 1 moves, by 2 steps."""
    row = [bf16_bits(v) for v in (127 / 64, 51 / 64, -0.75, 0.0)]
    entry, steps, bits, before, after, scale = adapter.cheapest_change(row)
    assert (entry, steps, before, after, scale) == (1, 2, 51, 50, 2**-6)
    assert bits == row[1] - 2
    assert adapter.code_of(adapter.bf16(bits), scale) == after
    assert adapter.code_of(adapter.bf16(bits + 1), scale) == before  # one step fewer is still 51


def test_the_largest_entry_is_never_chosen(adapter: ModuleType) -> None:
    """The largest magnitude sets the row's scale, so it never moves, though one step would move
    its code (127/64 less 2^-7 is 126.5 codes, which rounds to the even 126): in ROW0 an entry of
    5 steps moves instead, and in a row where no other entry has a code to move, nothing does."""
    entry, steps, *_ = adapter.cheapest_change([bf16_bits(v) for v in ROW0])
    assert abs(ROW0[entry]) < max(abs(v) for v in ROW0)
    assert steps == 5
    alone = [bf16_bits(v) for v in (127 / 64, -127 / 64, 2**-7, 0.0)]
    with pytest.raises(SystemExit, match="no entry of the row has a code to move"):
        adapter.cheapest_change(alone)


def test_perturb_refuses_another_change(adapter: ModuleType) -> None:
    with pytest.raises(SystemExit, match="perturb changes"):
        run_step(adapter, "perturb", change="one F32 weight of h.0.attn.c_attn.weight",
                 model_dir="/models", out_dir="/io/perturbed")  # fmt: skip
    assert not adapter.host("/io/perturbed").exists()


def test_perturb_takes_the_levels_model_change(adapter: ModuleType) -> None:
    """levels/L1.yaml's model change for this system is the change the harness hands perturb."""
    level = yaml.safe_load((ROOT / "levels/L1.yaml").read_text())
    assert perturbed(adapter, level["systems"]["zkvm-inference-8b"]["model_change"])["index"] == 3


def test_perturb_refuses_an_index_that_puts_the_tensor_elsewhere(adapter: ModuleType) -> None:
    """The pinned index puts block 0's output projection in model-00001-of-00004.safetensors, the
    shard whose digests the one-time check names; an index that puts it in another is refused."""
    index = adapter.host(f"/models/{INDEX}")
    doc = json.loads(index.read_text())
    doc["weight_map"][TENSOR] = SHARDS[1]
    index.write_text(json.dumps(doc))
    with pytest.raises(SystemExit, match=f"the index puts {TENSOR} in {SHARDS[1]}"):
        perturbed(adapter)
    assert not adapter.host("/io/perturbed").exists()


def test_perturb_refuses_a_tensor_that_is_not_bf16(adapter: ModuleType) -> None:
    write_model(adapter.host("/models"), dtype="F32")
    with pytest.raises(SystemExit, match=r"is F32 \[3, 8\], not a BF16 matrix"):
        perturbed(adapter)
    assert not adapter.host("/io/perturbed").exists()


def pin(adapter: ModuleType, monkeypatch: pytest.MonkeyPatch, p: dict[str, Any],
        integer_w_prime: str) -> None:  # fmt: skip
    """The one-time check as if made on the synthetic model: its shards are p's, its W''s
    integer file has the SHA-256 `integer_w_prime`."""
    monkeypatch.setattr(adapter, "SHARD_W", p["digest_w"])
    monkeypatch.setattr(adapter, "SHARD_W_PRIME", p["digest_w_prime"])
    monkeypatch.setattr(adapter, "INTEGER_W_PRIME", integer_w_prime)


def test_the_record_of_the_one_time_checks_w_prime_is_the_schemas(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When the shard's digests are the one-time check's (SHARD_W, SHARD_W_PRIME), perturb's
    record still holds adapter-out/1's fields alone: the harness reads it by that schema before it
    hands it to W''s commit as adapter-job/1's control.perturbation, which has the same fields.
    Its unit names the check's integer file then, and only then."""
    p = perturbed(adapter)
    shutil.rmtree(adapter.host("/io/perturbed"))
    pin(adapter, monkeypatch, p, "0" * 64)
    q = perturbed(adapter)  # run_step checks the out file against adapter-out/1
    assert set(q) == set(p)
    same = {k: v for k, v in p.items() if k != "unit"}
    assert {k: v for k, v in q.items() if k != "unit"} == same
    assert adapter.INTEGER_W_PRIME in q["unit"]
    assert adapter.INTEGER_W_PRIME not in p["unit"]


def test_w_primes_commit_is_held_to_the_one_time_check(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """C3 (§6.2): W''s commit gets perturb's record in its job and converts W'. When the record is
    of the one-time check's W' (shard digests SHARD_W and SHARD_W_PRIME), the integer file must have
    the SHA-256 INTEGER_W_PRIME, or commit stops: the level's model change (one int8 moved) is what
    the check saw. A record of another W' is not held to it. Here the constants are set as the
    check would give them on the synthetic model."""
    w_prime, p = w_prime_of(adapter, tmp_path)
    control = {"id": "C3", "perturbation": p}
    other, record = commit_apart(adapter, monkeypatch, tmp_path / "io-other", w_prime, control)
    sha = dict(line.split(" ", 1) for line in record.splitlines())["sha256"]
    pin(adapter, monkeypatch, p, sha)
    pinned, _ = commit_apart(adapter, monkeypatch, tmp_path / "io-pinned", w_prime, control)
    assert pinned["commitment_id"] == other["commitment_id"]
    pin(adapter, monkeypatch, p, "0" * 64)
    with pytest.raises(SystemExit, match="the one-time check's"):
        commit_apart(adapter, monkeypatch, tmp_path / "io-wrong", w_prime, control)
    assert not (tmp_path / "io-wrong/state/commitment.txt").exists()


def test_w_and_w_prime_convert_to_files_one_int8_apart(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The one-time check's figure on the synthetic model: the converter (the stub's, with
    upstream's quantise_rows) turns W and perturb's W' into integer files that differ in one byte,
    the int8 of the changed weight, moved by one toward zero (32 to 31)."""
    run_step(adapter, "commit", model_dir="/models")
    w_prime, p = w_prime_of(adapter, tmp_path)
    commit_apart(adapter, monkeypatch, tmp_path / "io-w-prime", w_prime,
                 {"id": "C3", "perturbation": p})  # fmt: skip
    a = adapter.host(WEIGHTS).read_bytes()
    b = (tmp_path / "io-w-prime/state/llama3-8b-instruct-int.bin").read_bytes()
    assert len(a) == len(b)
    (k,) = [i for i in range(len(a)) if a[i] != b[i]]
    assert struct.unpack("bb", bytes([a[k], b[k]])) == (32, 31)
