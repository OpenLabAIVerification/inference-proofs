"""Schemas of records G2 now reads (STANDARD.md §13): a re-verify and a controls part name a
run id, an image by digest and a full harness commit; a teacher-forced test covers at least
one prompt and a row is named by a system id."""

import copy
import json
from pathlib import Path

import pytest

from iproofs.schema import SchemaRegistry

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = SchemaRegistry.from_tree(ROOT / "schema")
TF = ROOT / "results/v1.0/teacher-forced"


def example(schema: str, name: str) -> dict[str, object]:
    doc: dict[str, object] = json.loads(
        (ROOT / f"schema/{schema}/examples/valid/{name}").read_text()
    )
    return doc


@pytest.mark.parametrize(
    ("schema", "name", "path", "value"),
    [
        ("reverify", "one-proof.json", ["run_id"], "not a run id"),
        ("reverify", "one-proof.json", ["image", "ref"], "ghcr.io/x/y:latest"),
        ("reverify", "one-proof.json", ["harness", "git_commit"], "unknown"),
        ("controls-part", "fake-part.json", ["image"], "iproofs-fake:dev"),
        ("controls-part", "fake-part.json", ["harness_commit"], "main"),
    ],
)
def test_loose_value_is_refused(schema: str, name: str, path: list[str], value: str) -> None:
    doc = example(schema, name)
    assert REGISTRY.errors(f"{schema}/1", doc) == []
    node = doc
    for key in path[:-1]:
        node = node[key]  # type: ignore[assignment]
    node[path[-1]] = value
    assert REGISTRY.errors(f"{schema}/1", doc) != []


@pytest.mark.parametrize(
    ("where", "key", "value"),
    [
        ("measure", "alpha", 1.0),
        ("measure", "resamples", 0),
        ("rows", "Not A System", {}),
        ("", "rung", ""),
    ],
)
def test_teacher_forced_bounds(where: str, key: str, value: object) -> None:
    doc = json.loads(next(TF.glob("*/teacher-forced.json")).read_text())
    assert REGISTRY.errors("teacher-forced/1", doc) == []
    node = doc[where] if where else doc
    if where == "rows":
        value = copy.deepcopy(next(iter(node.values())))
    node[key] = value
    assert REGISTRY.errors("teacher-forced/1", doc) != []
