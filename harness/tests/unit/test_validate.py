import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from iproofs import cli
from iproofs.errors import ErrorKind, IProofsError
from iproofs.schema import SchemaRegistry
from iproofs.serialize import dumps
from iproofs.validate import repo_root, resolve
from iproofs.validate.tree import (
    g2_schema,
    g2_xref,
    g5_labels,
    tracked_files,
    validate_tree,
)

ROOT = Path(__file__).resolve().parents[3]
GATES = ROOT / "harness/tests/fixtures/gates"
RUN_DIR = "results/v0.1/fake/2026-11-20-fake-fake-tiny-ci-ci-cpu-1"


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A minimal repository: the schemas, the fake system and its workload, the reference files
    (no rung plan: its jobs' systems are not here)."""
    for rel in [
        "schema",
        "systems/fake",
        "workloads/fake-tiny-ci.yaml",
        "reference",
        "harness/tests/fixtures/prompts",
    ]:
        src, dst = ROOT / rel, tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        rung_plans = shutil.ignore_patterns("*-plan.yaml")
        shutil.copytree(src, dst, ignore=rung_plans) if src.is_dir() else shutil.copy(src, dst)
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "-c", "user.email=ci@example.org", "-c", "user.name=ci", "commit", "-qm", "base")
    return tmp_path


def place(repo: Path, fixture: str, target: str) -> None:
    dst = repo / target
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(GATES / fixture, dst)
    git(repo, "add", "-A")


def rules(repo: Path) -> set[tuple[str, str]]:
    return {(f.gate, f.rule) for f in validate_tree(repo)}


def write(repo: Path, rel: str, doc: object) -> str:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc) if rel.endswith(".json") else yaml.safe_dump(doc))
    return rel


def test_clean_repository_passes(repo: Path) -> None:
    assert validate_tree(repo) == []
    assert validate_tree(repo, base_ref="HEAD") == []  # APP-1 and CARD-* against itself


def test_outside_a_repository(tmp_path: Path) -> None:
    with pytest.raises(IProofsError) as e:
        tracked_files(tmp_path)
    assert e.value.kind == ErrorKind.ENVIRONMENT
    with pytest.raises(IProofsError):
        repo_root(tmp_path)
    assert resolve(tmp_path, "missing.json#/a") is None


def test_g2_claim_card_and_failing_example(repo: Path) -> None:
    card = "systems/fake/claim.yaml"
    shutil.copy(ROOT / "schema/claim/examples/valid/binding-edges.yaml", repo / card)
    (repo / "schema/system/examples/valid/broken.yaml").write_text('schema: "system/1"\n')
    found = g2_schema(repo, [card], SchemaRegistry.from_tree(repo / "schema"))
    assert sorted({(f.path, f.rule) for f in found}) == [
        ("schema", "EXAMPLE"),  # a valid example that fails its schema
        (card, "CLAIM-PIN"),  # the card goes through check_claim, not the plain schema load
        (card, "INV-CLAIM-3"),
    ]


def test_g2_site_facts(repo: Path) -> None:
    """§13 G2 input: web/content/facts.json validates against site-facts/1."""
    facts = "web/content/facts.json"
    doc = json.loads((ROOT / "schema/site-facts/examples/valid/facts.json").read_text())
    write(repo, facts, doc)
    registry = SchemaRegistry.from_tree(repo / "schema")
    assert g2_schema(repo, [facts], registry) == []
    doc["rows"]["fake"]["name"] = 1
    write(repo, facts, doc)
    assert [(f.path, f.rule) for f in g2_schema(repo, [facts], registry)] == [(facts, "SCHEMA")]


def test_g2_xref_rules(repo: Path) -> None:
    run = "results/v0.1/fake/r"
    files = [
        write(repo, f"{run}/run.json", {"schema": "run/1", "workload": {"id": "fake-tiny-ci"},
                                        "system": "nope", "release": "v9", "profile": "nope"}),
        write(repo, f"{run}/manifest.json", {"runner": {"organisation": "Org A"}}),
        write(repo, "releases/v0.1/release.yaml", {"schema": "release/1", "reference_file":
                                                   "reference/v9.yaml", "runs": [f"{run}-gone"]}),
    ]  # fmt: skip
    assert [(f.path, f.rule, f.message) for f in g2_xref(repo, files)] == [
        ("releases/v0.1/release.yaml", "XREF-4", f"run {run}-gone does not exist"),
        ("releases/v0.1/release.yaml", "XREF-4", "reference file does not exist"),
        (f"{run}/run.json", "XREF-1", "unknown system nope"),
        (f"{run}/run.json", "XREF-1", "unknown profile nope"),
    ]


def test_g5_ratio_scope(repo: Path) -> None:
    rel = "results/v0.1/fake/r/run.json"
    q = {"value": 1.0, "unit": "ratio", "grade": "derived"}
    rate = f"{rel}#/metrics/rate"
    metrics = {
        "rate": {**q, "unit": "token/s", "grade": "measured", "scope": "steady"},
        "ratio_bad": {**q, "scope": "end_to_end", "source": {"inputs": [rate]}},
        "ratio_ok": {**q, "scope": "steady", "source": {"inputs": [rate]}},
        "ratio_bare": {**q, "source": {"inputs": []}},
    }
    write(repo, rel, {"metrics": metrics})
    assert [(f.rule, f.pointer, f.message) for f in g5_labels(repo, [rel])] == [
        ("LBL-1", "/metrics/ratio_bad/scope", "scope must be steady"),
    ]


def test_g2_unknown_workload(repo: Path) -> None:
    place(repo, "G2/run-unknown-workload.json", f"{RUN_DIR}/run.json")
    assert ("G2", "XREF-1") in rules(repo)


def test_g2_rate_without_scope(repo: Path) -> None:
    place(repo, "G2/run-rate-without-scope.json", f"{RUN_DIR}/run.json")
    found = [f for f in validate_tree(repo) if f.rule == "SCHEMA"]
    assert any(f.message.startswith("/metrics/rate_prove.steady:") for f in found)


def test_failure_output_sorted_and_formatted(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    place(repo, "G2/run-unknown-workload.json", f"{RUN_DIR.replace('-1', '-2')}/run.json")
    place(repo, "G2/run-unknown-workload.json", f"{RUN_DIR}/run.json")
    monkeypatch.chdir(repo)
    assert cli.main(["validate"]) == 1
    out = capsys.readouterr()
    lines = out.out.splitlines()
    assert lines == sorted(lines, key=lambda line: (line.split()[0], line.split()[1].encode()))
    line_re = r"^G\d+ \S+ [A-Z0-9-]+: .+$"
    assert all(re.match(line_re, line) for line in lines), lines
    xref = [line.split()[1] for line in lines if " XREF-1:" in line]
    assert len(xref) == len(set(xref)) == 2
    assert xref == sorted(xref)
    assert re.search(r"validate: \d+ failures in \d+ files", out.err)


def test_format_json_fields(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (repo / "notes.txt").write_text("hf_" + "a" * 34 + "\n")
    git(repo, "add", "-A")
    monkeypatch.chdir(repo)
    assert cli.main(["validate", "--format", "json"]) == 1
    [item] = json.loads(capsys.readouterr().out)
    assert set(item) == {"gate", "path", "pointer", "line", "rule", "message", "hint"}
    found = (item["gate"], item["path"], item["line"], item["rule"])
    assert found == ("G9", "notes.txt", 1, "SEC-1")


def test_fmt_writes_the_canonical_form(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    place(repo, "G3/not-canonical.json", "workloads/a.json")
    monkeypatch.chdir(repo)
    assert cli.main(["fmt", "workloads/a.json"]) == 0
    written = (repo / "workloads/a.json").read_bytes()
    assert written == dumps(json.loads(written))


def test_fmt_is_hidden(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        cli.main(["--help"])
    assert " fmt" not in capsys.readouterr().out


def test_memo_gives_the_same_findings_and_sees_a_changed_file(repo: Path, tmp_path: Path) -> None:
    """A stored result is reused for the same bytes only: a file that changes is checked again,
    and a store written under another salt (another checker or schema tree) is not read."""
    store = tmp_path.parent / f"{tmp_path.name}-memo.json"
    workload = repo / "workloads/fake-tiny-ci.yaml"
    assert validate_tree(repo, memo_path=store) == validate_tree(repo) == []
    stored = json.loads(store.read_text())
    assert any(k.startswith("G2.yaml:") for k in stored["entries"])
    workload.write_text(workload.read_text().replace('schema: "workload/1"', 'schema: "nope/1"'))
    token = "hf_" + "a" * 34
    (repo / "notes.txt").write_text(f"{token}\n")
    git(repo, "add", "-A")
    fresh = validate_tree(repo)
    assert {("G2", "SCHEMA"), ("G9", "SEC-1")} <= {(f.gate, f.rule) for f in fresh}
    assert validate_tree(repo, memo_path=store) == fresh
    # every entry says "no problem" under a salt that is not this checker's: none is believed
    entries = json.loads(store.read_text())["entries"]
    poisoned: dict[str, object] = {key: [] for key in entries}
    store.write_text(json.dumps({"salt": "0" * 64, "entries": poisoned}))
    assert validate_tree(repo, memo_path=store) == fresh
