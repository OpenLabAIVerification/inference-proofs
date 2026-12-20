"""Level 1 (STANDARD.md §3) on CPU for FlashProve 2 (c0b9013, spec fastest): the setup in place
and its commit, a session's commit over it, one batch proved with a proof released per request
and the proved prompt read from upstream's receipt, the verify wiring and the verdict of every
documented exit code, the controls C1, C2 and C3 and P1's path (§6.2, §10.1), and the AGENTS.md
rule 4 guard. Every upstream process is flashprove_stub.py, which replays upstream's documented
lines in shape; the probe stores the real ones (systems/README.md §7)."""

import contextlib
import io
import json
import re
import shutil
import tarfile
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import flashprove_stub as stub
import pytest
from flashprove_fixtures import (
    START,
    command_lines,
    commands,
    lay_state,
    load,
    proved_prompts,
    run_step,
    scripts,
    system,
)

from iproofs.adapter import IoDirs, check_proofs, check_requests
from iproofs.end_tokens import end_ids
from iproofs.errors import IProofsError
from iproofs.model import AdapterOut
from iproofs.proved_prompt import check_proved

CHAIN = ["run/convert.py ten", "run/kit.py plan", "run/lean.py keep", "run/setup.py",
         "run/lean.py keep", "run/lean.py offer"]  # fmt: skip


@pytest.fixture
def adapter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    return load(tmp_path, monkeypatch)


def commit(adapter: ModuleType, **over: Any) -> dict[str, Any]:
    return run_step(adapter, "commit", model_dir="/models", **over)


def prove(adapter: ModuleType, c: dict[str, Any], count: int = 4, **over: Any) -> dict[str, Any]:
    prompts = proved_prompts(count)
    adapter.host("/io/proved-prompts.jsonl").write_text("".join(json.dumps(p) + "\n"
                                                                for p in prompts))  # fmt: skip
    fields = {"commitment_id": c["commitment_id"], "model_dir": "/models",
              "prover_files": c["prover_files"], "prompts_file": "/io/proved-prompts.jsonl",
              "batch_size": count, "batches": 1, **over}  # fmt: skip
    return run_step(adapter, "prove", per_batch=count, **fields)


def session(adapter: ModuleType, count: int = 4) -> dict[str, Any]:
    s = run_step(adapter, "setup")
    c = commit(adapter)
    return {"setup": s, "commit": c, "prove": prove(adapter, c, count)}


def verifier_home(adapter: ModuleType, c: dict[str, Any]) -> dict[str, Any]:
    """/io/verifier-home as the harness links it: one folder per commitment in a job, made by
    verifier_setup the first time the job verifies against that commitment (STANDARD.md §6.4)."""
    folder = adapter.host("/io").parent / f"verifier-home-{c['commitment_id'][:16]}"
    link = adapter.host("/io/verifier-home")
    if link.is_symlink():
        link.unlink()
    made = folder.exists()
    folder.mkdir(exist_ok=True)
    link.symlink_to(folder)
    if not made:
        run_step(adapter, "verifier_setup", commitment_id=c["commitment_id"],
                 verifier_files=c["verifier_files"], verifier_home="/io/verifier-home")  # fmt: skip
    return {"verifier_home": "/io/verifier-home"}


def verify(adapter: ModuleType, c: dict[str, Any], i: int, reply: list[int],
           request: list[int] | None = None, **over: Any) -> dict[str, Any]:  # fmt: skip
    fields = {"commitment_id": c["commitment_id"], "verifier_files": c["verifier_files"],
              "request": proved_prompts(i + 1)[i] if request is None else request,
              "claimed_output": reply, "proof_dir": f"/io/proofs/req-{i}", **over}  # fmt: skip
    fields |= verifier_home(adapter, {**c, "verifier_files": fields["verifier_files"]})
    return run_step(adapter, "verify", **fields)


# ------------------------------------------------------------------ setup and commit


def test_info_names_the_row(adapter: ModuleType) -> None:
    out = run_step(adapter, "info")
    assert (out["upstream_commit"], out["profile"]) == (
        "c0b901329435f3060a9b98720529ef1d5575ae69",
        "prover-h200x8-hosted",
    )
    assert out["workloads"] == ["l1-maverick-p512-o512-b120", "flashprove-toy"]
    assert out["optional_subcommands"] == ["perturb", "verifier_setup"]


def test_setup_makes_nothing_and_needs_no_state(adapter: ModuleType) -> None:
    """A session's setup runs before the harness links /io/state (B's in-place campaign)."""
    adapter.host("/io/state").unlink()
    out = run_step(adapter, "setup")
    assert (out["ready"], out["warnings"]) == (True, [])
    assert commands(adapter) == []
    assert not adapter.host("/io/state").exists()


def test_setup_refuses_a_job_without_leans_programs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = load(tmp_path, monkeypatch, lean=False)
    with pytest.raises(SystemExit, match="Lean's programs are not at"):
        run_step(adapter, "setup")
    assert commands(adapter) == []


def test_commit_runs_the_one_command_in_place(adapter: ModuleType, tmp_path: Path) -> None:
    """U/run/all.py's sequence for fastest, every path the job's /io/state; the processes get its
    resolved folder (upstream's links and marks name whole paths) and Lean's programs as KL."""
    c = commit(adapter)
    assert scripts(adapter) == CHAIN
    s, py = "/io/state", "/opt/venv/bin/python3"
    assert commands(adapter) == [
        [py, "/src/run/convert.py", "ten", "/models", f"{s}/ten"],
        [py, "/src/run/kit.py", "plan", f"{s}/pk", "--spec", "fastest", "--length-keys", "all",
         "--settings", f"{s}/ten"],
        [py, "/src/run/lean.py", "keep", f"{s}/pk", "--own"],
        [py, "/src/run/setup.py", "/models", f"{s}/pk", f"{s}/site", "--converted", f"{s}/ten",
         "--served", "/models"],
        [py, "/src/run/lean.py", "keep", f"{s}/pk", "--own", "--index-records",
         f"{s}/site/public/keep"],
        [py, "/src/run/lean.py", "offer", f"{s}/pk", f"{s}/site/public", "--keep"],
    ]  # fmt: skip
    lines = command_lines(adapter)
    assert all(ln["env"]["HOME"] == f"{s}/home" for ln in lines)
    keyed = {ln["raw"]: ln for ln in lines if "KL" in ln["env"]}
    assert len(keyed) == 5  # every call but convert reads Lean's programs
    assert all(ln["env"]["KL"] == "/io/inputs/lean/programs" for ln in keyed.values())
    assert all(list(ln["inputs"]) == ["/io/inputs/lean/MANIFEST"] for ln in keyed.values())
    real = tmp_path / "in-place/setup/state"
    assert (real / "site/public/ids.json").is_file()  # written through the link
    assert c["commitment_id"] == json.loads((real / "site/public/ids.json").read_text())["weights"]
    assert [p["name"] for p in c["phases"]] == ["setup"]
    assert c["warnings"] == []


def test_leans_files_of_upstreams_tree_go_back_before_the_chain(
    adapter: ModuleType, tmp_path: Path
) -> None:
    """programs/tree/proved/out/lower, stored by the Lean-build job, is at /src/proved/out/lower
    with its bytes and mode when commit runs the chain."""
    stored = tmp_path / "inputs/lean/programs/tree/proved/out/lower"
    stored.parent.mkdir(parents=True)
    stored.write_bytes(b"stub lower\n")
    stored.chmod(0o755)
    commit(adapter)
    placed = tmp_path / "src/proved/out/lower"
    assert placed.read_bytes() == b"stub lower\n"
    assert placed.stat().st_mode & 0o777 == 0o755


def test_commit_writes_commitments_as_fp_commit_prints_them(adapter: ModuleType) -> None:
    """COMMITMENTS for check.py: ids.json's commitments renamed as U/fp L240 does, and the key's
    and texts' digests of the `Clients pin:` line; the verifier files are three plain files that
    hold SITE/public and SITE/text, never SITE/private."""
    c = commit(adapter)
    assert c["verifier_files"] == ["/io/state/verifier/commitments.json",
                                   "/io/state/verifier/public.tar",
                                   "/io/state/verifier/text.tar"]  # fmt: skip
    assert c["prover_files"] == ["/io/state/flashprove.json"]
    site = adapter.state() / "site"
    ids = json.loads((site / "public/ids.json").read_text())
    pins = json.loads(adapter.host("/io/state/verifier/commitments.json").read_text())
    assert pins == {"model": ids["weights"], "safeguards": ids["safeguard"],
                    "vk": stub.digest((site / "public/kit.txz").read_bytes().hex()),
                    "text": stub.tree_digest(site / "text")}  # fmt: skip
    with tarfile.open(adapter.host("/io/state/verifier/public.tar")) as tar:
        names = tar.getnames()
    assert "public/ids.json" in names
    assert not any("private" in n for n in names)
    assert c["sizes"]["verifier_bytes"] == sum(
        adapter.host(f).stat().st_size for f in c["verifier_files"]
    )


def test_the_verifier_files_are_the_same_bytes_from_the_same_site(adapter: ModuleType) -> None:
    commit(adapter)
    first = adapter.host("/io/state/verifier/public.tar").read_bytes()
    again = adapter.host("/io").parent / "again.tar"
    adapter.plain_tar(adapter.state() / "site/public", again)
    assert again.read_bytes() == first


def test_a_root_commitment_is_the_commitment(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Under length keys ids.json may name the model's commitment `root` (U/run/ask.py L126)."""
    monkeypatch.setenv("IPROOFS_FLASHPROVE_STUB_IDS", "root")
    c = commit(adapter)
    pins = json.loads(adapter.host("/io/state/verifier/commitments.json").read_text())
    assert c["commitment_id"] == pins["root"]
    assert "model" not in pins


def test_a_sessions_commit_finds_the_site_and_makes_nothing(adapter: ModuleType) -> None:
    made = commit(adapter)
    before = len(commands(adapter))
    again = commit(adapter, setup_state={"commitment_id": made["commitment_id"]})
    assert len(commands(adapter)) == before  # no setup-type work in a session
    assert again["commitment_id"] == made["commitment_id"]
    assert again["verifier_files"] == made["verifier_files"]
    assert [p["name"] for p in again["phases"]] == ["reuse"]


def test_a_sessions_commit_refuses_another_site(adapter: ModuleType, tmp_path: Path) -> None:
    commit(adapter)
    with pytest.raises(SystemExit, match="not to the setup's"):
        commit(adapter, setup_state={"commitment_id": "0" * 64})
    lay_state(tmp_path, adapter.host("/io"), "empty")
    with pytest.raises(SystemExit, match="holds no committed site"):
        commit(adapter, setup_state={"commitment_id": "0" * 64})


def test_a_conversion_already_done_is_not_run_again(adapter: ModuleType) -> None:
    """U/run/all.py L155: a step whose folder says it ended is skipped."""
    with contextlib.redirect_stdout(io.StringIO()):
        stub.convert(["ten", str(adapter.host("/models")), str(adapter.state() / "ten")])
    commit(adapter)
    assert scripts(adapter) == CHAIN[1:]


def test_nothing_offered_is_a_warning_and_verify_has_no_verdict(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """U/run/all.py L385-L387 goes on behind `lean.py offer`'s exit 2; without the verifier's
    programs in SITE/public/lean check.py gives no verdict (U/check.py L19)."""
    monkeypatch.setenv("IPROOFS_FLASHPROVE_STUB_FAIL", "offer")
    c = commit(adapter)
    assert c["warnings"] == [adapter.NOT_OFFERED]
    monkeypatch.delenv("IPROOFS_FLASHPROVE_STUB_FAIL")
    p = prove(adapter, c, 1)
    out = verify(adapter, c, 0, p["proofs"][0]["claimed_output"])
    assert (out["verdict"], out["raw_exit_code"]) == ("no_verdict", 3)


def test_a_failed_setup_stops_commit_with_its_lines(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_converted(script: str, *words: str) -> list[str]:
        argv = [adapter.PYTHON, f"{adapter.SRC}/{script}", *words]
        return argv[: argv.index("--converted")] if "--converted" in argv else argv

    monkeypatch.setattr(adapter, "upstream", no_converted)
    with pytest.raises(SystemExit, match="Fastest takes --converted"):
        commit(adapter)
    assert not adapter.host("/io/state/flashprove.json").exists()


# ------------------------------------------------------------------ prove


def test_one_batch_one_proof_per_request(adapter: ModuleType) -> None:
    """Every request of the batch gets a proof directory of plain files, its 512 reply tokens
    and the prompt upstream proved; the harness's own checks pass on it."""
    done = session(adapter, 6)
    out = AdapterOut.from_tree(done["prove"])
    assert [p.proof_id for p in out.proofs or ()] == [f"req-{i}" for i in range(6)]
    for p in done["prove"]["proofs"]:
        assert p["parts"] == ["layout", "proof", "receipts", "room"]  # keep/ is in public.tar
        assert len(p["claimed_output"]) == 512
    assert done["prove"]["warnings"] == []
    io = IoDirs(adapter.host("/io"))
    assert check_proofs(io, out, system()) == []
    check_requests(out, 512, 6)  # INV-REQ-2
    check_proved(out, proved_prompts(6), required=True)  # PROVED-PROMPT
    assert not list(adapter.host("/io/proofs").glob(".tmp-*"))
    assert [p["name"] for p in done["prove"]["phases"]] == ["prepare", "write", "start", "batch",
                                                            "end", "release"]  # fmt: skip


def test_the_proved_prompt_is_upstreams_record_not_the_job(adapter: ModuleType) -> None:
    """proved_prompt comes from the receipt run/prove.py released (U/run/prove.py L47-L48)."""
    done = session(adapter, 2)
    for i, p in enumerate(done["prove"]["proofs"]):
        receipt = json.loads(adapter.host(f"/io/proofs/req-{i}/receipts").read_text())
        assert p["proved_prompt"] == receipt["prompt"] == proved_prompts(2)[i]
        assert p["claimed_output"] == receipt["reply"]


def test_the_asked_lines_are_the_proved_prompts_unchanged(adapter: ModuleType) -> None:
    """The ids of prompts_file go to run/reply.py as they are, the start token first and never
    added twice, with the keys U/run/reply.py L292 takes, a greedy request of 512 tokens."""
    session(adapter, 3)
    asked = [json.loads(ln) for ln in
             adapter.host("/io/work/prove/asked-0.jsonl").read_text().splitlines()]  # fmt: skip
    assert [a["prompt"] for a in asked] == proved_prompts(3)
    assert all(a["prompt"][:2] != [START, START] for a in asked)
    assert {json.dumps(sorted(a)) for a in asked} == {
        '["limit", "prompt", "seed", "stops", "temperature"]'
    }
    assert {(a["seed"], a["temperature"], a["limit"]) for a in asked} == {(adapter.SEED, 0, 512)}
    assert asked[0]["stops"] == stub.STOPS


def test_the_seed_is_neither_the_fillers_nor_the_pieces_mark(adapter: ModuleType) -> None:
    assert adapter.SEED not in ("0" * 64, "f" * 64)
    assert re.fullmatch("[0-9a-f]{64}", adapter.SEED)


def test_the_marks_bracket_the_writer_and_the_proof_follows(adapter: ModuleType) -> None:
    """§4.3: generation is run/reply.py's call; run/prove.py starts after generation.end."""
    session(adapter, 2)
    lines = command_lines(adapter)
    reply = next(ln for ln in lines if ln["argv"][1].endswith("run/reply.py"))
    proof = next(ln for ln in lines if ln["argv"][1].endswith("run/prove.py"))
    marks = adapter.host("/io/marks")
    assert sorted(f.name for f in marks.iterdir()) == ["generation.end", "generation.start"]
    start, end = (marks / n for n in ("generation.start", "generation.end"))
    assert start.stat().st_mtime_ns <= end.stat().st_mtime_ns
    assert reply["started_mono_ns"] < proof["started_mono_ns"]
    assert reply["argv"][2:] == ["/io/state/site", "/io/work/prove/asked-0.jsonl",
                                 "/io/work/prove/replies-0.jsonl"]  # fmt: skip
    assert proof["argv"][2:] == ["/io/state/site", "/io/work/prove/replies-0.jsonl",
                                 "/io/work/prove/out-0"]  # fmt: skip
    assert (reply["request_args"], proof["request_args"]) == ([3, 4], [3])


def test_a_prompt_without_the_start_token_stops_prove_before_the_writer(
    adapter: ModuleType,
) -> None:
    c = commit(adapter)
    before = len(commands(adapter))
    adapter.host("/io/proved-prompts.jsonl").write_text(json.dumps(list(range(1, 514))) + "\n")
    with pytest.raises(SystemExit, match="start token"):
        run_step(adapter, "prove", per_batch=1, batch_size=1, commitment_id=c["commitment_id"],
                 model_dir="/models", prover_files=c["prover_files"],
                 prompts_file="/io/proved-prompts.jsonl", batches=1)  # fmt: skip
    assert len(commands(adapter)) == before
    assert not adapter.host("/io/marks").exists()


def test_a_request_without_a_receipt_gets_no_proof(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """U/run/prove.py L9, L111: exit 2 when a line has no receipt; the others are released."""
    c = commit(adapter)
    monkeypatch.setenv("IPROOFS_FLASHPROVE_STUB_FAIL", "receipt")
    p = prove(adapter, c, 3)
    assert [q["proof_id"] for q in p["proofs"]] == ["req-0", "req-1"]
    assert p["warnings"] == ["request 2: run/prove.py gave it no receipt; no proof released"]
    assert sorted(d.name for d in adapter.host("/io/proofs").iterdir()) == ["req-0", "req-1"]


def test_prove_refuses_another_sites_commitment(adapter: ModuleType) -> None:
    c = commit(adapter)
    with pytest.raises(SystemExit, match="not to the job's"):
        prove(adapter, {**c, "commitment_id": "1" * 64}, 1)


def test_a_forbidden_flag_is_refused_before_its_process(adapter: ModuleType) -> None:
    for flag in adapter.FORBIDDEN_FLAGS:
        with pytest.raises(SystemExit, match="forbidden_flags"):
            adapter.run(adapter.upstream("run/setup.py", f"{flag}=x"), home="/io/work/h")
    assert commands(adapter) == []


# ------------------------------------------------------------------ verify


def test_verify_accepts_the_honest_proof(adapter: ModuleType) -> None:
    done = session(adapter, 2)
    c, p = done["commit"], done["prove"]
    out = verify(adapter, c, 1, p["proofs"][1]["claimed_output"])
    assert (out["verdict"], out["raw_exit_code"]) == ("accept", 0)
    assert out["raw_last_line"].startswith("PASSED")
    w = "/io/work/verify"
    assert commands(adapter)[-1] == [
        "/opt/venv/bin/python3", "-I", "/src/check.py", "/io/verifier-home/keys/verifier",
        f"{w}/commitments.json", f"{w}/folder", "--requests", f"{w}/requests.jsonl",
        "--text", f"{w}/text", "--exact"]  # fmt: skip
    assert command_lines(adapter)[-1]["env"]["XDG_CACHE_HOME"] == "/io/verifier-home/home/.cache"
    line = json.loads(adapter.host(f"{w}/requests.jsonl").read_text())
    assert line["prompt"] == proved_prompts(2)[1]
    assert line["reply"] == p["proofs"][1]["claimed_output"]


def test_verify_after_a_bucket_round_trip_without_weights_or_state(
    adapter: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§10.1: the verifier host has the recorded verifier files and the proof's parts as plain
    copies (modes and hard links dropped), and Lean's programs (IPROOFS_LEAN), no /models and no
    /io/state."""
    done = session(adapter, 2)
    c, p = done["commit"], done["prove"]
    fresh = tmp_path / "verifier-io"
    (fresh / "proofs/req-0").mkdir(parents=True)
    (fresh / "store").mkdir()
    (fresh / "inputs").symlink_to(tmp_path / "inputs")
    for part in adapter.host("/io/proofs/req-0").iterdir():
        shutil.copyfile(part, fresh / "proofs/req-0" / part.name)
    files = []
    for f in c["verifier_files"]:
        shutil.copyfile(adapter.host(f), fresh / "store" / Path(f).name)
        files.append(f"/io/store/{Path(f).name}")
    monkeypatch.setenv("IPROOFS_IO", str(fresh))
    monkeypatch.setenv("IPROOFS_MODELS", str(tmp_path / "no-models"))
    out = verify(adapter, c, 0, p["proofs"][0]["claimed_output"], verifier_files=files)
    assert out["verdict"] == "accept"
    assert not (fresh / "state").exists()


def test_the_verifier_makes_and_keeps_the_unlisted_key_itself(adapter: ModuleType) -> None:
    """verifier_setup gives the key's texts to `./fp index --from PUBLIC` (U/guide/client.md
    L44), which makes and keeps the key with Lean's programs; once per commitment, so the job's
    later verifies run check.py alone, on KEYS/verifier."""
    done = session(adapter, 2)
    before = len(commands(adapter))
    for i in (0, 1):
        assert verify(adapter, done["commit"], i, done["prove"]["proofs"][i]["claimed_output"])[
            "verdict"] == "accept"  # fmt: skip
    v, py = "/io/verifier-home", "/opt/venv/bin/python3"
    assert commands(adapter)[before:-2] == [
        [py, "/src/fp", "index", f"{v}/kit/model", f"{v}/kit/constraints", f"{v}/kit/par",
         f"{v}/keys", "--from", f"{v}/public"],
    ]  # fmt: skip
    assert commands(adapter)[-1][3] == f"{v}/keys/verifier"
    lines = command_lines(adapter)[before:]
    assert all(line["env"]["HOME"] == f"{v}/home" for line in lines)
    assert lines[0]["env"]["KL"] == "/io/inputs/lean/programs"
    assert scripts(adapter)[before:] == ["fp index", "check.py", "check.py"]


def test_without_the_verifiers_own_key_there_is_no_verdict(adapter: ModuleType) -> None:
    """At the pin an unlisted key made elsewhere gives no verdict (unkept.txt "refused"): a
    verifier home whose key is not noted as made here checks nothing."""
    done = session(adapter, 1)
    c = done["commit"]
    verify(adapter, c, 0, done["prove"]["proofs"][0]["claimed_output"])
    made = next(adapter.host("/io/verifier-home").glob("home/.cache/proved-inference/lean/made/*"))
    made.unlink()
    out = verify(adapter, c, 0, done["prove"]["proofs"][0]["claimed_output"])
    assert (out["verdict"], out["raw_exit_code"]) == ("no_verdict", 3)


def test_verify_refuses_a_home_without_the_verifiers_key(adapter: ModuleType) -> None:
    done = session(adapter, 1)
    c = done["commit"]
    with pytest.raises(SystemExit, match="verifier_setup"):
        run_step(adapter, "verify", commitment_id=c["commitment_id"],
                 verifier_files=c["verifier_files"], request=proved_prompts(1)[0],
                 claimed_output=done["prove"]["proofs"][0]["claimed_output"],
                 proof_dir="/io/proofs/req-0")  # fmt: skip


@pytest.mark.parametrize(("v3", "kind"), [(True, "x86_64-v3"), (False, "x86_64")])
def test_a_host_outside_the_images_fv_class_has_fv_built_for_it_by_verifier_setup(
    adapter: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, v3: bool, kind: str
) -> None:
    """An x86_64-v4 fv on a host without AVX-512: verifier_setup runs upstream's `sh build.sh
    proved` (U/check.py L292) once, and its verify calls run the fv built here, of the best class
    the host runs (the plain machine's where it runs none, U/proved/build.sh L116-L120)."""
    done = session(adapter, 1)
    inputs = json.loads(adapter.INPUTS.read_text())
    inputs["toolchains"]["sums"] = "x86_64-v3/road x86_64/verifier x86_64-v4/fv"
    adapter.INPUTS.write_text(json.dumps(inputs))
    fast = adapter.host("/io").parent / "src/proved/fast"
    fast.mkdir(parents=True)
    v3_flags = "+avx2,+bmi1,+bmi2,+lzcnt,+movbe,+popcnt,+pclmulqdq"
    (fast / "x86_64-v3.flags").write_text(f"-Ctarget-feature={v3_flags}\n")
    (fast / "x86_64-v4.flags").write_text(
        f"-Ctarget-feature={v3_flags},+avx512f,+avx512cd,+avx512dq,+avx512bw,+avx512vl\n"
    )
    monkeypatch.setattr(adapter.os, "uname", lambda: SimpleNamespace(machine="x86_64"))
    cpuinfo = tmp_path / "cpuinfo"
    cpuinfo.write_text("flags\t\t: fpu sse avx2 bmi1 bmi2 abm movbe popcnt pclmulqdq\n"
                       if v3 else "flags\t\t: fpu sse\n")  # fmt: skip
    monkeypatch.setattr(adapter, "CPUINFO", cpuinfo)
    reply = done["prove"]["proofs"][0]["claimed_output"]
    for _ in range(2):
        out = verify(adapter, done["commit"], 0, reply)
        assert out["verdict"] == "accept"
    assert [c[1:] for c in commands(adapter) if c[0] == "sh"] == [["/src/build.sh", "proved"]]
    assert (adapter.host("/io/verifier-home") / "fv-class").read_text() == kind + "\n"


def test_commit_proofs_go_once_with_the_verifier_files(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """§4.2 #14: the batch's keep/ is SITE/public/keep, in commit's public.tar; a request carries
    only what keep/ holds beyond it (a linked copy's files), and verify lays both."""
    done = session(adapter, 1)
    assert "keep.tar" not in done["prove"]["proofs"][0]["parts"]
    monkeypatch.setenv("IPROOFS_FLASHPROVE_STUB_LINKED", "1")
    c = done["commit"]
    shutil.rmtree(adapter.host("/io/proofs"))  # a session's io is its own
    p = prove(adapter, c, 1)
    assert p["proofs"][0]["parts"] == ["keep.tar", "layout", "proof", "receipts", "room"]
    with tarfile.open(adapter.host("/io/proofs/req-0/keep.tar")) as tar:
        assert [m.name for m in tar.getmembers() if m.isfile()] == ["keep/STACK.link"]
    out = verify(adapter, c, 0, p["proofs"][0]["claimed_output"])
    assert out["verdict"] == "accept"
    folder = adapter.host("/io/work/verify/folder/keep")
    assert sorted(x.name for x in folder.iterdir()) == ["0.jsonl", "STACK.link"]


@pytest.mark.parametrize("position", [0, 255, 511])
def test_c1_a_changed_reply_token_is_refused(adapter: ModuleType, position: int) -> None:
    done = session(adapter, 1)
    reply = list(done["prove"]["proofs"][0]["claimed_output"])
    reply[position] = (reply[position] + 1) % 199999 + 1
    out = verify(adapter, done["commit"], 0, reply)
    assert (out["verdict"], out["raw_exit_code"]) == ("reject", 1)


@pytest.mark.parametrize("position", [1, 512])
def test_c2_a_changed_prompt_token_is_refused(adapter: ModuleType, position: int) -> None:
    """C2 changes one of the level's ids, positions 1 to 512 of the proved prompt."""
    done = session(adapter, 1)
    request = proved_prompts(1)[0]
    request[position] = (request[position] + 1) % 200000
    out = verify(adapter, done["commit"], 0, done["prove"]["proofs"][0]["claimed_output"],
                 request=request)  # fmt: skip
    assert (out["verdict"], out["raw_exit_code"]) == ("reject", 1)


def stored(adapter: ModuleType, c: dict[str, Any]) -> dict[str, Any]:
    """The commit's verifier files as the harness keeps them, copies in its commitment store."""
    store = adapter.host("/io/store")
    store.mkdir(exist_ok=True)
    for f in c["verifier_files"]:
        shutil.copyfile(adapter.host(f), store / Path(f).name)
    return {**c, "verifier_files": [f"/io/store/{Path(f).name}" for f in c["verifier_files"]]}


CHANGE = "one integer of layer0/o moved by one step toward zero"


def w_prime_commit(
    adapter: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[dict[str, Any], dict[str, Any]]:
    """perturb's W' in /io/perturbed, then C3's commit with W' at /models and /io/state a link
    to ROOT/perturbed/state (B's campaign). Returns the commit's out and the perturbation."""
    made = run_step(adapter, "perturb", change=CHANGE, model_dir="/models",
                    out_dir="/io/perturbed")  # fmt: skip
    monkeypatch.setenv("IPROOFS_MODELS", str(adapter.host("/io/perturbed")))
    lay_state(tmp_path, adapter.host("/io"), "perturbed")
    control = {"id": "C3", "perturbation": made["perturbation"]}
    return commit(adapter, control=control), made["perturbation"]


def test_c3_the_honest_proof_against_the_commitment_of_other_weights(
    adapter: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    done = session(adapter, 1)
    honest = done["commit"]
    shutil.copytree(adapter.host("/io/proofs"), tmp_path / "kept-proofs")
    other, _ = w_prime_commit(adapter, tmp_path, monkeypatch)
    assert other["commitment_id"] != honest["commitment_id"]
    assert scripts(adapter)[-5:] == CHAIN[1:]  # W' gets its own site, from its own conversion
    out = verify(adapter, other, 0, done["prove"]["proofs"][0]["claimed_output"])
    assert (out["verdict"], out["raw_exit_code"]) == ("reject", 1)


def test_p1_proofs_made_on_other_weights_are_refused_against_ws_commitment(
    adapter: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P1: the site set up on W' proves the requests, the harness gives W's commitment, and the
    proofs are verified against W's verifier files (B's campaign, step 4)."""
    honest = stored(adapter, commit(adapter))
    other, perturbation = w_prime_commit(adapter, tmp_path, monkeypatch)
    p = prove(adapter, other, 1, commitment_id=honest["commitment_id"],
              control={"id": "P1", "perturbation": perturbation})  # fmt: skip
    assert p["warnings"][0].startswith("control job P1")
    out = verify(adapter, honest, 0, p["proofs"][0]["claimed_output"])
    assert (out["verdict"], out["raw_exit_code"]) == ("reject", 1)


def test_verify_refuses_verifier_files_of_another_commitment(adapter: ModuleType) -> None:
    done = session(adapter, 1)
    with pytest.raises(SystemExit, match="do not match commitment_id"):
        verify(adapter, {**done["commit"], "commitment_id": "2" * 64}, 0,
               done["prove"]["proofs"][0]["claimed_output"])  # fmt: skip


def test_a_missing_proof_part_has_no_verdict(adapter: ModuleType) -> None:
    done = session(adapter, 1)
    adapter.host("/io/proofs/req-0/proof").unlink()
    out = verify(adapter, done["commit"], 0, done["prove"]["proofs"][0]["claimed_output"])
    assert (out["verdict"], out["raw_exit_code"]) == ("no_verdict", 3)


# U/check.py L27-L29 with the road's words (U/client/src/road/main.rs L32) and U/README.md
# L122-L129's last lines
DOCUMENTED = [
    (0, "PASSED (the safeguard on trust, without Lean)", "accept"),
    (1, "NO: line 1 is rejected", "reject"),
    (2, "NOT PASSED", "reject"),
    (2, "NOT PASSED: replies are padded or cut short", "reject"),
    (3, "NO VERDICT: the verifier lacks the key's programs", "no_verdict"),
    (4, "ALARM", "reject"),
    (5, "PENDING", "no_verdict"),
    (6, "CONSISTENT, too few to judge", "no_verdict"),
    (6, "CONSISTENT, without texts", "no_verdict"),
]


@pytest.mark.parametrize(("code", "line", "verdict"), DOCUMENTED)
def test_the_verdict_of_each_documented_code(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch, code: int, line: str, verdict: str
) -> None:
    done = session(adapter, 1)
    monkeypatch.setenv("IPROOFS_FLASHPROVE_STUB_CHECK", f"{code}|{line}")
    out = verify(adapter, done["commit"], 0, done["prove"]["proofs"][0]["claimed_output"])
    assert (out["verdict"], out["raw_exit_code"], out["raw_last_line"]) == (verdict, code, line)


@pytest.mark.parametrize(("code", "line"), [(0, "NO: but exit 0"), (1, "PASSED"), (7, "PASSED"),
                                            (2, "NOTPASSED"), (3, "")])  # fmt: skip
def test_an_undocumented_signal_stops_the_adapter(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch, code: int, line: str
) -> None:
    done = session(adapter, 1)
    monkeypatch.setenv("IPROOFS_FLASHPROVE_STUB_CHECK", f"{code}|{line}")
    with pytest.raises(SystemExit, match="no documented signal"):
        verify(adapter, done["commit"], 0, done["prove"]["proofs"][0]["claimed_output"])


def test_a_long_last_line_is_cut_to_the_schemas_limit(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    done = session(adapter, 1)
    monkeypatch.setenv("IPROOFS_FLASHPROVE_STUB_CHECK", "1|NO: " + "x" * 5000)
    out = verify(adapter, done["commit"], 0, done["prove"]["proofs"][0]["claimed_output"])
    assert (out["verdict"], len(out["raw_last_line"])) == ("reject", adapter.RAW_LINE)


def test_a_short_reply_passes_the_harness_unless_an_end_token_comes_before_its_last(
    adapter: ModuleType,
) -> None:
    """INV-REQ-2, STANDARD.md §3.1: system.yaml declares the model's stops, so a released reply
    of 10 tokens that ends at 200008 holds, one of 9 that the writer cut short of a closed token
    holds for check.py to judge (§5.1), and one with 200008 before its last is the adapter's
    error at the harness, not hidden by the adapter (AGENTS.md rule 5)."""
    ends = end_ids(system().end_tokens)
    assert ends == {200001, 200007, 200008}
    done = session(adapter, 1)
    first = done["prove"]["proofs"][0]

    def claimed(reply: list[int]) -> AdapterOut:
        return AdapterOut.from_tree(
            {**done["prove"], "proofs": [{**first, "claimed_output": reply}]}
        )

    check_requests(claimed([*first["claimed_output"][:9], 200008]), 512, 1, ends)
    check_requests(claimed(first["claimed_output"][:9]), 512, 1, ends)
    with pytest.raises(IProofsError, match="INV-REQ-2"):
        check_requests(claimed([*first["claimed_output"][:9], 200008, 5]), 512, 1, ends)
