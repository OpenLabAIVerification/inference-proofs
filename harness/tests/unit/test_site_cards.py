"""The cards' data against the board it is written from (AGENTS.md rule 3): a card holds the
board's own figures, states and steps (STANDARD.md §4.2, §12), and its standing follows the row's
checks and required figures (§4.1, §6.1)."""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from iproofs.board import build_board
from iproofs.site import cards
from iproofs.site.learn import learn_words
from iproofs.site.names import names
from iproofs.site.view import site_view

ROOT = Path(__file__).resolve().parents[3]
Boarded = tuple[dict[str, Any], dict[str, Any], dict[str, Any]]


@pytest.fixture(scope="module")
def boarded(tmp_path_factory: pytest.TempPathFactory) -> Boarded:
    """v1.0's stored records on a board/2 file, its view and its cards."""
    board = build_board(ROOT, "v1.0", "L1", standard="f" * 40)
    path = tmp_path_factory.mktemp("board") / "board.json"
    path.write_text(json.dumps(board))
    view = site_view(ROOT, path)
    return board, view, cards.summary(view, names(ROOT))


def test_no_slot_is_left_in_learns_words(boarded: Boarded) -> None:
    """Every level constant a sentence names is filled: no `{slot}` reaches a reader."""
    board, view, _ = boarded
    words = json.dumps(learn_words(ROOT, view, names(ROOT)), ensure_ascii=False)
    assert board["rungs"]
    assert not re.search(r"\{[a-z_]+\}", words)


def same(card: dict[str, Any] | None, stored: dict[str, Any]) -> bool:
    """A card's figure is the board's: its value in its unit, or null with the board's reason."""
    assert card is not None
    if stored["value"] is None:
        return card["v"] is None and card["reason"] == stored["null_reason"]
    return bool(card["v"] == stored["value"] and card["unit"] == stored["unit"])


def test_a_card_holds_the_boards_figures(boarded: Boarded) -> None:
    board, _, ip = boarded
    by_id = {s["id"]: s for r in ip["rungs"] for s in r["systems"]}
    rows = [row for rung in board["rungs"] for row in rung["rows"]]
    assert set(by_id) == {row["system"] for row in rows}
    for row in rows:
        card = by_id[row["system"]]
        for key, name in cards.FIGURES.items():
            assert same(card[key], row[name]), (row["system"], name)
        for key, name in cards.ONCE.items():
            assert same(card["once"][key], row[name]), (row["system"], name)
        for key, name in cards.DEVICE.items():
            assert same(card["device"][key], row["device"][name]), (row["system"], name)
        assert (card["passed"], card["position"]) == (row["passed"], row["position"])
        assert card["incomplete"] == row["incomplete"]
        assert {c["id"]: c["state"] for c in card["checks"]} == {
            k: c["state"] for k, c in row["checks"].items()
        }
        assert {c["id"]: c["step"] for c in card["criteria"]} == {
            p["id"]: p["step"] for p in row["glyph"]
        }


def test_a_model_holds_its_baseline(boarded: Boarded) -> None:
    board, _, ip = boarded
    for rung, model in zip(board["rungs"], ip["rungs"], strict=True):
        base, serving = rung["baseline"], model["serving"]
        assert same(serving["seconds"], base["seconds_per_reply"])
        assert same(serving["tokens_per_s"], base["served_tokens_per_second"])


def _row(passed: bool, states: tuple[str, ...], missing: int) -> dict[str, Any]:
    return {"passed": passed, "checks": [{"state": s} for s in states],
            "incomplete": [{"figure": 13, "name": "verify", "reason": "r"}] * missing}  # fmt: skip


@pytest.mark.parametrize(
    ("row", "word"),
    [
        (_row(True, ("held",) * 6, 0), cards.PASSED),
        (_row(True, ("held",) * 6, 1), cards.INCOMPLETE),
        (_row(False, ("held", "failed", "undecided", "held", "held", "held"), 1), cards.NOT_PASSED),
        (_row(False, ("held", "undecided", "held", "held", "held", "held"), 0),
         cards.NOT_PASSED_YET),
    ],
)  # fmt: skip
def test_standing_follows_the_checks_then_the_figures(row: dict[str, Any], word: str) -> None:
    """A failed check is Not passed, an undecided one Not passed yet; a row that passed and
    lacks a required figure is Incomplete, else Passed."""
    assert cards.standing(row) == word
