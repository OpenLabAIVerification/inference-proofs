"""What a system page prints beside the board's figures (STANDARD.md §12): a Statement row prints
the claim card's own text with the link the card gives it, never another field's link (§4.4);
the proved precision is the board's (§4.2 #20); the verifying machine is the one the verdicts
were reached on (§6.4)."""

import json
from pathlib import Path
from typing import Any

import pytest

from iproofs.errors import IProofsError
from iproofs.site.system import card_refs, machine, precision

ROOT = Path(__file__).resolve().parents[3]
CARD = {
    "assumptions": ["first", "second", "third"],
    "binding": {"statement": "the ID is a hash"},
    "sources": {"assumptions": "https://x/a#L1", "assumptions.2": "https://x/a#L3",
                "binding": "https://x/b#L9"},
}  # fmt: skip


def test_item_and_nested_field_links() -> None:
    """Item 0 of a list takes the list's link; item 2 its own; a nested field its parent's."""
    got = card_refs(CARD, ["assumptions.0", "assumptions.2", "binding.statement"], "t")
    assert got is not None
    assert [(r["text"], r["url"]) for r in got] == [
        ("first", "https://x/a#L1"), ("third", "https://x/a#L3"),
        ("the ID is a hash", "https://x/b#L9")]  # fmt: skip


def test_item_without_its_own_link_is_refused() -> None:
    """Item 1 has no `assumptions.1` key: the list's link is item 0's, so it is not used."""
    with pytest.raises(IProofsError):
        card_refs(CARD, ["assumptions.1"], "t")


def test_not_stated_and_unknown_field() -> None:
    assert card_refs(CARD, "not stated", "t") is None
    with pytest.raises(IProofsError):
        card_refs(CARD, ["assumptions.9"], "t")


def _row(held: object) -> dict[str, Any]:
    return {"system": "sash", "workload": "l1-l31-8b-p512-o512", "proved_precision": held,
            "record": "board.json#/rungs/1/rows/0"}  # fmt: skip


def test_precision_is_the_boards() -> None:
    """The bits and their scope are the board's proved precision, never the workload's own
    width; the publisher's silence and a precision not read are told apart."""
    read = precision(ROOT, _row({"scope": "part", "bits": 8, "source": "https://x#L1"}), {})
    assert read is not None
    assert (read["bits"], read["bits_covers"], read["bits_source"], read["not_stated"]) == (
        8, "part", "https://x#L1", False)  # fmt: skip
    silent = precision(ROOT, _row("not stated"), {})
    unread = precision(ROOT, _row(None), {})
    assert silent is not None
    assert unread is not None
    assert (silent["bits"], silent["not_stated"]) == (None, True)
    assert (unread["bits"], unread["not_stated"]) == (None, False)


def _session(root: Path, run_id: str, verifier_host: str, reverify: bool) -> None:
    d = root / "results" / "v1.0" / "x" / run_id
    d.mkdir(parents=True)
    own = {"verifier_host": "same_as_prover", "cpu": {"model": "prover cpu"}}
    (d / "manifest.json").write_text(json.dumps({"machine": own}))
    if reverify:
        host = {
            "verifier_host": verifier_host,
            "cpu": {"model": "verifier cpu", "bound_verifier": list(range(16))},
        }
        (d / "reverify").mkdir()
        (d / "reverify" / "reverify.json").write_text(json.dumps({"host": {"machine": host}}))


def test_the_verifying_machine_is_the_reverify_host(tmp_path: Path) -> None:
    """A session with a stored re-verify was verified on the re-verify's host, named by its
    record; a session without one on its own host."""
    _session(tmp_path, "run-1", "separate", reverify=True)
    _session(tmp_path, "run-2", "separate", reverify=False)
    row = {"system": "x", "sessions": [{"run_id": "run-1"}, {"run_id": "run-2"}]}
    got = machine(tmp_path, "v1.0", row, {})
    assert got is not None
    assert got["verify_records"] == ["results/v1.0/x/run-1/reverify/reverify.json"]
    assert got["verifier_host"] == ["same_as_prover", "separate"]
    assert got["verifier_cpu_model"] == ["prover cpu", "verifier cpu"]
    assert got["verifier_cpus"] == [16]
