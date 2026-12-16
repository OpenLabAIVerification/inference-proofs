"""Level 1 (STANDARD.md §3) on CPU: the upstream command lines, the prompt as text, commit's
setup and its reuse, five proofs of 512 tokens a session, the proof file's checks, the verdict
of each control path (C1, C2, C3, C5, C8, P1), and C1's mutation. Every upstream process is
deepprove_stub.py, whose files follow the layout README.md §Proof file reads."""

import hashlib
import json
import shutil
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import deepprove_stub as stub
import pytest
import yaml
from deepprove_fixtures import ROOT, commands, load, run_step, vocab

from iproofs.adapter import check_requests
from iproofs.checks import _p1_refused, p1_refusals
from iproofs.controls import prove_failure
from iproofs.errors import ErrorKind, IProofsError
from iproofs.model import AdapterOut
from iproofs.runview import RunView

SPACE = 220  # GPT-2's "Ġ", the single-byte token of b" "
PROMPTS = [[SPACE if k % 7 == 6 else (i * 13 + k) % 94 for k in range(512)] for i in range(5)]
B2 = ("117b49e5570b4490b9377962c295e369506116e1db6ee035a7a28bcd83011366297bc486ca8df6cb62f247e2"
      "fd0f52d44c892ea4f033393457fbb264a59c75ac")  # fmt: skip
PERTURBATION = {
    "tensor": "t",
    "index": 0,
    "old": "00",
    "new": "01",
    "unit": "u",
    "digest_w": "sha256:a",
    "digest_w_prime": "sha256:b",
    "digest_tool": None,
}


@pytest.fixture
def adapter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    return load(tmp_path, monkeypatch)


def commit(adapter: ModuleType, **over: Any) -> dict[str, Any]:
    return run_step(adapter, "commit", model_dir="/models", **over)


def prove(adapter: ModuleType, c: dict[str, Any], prompts: list[list[int]]) -> dict[str, Any]:
    adapter.host("/io/prompts.jsonl").write_text("".join(json.dumps(p) + "\n" for p in prompts))
    return run_step(adapter, "prove", commitment_id=c["commitment_id"], model_dir="/models",
                    prover_files=c["prover_files"], prompts_file="/io/prompts.jsonl",
                    batch_size=1, batches=len(prompts))  # fmt: skip


def session(adapter: ModuleType, prompts: list[list[int]] = PROMPTS) -> dict[str, Any]:
    c = commit(adapter)
    return {"commit": c, "prove": prove(adapter, c, prompts)}


def change_model(adapter: ModuleType) -> None:
    """W' at /models: one byte of model.safetensors changed."""
    path = adapter.host("/models/model.safetensors")
    path.write_bytes(b"N" + path.read_bytes()[1:])


# ------------------------------------------------------------------ prompt text and argv


def test_byte_alphabet_matches_gpt2() -> None:
    """bytes_to_unicode: 256 characters; space is Ġ (U+0120), newline Ċ (U+010A), NUL Ā."""
    dec = vocab()
    assert len([t for t, i in dec.items() if i < 256]) == 256
    assert (dec["Ġ"], dec["Ċ"], dec["Ā"], dec["!"]) == (220, 198, 188, 0)


def test_prompt_text_hand_case(adapter: ModuleType) -> None:
    """GPT-2's vocabulary reads [15496, 995] as "Hello world"."""
    assert adapter.prompt_text([15496, 995], "/models/vocab.json") == "Hello world"
    assert adapter.prompt_text([15496, 50256], "/models/vocab.json") == "Hello<|endoftext|>"


def test_prompt_text_refuses_a_cut_character(adapter: ModuleType) -> None:
    """A window that ends inside a UTF-8 character (here 0xE2 alone) cannot be a string."""
    e2 = adapter.byte_decoder()  # character -> byte; the id of byte 0xE2 is its vocab index
    ids = json.loads(adapter.host("/models/vocab.json").read_text())
    cut = ids[next(c for c, b in e2.items() if b == 0xE2)]
    with pytest.raises(SystemExit, match="not UTF-8"):
        adapter.prompt_text([15496, cut], "/models/vocab.json")
    nul = ids[next(c for c, b in e2.items() if b == 0)]
    with pytest.raises(SystemExit, match="NUL"):
        adapter.prompt_text([15496, nul], "/models/vocab.json")


def test_upstream_argv(adapter: ModuleType) -> None:
    """worker/main.rs L280-L326 (setup), L202-L221 and L327-L413 (one-shot), verify.rs L28-L45;
    nothing else is passed."""
    model = [
        "--model",
        "/models/model.safetensors",
        "--model-format",
        "safetensors",
        "--tokenizer",
        "/models/tokenizer.json",
        "--config",
        "/models/config.json",
    ]
    assert adapter.setup_argv("/models") == [
        "/usr/local/bin/deep-prove-worker",
        "setup",
        *model,
        "--max-context",
        "1024",
        "--out",
        "/io/state/params/gpt2",
        "--quantization-seed",
        "0",
        "--srs-ceremony",
        "/opt/deepprove/ppot_0080_20.ptau",
        "--srs-ceremony-digest",
        B2,
    ]
    assert adapter.worker_argv("/models", "-x y") == [
        "/usr/local/bin/deep-prove-worker", "--tensor-store", "temporary", "one-shot", *model,
        "--max-new-tokens", "512", "--ignore-eos", "--params", "/io/state/params/gpt2",
        "--prompt=-x y"]  # fmt: skip
    assert adapter.verify_argv("/io/verify/proof.bin", "/io/verifier/gpt2.vk") == [
        "/usr/local/bin/deep-prove-cli",
        "verify",
        "/io/verify/proof.bin",
        "--vk",
        "/io/verifier/gpt2.vk",
        "--max-context",
        "1024",
        "--ignore-eos",
        "true",
    ]


# ------------------------------------------------------------------ commit


def test_commit_runs_setup_once_and_records_it(adapter: ModuleType) -> None:
    c = commit(adapter)
    assert commands(adapter) == [adapter.setup_argv("/models")]
    assert c["verifier_files"] == ["/io/state/params/gpt2.vk", "/io/state/commit.json"]
    assert c["prover_files"] == ["/io/state/params/gpt2.pk"]
    vk, pk, rec = (adapter.host(f"/io/state/{f}") for f in ("params/gpt2.vk", "params/gpt2.pk",
                                                            "commit.json"))  # fmt: skip
    assert c["sizes"] == {"verifier_bytes": vk.stat().st_size + rec.stat().st_size,
                          "prover_bytes": pk.stat().st_size}  # fmt: skip
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()  # noqa: E731
    # by hand: the verifier files' digests, one `name<TAB>sha256:hex` line each, by path order
    lines = f"commit.json\tsha256:{sha(rec)}\ngpt2.vk\tsha256:{sha(vk)}\n"
    assert c["commitment_id"] == "sha256:" + hashlib.sha256(lines.encode()).hexdigest()
    record = json.loads(rec.read_text())
    model = hashlib.sha256(b"model.safetensors" + b"config.json").hexdigest()
    assert record["model_digest"] == "sha256:" + model
    assert (record["quantization_seed"], record["capacity"]) == (0, 1024)
    assert record["ptau"]["blake2b_512"] == B2
    assert record["setup"]["model_digest"] == model
    assert record["setup"]["srs"] == {"kind": "ceremony", "name": "ppot_0080_20.ptau",
                                      "hash": "BLAKE2b", "digest": B2}  # fmt: skip
    assert record["setup_log"] == {
        "powers_of_tau": "Reading 1048577 powers of tau",
        "wrote": "Wrote proving key to /io/state/params/gpt2.pk and verifying key to "
                 "/io/state/params/gpt2.vk"}  # fmt: skip
    assert record["vk"] == {"file": "gpt2.vk", "sha256": "sha256:" + sha(vk),
                            "bytes": vk.stat().st_size}  # fmt: skip
    assert record["pk"]["sha256"] == "sha256:" + sha(pk)
    assert c["warnings"] == []


def test_setup_state_is_checked_and_nothing_runs(adapter: ModuleType) -> None:
    c = commit(adapter)
    again = commit(adapter, setup_state={"commitment_id": c["commitment_id"]})
    assert len(commands(adapter)) == 1
    assert (again["commitment_id"], again["sizes"]) == (c["commitment_id"], c["sizes"])
    assert [p["name"] for p in again["phases"]] == ["setup_check"]


def test_setup_state_refuses_another_state(adapter: ModuleType) -> None:
    c = commit(adapter)
    with pytest.raises(SystemExit, match="hash to"):
        commit(adapter, setup_state={"commitment_id": "sha256:" + "1" * 64})
    pk = adapter.host("/io/state/params/gpt2.pk")
    original = pk.read_bytes()
    pk.write_bytes(original + b"\x00")
    with pytest.raises(SystemExit, match="pk hashes to"):
        commit(adapter, setup_state={"commitment_id": c["commitment_id"]})
    pk.write_bytes(original)
    change_model(adapter)
    with pytest.raises(SystemExit, match="model files are not the record's"):
        commit(adapter, setup_state={"commitment_id": c["commitment_id"]})
    with pytest.raises(SystemExit, match="never a restored setup"):
        commit(adapter, setup_state={"commitment_id": c["commitment_id"]},
               control={"id": "C3", "perturbation": PERTURBATION})  # fmt: skip
    assert len(commands(adapter)) == 1


def test_a_control_commit_runs_setup_on_w_prime(adapter: ModuleType) -> None:
    c = commit(adapter)
    change_model(adapter)
    c3 = commit(adapter, control={"id": "C3", "perturbation": PERTURBATION})
    assert commands(adapter) == [adapter.setup_argv("/models")] * 2
    assert c3["commitment_id"] != c["commitment_id"]


# ------------------------------------------------------------------ prove


def test_one_commit_five_proofs_of_512(adapter: ModuleType) -> None:
    done = session(adapter)
    proofs = done["prove"]["proofs"]
    assert [p["proof_id"] for p in proofs] == [f"req-{i}" for i in range(5)]
    for i, p in enumerate(proofs):
        assert p["parts"] == ["proof.bin"]
        assert p["claimed_output"] == stub.reply_of(PROMPTS[i], 512)
        # the worker's autotune cache (the stub writes it as CubeCL does) stays out of a proof
        assert [f.name for f in adapter.host(f"/io/proofs/req-{i}").iterdir()] == ["proof.bin"]
    assert done["prove"]["warnings"] == []
    assert not list(adapter.host("/io/proofs").glob(".tmp-*"))
    assert not list(adapter.host("/io/state").glob("llm-proof-*"))
    workers = commands(adapter)[1:]
    assert len(workers) == 5
    for argv, prompt in zip(workers, PROMPTS, strict=True):
        assert argv == adapter.worker_argv("/models", argv[-1].removeprefix("--prompt="))
        assert [stub.byte_ids()[b] for b in argv[-1].removeprefix("--prompt=").encode()] == prompt
    check_requests(AdapterOut.from_tree(done["prove"]), 512)  # INV-REQ-2, STANDARD.md §6.1


def test_each_call_keeps_its_raw_output_and_marks_its_request(adapter: ModuleType) -> None:
    """STANDARD.md §5.2, §11.1: every upstream call's whole stdout and stderr under /io/raw, named
    by its command-log line, and the prompt text and the verify proof path marked as request
    arguments, which the prover identity leaves out."""
    verify(adapter, session(adapter, PROMPTS[:1])["commit"])
    lines = [json.loads(ln) for ln in adapter.host("/io/commands.jsonl").read_text().splitlines()]
    assert [c["raw"] for c in lines] == ["commit-000-deep-prove-worker",
                                         "prove-001-deep-prove-worker",
                                         "verify-002-deep-prove-cli"]  # fmt: skip
    raw = adapter.host("/io/raw")
    assert sorted(p.name for p in raw.iterdir()) == sorted(
        f"{c['raw']}{s}" for c in lines for s in (".out", ".err"))  # fmt: skip
    assert "Proof generated" in (raw / "prove-001-deep-prove-worker.out").read_text()
    assert [c["env"] for c in lines] == [{"TMPDIR": "/io/state/tmp"}] * 2 + [{}]
    assert [c["inputs"] for c in lines] == [{}] * 3
    marked = [[c["argv"][i] for i in c["request_args"]] for c in lines]
    assert marked == [[], [lines[1]["argv"][-1]], ["/io/verify/proof.bin"]]
    assert marked[1][0].startswith("--prompt=")


# ------------------------------------------------------------------ the steps of a prove call


def test_prove_reports_its_steps(adapter: ModuleType) -> None:
    """STANDARD.md §4.3: every call cut at upstream's lines, summed over the session's calls."""
    out = session(adapter)["prove"]
    assert [p["name"] for p in out["phases"]] == ["load", "generate", "trace", "prove", "write"]
    assert all(p["seconds"] >= 0 for p in out["phases"])
    assert out["warnings"] == []


def test_the_board_reads_the_generate_step_as_generation(adapter: ModuleType) -> None:
    """§4.3 splits a reply only at the phase system.yaml names for this system."""
    system = yaml.safe_load((ROOT / "systems/deepprove/system.yaml").read_text())
    assert system["generation_phase"] == adapter.GENERATE
    assert adapter.GENERATE in adapter.STEPS


@pytest.mark.parametrize(("knob", "why"), [
    ("missing", "'Proving the trace' logged 0 times"),
    ("twice", "'LLM: running model with initial shape' logged 2 times")])  # fmt: skip
def test_a_call_whose_lines_are_off_reports_no_steps(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch, knob: str, why: str
) -> None:
    """The proofs stand; the session's time is one prove phase, and the warning says why."""
    monkeypatch.setenv("IPROOFS_DEEPPROVE_STUB_STEPS", knob)
    out = session(adapter, PROMPTS[:2])["prove"]
    assert [p["proof_id"] for p in out["proofs"]] == ["req-0", "req-1"]
    assert [p["name"] for p in out["phases"]] == ["prove"]
    assert out["warnings"] == [f"prove is not reported by step (STANDARD.md §4.3): req-0: {why}; "
                               f"req-1: {why}"]  # fmt: skip


def test_call_steps_hand_case(adapter: ModuleType) -> None:
    """A call from 100.0 s to 130.0 s (Unix time) with its four lines at 110.25, 112.5, 113.0
    and 129.0 s: load 10.25, generate 2.25, trace 0.5, prove 16, write 1 (seconds)."""

    def line(at: str, words: str) -> str:
        return f"\x1b[2m1970-01-01T00:{at}Z\x1b[0m \x1b[32m INFO\x1b[0m zkml::model::llm: {words}"

    out = "\n".join(
        [
            line("01:50.250000", "LLM: running model with initial shape: [512]"),
            line("01:52.5", "Running last iteration (heavy) with 1024 tokens"),
            line("01:53", "Proving the trace"),
            line("02:09.000000", "Proof generated"),
        ]
    )
    assert adapter.call_steps(out, 100.0, 130.0, 30.0) == {
        "load": 10.25,
        "generate": 2.25,
        "trace": 0.5,
        "prove": 16.0,
        "write": 1.0,
    }
    assert adapter.call_steps(out, 111.0, 130.0, 19.0) == ("the logged steps are not in order "
                                                           "inside the call")  # fmt: skip
    assert adapter.call_steps(out, 100.0, 130.0, 25.0) == ("the wall clock moved +5.000 s "
                                                           "against the monotonic one during "
                                                           "the call")  # fmt: skip
    other = out.replace("zkml::model::llm: Proof generated", "dp_crypto::x: Proof generated")
    assert adapter.call_steps(other, 100.0, 130.0, 30.0) == "'Proof generated' logged 0 times"
    bare = out.replace("\x1b[2m1970-01-01T00:01:53Z\x1b[0m ", "")
    assert adapter.call_steps(bare, 100.0, 130.0, 30.0) == ("'Proving the trace' logged "
                                                            "without a time")  # fmt: skip


def test_prove_refuses_a_proof_of_other_tokens(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Upstream tokenizes the text itself; when its tokens are not the request's, the proof is
    of another prompt and is not released."""
    monkeypatch.setenv("IPROOFS_DEEPPROVE_STUB_DROP", "1")
    with pytest.raises(SystemExit, match=r"request 0: .* from position 0"):
        session(adapter, PROMPTS[:1])
    assert not adapter.host("/io/proofs/req-0").exists()


@pytest.mark.parametrize("knob", stub.FIELDS)
def test_prove_refuses_a_proof_of_another_run(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch, knob: str
) -> None:
    """Window, end-token handling, a carried key, a trailing byte, a short reply, and each
    setup field: any one of them other than asked and nothing is released."""
    monkeypatch.setenv("IPROOFS_DEEPPROVE_STUB_FIELD", knob)
    with pytest.raises(SystemExit, match="request 0"):
        session(adapter, PROMPTS[:1])
    assert not adapter.host("/io/proofs/req-0").exists()


def test_p1_upstream_refuses_w_prime_against_the_committed_pk(adapter: ModuleType) -> None:
    """P1 (STANDARD.md §6.2): W' at /models, the honest pk mounted; upstream's own check refuses
    it, its reason ends the adapter's stderr after upstream's log, and the board counts the trial
    as refused under system.yaml's p1_refusals."""
    c = commit(adapter)
    change_model(adapter)
    with pytest.raises(SystemExit, match="deep-prove-worker --tensor-store exited 1") as e:
        prove(adapter, c, PROMPTS[:1])
    assert len(commands(adapter)) == 2
    assert not adapter.host("/io/proofs/req-0").exists()
    stderr = str(e.value.code).splitlines()
    assert "Reusing parameters generated for a context of 1024 tokens" in stderr[1]
    assert stderr[-1].startswith("  - model file: parameters were generated from ")
    failed = IProofsError(ErrorKind.ADAPTER, "prove exited 1", step="prove", exit_code=1,
                          last_lines=tuple(stderr))  # fmt: skip
    outcome, line = prove_failure(failed)
    assert outcome == "prover_failed"
    nothing = RunView(Path("."), {}, {}, None)
    assert _p1_refused(line, p1_refusals(ROOT, "deepprove"), nothing)


# ------------------------------------------------------------------ verify


def verify(adapter: ModuleType, c: dict[str, Any], **over: Any) -> dict[str, Any]:
    job = {"commitment_id": c["commitment_id"], "verifier_files": c["verifier_files"],
           "request": PROMPTS[0], "claimed_output": stub.reply_of(PROMPTS[0], 512),
           "proof_dir": "/io/proofs/req-0", **over}  # fmt: skip
    return run_step(adapter, "verify", **job)


def test_verify_accepts_the_honest_proof_and_opens_no_model(adapter: ModuleType) -> None:
    c = session(adapter, PROMPTS[:1])["commit"]
    shutil.rmtree(adapter.host("/models"))  # verify runs with no /models (STANDARD.md §6.4)
    out = verify(adapter, c)
    assert (out["verdict"], out["raw_exit_code"], out["warnings"]) == ("accept", 0, [])
    argv = commands(adapter)[-1]
    assert argv == adapter.verify_argv("/io/verify/proof.bin", "/io/state/params/gpt2.vk")
    assert not any("/models" in a for a in argv)


def test_verify_checks_the_record_first(adapter: ModuleType) -> None:
    c = session(adapter, PROMPTS[:1])["commit"]
    before = len(commands(adapter))
    with pytest.raises(SystemExit, match="do not match commitment_id"):
        verify(adapter, c, commitment_id="sha256:" + "1" * 64)
    with pytest.raises(SystemExit, match="are not commit's"):
        verify(adapter, c, verifier_files=["/io/state/commit.json"])
    assert len(commands(adapter)) == before


def test_c1_a_changed_reply_is_rejected(adapter: ModuleType) -> None:
    c = session(adapter, PROMPTS[:1])["commit"]
    run_step(adapter, "mutate_reply", proof_dir="/io/proofs/req-0", position=7, token=9,
             out_dir="/io/mutated")  # fmt: skip
    out = verify(adapter, c, proof_dir="/io/mutated")
    assert (out["verdict"], out["raw_exit_code"]) == ("reject", 1)
    assert len(out["warnings"]) == 1  # the honest claimed_output is not the mutated reply


def test_c2_the_request_reaches_upstream_and_a_changed_one_is_rejected(adapter: ModuleType) -> None:
    c = session(adapter, PROMPTS[:1])["commit"]
    request = [PROMPTS[0][0] + 1, *PROMPTS[0][1:]]
    original = adapter.host("/io/proofs/req-0/proof.bin").read_bytes()
    out = verify(adapter, c, request=request)
    assert (out["verdict"], out["raw_exit_code"]) == ("reject", 1)
    copy = adapter.host("/io/verify/proof.bin").read_bytes()
    assert adapter.read_head(copy).tokens == request
    head = adapter.read_head(original)
    assert copy[adapter.read_head(copy).end :] == original[head.end :]
    assert adapter.host("/io/proofs/req-0/proof.bin").read_bytes() == original


def test_c3_another_models_key_is_rejected(adapter: ModuleType) -> None:
    session(adapter, PROMPTS[:1])
    change_model(adapter)
    c3 = commit(adapter, control={"id": "C3", "perturbation": PERTURBATION})
    out = verify(adapter, c3)
    assert (out["verdict"], out["raw_exit_code"]) == ("reject", 1)


def test_a_stated_window_the_proof_does_not_claim_is_rejected(adapter: ModuleType) -> None:
    c = session(adapter, PROMPTS[:1])["commit"]
    head = adapter.read_head(adapter.host("/io/proofs/req-0/proof.bin").read_bytes())
    ident = adapter.host("/io/state/params/gpt2.vk").read_bytes()[9:-300]
    prompt = PROMPTS[0]
    data = stub.proof_file(head.prompt, prompt, prompt, stub.reply_of(prompt, 512), ident,
                           stub.Fields(max_context=1000))  # fmt: skip
    adapter.host("/io/claims/proof.bin").parent.mkdir()
    adapter.host("/io/claims/proof.bin").write_bytes(data)
    out = verify(adapter, c, proof_dir="/io/claims")
    assert (out["verdict"], out["raw_exit_code"]) == ("reject", 1)


@pytest.mark.parametrize("damage", ["truncated", "magic", "missing"])
def test_an_unreadable_proof_is_an_invalid_call(adapter: ModuleType, damage: str) -> None:
    """C5 and C8 (STANDARD.md §6.3), and a file of another format."""
    c = session(adapter, PROMPTS[:1])["commit"]
    path = adapter.host("/io/proofs/req-0/proof.bin")
    data = path.read_bytes()
    if damage == "missing":
        path.unlink()
    else:
        path.write_bytes(data[: len(data) // 2] if damage == "truncated" else b"X" + data[1:])
    out = verify(adapter, c)
    assert (out["verdict"], out["raw_exit_code"]) == ("invalid_call", 1)


def test_a_panic_is_no_verdict(adapter: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    c = session(adapter, PROMPTS[:1])["commit"]
    monkeypatch.setenv("IPROOFS_DEEPPROVE_STUB_PANIC", "1")
    out = verify(adapter, c)
    assert (out["verdict"], out["raw_exit_code"]) == ("no_verdict", 101)


def test_an_unknown_outcome_fails_the_adapter(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    c = session(adapter, PROMPTS[:1])["commit"]
    usage = tmp_path / "usage.py"
    usage.write_text(
        f"#!{sys.executable}\nimport sys\n"
        "print('error: unexpected argument', file=sys.stderr)\nsys.exit(2)\n"
    )
    usage.chmod(0o755)
    monkeypatch.setattr(adapter, "STUB", str(usage))
    with pytest.raises(SystemExit, match="exited 2 with an outcome the adapter does not know"):
        verify(adapter, c)


FIXTURES = Path(__file__).resolve().parent / "fixtures" / "verifier"


@pytest.mark.parametrize(("case", "verdict"), [
    ("accept", "accept"), ("reply-changed", "reject"), ("prompt-changed", "reject"),
    ("other-setup", "reject"), ("truncated", "invalid_call"), ("missing", "invalid_call"),
    ("bitflip-rejected", "reject"), ("bitflip-panic", "no_verdict"),
    ("bitflip-unread", "accept")])  # fmt: skip
def test_verdicts_of_the_real_verifier(adapter: ModuleType, case: str, verdict: str) -> None:
    """INV-ADAPTER-9: every documented exit code (0, 1, 101) of upstream's verifier, from its own
    output (tests/fixtures/verifier/README.md)."""
    code = int((FIXTURES / f"{case}.exit").read_text())
    out, err = ((FIXTURES / f"{case}.{s}").read_text() for s in ("stdout", "stderr"))
    assert adapter.verdict_of(code, out, err) == verdict


@pytest.mark.parametrize(("code", "stdout", "stderr"), [
    (0, "", ""),  # exit 0 without the success line
    (1, "", "Error: loading `/io/verifier/gpt2.vk`\n\nCaused by:\n    decoding"),  # our vk
    (1, "x SRS: ceremony a (BLAKE2b 00)", "Error: this run needs a context window of 1024"),
    (1, "", "Error: Final numerator was non-zero"),  # a failure before the key was accepted
    (137, "", ""),  # killed
])  # fmt: skip
def test_verdict_of_unknown_outcomes(adapter: ModuleType, code: int, stdout: str,
                                     stderr: str) -> None:  # fmt: skip
    assert adapter.verdict_of(code, stdout, stderr) is None


def test_a_claimed_output_other_than_the_proofs_is_a_note(adapter: ModuleType) -> None:
    c = session(adapter, PROMPTS[:1])["commit"]
    out = verify(adapter, c, claimed_output=[1] * 512)
    assert out["verdict"] == "accept"
    assert len(out["warnings"]) == 1


def test_an_srs_other_than_ours_is_a_warning(adapter: ModuleType,
                                             monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    c = session(adapter, PROMPTS[:1])["commit"]
    monkeypatch.setattr(adapter, "PTAU_B2", "0" * 128)
    out = verify(adapter, c)
    assert out["verdict"] == "accept"
    assert len(out["warnings"]) == 1


# ------------------------------------------------------------------ the proof file and C1


def mutate(adapter: ModuleType, position: int, token: int) -> dict[str, Any]:
    return run_step(adapter, "mutate_reply", proof_dir="/io/proofs/req-2", position=position,
                    token=token, out_dir="/io/mutated")  # fmt: skip


@pytest.mark.parametrize("position", [0, 511, 200])  # C1: first, last, interior reply token
def test_mutate_reply_changes_two_elements_and_nothing_else(adapter: ModuleType,
                                                            position: int) -> None:  # fmt: skip
    session(adapter)
    out = mutate(adapter, position, 7777)
    i = 512 + position
    assert out["mutated"] == {"parts": ["proof.bin"],
                              "fields": [f"proof.bin io.input[0][{i}]",
                                         f"proof.bin io.output[0][{i - 1}]"]}  # fmt: skip
    before = adapter.host("/io/proofs/req-2/proof.bin").read_bytes()
    after = adapter.host("/io/mutated/proof.bin").read_bytes()
    proof = adapter.read_proof(before)
    old = stub.reply_of(PROMPTS[2], 512)[position]
    assert proof.input.data[i] == proof.output.data[i - 1] == old
    expected = bytearray(before)
    for slot in (proof.input.data_at + 33 * i, proof.output.data_at + 33 * (i - 1)):
        assert expected[slot] == 32  # the element's length byte stays
        expected[slot + 1 : slot + 33] = (7777).to_bytes(32, "little")
    assert after == bytes(expected)
    mutated = adapter.read_proof(after)
    assert mutated.input.data[i] == mutated.output.data[i - 1] == 7777
    assert (mutated.head, mutated.setup, mutated.max_context, mutated.ignore_eos) == (
        proof.head,
        proof.setup,
        proof.max_context,
        proof.ignore_eos,
    )


def test_mutate_reply_refuses_a_position_past_the_reply(adapter: ModuleType) -> None:
    session(adapter)
    with pytest.raises(SystemExit, match="outside the reply's 512 tokens"):
        mutate(adapter, 512, 1)


def proof_bytes(adapter: ModuleType, **over: Any) -> bytes:
    ident = adapter.host("/io/state/params/gpt2.vk").read_bytes()[9:-300]
    prompt = PROMPTS[0]
    fields = stub.Fields(**{"max_context": 1024, **over})
    return stub.proof_file("p", prompt, prompt, stub.reply_of(prompt, 512), ident, fields)


def test_read_proof_decodes_the_split_maps(adapter: ModuleType) -> None:
    commit(adapter)
    proof = adapter.read_proof(proof_bytes(adapter, splits=({3: [[1, 2], [5]]}, None)))
    assert [t.data for t in proof.splitted_inputs[3]] == [[1, 2], [5]]
    assert proof.splitted_outputs is None
    assert (proof.max_context, proof.ignore_eos, proof.carries_key) == (1024, True, False)
    assert proof.reply == stub.reply_of(PROMPTS[0], 512)


@pytest.mark.parametrize("over", [{"trailing": b"\x00"}, {"verifier": b"\x09" * 300}])
def test_read_proof_refuses_bytes_after_the_setup(adapter: ModuleType,
                                                  over: dict[str, Any]) -> None:  # fmt: skip
    commit(adapter)
    with pytest.raises(SystemExit, match="does not end after its setup identity"):
        adapter.read_proof(proof_bytes(adapter, **over))


def test_read_proof_refuses_an_unexpected_layout(adapter: ModuleType) -> None:
    commit(adapter)
    buf = proof_bytes(adapter)
    with pytest.raises(SystemExit, match="does not begin with DPLLMPF3"):
        adapter.read_proof(buf[8:])
    with pytest.raises(SystemExit, match="not BN254"):
        adapter.read_proof(buf[:8] + b"\x01" + buf[9:])
    head = adapter.read_head(buf)
    other = adapter.encode_head(head, [1, *head.tokens[1:]]) + buf[head.end :]
    with pytest.raises(SystemExit, match="exactly once"):
        adapter.read_proof(other)
    io_at = adapter.read_proof(buf).io_at
    with pytest.raises(SystemExit, match="exactly once"):
        adapter.read_proof(buf + buf[io_at:])


# ------------------------------------------------------------------ perturb (STANDARD.md §6.2)


def test_perturb_returns_weight_changes_record(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The wiring: weight_change.perturbation(model_dir, out_dir, change) on host paths, its
    record returned as §6.2 asks. weight_change.py's own cases are its tests'."""
    calls = []

    def perturbation(model_dir: Path, out_dir: Path, change: str) -> dict[str, object]:
        calls.append((model_dir, out_dir, change))
        return {**PERTURBATION, "extra": 1}

    monkeypatch.setattr(
        adapter, "adapter_module", lambda name: SimpleNamespace(perturbation=perturbation)
    )
    out = run_step(adapter, "perturb", change="one weight", model_dir="/models",
                   out_dir="/io/perturbed")  # fmt: skip
    assert out["perturbation"] == PERTURBATION
    assert calls == [(adapter.host("/models"), adapter.host("/io/perturbed"), "one weight")]
    monkeypatch.setattr(
        adapter,
        "adapter_module",
        lambda name: SimpleNamespace(perturbation=lambda *a: {"tensor": "t"}),
    )
    with pytest.raises(SystemExit, match="record has no"):
        run_step(adapter, "perturb", change="one weight", model_dir="/models",
                 out_dir="/io/perturbed")  # fmt: skip


def test_weight_change_and_mutate_reply_lie_beside_the_entrypoint(adapter: ModuleType) -> None:
    assert callable(adapter.adapter_module("weight_change").perturbation)
    assert callable(adapter.adapter_module("mutate_reply").mutate)
