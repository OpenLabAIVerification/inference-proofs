"""G6 (STANDARD.md §13): forbidden flags inside shell scripts and in the adapter's command log
(§5.2), interior wildcards in POL-3, and the Level 1 check reading flags by the same glob
rule."""

import json
import shutil
from pathlib import Path

from iproofs.checks import _weakened
from iproofs.runview import RunView
from iproofs.validate.tree import g6_policy

ROOT = Path(__file__).resolve().parents[3]
RUN_DIR = "results/v0.1/fake/2026-11-20-fake-fake-tiny-ci-ci-cpu-1"


def repo(tmp_path: Path, forbidden: str = '["--unsound-skip-"]') -> Path:
    shutil.copytree(ROOT / "systems/fake", tmp_path / "systems/fake")
    path = tmp_path / "systems/fake/system.yaml"
    path.write_text(path.read_text().replace('forbidden_flags: ["--unsound-skip-"]',
                                             f"forbidden_flags: {forbidden}"))  # fmt: skip
    return tmp_path


def manifest(root: Path, argv: list[str], *, control: bool = False) -> str:
    doc = {"control": control, "system": {"name": "fake"}, "commands": [{"argv": argv}]}
    (root / RUN_DIR).mkdir(parents=True, exist_ok=True)
    (root / RUN_DIR / "manifest.json").write_text(json.dumps(doc))
    return f"{RUN_DIR}/manifest.json"


def test_flag_inside_a_shell_script_fails(tmp_path: Path) -> None:
    root = repo(tmp_path)
    rel = manifest(root, ["/bin/sh", "-c", "prover --unsound-skip-tag --out /io/p"])
    assert [f.rule for f in g6_policy(root, [rel])] == ["POL-1"]


def test_command_log_of_a_measured_run_is_checked(tmp_path: Path) -> None:
    root = repo(tmp_path)
    rel = manifest(root, ["docker", "start"])
    log = root / RUN_DIR / "logs/commands.jsonl"
    log.parent.mkdir()
    lines = [{"argv": ["prover", "--fast"]}, {"argv": ["bash", "-lc", "prover --unsound-skip-x"]}]
    log.write_text("".join(json.dumps(x) + "\n" for x in lines))
    found = g6_policy(root, [rel, f"{RUN_DIR}/logs/commands.jsonl"])
    assert [(f.rule, f.path) for f in found] == [("POL-1", f"{RUN_DIR}/logs/commands.jsonl:2")]
    manifest(root, ["docker", "start"], control=True)  # a control job may use the flag
    assert g6_policy(root, [rel, f"{RUN_DIR}/logs/commands.jsonl"]) == []


def test_interior_wildcard_literal_is_found(tmp_path: Path) -> None:
    root = repo(tmp_path, '["--skip-*-check"]')
    (root / "systems/fake/entrypoint").write_text('args = ["--skip-tag-check"]\n')
    found = g6_policy(root, ["systems/fake/entrypoint"])
    assert [(f.rule, f.path) for f in found] == [("POL-3", "systems/fake/entrypoint:1")]


def test_level_check_reads_flags_as_globs() -> None:
    argv = ["prover", "--unsound-skip-commit", "sh", "-c", "x"]
    run = RunView(Path("."), {}, {"commands": [{"argv": argv}]}, None)
    assert _weakened(run, ["--unsound-skip-*"]) == ["--unsound-skip-commit"]
    shell = RunView(Path("."), {}, {"commands": [{"argv": ["sh", "-c", "p --unsound-skip-a"]}]},
                    None)  # fmt: skip
    assert _weakened(shell, ["--unsound-skip-"]) == ["--unsound-skip-a"]
