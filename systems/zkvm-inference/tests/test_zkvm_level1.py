"""Level 1 (STANDARD.md §3) on CPU: a session of five requests with one proof released per request,
the end token kept in the reply, the commit and verify wiring (a reused setup included), the
verdict of every captured output of the real verifier (INV-ADAPTER-9), the controls C1 to C5 and
P1's path (C8 needs a proof of two parts or more), and perturb (§6.2), for build B (`tensor`,
`tensor-model-verify`). Every upstream process is zkvm_stub.py; tests/fixtures/verifier holds the
real verifier's own output."""

import json
import shutil
import struct
import subprocess
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml
import zkvm_stub as stub
from zkvm_fixtures import (
    COLS,
    ROWS_IN,
    SYSTEM,
    TENSOR,
    captured,
    commands,
    load,
    run_step,
    synthetic_values,
)

from iproofs.adapter import check_requests
from iproofs.errors import IProofsError
from iproofs.model import AdapterOut

PROMPTS = [[(i * 131 + k * 17) % 50257 for k in range(512)] for i in range(5)]
CHANGE = (f"one F32 weight of {TENSOR}, moved by the fewest F32 steps that change its int8 code "
          "by one and not its row's scale")  # fmt: skip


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


# ------------------------------------------------------------------ session


def test_setup_makes_nothing_and_commit_converts(adapter: ModuleType) -> None:
    """A session that reuses a setup restores /io/state after the setup step and refuses one that
    holds files (the harness's iproofs.setups), so setup writes nothing and commit converts."""
    out = run_step(adapter, "setup")
    assert (out["ready"], out["warnings"]) == (True, [])
    assert commands(adapter) == []
    assert not adapter.host("/io/state").exists()
    c = run_step(adapter, "commit", model_dir="/models")
    record = json.loads(adapter.host("/io/state/converted.json").read_text())
    assert sorted(record["model_files"]) == ["config.json", "model.safetensors"]
    assert adapter.host("/io/state/gpt2-int.bin").read_bytes().startswith(b"INTGPT2-STUB")
    convert, root = commands(adapter)
    assert convert == [
        "/opt/zkvm-inference/python3", "-m", "intgpt2.convert",
        "--model", "/models/model.safetensors", "--config", "/models/config.json",
        "--calibration", "/opt/zkvm-inference/convert/calibration/calibration.tokens.txt",
        "--out", "/io/state/gpt2-int.bin",
        "--report", "/io/state/gpt2-int.bin.report.json"]  # fmt: skip
    assert root == ["/usr/local/bin/tensor", "model-root", "/io/state/gpt2-int.bin"]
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
    adapter.host("/models/config.json").write_text('{"n_layer": 2}\n')  # other model files
    with pytest.raises(SystemExit, match="other model files"):
        run_step(adapter, "commit", model_dir="/models",
                 setup_state={"commitment_id": made["commitment_id"]})  # fmt: skip
    shutil.rmtree(adapter.host("/io/state"))
    with pytest.raises(SystemExit, match="holds no converted weights"):
        run_step(adapter, "commit", model_dir="/models",
                 setup_state={"commitment_id": made["commitment_id"]})  # fmt: skip


def test_commit_is_r_the_root_model_root_prints(adapter: ModuleType) -> None:
    """INTEGRATION.md L36-L38, L57-L63: build B's claim names the model by `R`; `tensor
    model-root` prints `R` and the file's SHA-256 `H`, and saves `R`'s tree beside the file."""
    run_step(adapter, "setup")
    c = run_step(adapter, "commit", model_dir="/models")
    weights = str(adapter.host("/io/state/gpt2-int.bin"))
    assert c["commitment_id"] == stub.root(weights)
    assert c["verifier_files"] == ["/io/state/commitment.txt"]
    assert c["prover_files"] == ["/io/state/gpt2-int.bin", "/io/state/gpt2-int.bin.r"]
    record = adapter.host("/io/state/commitment.txt").read_text().split()
    assert record == ["root", c["commitment_id"], "sha256", stub.sha(weights), "semantics",
                      "intgpt2-v1", "description_sha256", stub.DESCRIPTION]  # fmt: skip
    assert commands(adapter)[-1] == ["/usr/local/bin/tensor", "model-root",
                                     "/io/state/gpt2-int.bin"]  # fmt: skip


def test_model_root_of_another_description_stops_commit(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The adapter proves GPT-2 124M's description only: a `RESULT model_root` line with another
    description's SHA-256 stops commit."""
    real = adapter.run

    def other(argv: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        if argv[1:2] == ["model-root"]:
            text = adapter.host(kw["stdout"])
            p = real(argv, **kw)
            text.write_text(text.read_text().replace(adapter.DESCRIPTION_SHA256, "1" * 64))
            return p
        return real(argv, **kw)

    monkeypatch.setattr(adapter, "run", other)
    with pytest.raises(SystemExit, match="not GPT-2 124M's"):
        run_step(adapter, "commit", model_dir="/models")


def test_commit_without_setup_converts_first(adapter: ModuleType) -> None:
    c = run_step(adapter, "commit", model_dir="/models")
    steps = [a[2] if a[1] == "-m" else a[1] for a in commands(adapter)]
    assert steps == ["intgpt2.convert", "model-root"]
    assert c["commitment_id"] == stub.root(str(adapter.host("/io/state/gpt2-int.bin")))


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
    # the tensor proof (6,295,928 bytes for M34's request) stays with the prover, and is not kept
    assert sorted(p.name for p in adapter.host("/io/work/session").iterdir()) == []
    check_requests(AdapterOut.from_tree(done["prove"]), 512)  # INV-REQ-2, STANDARD.md §6.1
    phases = [p["name"] for p in done["prove"]["phases"]]
    assert phases == ["weights", "generation", "session_setup", "tensor_proof", "sp1_proof",
                      "session_other"]  # fmt: skip
    assert all(p["seconds"] >= 0 for p in done["prove"]["phases"])


def test_the_argv_of_each_request(adapter: ModuleType) -> None:
    """INTEGRATION.md, "A session of requests" and "Writing the replies", at the pin: `tensor
    model-request` for each reply, then one `tensor card-session` (crates/tensor-host/src/card.rs,
    session_cmd); nothing else."""
    session(adapter, PROMPTS[:2])
    argv = commands(adapter)
    make0, make1 = sorted(argv[-3:-1], key=lambda a: a[4])  # logged as each ends
    card = argv[-1]
    assert make0 == ["/usr/local/bin/tensor", "model-request", "/io/state/gpt2-int.bin",
                     "/io/work/prompt-0.txt", "r0", "512", "512"]  # fmt: skip
    assert make1[4] == "r1"
    assert card == ["/usr/local/bin/tensor", "card-session", "/io/state/gpt2-int.bin", "28",
                    "/io/work/session", "cuda", "/io/work/request-0.txt",
                    "/io/work/request-1.txt"]  # fmt: skip
    for forbidden in ("--any-program", "--unchecked", "host", "profile", "single", "cpu", "mock"):
        assert all(forbidden not in a for a in argv)  # forbidden_flags; card-prove's options
    # §4.3, §5.2, §11.1: each line names its raw output, there whole; the request's files, id
    # and proof path are marked as the arguments that carry it, no other
    lines = [json.loads(ln) for ln in adapter.host("/io/commands.jsonl").read_text().splitlines()]
    raw = adapter.host("/io/raw")
    assert sorted(p.name for p in raw.iterdir()) == sorted(
        f"{c['raw']}{s}" for c in lines for s in (".out", ".err"))  # fmt: skip
    assert all({"env", "inputs", "request_args"} <= set(c) for c in lines)
    marked = sorted([c["argv"][i] for i in c["request_args"]] for c in lines[-3:])
    assert marked == [["/io/work/prompt-0.txt", "r0"], ["/io/work/prompt-1.txt", "r1"],
                      ["/io/work/request-0.txt", "/io/work/request-1.txt"]]  # fmt: skip
    assert lines[-1]["env"] == {"TMPDIR": "/io/work/tmp"}  # SP1's defaults otherwise (§4.7)
    assert lines[-2]["env"] == {}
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
    """STANDARD.md §2, Request: upstream's model-request does not stop at 50256 (the stub writes it
    at position 100, as a model would choose it)."""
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
        session(adapter, PROMPTS[:1])
    assert "SP1's prover stopped" in str(e.value)
    assert not adapter.host("/io/proofs/req-0").exists()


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


def test_public_values_other_than_the_claim_stop_prove(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """card-session prints whether each proof's public values are the claim, C and the
    description, `yes` or `no` (crates/tensor-host/src/card.rs, sp1_one): on `no`, nothing is
    released."""
    monkeypatch.setenv("IPROOFS_ZKVM_STUB_FAIL", "public-values")
    with pytest.raises(SystemExit, match="description=no, not yes"):
        session(adapter, PROMPTS[:1])
    assert not adapter.host("/io/proofs/req-0").exists()
    line = json.loads(adapter.host("/io/commands.jsonl").read_text().splitlines()[-1])
    assert line["argv"][1] == "card-session"  # the stopped call still has its line


def test_prove_releases_the_proof_on_the_lines_upstream_prints(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """prove reads card_sp1_prove's line as M34 printed it, not only as the stub prints it."""
    monkeypatch.setenv("IPROOFS_ZKVM_STUB_LINES", "m34")
    done = session(adapter, PROMPTS[:1])
    assert [p["proof_id"] for p in done["prove"]["proofs"]] == ["req-0"]
    assert adapter.host("/io/proofs/req-0/full.sp1").is_file()


def test_a_request_without_the_saved_root_is_a_warning(adapter: ModuleType) -> None:
    """INTEGRATION.md L61-L63: the session reads back the `R` commit saved; a session that made it
    again (R_from=made) is said."""
    adapter.host("/io/prompts.jsonl").write_text(json.dumps(PROMPTS[0]) + "\n")
    c = run_step(adapter, "commit", model_dir="/models")
    adapter.host("/io/state/gpt2-int.bin.r").unlink()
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
    weights = str(adapter.host("/io/state/gpt2-int.bin"))
    assert request[0] == f"commitment {stub.sha(weights)}"  # H: printed, not compared upstream
    assert commands(adapter)[-1] == [
        "/usr/local/bin/tensor-model-verify", "--proof", "/io/proofs/req-0/full.sp1",
        "--request", "/io/verify/request.txt",
        "--root", done["commit"]["commitment_id"]]  # fmt: skip


@pytest.mark.parametrize("position", [0, 511, 200])  # C1: first, last, interior
def test_c1_a_changed_reply_token_is_refused(adapter: ModuleType, position: int) -> None:
    done = session(adapter, PROMPTS[:1])
    reply = list(done["prove"]["proofs"][0]["claimed_output"])
    reply[position] = (reply[position] + 1) % 50257
    out = verify(adapter, done["commit"], 0, reply)
    assert out["verdict"] == "reject"
    assert out["raw_last_line"].startswith("REFUSED claim-reply")


def test_c2_a_changed_prompt_token_is_refused(adapter: ModuleType) -> None:
    done = session(adapter, PROMPTS[:1])
    reply = done["prove"]["proofs"][0]["claimed_output"]
    prompt = list(PROMPTS[0])
    prompt[300] = (prompt[300] + 1) % 50257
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


def test_verify_checks_the_record_first(adapter: ModuleType) -> None:
    done = session(adapter, PROMPTS[:1])
    reply = done["prove"]["proofs"][0]["claimed_output"]
    with pytest.raises(SystemExit, match="do not match commitment_id"):
        verify(adapter, done["commit"], 0, reply, commitment_id="0" * 64)
    with pytest.raises(SystemExit, match="are not commit's"):
        verify(adapter, done["commit"], 0, reply, verifier_files=["/io/state/other.txt"])


def perturbed(adapter: ModuleType) -> dict[str, Any]:
    out = run_step(adapter, "perturb", change=CHANGE, model_dir="/models", out_dir="/io/perturbed")
    return dict(out["perturbation"])


def test_p1_proving_with_other_weights_gives_no_accepted_proof(
    adapter: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§6.2 P1: commit W, prove with W' (the harness hands /models = W' with the honest state).
    prove converts W' again, its proof claims W''s root, and verify against W's refuses it
    (claim-root): no accepted proof."""
    done = session(adapter, PROMPTS[:1])
    perturbed(adapter)
    w_prime = tmp_path / "w-prime"
    shutil.move(adapter.host("/io/perturbed"), w_prime)
    for d in ("/io/proofs", "/io/work"):
        shutil.rmtree(adapter.host(d))
    monkeypatch.setenv("IPROOFS_MODELS", str(w_prime))
    p1 = run_step(adapter, "prove", commitment_id=done["commit"]["commitment_id"],
                  model_dir="/models", prover_files=done["commit"]["prover_files"],
                  prompts_file="/io/prompts.jsonl", batch_size=1, batches=1,
                  control=True)  # fmt: skip
    assert "converted again" in p1["warnings"][0]
    assert "not the ones whose root is commitment_id" in p1["warnings"][1]
    assert len(p1["warnings"]) == 2  # W' has no saved R: made in memory, as for any other file
    out = verify(adapter, done["commit"], 0, p1["proofs"][0]["claimed_output"])
    assert out["verdict"] == "reject"
    assert out["raw_last_line"].startswith("REFUSED claim-root")


def test_c3_the_honest_proof_against_the_commitment_of_other_weights(adapter: ModuleType) -> None:
    """§6.2 C3: the harness's commit record of W' names W''s root (commit run on W': its integer
    file and `tensor model-root`); the honest proof is refused (claim-root)."""
    done = session(adapter, PROMPTS[:1])
    p = perturbed(adapter)
    w_prime = "/io/state/w-prime/gpt2-int.bin"
    adapter.convert("/io/perturbed", w_prime)
    other, sha = adapter.root_of(w_prime, "/io/state/w-prime/model-root.txt")
    assert other != done["commit"]["commitment_id"]
    assert f"sha256:{sha}" == p["digest_w_prime"]  # perturb's digest is H of the same file
    record = "/io/state/w-prime/commitment.txt"
    adapter.host(record).write_text(f"root {other}\nsha256 {sha}\nsemantics intgpt2-v1\n"
                                    f"description_sha256 {stub.DESCRIPTION}\n")  # fmt: skip
    out = verify(adapter, done["commit"], 0, done["prove"]["proofs"][0]["claimed_output"],
                 commitment_id=other, verifier_files=[record])  # fmt: skip
    assert out["verdict"] == "reject"
    assert out["raw_last_line"].startswith("REFUSED claim-root")


# ------------------------------------------------------------------ the real verifier's output


@pytest.mark.parametrize(("case", "verdict"), [
    ("accept", "accept"), ("reply-changed", "reject"), ("prompt-changed", "reject"),
    ("other-root", "reject"), ("other-h", "accept"), ("truncated", "reject"), ("bitflip", "reject"),
    ("chip-name-newline", "reject"), ("missing", "invalid_call")])  # fmt: skip
def test_verdicts_of_the_real_verifier(adapter: ModuleType, case: str, verdict: str) -> None:
    """INV-ADAPTER-9: every documented exit code (0, 1, 2) of upstream's verifier, from its own
    output (tests/fixtures/verifier/README.md). `other-h`: the request file's `H` is printed and
    not compared (crates/tensor-model-verifier/src/main.rs L12-L14), so the proof is accepted;
    the adapter writes `H` from commit's record."""
    code, stdout, stderr = captured(case)
    assert adapter.verdict_of(code, adapter.verdict_line(stdout, stderr)) == verdict


def test_the_captured_accept_is_m34s_proof_of_the_recorded_program() -> None:
    """The fixtures are of upstream's proof of M34 (INTEGRATION.md L130) and the program of
    crates/tensor-model-verifier/program.txt at the pin, against the root of GPT-2 124M's file."""
    _, stdout, _ = captured("accept")
    assert "proof file: 1276795 bytes, sha256 " \
        "492416aac42ec150309a2ee47306c2c95707afb6c44735305910e4758b3ca4c0" in stdout  # fmt: skip
    assert "verifying key hash 0x0010a84d68c8c0610a48cdcc2e4c2a20bf4a1e4bfde1d0303bca4450fbeef3d3" \
        in stdout  # fmt: skip
    assert "root R 96361072cd714a5d92d06515d21a634db86b13127fc73b3372464f015e687777" in stdout
    assert f"sha256 {stub.DESCRIPTION}" in stdout


def test_the_verdict_is_the_first_verdict_line_not_the_last_line(adapter: ModuleType) -> None:
    """A refusal's reason can quote the proof file: here SP1 names a chip whose name holds a line
    break, so the last line is the end of the reason."""
    _, stdout, stderr = captured("chip-name-newline")
    assert adapter.last_line(stdout, stderr) == "ct)"
    assert adapter.verdict_line(stdout, stderr).startswith("REFUSED proof: SP1's verifier rejects")


def test_claim_requests_is_a_rejection(adapter: ModuleType) -> None:
    """A proof of a batch of another number of requests (crates/tensor-model-verifier/src/lib.rs
    L151), in the words the first design's record prints (research/runs/M12-exit-test.md L1575)."""
    line = ("REFUSED claim-requests: the proof is about another claim: a batch of 2 requests, "
            "expected 1")  # fmt: skip
    assert adapter.verdict_of(1, line) == "reject"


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
        adapter.verdict_of(0, "accepted: request 0 of 1")
    with pytest.raises(SystemExit, match="no documented signal"):  # the first design's word only
        adapter.verdict_of(1, "REFUSED request: the request file names another commitment")
    with pytest.raises(SystemExit, match="no documented signal"):
        adapter.verdict_of(101, "thread 'main' panicked")


# ------------------------------------------------------------------ perturb (§6.2)


def test_perturb_moves_one_int8_code_by_one(adapter: ModuleType) -> None:
    p = perturbed(adapter)
    assert p["tensor"] == TENSOR
    assert p["digest_w"] != p["digest_w_prime"]
    assert p["digest_w"].startswith("sha256:")
    assert p["digest_w_prime"].startswith("sha256:")
    before = adapter.host("/models/model.safetensors").read_bytes()
    after = adapter.host("/io/perturbed/model.safetensors").read_bytes()
    assert len(before) == len(after)
    changed = [k for k in range(len(before)) if before[k] != after[k]]
    assert 1 <= len(changed) <= 4
    assert changed[-1] - changed[0] < 4  # one F32 value
    values = synthetic_values()
    old = struct.unpack("<f", bytes.fromhex(p["old"]))[0]
    new = struct.unpack("<f", bytes.fromhex(p["new"]))[0]
    assert old == pytest.approx(values[p["index"]])
    assert abs(new) < abs(old)
    assert p["index"] % COLS == 0  # row 0 of the integer matrix
    assert p["index"] // COLS < ROWS_IN
    assert adapter.host("/io/perturbed/config.json").is_file()


def test_cheapest_change_hand_case(adapter: ModuleType) -> None:
    """Row [1.27, 0.5, -0.1, 0.0]: scale 1.27 / 127 = 0.01. 0.5 is code 50 and becomes 49 below
    0.495, 0.005 away, where a float32 step is 2^-25: about 167,772 steps. -0.1 is code -10 and
    becomes -9 above -0.095, also 0.005 away, but there a step is 2^-27: about 671,089 steps. 1.27
    is the largest (never moved) and 0.0 has code 0 (nothing toward zero). So entry 1 moves."""
    entry, steps, bits, before, after, scale = adapter.cheapest_change([1.27, 0.5, -0.1, 0.0])
    assert scale == pytest.approx(0.01)
    assert (entry, before, after) == (1, 50, 49)
    assert steps == pytest.approx(0.005 * 2**25, rel=0.01)
    assert adapter.code_of(adapter.f32(bits), scale) == after
    assert adapter.code_of(adapter.f32(bits + 1), scale) == before  # one step fewer is still 50


def test_perturb_refuses_another_change(adapter: ModuleType) -> None:
    with pytest.raises(SystemExit, match="perturb changes"):
        run_step(adapter, "perturb", change="one BF16 weight of o_proj", model_dir="/models",
                 out_dir="/io/perturbed")  # fmt: skip


def test_a_change_that_moves_more_than_one_code_is_refused(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If the converter's integer files of W and W' differ in more than the one int8 (here: a
    stand-in for a calibration that moved), perturb stops rather than report a wrong change."""
    real = adapter.convert

    def convert_and_spoil(model_dir: str, out: str) -> None:
        real(model_dir, out)
        if "prime" in out:
            data = bytearray(adapter.host(out).read_bytes())
            data[-1] ^= 1
            adapter.host(out).write_bytes(bytes(data))

    monkeypatch.setattr(adapter, "convert", convert_and_spoil)
    with pytest.raises(SystemExit, match="differ in 2 bytes, not one int8"):
        perturbed(adapter)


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
