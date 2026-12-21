"""The steps of a prove call (README.md §The steps of a prove call; STANDARD.md §4.3): the
phases start, batch and end of one run/prove.py call, read from the prover's private log of each
start, stamped as it grows, and from run/prove.py's stdout. Hand cases for the pure parts, then
calls through flashprove_stub.py, whose run/prove.py writes its logs as upstream lays them and
erases them at its exit."""

import importlib.machinery
import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import flashprove_stub as stub
import pytest
from flashprove_fixtures import SYSTEM, command_lines, load, proved_prompts, run_step

TURN = "/site/private/turn.0a1b2c3d"
BATCH = [stub.batch_line(n) for n in range(3)]
PINNED = "all is pinned after 76.5 s"


@pytest.fixture
def adapter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    return load(tmp_path, monkeypatch)


def proving(at: dict[str, float]) -> list[tuple[float, str]]:
    """A proving start's kept lines, stamped as `at` gives."""
    texts = {"began": "began", "loaded": "loaded in 75.0 s", "b0": BATCH[0], "pinned": PINNED,
             "b1": BATCH[1], "b2": BATCH[2], "ended": "ended 0"}  # fmt: skip
    return sorted((stamp, texts[name]) for name, stamp in at.items())


PLAIN = {"began": 100.5, "loaded": 180.0, "b0": 200.0, "pinned": 201.0, "b1": 230.5, "b2": 260.0,
         "ended": 261.0}  # fmt: skip
WALK = [(10.0, "began"), (60.0, BATCH[0]), (61.0, PINNED), (90.0, BATCH[1]), (91.0, "ended 0")]
# a start that proved batch 0, 1 and 2 before the proving one: it may have proved ours
UNWALKED = [(10.0, "began"), (60.0, BATCH[0]), (70.0, BATCH[1]), (80.0, BATCH[2])]


# ------------------------------------------------------------------ by hand


@pytest.fixture(scope="module")
def pure() -> ModuleType:
    """The entrypoint's pure functions, without /io."""
    loader = importlib.machinery.SourceFileLoader("flashprove_pure", str(SYSTEM / "entrypoint"))
    spec = importlib.util.spec_from_loader("flashprove_pure", loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def test_a_plain_call_splits_at_the_pin_line_and_batch_1(pure: ModuleType) -> None:
    """Launch 100 s, exit 270 s: start to the pin line after batch 0, 201 - 100 = 101 s; batch
    to batch 1, 230.5 - 201 = 29.5 s; end to the exit, 270 - 230.5 = 39.5 s; 170 s in all."""
    split = pure.prove_split({0: proving(PLAIN)}, 100.0, 270.0, 0)
    assert split == {"start": 101.0, "batch": 29.5, "end": 39.5}
    assert sum(split.values()) == 270.0 - 100.0


def test_a_walk_puts_its_starts_in_start(pure: ModuleType) -> None:
    """A new copy's walk, starts 0 and 1, before the proving start 2. Launch 0 s, exit 470 s:
    start 401.5 s (its pin line), batch 430 - 401.5 = 28.5 s, end 470 - 430 = 40 s."""
    at = {"began": 300.0, "b0": 400.0, "pinned": 401.5, "b1": 430.0, "b2": 460.0}
    split = pure.prove_split({0: WALK, 1: WALK, 2: proving(at)}, 0.0, 470.0, 2)
    assert split == {"start": 401.5, "batch": 28.5, "end": 40.0}


def test_without_a_pin_line_batch_begins_at_batch_0(pure: ModuleType) -> None:
    at = {key: v for key, v in PLAIN.items() if key != "pinned"}
    split = pure.prove_split({0: proving(at)}, 100.0, 270.0, 0)
    assert split == {"start": 100.0, "batch": 30.5, "end": 39.5}


@pytest.mark.parametrize(
    ("starts", "exit_at", "released"),
    [
        ({}, 270.0, 0),  # no log was read
        ({0: proving(PLAIN)}, 270.0, None),  # stdout names no released run 1
        ({0: proving({k: v for k, v in PLAIN.items() if k != "b2"})}, 270.0, 0),  # fewer batches
        ({0: proving(PLAIN), 1: WALK}, 270.0, 0),  # a start after the one released
        ({0: proving(PLAIN)}, 250.0, 0),  # batch 2 stamped after the exit
        ({0: proving(PLAIN | {"pinned": 240.0})}, 270.0, 0),  # the pin line after batch 1
        ({0: [*proving(PLAIN), (202.0, PINNED)]}, 270.0, 0),  # two pin lines
        ({0: UNWALKED, 1: proving(PLAIN)}, 270.0, 1),  # an earlier start that is not a walk's
    ],
)
def test_lines_that_are_not_the_expected_ones_split_nothing(
    pure: ModuleType,
    starts: dict[int, list[tuple[float, str]]],
    exit_at: float,
    released: int | None,
) -> None:
    assert pure.prove_split(starts, 100.0, exit_at, released) is None


WALKED = "".join(f"{TURN}/start{k}/{n}: a trial gave the expected proof\n"
                 for k in (0, 1) for n in (0, 1))  # a new copy's walk  # fmt: skip


def trio(k: int) -> str:
    return (f"{TURN}/start{k}/0: a trial gave the expected proof\n"
            f"{TURN}/start{k}/1 is released: YES: 120 replies\n"
            f"{TURN}/start{k}/2: a trial gave the expected proof\n")  # fmt: skip


@pytest.mark.parametrize(
    ("out", "released"),
    [
        (trio(0) + "proved: /io/work/prove/out-0\n", 0),
        (WALKED + trio(2), 2),
        (f"{TURN}/start0: a FAULT; the prover ended with code 9\n" + trio(1), None),
        (trio(0).replace("/2: a trial gave the expected", "/2: a trial gave ANOTHER"), None),
        (trio(0).replace("start0/1 is released", "start0/0 is released"), None),
        (trio(0) + f"{TURN}/start0/1 is WITHHELD: fv says NO\n", None),
    ],
)
def test_the_released_start_is_read_from_stdout(
    pure: ModuleType, out: str, released: int | None
) -> None:
    assert pure.released_start(out) == released


@pytest.mark.parametrize(
    ("line", "kept"),
    [
        (BATCH[1], BATCH[1]),
        (PINNED, PINNED),
        ("loaded in 75.0 s, 12.00 GB are left", "loaded in 75.0 s"),
        (f"wrote {TURN}/start3/1/proof", "wrote 1"),
        ("began 1766200000.25", "began"),
        ("ended 1766200100.5 0", "ended 0"),
        ("the last proof took 2.5 ms more to write", "the last proof took 2.5 ms more to write"),
        ("spare CPUs: 3,7", None),
        ("dropped a proof, for values outside their windows at 3 7", None),
        ("stderr: not all wiped", None),
        ("cold: 700 GB, free: 900 GB", None),
    ],
)
def test_only_timing_lines_are_kept(pure: ModuleType, line: str, kept: str | None) -> None:
    assert pure.timing_line(line) == kept


# ------------------------------------------------------------------ through the stub


def prove(adapter: ModuleType, count: int = 3) -> dict[str, Any]:
    run_step(adapter, "setup")
    c = run_step(adapter, "commit", model_dir="/models")
    prompts = "".join(json.dumps(p) + "\n" for p in proved_prompts(count))
    adapter.host("/io/proved-prompts.jsonl").write_text(prompts)
    return run_step(adapter, "prove", per_batch=count, commitment_id=c["commitment_id"],
                    model_dir="/models", prover_files=c["prover_files"],
                    prompts_file="/io/proved-prompts.jsonl", batch_size=count,
                    batches=1)  # fmt: skip


def phases(out: dict[str, Any]) -> dict[str, float]:
    return {p["name"]: p["seconds"] for p in out["phases"]}


def logged(err: str) -> dict[str, Any]:
    [line] = [ln for ln in err.splitlines() if ln.startswith("flashprove: run/prove.py's")]
    record: dict[str, Any] = json.loads(line.split(" lines ", 1)[1])
    return record


def again(adapter: ModuleType, record: dict[str, Any]) -> dict[str, float] | None:
    """The phases read again from the stored stderr line alone."""
    starts = {int(k): [(at, text) for at, text in lines] for k, lines in record["starts"].items()}
    split: dict[str, float] | None = adapter.prove_split(starts, record["launch"], record["exit"],
                                                         record["released"])  # fmt: skip
    return split


def test_a_call_reports_start_batch_and_end_and_keeps_its_timing_lines(
    adapter: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    """The stub's prover loads for PAUSE_S and proves our batch for PAUSE_S at least, each read
    within one poll of the log; the three phases sum to the call, and the stderr line gives them
    again."""
    out = prove(adapter)
    split = phases(out)
    assert list(split) == ["prepare", "write", "start", "batch", "end", "release"]
    assert out["warnings"] == []
    assert min(split["start"], split["batch"]) >= stub.PAUSE_S - adapter.POLL_S
    record = logged(capsys.readouterr().err)
    assert (record["call"], record["released"]) == (command_lines(adapter)[-1]["raw"], 0)
    assert again(adapter, record) == {k: split[k] for k in ("start", "batch", "end")}
    assert sum(split[k] for k in ("start", "batch", "end")) == pytest.approx(
        record["exit"] - record["launch"], abs=1e-9
    )
    kept = [text for _, text in record["starts"]["0"]]
    assert kept == ["began", "loaded in 75.0 s", BATCH[0], PINNED, "wrote 0", BATCH[1], "wrote 1",
                    BATCH[2], "wrote 2", "the last proof took 2.5 ms more to write",
                    "ended 0"]  # fmt: skip
    assert list(adapter.host("/io/state/site/private").glob("turn.*")) == []  # erased


def test_a_walk_and_a_turn_folder_left_before_the_call(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A new copy's walk: starts 0 and 1, then start 2 proves, and start holds the walk. A turn
    folder that a crashed call left is not read, and neither is the card test's alone log."""
    run_step(adapter, "setup")
    run_step(adapter, "commit", model_dir="/models")
    left = adapter.host("/io/state/site/private/turn.deadbeef/start7")
    left.mkdir(parents=True)
    (left / "log").write_text("".join(f"{b}\n" for b in BATCH))
    monkeypatch.setenv("IPROOFS_FLASHPROVE_STUB_LOG", "walk")
    capsys.readouterr()
    out = prove(adapter)
    record = logged(capsys.readouterr().err)
    assert (sorted(record["starts"]), record["released"]) == (["0", "1", "2"], 2)
    assert out["warnings"] == []
    # the walk's two starts load and prove batch 1 after PAUSE_S each, before start 2 loads
    assert phases(out)["start"] >= 5 * stub.PAUSE_S - adapter.POLL_S
    assert again(adapter, record) == {k: phases(out)[k] for k in ("start", "batch", "end")}


@pytest.mark.parametrize("log", ["none", "short", "total"])
def test_a_log_without_its_lines_keeps_the_session_as_one_prove_phase(
    adapter: ModuleType, monkeypatch: pytest.MonkeyPatch, log: str
) -> None:
    """No start log, a proving start without batch 2's line, or a batch the prover dropped and
    proved again on the room's total program, after a start of two batches that stdout does not
    name: the call is one phase, prove, with one warning, and every proof is released."""
    monkeypatch.setenv("IPROOFS_FLASHPROVE_STUB_LOG", log)
    out = prove(adapter)
    assert list(phases(out)) == ["prepare", "write", "prove", "release"]
    assert len(out["warnings"]) == 1
    assert [p["proof_id"] for p in out["proofs"]] == ["req-0", "req-1", "req-2"]
