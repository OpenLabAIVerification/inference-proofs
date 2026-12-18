"""The same inputs give the same site data, byte for byte, whatever the git state (STANDARD.md
§12, §13: site data equals what the harness writes from stored records). Compared: the files
`iproofs site data` writes (view, ip, prover, learn, note), from v1.0's stored records on a
board/2 file, in this tree and in a copy of it with no git.
"""

import contextlib
import json
import shutil
from pathlib import Path

import pytest

from iproofs import cli
from iproofs.board import build_board

ROOT = Path(__file__).resolve().parents[3]
# what the data is not written from: caches, dependencies, builds and git
SKIP = (".git", ".venv", "node_modules", "__pycache__", ".mypy_cache", ".pytest_cache",
        ".ruff_cache", ".hypothesis", ".claude", "dist")  # fmt: skip


@pytest.fixture(scope="module")
def board(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """v1.0's stored records on a board/2 file, written outside the tree."""
    path = tmp_path_factory.mktemp("board") / "board.json"
    path.write_text(json.dumps(build_board(ROOT, "v1.0", "L1", standard="f" * 40)))
    return path


def written(tree: Path, board: Path, out: Path) -> dict[str, bytes]:
    """`iproofs site data --board board --out out`, run inside `tree`; the bytes of each file."""
    with contextlib.chdir(tree):
        assert cli.main(["site", "data", "--board", str(board), "--out", str(out)]) == 0
    return {p.name: p.read_bytes() for p in sorted(out.iterdir())}


def test_two_writes_same_bytes(board: Path, tmp_path: Path) -> None:
    """The same inputs give the same bytes."""
    assert written(ROOT, board, tmp_path / "a") == written(ROOT, board, tmp_path / "b")


def test_data_ignores_git(board: Path, tmp_path: Path) -> None:
    """The data reads no git history and no tracking state: a copy of the tree with no
    `.git` gives the same bytes (site.yml checks the committed data on a shallow clone)."""
    bare = tmp_path / "bare"
    shutil.copytree(ROOT, bare, ignore=shutil.ignore_patterns(*SKIP), symlinks=True)
    assert not (bare / ".git").exists()
    assert written(bare, board, tmp_path / "out-bare") == written(ROOT, board, tmp_path / "out")
