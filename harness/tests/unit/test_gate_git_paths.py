"""The tree gates see a file whose name git would C-quote (a non-ASCII byte), and APP-1 still
refuses a change to such a stored record (STANDARD.md §12, §13)."""

import subprocess
from pathlib import Path

from iproofs.validate.tree import g2_append_only, tracked_files

RUN_DIR = "results/v0.1/fake/2026-11-20-fake-fake-tiny-ci-ci-cpu-1"


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), "-c", "user.email=ci@example.org", "-c",
                    "user.name=ci", *args], check=True, capture_output=True)  # fmt: skip


def test_non_ascii_name_is_tracked(tmp_path: Path) -> None:
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes/résumé.txt").write_text("x\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    assert tracked_files(tmp_path) == ["notes/résumé.txt"]


def test_changed_non_ascii_result_file_fails_app_1(tmp_path: Path) -> None:
    run = tmp_path / RUN_DIR
    run.mkdir(parents=True)
    (run / "run.json").write_text("{}\n")
    (run / "notes-é.json").write_text("{}\n")
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    git(tmp_path, "checkout", "-qb", "change")
    (run / "notes-é.json").write_text('{"edited": true}\n')
    (run / "added-ü.json").write_text("{}\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "change")
    found = g2_append_only(tmp_path, "main")
    assert [(f.path, f.rule) for f in found] == [(f"{RUN_DIR}/notes-é.json", "APP-1")]
