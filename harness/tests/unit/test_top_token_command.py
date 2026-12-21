"""`iproofs top-token run` and `report` (STANDARD.md §7.4, §10.5) on a synthetic rung, the image
call replaced by a fake that answers each request as the entrypoint does: what is sent, what is
stored when a call stops, and the figures read back."""

import argparse
import json
import os
import signal
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest

from fixtures.board import RELEASE, RUNG, SYSTEM, Tree, fidelity, reject, three_sessions
from iproofs.commands import fidelity as fid
from iproofs.commands import top_token as cmd
from iproofs.errors import ErrorKind, IProofsError
from iproofs.serialize import write_jsonl
from iproofs.top_token import read_scores, top_token_dir

GGUF = "sha256:" + "9" * 64
IMAGE = "local/ref-fidelity-cpu@sha256:" + "e" * 64


class FakeImage:
    """`fid._call` for the ref-fidelity image: `info` says the level's pin; the top-token call
    answers the requests file with the top token `top(reply)` for each, writing at most `lines`
    of them and then a cut line when `lines` is given; `stop` sends this process SIGTERM after
    the lines are written (the job's deadline)."""

    def __init__(self, commit: str, top: Callable[[list[int]], list[int]]) -> None:
        self.commit = commit
        self.top = top
        self.lines: int | None = None
        self.stop = False
        self.jobs: list[Mapping[str, Any]] = []
        self.sent: list[list[str]] = []

    def __call__(
        self, containers: object, image: str, io: Path, job: Mapping[str, Any], models: object,
        args: object, name: str,
    ) -> tuple[dict[str, object], dict[str, object]]:  # fmt: skip
        self.jobs.append(job)
        record: dict[str, object] = {"call": name, "step": job["subcommand"], "exit_code": 0,
                                     "seconds": 1.0, "stderr_tail": [], "phases": []}  # fmt: skip
        if job["subcommand"] == "info":
            return record, {"upstream_commit": self.commit, "adapter_commit": "a" * 40,
                            "adapter_dirty": False}  # fmt: skip
        requests = [json.loads(x) for x in (io / cmd.REQUESTS).read_text().splitlines()]
        self.sent.append([r["key"] for r in requests])
        (io / "top-token").mkdir(parents=True)
        (io / "top-token" / "status.json").write_text(json.dumps({"reference_gguf": GGUF}))
        (io / "fidelity" / "logs").mkdir(parents=True)
        (io / "fidelity" / "logs" / "server-top-token.log").write_text("served\n")
        done = requests if self.lines is None else requests[: self.lines]
        text = "".join(json.dumps({"key": r["key"], "top": self.top(r["reply"])}) + "\n"
                       for r in done)  # fmt: skip
        if self.lines is not None:
            text += '{"key": "sha256:' + "f" * 20  # a line cut by the stop
            record["exit_code"] = 124
        (io / "top-token" / "scores.jsonl").write_text(text)
        if self.stop:
            os.kill(os.getpid(), signal.SIGTERM)
        return record, {}


@pytest.fixture
def rung(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Tree, FakeImage, Path]:
    """The rung of the board fixture: SASH's three sessions (every reply token 7, the
    reference's own), the fidelity run, its prompts, and the fake image."""
    from iproofs.level import load_level  # noqa: PLC0415

    tree = Tree(tmp_path / "tree")
    three_sessions(tree)
    fidelity(tree)
    system = tree.root / "systems" / "ref-fidelity-cpu"
    system.mkdir(parents=True)
    src = Path(__file__).resolve().parents[3] / "systems" / "ref-fidelity-cpu" / "system.yaml"
    (system / "system.yaml").write_text(src.read_text())
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    stream = [[100 + i] * 512 for i in range(20)]
    write_jsonl(prompts / "prompts.jsonl", stream)
    record_path = tree.root / "results" / RELEASE / "fidelity" / RUNG / "fidelity-run.json"
    record = json.loads(record_path.read_text())
    record["prompts_digest"] = write_jsonl(tmp_path / "rung.jsonl", stream[:15])
    record_path.write_text(json.dumps(record))
    release = tmp_path / "release"
    release.mkdir()
    git = ["git", "-C", str(tree.root), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "tree"], check=True)
    level = load_level(tree.root, "L1")
    fake = FakeImage(str(level.fidelity.engine.commit), lambda reply: [7] * len(reply))
    monkeypatch.setattr(fid, "_root", lambda: tree.root)
    monkeypatch.setattr(fid, "_containers", lambda root, args, registry, system: (None, IMAGE))
    monkeypatch.setattr(
        fid, "_reference_dir",
        lambda root, registry, rung, given: (release, {
            "source": {"hub": "huggingface", "repo": "example/model", "revision": "r" * 40},
            "files": {"model.safetensors": "sha256:" + "5" * 64}}),
    )  # fmt: skip
    monkeypatch.setattr(fid, "_convertible", lambda args, directory, copy: (directory, None))
    monkeypatch.setattr(fid, "_call", fake)
    return tree, fake, prompts


def args(tree: Tree, prompts: Path, **more: object) -> argparse.Namespace:
    base: dict[str, Any] = {"level": "L1", "rung": RUNG, "release": RELEASE,
                            "prompts_dir": prompts, "engine": "llama.cpp-cpu",
                            "reference_dir": None, "sets": None, "limit": None, "slots": 1,
                            "gpus": [], "cpuset": None, "timeout_h": 1.0,
                            "work": tree.root.parent / "work", "tree": None, "results": None,
                            "name": None, "rate_load_s": None, "rate_unit_s": None,
                            "hosted": False, "image": None, "in_process": False,
                            "quiet": True}  # fmt: skip
    return argparse.Namespace(**{**base, **more})


def stored(tree: Tree, name: str) -> dict[str, Any]:
    out = top_token_dir(tree.root / "results", RELEASE, RUNG)
    doc: dict[str, Any] = json.loads((out / f"run-{name}.json").read_text())
    return doc


def test_each_key_is_sent_once_and_never_again(rung: tuple[Tree, FakeImage, Path]) -> None:
    tree, fake, prompts = rung
    # SASH's replies are the reference's own: the two sets share each prompt's key
    assert cmd.run(args(tree, prompts, sets="reference,sash", limit=10)) == 0
    first = stored(tree, "llama.cpp-cpu-1")
    assert first["sets"]["sash"] == first["sets"]["reference"]
    assert len(set(first["sets"]["sash"])) == 15
    assert fake.sent[0] == first["sets"]["sash"][:10]
    assert (first["requested"], first["stored"], first["limit"]) == (10, 10, 10)
    assert first["reference_gguf"] == GGUF
    assert first["stopped"] is None
    assert "expect_reference_gguf" not in fake.jobs[1]
    # every control and row: nothing stored is sent again, and the conversion must match
    assert cmd.run(args(tree, prompts)) == 0
    second = stored(tree, "llama.cpp-cpu-2")
    assert "reference" not in second["sets"]
    assert not set(fake.sent[1]) & set(fake.sent[0])
    assert fake.jobs[3]["expect_reference_gguf"] == GGUF
    every = {k for ks in second["sets"].values() for k in ks}
    assert sorted(fake.sent[0] + fake.sent[1]) == sorted(every)
    # nothing left: no call
    assert cmd.run(args(tree, prompts)) == 0
    assert len(fake.sent) == 2


def test_a_reply_not_accepted_is_never_sent(rung: tuple[Tree, FakeImage, Path]) -> None:
    """§5.1, §7.4: slot 3's verifier rejected request 4 (prompt 14): the row's set holds its
    other 14 replies, and nothing is sent for prompt 14."""
    tree, fake, prompts = rung
    (path,) = (tree.root / "results" / RELEASE / SYSTEM).glob("*-hosted-3")
    reject(path, "req-4")
    assert cmd.run(args(tree, prompts, sets="sash")) == 0
    found = stored(tree, "llama.cpp-cpu-1")
    assert (len(found["sets"]["sash"]), len(fake.sent[0])) == (14, 14)
    assert sorted(fake.sent[0]) == sorted(found["sets"]["sash"])


def test_a_tree_copy_gives_the_replies_and_the_earlier_runs(
    rung: tuple[Tree, FakeImage, Path], tmp_path: Path
) -> None:
    """--tree: the sets and the stored runs come from the copy, the git state from the checkout;
    a key the copy stores is not sent again, and the run takes the copy's next free name."""
    import shutil  # noqa: PLC0415

    tree, fake, prompts = rung
    assert cmd.run(args(tree, prompts, sets="q8_0", limit=1)) == 0
    copy = tmp_path / "copy"
    shutil.copytree(tree.root, copy, ignore=shutil.ignore_patterns(".git"))
    shutil.rmtree(tree.root / "results" / RELEASE / "fidelity")  # only the copy has the replies
    from_copy = args(tree, prompts, sets="q8_0")
    from_copy.tree = copy
    assert cmd.run(from_copy) == 0
    assert len(fake.sent[1]) == 14
    assert not set(fake.sent[1]) & set(fake.sent[0])
    out = top_token_dir(copy / "results", RELEASE, RUNG)
    doc = json.loads((out / "run-llama.cpp-cpu-2.json").read_text())
    assert doc["requested"] == 14
    head = subprocess.run(["git", "-C", str(tree.root), "rev-parse", "HEAD"], check=True,
                          capture_output=True, text=True).stdout.strip()  # fmt: skip
    assert doc["harness"]["git_commit"] == head


def test_report_reads_every_set_at_the_newest_identity(
    rung: tuple[Tree, FakeImage, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    tree, _, prompts = rung
    assert cmd.run(args(tree, prompts)) == 0
    capsys.readouterr()
    assert cmd.report(args(tree, prompts)) == 0
    doc = json.loads(capsys.readouterr().out)
    controls = {c["id"]: c for c in doc["controls"]}
    # top token 7 everywhere: SASH (token 7 throughout) agrees at its 4 fresh positions, 0 to 3;
    # reference-2 (the reference's first 510 tokens, then 11) at 4 of its 6 fresh ones (0 to 3,
    # 510, 511) and 510 of 512 in all
    assert (doc["rows"]["sash"]["fresh_positions"], doc["rows"]["sash"]["percent"]) == (60, 100.0)
    assert controls["reference-2"]["percent"] == pytest.approx(200 / 3)
    assert controls["reference-2"]["all_percent"] == pytest.approx(510 / 512 * 100)
    assert controls["smaller-model"]["all_percent"] == pytest.approx(10 / 512 * 100)
    assert doc["reference"]["percent"] == 100.0


def test_a_stopped_call_keeps_its_finished_lines(rung: tuple[Tree, FakeImage, Path]) -> None:
    tree, fake, prompts = rung
    fake.lines = 3
    assert cmd.run(args(tree, prompts, sets="q8_0")) == 4
    doc = stored(tree, "llama.cpp-cpu-1")
    assert (doc["requested"], doc["stored"]) == (15, 3)
    out = top_token_dir(tree.root / "results", RELEASE, RUNG)
    assert list(read_scores(out, 512)) == fake.sent[0][:3]
    # the rest is sent by the next run
    fake.lines = None
    assert cmd.run(args(tree, prompts, sets="q8_0")) == 0
    assert fake.sent[1] == fake.sent[0][3:]


def test_the_deadline_stores_what_finished(
    rung: tuple[Tree, FakeImage, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    tree, fake, prompts = rung

    def leave(code: int) -> None:
        raise SystemExit(code)

    monkeypatch.setattr(os, "_exit", leave)
    fake.lines, fake.stop = 2, True
    before = signal.getsignal(signal.SIGTERM)
    with pytest.raises(SystemExit) as stop:
        cmd.run(args(tree, prompts, sets="q2_k"))
    assert stop.value.code == 124
    assert signal.getsignal(signal.SIGTERM) == before
    doc = stored(tree, "llama.cpp-cpu-1")
    assert doc["stored"] == 2
    assert doc["stopped"].startswith("stopped by signal")
    assert doc["calls"][-1]["exit_code"] == 124


@pytest.mark.parametrize("saved", [0, 2])
def test_the_rate_check_stops_a_slow_call_and_keeps_its_lines(
    rung: tuple[Tree, FakeImage, Path], monkeypatch: pytest.MonkeyPatch, saved: int
) -> None:
    """§10: a call that saves nothing by 2 x (load + one reply), or whose second save does not
    come within 2 x its replies' time, is stopped inside the call; what it saved is stored."""
    import time  # noqa: PLC0415

    tree, fake, prompts = rung
    monkeypatch.setattr(cmd, "RATE_POLL_S", 0.01)
    killed: list[bool] = []

    def slow(*call: Any) -> tuple[dict[str, object], dict[str, object]]:
        io, job = call[2], call[3]
        if job["subcommand"] == "info":
            return fake(*call)
        requests = [json.loads(x) for x in (io / cmd.REQUESTS).read_text().splitlines()]
        (io / "top-token").mkdir(parents=True)
        (io / "top-token" / "scores.jsonl").write_text(
            "".join(
                json.dumps({"key": r["key"], "top": [7] * 512}) + "\n" for r in requests[:saved]
            )
        )
        try:
            time.sleep(30)  # the engine, hung
        finally:
            killed.append(True)  # the runner kills the call on the way out
        raise AssertionError("the call was not stopped")

    monkeypatch.setattr(fid, "_call", slow)
    before = signal.getsignal(cmd.RATE_SIGNAL)
    assert cmd.run(args(tree, prompts, sets="q8_0", rate_load_s=0.1, rate_unit_s=0.01)) == 4
    assert killed == [True]
    assert signal.getsignal(cmd.RATE_SIGNAL) == before
    doc = stored(tree, "llama.cpp-cpu-1")
    assert doc["stopped"].startswith("stopped by the rate check: ")
    assert doc["stored"] == saved
    assert [s["replies"] for s in doc["rate_check"]["saves"]] == ([saved] if saved else [])
    assert doc["calls"][-1]["exit_code"] == 124


def test_other_prompts_or_unasked_lines_are_refused(rung: tuple[Tree, FakeImage, Path]) -> None:
    tree, fake, prompts = rung
    write_jsonl(prompts / "prompts.jsonl", [[5] * 512 for _ in range(20)])
    with pytest.raises(IProofsError, match="not the ones the rung's fidelity run answered"):
        cmd.run(args(tree, prompts))
    assert fake.jobs == []


def test_a_line_the_run_did_not_ask_for_stops_it(tmp_path: Path) -> None:
    (tmp_path / "top-token").mkdir()
    asked = "sha256:" + "1" * 64
    line = json.dumps({"key": "sha256:" + "2" * 64, "top": [7] * 4}) + "\n"
    (tmp_path / "top-token" / "scores.jsonl").write_text(line)
    with pytest.raises(IProofsError, match="not a score of a key this run asked for"):
        cmd.finished(tmp_path, {asked: {}}, 4)


def test_a_reply_that_ended_early_has_one_top_token_per_position(tmp_path: Path) -> None:
    """§3.1, §7.4: a request whose reply ended at 3 of 4 tokens is scored at its 3 positions;
    a line of 4 tops for it is not its score."""
    (tmp_path / "top-token").mkdir()
    asked = {"sha256:" + "1" * 64: {"reply": [5, 6, 200001]}}
    path = tmp_path / "top-token" / "scores.jsonl"
    path.write_text(json.dumps({"key": "sha256:" + "1" * 64, "top": [5, 6, 9]}) + "\n")
    assert cmd.finished(tmp_path, asked, 4) == {"sha256:" + "1" * 64: (5, 6, 9)}
    path.write_text(json.dumps({"key": "sha256:" + "1" * 64, "top": [5, 6, 9, 9]}) + "\n")
    with pytest.raises(IProofsError, match="not a score of a key this run asked for"):
        cmd.finished(tmp_path, asked, 4)


def test_stored_runs_of_one_identity_must_agree_on_the_conversion() -> None:
    ident = "sha256:" + "3" * 64
    runs = [("run-a.json", {"identity_digest": ident, "reference_gguf": GGUF}),
            ("run-b.json", {"identity_digest": "sha256:" + "4" * 64,
                            "reference_gguf": "sha256:" + "8" * 64})]  # fmt: skip
    assert cmd._expected_gguf(runs, ident) == GGUF
    runs.append(("run-c.json", {"identity_digest": ident, "reference_gguf": "sha256:" + "8" * 64}))
    with pytest.raises(IProofsError, match="converted different files"):
        cmd._expected_gguf(runs, ident)


def start_sessions(tree: Tree, starts: tuple[int, int, int]) -> None:
    """§3.2: SASH's three sessions as if its system proved each prompt after a start token."""
    paths = sorted((tree.root / "results" / RELEASE).glob("sash/*/manifest.json"))
    assert len(paths) == len(starts)
    for path, start in zip(paths, starts, strict=True):
        doc = json.loads(path.read_text())
        doc["proved_prompt"] = {"start_token": start, "prompt_set_digest": "sha256:" + "c" * 64,
                                "source": {"file": "f", "line": 1, "quote": str(start),
                                           "url": "https://example.invalid/f#L1"}}  # fmt: skip
        path.write_text(json.dumps(doc))


def test_a_row_proved_after_a_start_token_is_sent_that_prompt(
    rung: tuple[Tree, FakeImage, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """§7.4: the reference receives the prompt as the row proved it, the start token first;
    the row's keys hold the token, so they are no longer the reference's own."""
    tree, fake, prompts = rung
    start_sessions(tree, (99, 99, 99))
    sent: list[dict[str, Any]] = []

    def call(containers: object, image: str, io: Path, job: Mapping[str, Any],
             *rest: Any) -> tuple[dict[str, object], dict[str, object]]:  # fmt: skip
        if job["subcommand"] != "info":
            sent.extend(json.loads(x) for x in (io / cmd.REQUESTS).read_text().splitlines())
        return fake(containers, image, io, job, *rest)

    monkeypatch.setattr(fid, "_call", call)
    assert cmd.run(args(tree, prompts, sets="reference,sash")) == 0
    first = stored(tree, "llama.cpp-cpu-1")
    assert first["starts"] == {"sash": 99}
    assert not set(first["sets"]["sash"]) & set(first["sets"]["reference"])
    level = [json.loads(x) for x in (prompts / "prompts.jsonl").read_text().splitlines()][:15]
    by_key = {r["key"]: r["prompt"] for r in sent}
    assert [by_key[k] for k in first["sets"]["sash"]] == [[99, *p] for p in level]
    assert [by_key[k] for k in first["sets"]["reference"]] == level
    capsys.readouterr()
    assert cmd.report(args(tree, prompts)) == 0
    doc = json.loads(capsys.readouterr().out)
    assert (doc["rows"]["sash"]["fresh_positions"], doc["rows"]["sash"]["percent"]) == (60, 100.0)


def test_counted_sessions_with_other_start_tokens_stop_the_run(
    rung: tuple[Tree, FakeImage, Path],
) -> None:
    tree, _, prompts = rung
    start_sessions(tree, (99, 99, 98))
    with pytest.raises(IProofsError) as e:
        cmd.run(args(tree, prompts, sets="sash"))
    assert e.value.kind is ErrorKind.INTEGRITY
