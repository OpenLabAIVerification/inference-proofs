"""A prover's versions (STANDARD.md §9): which system is current, and what an earlier version may
name."""

from pathlib import Path

import yaml

from iproofs.versions import current, is_earlier, problems, versions


def _system(root: Path, name: str, commit: str, of: str | None = None,
            repo: str = "example/prover") -> None:  # fmt: skip
    path = root / "systems" / name / "system.yaml"
    path.parent.mkdir(parents=True)
    doc = {"name": name, "upstream": {"repo": repo, "commit": commit * 40}}
    path.write_text(yaml.safe_dump({**doc, **({"earlier_version_of": of} if of else {})}))


def test_the_versions_of_a_prover(tmp_path: Path) -> None:
    _system(tmp_path, "p", "3")
    _system(tmp_path, "p-1", "1", "p")
    _system(tmp_path, "p-2", "2", "p")
    _system(tmp_path, "q", "4")
    assert versions(tmp_path, "p") == versions(tmp_path, "p-1") == ["p", "p-2", "p-1"]
    assert versions(tmp_path, "q") == ["q"]
    assert (current(tmp_path, "p-1"), is_earlier(tmp_path, "p-1")) == ("p", True)
    assert not is_earlier(tmp_path, "p")
    assert [problems(tmp_path, s) for s in ("p", "p-1", "p-2", "q")] == [[]] * 4


def test_what_an_earlier_version_may_not_name(tmp_path: Path) -> None:
    """No system, itself, another earlier version, another repository, or its own pin again."""
    _system(tmp_path, "p", "3")
    _system(tmp_path, "p-1", "1", "p")
    _system(tmp_path, "gone", "1", "nowhere")
    _system(tmp_path, "self", "1", "self")
    _system(tmp_path, "chain", "1", "p-1")
    _system(tmp_path, "elsewhere", "1", "p", repo="other/prover")
    _system(tmp_path, "twin", "3", "p")
    for name in ("gone", "self", "chain", "elsewhere", "twin"):
        assert len(problems(tmp_path, name)) == 1, name
