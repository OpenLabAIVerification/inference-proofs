"""A campaign's session handed to W''s job through the bucket (iproofs.handoff, STANDARD.md
§10.5): the record lists what keep-proofs keeps with each file's sha256, never the in-place state
a link leads to; a copy that differs by a byte is refused, files added to the stored run later
are removed; a pointer of another commit is refused."""

import hashlib
import json
import os
import shutil
from pathlib import Path

import pytest

from iproofs import cli
from iproofs.errors import ErrorKind, IProofsError
from iproofs.handoff import (
    check_copy,
    kept_files,
    lowest_slot,
    pointed_folder,
    session_record,
    stage,
    unlisted,
)


def session(tmp_path: Path, *, status: str = "completed") -> Path:
    """An in-place session as a campaign leaves it: records, kept io, a commitment store with
    both sides, and io/state a link to the prover's state."""
    state = tmp_path / "in-place/setup/state"
    state.mkdir(parents=True)
    (state / "private").write_text("key")
    run = tmp_path / "dev-results/v1.0/flashprove/r-1"
    for rel, text in {
        "run.json": json.dumps({"run_id": "r-1", "status": status}),
        "manifest.json": json.dumps({"session": {"slot": 1}, "commitment": {"commitment_id": "c"}}),
        "logs/harness.jsonl": "{}\n",
        "io/prompts.jsonl": "[1]\n",
        "io/commit.out.json": "{}",
        "io/prove.out.json": "{}",
        "io/proofs/req-0/proof": "p",
        "io/proofs/req-0/keep.tar": "t",
        "io/scratch.bin": "s",
        "commitment/verifier/public.tar": "v",
        "commitment/prover/flashprove.json": "k",
    }.items():
        (run / rel).parent.mkdir(parents=True, exist_ok=True)
        (run / rel).write_text(text)
    (run / "io/state").symlink_to(state, target_is_directory=True)
    return run


def sha(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


def test_the_record_lists_the_kept_files_and_never_the_state(tmp_path: Path) -> None:
    run = session(tmp_path)
    record = session_record(run, "dev-results/v1.0/flashprove/r-1")
    assert record["slot"] == 1
    assert record["commitment_id"] == "c"
    assert record["files"] == {
        "commitment/verifier/public.tar": sha("v"),
        "io/commit.out.json": sha("{}"),
        "io/prompts.jsonl": sha("[1]\n"),
        "io/proofs/req-0/keep.tar": sha("t"),
        "io/proofs/req-0/proof": sha("p"),
        "io/prove.out.json": sha("{}"),
        "logs/harness.jsonl": sha("{}\n"),
        "manifest.json": sha(json.dumps({"session": {"slot": 1},
                                         "commitment": {"commitment_id": "c"}})),
        "run.json": sha(json.dumps({"run_id": "r-1", "status": "completed"})),
    }  # fmt: skip


def test_a_failed_session_is_not_handed_off(tmp_path: Path) -> None:
    with pytest.raises(IProofsError) as e:
        session_record(session(tmp_path, status="failed"), "dev-results/v1.0/flashprove/r-1")
    assert e.value.kind is ErrorKind.CONFIG


def test_a_link_inside_a_kept_part_is_refused(tmp_path: Path) -> None:
    run = session(tmp_path)
    (run / "io/proofs/req-1").symlink_to(tmp_path / "in-place/setup/state")
    with pytest.raises(IProofsError) as e:
        kept_files(run)
    assert e.value.kind is ErrorKind.INTEGRITY


def test_staged_copy_round_trip_and_its_checks(tmp_path: Path) -> None:
    """Staged as hard links, sent, copied back: it passes; a file another job added is removed;
    one changed byte, or a missing file, is refused."""
    run = session(tmp_path)
    record = session_record(run, "dev-results/v1.0/flashprove/r-1")
    staged = tmp_path / "staged/r-1"
    stage(run, record["files"], staged)
    assert (staged / "io/proofs/req-0/proof").stat().st_ino == (
        run / "io/proofs/req-0/proof").stat().st_ino  # fmt: skip
    assert not (staged / "io/state").exists()
    assert not (staged / "commitment/prover").exists()
    copy = tmp_path / "copy/r-1"
    shutil.copytree(staged, copy)
    (copy / "reverify").mkdir()
    (copy / "reverify/reverify.json").write_text("{}")
    assert check_copy(copy, record) == ["reverify/reverify.json"]
    assert not (copy / "reverify").exists()
    (copy / "io/proofs/req-0/proof").write_text("q")
    with pytest.raises(IProofsError) as e:
        check_copy(copy, record)
    assert e.value.kind is ErrorKind.INTEGRITY
    (copy / "io/proofs/req-0/proof").unlink()
    with pytest.raises(IProofsError) as e:
        check_copy(copy, record)
    assert e.value.kind is ErrorKind.INTEGRITY


def test_a_pointer_of_another_commit_or_an_earlier_launch_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "fp-campaign.json"
    path.write_text(json.dumps({"label": "fp-campaign", "folder": "runs/20261219T000000Z-x",
                                "commit": "a" * 40, "started": 1000}))  # fmt: skip
    assert pointed_folder(path, "a" * 40, 1000) == "runs/20261219T000000Z-x"
    with pytest.raises(IProofsError) as e:
        pointed_folder(path, "b" * 40, 0)
    assert e.value.kind is ErrorKind.CONFIG
    with pytest.raises(IProofsError) as e:  # a campaign of the same label that started earlier
        pointed_folder(path, "a" * 40, 1001)
    assert e.value.kind is ErrorKind.CONFIG
    path.write_text(json.dumps({"commit": "a" * 40, "folder": "runs/../x", "started": 1000}))
    with pytest.raises(IProofsError):
        pointed_folder(path, "a" * 40, 0)


def test_the_commands_write_check_and_point(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = session(tmp_path)
    assert cli.main(["handoff", "record", str(run), "dev-results/v1.0/flashprove/r-1"]) == 0
    record = tmp_path / "slot-1.json"
    record.write_text(capsys.readouterr().out)
    staged = tmp_path / "staged/r-1"
    assert cli.main(["handoff", "stage", str(run), str(record), str(staged)]) == 0
    assert cli.main(["handoff", "check", str(staged), str(record)]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "checked 9 files of r-1"
    os.unlink(staged / "run.json")
    assert cli.main(["handoff", "check", str(staged), str(record)]) != 0
    assert cli.main(["handoff", "pointer", "--label", "l", "--folder", "runs/f",
                     "--commit", "c", "--started", "5"]) == 0  # fmt: skip
    pointer = tmp_path / "l.json"
    pointer.write_text(capsys.readouterr().out)
    assert cli.main(["handoff", "folder", str(pointer), "--commit", "c", "--not-before", "5"]) == 0
    assert capsys.readouterr().out.strip() == "runs/f"
    assert cli.main(["handoff", "folder", str(pointer), "--commit", "c", "--not-before", "6"]) != 0


def test_a_listing_shows_what_a_sync_has_not_sent(tmp_path: Path) -> None:
    """`hf buckets ls --recursive` (size, date, path from the bucket's top): a file of the record
    is sent when the listing holds it at its path with the staged copy's size."""
    run = session(tmp_path)
    record = session_record(run, "dev-results/v1.0/flashprove/r-1")
    staged = tmp_path / "staged"
    stage(run, record["files"], staged)
    top = "runs/f/dev-results/v1.0/flashprove/r-1"
    lines = [f"{(staged / rel).stat().st_size:>12}  2026-12-18 00:00:00  {top}/{rel}"
             for rel in record["files"]]  # fmt: skip
    assert unlisted(record, staged, "\n".join(lines), top + "/") == []
    short = [line.replace(" 1  ", " 2  ", 1) if line.endswith("/proof") else line
             for line in lines if "public.tar" not in line]  # fmt: skip
    assert unlisted(record, staged, "\n".join(short), top) == [
        "commitment/verifier/public.tar", "io/proofs/req-0/proof"]  # fmt: skip
    assert unlisted(record, staged, "(empty)", top) == sorted(record["files"])


def test_the_lowest_slot_handed_off_is_taken_first() -> None:
    names = ("slot-3.json", "slot-10.json", "slot-2.json", "notes.txt")
    listing = "\n".join(f"{90:>12}  2026-12-18 00:00:00  runs/f/sessions/{n}" for n in names)
    assert lowest_slot(listing) == "slot-2.json"
    assert lowest_slot("(empty)") is None
