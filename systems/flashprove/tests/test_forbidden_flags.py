"""STANDARD.md §13, weakening flags: an option that gives up FlashProve's weight hiding is
refused before any upstream process starts."""

from pathlib import Path
from types import ModuleType

import flashprove_stubs
import pytest
from flashprove_stubs import commands, job

adapter = flashprove_stubs.adapter  # the fixture


def test_forbidden_flags_listed(adapter: ModuleType) -> None:
    assert adapter.FORBIDDEN_FLAGS == ["-public-weights", "-keep-for-the-audit"]


@pytest.mark.parametrize("flag", ["-public-weights", "-keep-for-the-audit"])
def test_forbidden_flags_guarded(adapter: ModuleType, tmp_path: Path, flag: str) -> None:
    with pytest.raises(SystemExit, match="forbidden_flags"):
        adapter.run(["cp_prove", flag], job("prove", control=True), tmp_path, tmp_path / "out")
    assert commands(adapter) == []
