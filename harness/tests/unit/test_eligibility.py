"""STANDARD.md §5.1, §11.1: which stored runs may enter a release, with stable reasons."""

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from iproofs.adapter import InProcessRunner
from iproofs.runner import JobSpec, Runner
from iproofs.runview import REASONS, RunView, ineligible
from iproofs.schema import SchemaRegistry

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")
ENV = {"IPROOFS_FAKE_UPSTREAM": "64168df9fd0706dfd955b6795fa6f535872dff78",
       "IPROOFS_FAKE_DELAY_S": "0"}  # fmt: skip
PUBLIC = "ghcr.io/openlabaiverification/iproofs-fake@sha256:" + "a" * 64


@pytest.fixture(scope="module")
def stored(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One completed fake run, as written by the runner over a local image."""
    out = tmp_path_factory.mktemp("stored")
    containers = InProcessRunner(ROOT / "systems/fake/entrypoint", REGISTRY, env=ENV)
    runner = Runner(containers, root=ROOT, registry=REGISTRY, image="local/x@sha256:" + "0" * 64)
    return runner.run(JobSpec("fake", "fake-tiny-ci", 1, "ci-cpu", 1, False, str(out), "v0.1"))


def reasons(tmp_path: Path, stored: Path, edit: Callable[[dict[str, Any]], None]) -> list[str]:
    """The reasons of a copy of the stored run, its manifest changed by `edit`."""
    run_dir = tmp_path / stored.name
    shutil.copytree(stored, run_dir)
    m = json.loads((run_dir / "manifest.json").read_text())
    edit(m)
    (run_dir / "manifest.json").write_text(json.dumps(m))
    found = ineligible(RunView.read(run_dir), "v0.1", REGISTRY)
    assert set(found) <= set(REASONS)
    return found


def public(m: dict[str, Any]) -> None:
    m["identity"]["base"] = PUBLIC


def test_a_run_over_a_local_image_is_not_public(tmp_path: Path, stored: Path) -> None:
    assert reasons(tmp_path, stored, lambda m: None) == ["base_not_public"]
    assert reasons(tmp_path / "public", stored, public) == []


def both(*edits: Callable[[dict[str, Any]], None]) -> Callable[[dict[str, Any]], None]:
    def edit(m: dict[str, Any]) -> None:
        for e in edits:
            e(m)

    return edit


@pytest.mark.parametrize(
    ("edit", "want"),
    [
        (lambda m: m.update(release="v0.2"), ["other_release"]),
        (lambda m: m["harness"].update(git_commit="abc123"), ["manifest_invalid"]),  # short pin
        # recorded, never a reason (§11.2)
        (lambda m: m["harness"].update(nonconforming=True, git_dirty=True), []),
        (lambda m: m["system"].update(adapter_dirty=True), []),
        (lambda m: m.update(self_test={"passed": False, "checks": []}), []),
    ],
)
def test_each_condition_has_its_reason(
    tmp_path: Path, stored: Path, edit: Callable[[dict[str, Any]], None], want: list[str]
) -> None:
    assert reasons(tmp_path, stored, both(public, edit)) == want
