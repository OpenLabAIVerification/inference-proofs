import shutil
import subprocess
from pathlib import Path

import pytest

from iproofs.validate.tree import g2_append_only

RUN = "results/v0.1/fake/2026-11-20-fake-fake-tiny-ci-ci-cpu-1"


def git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.email=ci@example.org", "-c", "user.name=ci", *args],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / RUN).mkdir(parents=True)
    (tmp_path / RUN / "run.json").write_text("{}\n")
    (tmp_path / RUN / "manifest.json").write_text("{}\n")
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    git(tmp_path, "checkout", "-qb", "change")
    return tmp_path


def commit(repo: Path) -> list[str]:
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "change")
    return [f.rule for f in g2_append_only(repo, "main")]


def test_modified_run_file_rejected(repo: Path) -> None:
    (repo / RUN / "run.json").write_text('{"edited": true}\n')
    assert commit(repo) == ["APP-1"]


def test_deleted_run_rejected(repo: Path) -> None:
    shutil.rmtree(repo / RUN)
    assert commit(repo) == ["APP-1", "APP-1"]


def test_a_new_file_in_an_existing_run_accepted(repo: Path) -> None:
    (repo / RUN / "controls.json").write_text("{}\n")
    (repo / RUN / "controls-parts/job-1").mkdir(parents=True)
    (repo / RUN / "controls-parts/job-1/controls-part-1.json").write_text("{}\n")
    assert commit(repo) == []


def test_new_run_directory_accepted(repo: Path) -> None:
    new = repo / RUN.replace("-1", "-2")
    new.mkdir(parents=True)
    (new / "run.json").write_text("{}\n")
    assert commit(repo) == []


def test_a_renamed_record_rejected(repo: Path) -> None:
    (repo / RUN / "run.json").rename(repo / RUN / "run-old.json")
    assert commit(repo) == ["APP-1"]  # the record at its path is gone; the new path is accepted


def test_a_modified_preview_record_rejected(repo: Path) -> None:
    record = repo / "preview/sash/slot-1/run.json"
    record.parent.mkdir(parents=True)
    record.write_text("{}\n")
    (repo / "preview/build.py").write_text("# builds the preview board\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "preview")
    git(repo, "branch", "-f", "main")
    record.write_text('{"edited": true}\n')
    (repo / "preview/build.py").write_text("# builds it again\n")  # code, not a record
    assert commit(repo) == ["APP-1"]


def test_a_modified_release_board_rejected(repo: Path) -> None:
    board = repo / "releases/v1.0/board.json"
    board.parent.mkdir(parents=True)
    board.write_text("{}\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "release")
    git(repo, "branch", "-f", "main")
    board.write_text('{"rebuilt": true}\n')
    assert commit(repo) == ["APP-1"]
