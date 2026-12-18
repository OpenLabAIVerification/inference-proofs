import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from iproofs.validate.tree import validate_tree

ROOT = Path(__file__).resolve().parents[3]
G7 = ROOT / "harness/tests/fixtures/gates/G7"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    for rel in [
        "schema",
        "systems/fake",
        "workloads/fake-tiny-ci.yaml",
        "reference",
        "harness/tests/fixtures/prompts",
    ]:
        src, dst = ROOT / rel, tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, dst) if src.is_dir() else shutil.copy(src, dst)
    subprocess.run(["git", "-C", str(tmp_path), "init", "-q"], check=True)
    return tmp_path


def place(repo: Path, fixture: str, target: str) -> list[tuple[str, str]]:
    shutil.copy(G7 / fixture, repo / target)
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    return [(f.path, f.rule) for f in validate_tree(repo) if f.gate == "G7"]


def test_fake_dockerfile_is_pinned(repo: Path) -> None:
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    assert [f for f in validate_tree(repo) if f.gate == "G7"] == []


def test_checkout_of_full_hash_or_variable_passes(repo: Path) -> None:
    dockerfile = repo / "systems/fake/Dockerfile"
    extra = f"RUN git checkout ${{UPSTREAM_COMMIT}}\nRUN git checkout {'0' * 40}\n"
    extra += "RUN pip install --no-index numpy==2.1.0 \\\n && true\n"  # `\` is no package
    dockerfile.write_text(dockerfile.read_text() + extra)
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    assert [f for f in validate_tree(repo) if f.gate == "G7"] == []


def test_unpinned_dockerfile(repo: Path) -> None:
    found = place(repo, "Dockerfile-unpinned", "systems/fake/Dockerfile")
    d = "systems/fake/Dockerfile"
    assert found == [
        (f"{d}:2", "PIN-2"),  # FROM without a digest
        (f"{d}:3", "PIN-1"),  # short upstream commit
        (f"{d}:4", "PIN-1"),  # git checkout of a branch
        (f"{d}:5", "PIN-5"),  # pip package without ==version (numpy==2.1.0 is fine)
        (f"{d}:7", "PIN-2"),
        (f"{d}:7", "PIN-5"),  # latest
    ]


def test_reference_range_rejected(repo: Path) -> None:
    found = place(repo, "reference-range.yaml", "reference/v0.1.yaml")
    assert found == [("reference/v0.1.yaml", "PIN-4")]


BASE = "ghcr.io/example/fake@sha256:" + "a" * 64


def adapter_stage(repo: Path, body: str) -> list[tuple[str, str]]:
    """`systems/fake/Dockerfile.adapter` over the base `system.yaml` names (§11.1)."""
    system = repo / "systems/fake/system.yaml"
    doc = yaml.safe_load(system.read_text())
    repository, digest = BASE.split("@")
    doc["base"] = {"repository": repository, "digest": digest}
    system.write_text(yaml.safe_dump(doc))
    (repo / "systems/fake/Dockerfile.adapter").write_text(body)
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    return [(f.path, f.rule) for f in validate_tree(repo) if f.gate == "G7"]


def test_adapter_stage_over_its_base_passes(repo: Path) -> None:
    body = (f"FROM {BASE}\nCOPY fake/entrypoint /opt/fake/\nARG IPROOFS_ADAPTER_COMMIT=x\n"
            "ENV IPROOFS_ADAPTER_COMMIT=${IPROOFS_ADAPTER_COMMIT}\nUSER 10001\n"
            'ENTRYPOINT ["python3", "/opt/fake/entrypoint"]\n')  # fmt: skip
    assert adapter_stage(repo, body) == []


def test_a_run_in_an_adapter_stage_fails(repo: Path) -> None:
    body = f"FROM {BASE}\nCOPY fake/entrypoint /opt/fake/\nRUN pip install numpy==2.1.0\n"
    assert adapter_stage(repo, body) == [("systems/fake/Dockerfile.adapter:3", "ADAPTER-STAGE")]


@pytest.mark.parametrize(
    "body",
    [
        "FROM ghcr.io/example/other@sha256:" + "b" * 64 + "\n",  # not the base
        f"FROM {BASE}\nCOPY sash/entrypoint /opt/\n",  # another system's files
        f"FROM {BASE}\nCOPY --from=builder /opt /opt\n",  # files of another stage
        f"FROM {BASE}\nADD fake/entrypoint /opt/\n",
    ],
)
def test_an_adapter_stage_that_changes_more_than_the_adapter_path_fails(
    repo: Path, body: str
) -> None:
    assert {rule for _, rule in adapter_stage(repo, body)} == {"ADAPTER-STAGE"}
