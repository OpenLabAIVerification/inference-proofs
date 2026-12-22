"""STANDARD.md §7.4's top-token agreement against hand-computed cases: loop positions, scores,
the pooled figure, keys, the stored scores a reader refuses and a set without every reply
scored."""

import hashlib
import json
from fractions import Fraction
from pathlib import Path

import pytest

from iproofs.errors import IProofsError
from iproofs.top_token import (
    ReplyScore,
    SetFigure,
    identity_digest,
    loop_positions,
    percent_interval,
    read_scores,
    release_digest,
    reply_agreement,
    rung_scores,
    runs,
    score,
    score_key,
    set_figure,
)

IDENTITY = {"engine": "llama.cpp", "commit": "c" * 40, "build": "sha256:" + "b" * 64,
            "dtype": "bf16", "release": "sha256:" + "r" * 64, "mask_copy": None}  # fmt: skip
PROMPTS = "sha256:" + "p" * 64


# 5 6 7 8 5 6 7 8 9 5 6 7 8: the 4-gram 5 6 7 8 ends at 3, again at 7 and at 12; every other
# 4-gram is new (5 at 4 and 6 at 5 repeat a token, not a 4-gram). Loop positions: 7 and 12.
LOOPING = [5, 6, 7, 8, 5, 6, 7, 8, 9, 5, 6, 7, 8]


def test_loop_positions_repeat_a_4_gram_after_the_first_3() -> None:
    assert [p for p, loop in enumerate(loop_positions(LOOPING)) if loop] == [7, 12]
    # a reply of one token: 0 to 2 are fresh by rule, 3 ends the first 4-gram, 4 and 5 repeat it
    assert loop_positions([1] * 6) == [False, False, False, False, True, True]
    assert loop_positions([1, 1, 1]) == [False, False, False]


def test_score_counts_fresh_positions_and_every_position() -> None:
    # top differs at 1, 6 and 10: 10 of 13 match; of the 11 fresh positions (all but 7 and 12),
    # 0, 2, 3, 4, 5, 8, 9 and 11 match: 8
    top = [5, 0, 7, 8, 5, 6, 0, 8, 9, 5, 0, 7, 8]
    assert score(top, LOOPING) == ReplyScore(fresh_matches=8, fresh=11, matches=10, positions=13)
    with pytest.raises(ValueError, match="top tokens"):
        score([7, 7], [7, 7, 3, 1])


def test_the_figure_pools_fresh_positions_over_the_replies() -> None:
    """The two replies above, the second [1] * 6 matched everywhere (4 fresh of 6): pooled
    (8 + 4) / (11 + 4) = 80 %, not the mean of 8/11 and 4/4; 4 of 19 positions loop, 16 of 19
    match."""
    top = [5, 0, 7, 8, 5, 6, 0, 8, 9, 5, 0, 7, 8]
    found = SetFigure("q2_k", (score(top, LOOPING), score([1] * 6, [1] * 6))).record()
    assert (found["n"], found["fresh_matches"], found["fresh_positions"]) == (2, 12, 15)
    assert found["percent"] == pytest.approx(80.0)
    assert found["loop_percent"] == pytest.approx(4 / 19 * 100)
    assert found["all_percent"] == pytest.approx(16 / 19 * 100)


def test_keys_bind_identity_prompts_index_and_reply() -> None:
    ident = identity_digest(IDENTITY)
    # by hand: sha256 of the identity as a generated document (keys sorted, indent 2, LF)
    canonical = (json.dumps(IDENTITY, sort_keys=True, indent=2) + "\n").encode()
    assert ident == "sha256:" + hashlib.sha256(canonical).hexdigest()
    data = b"\x00".join((ident.encode(), PROMPTS.encode(), b"3", b"[7,7,3,1]"))
    assert (
        score_key(ident, PROMPTS, 3, [7, 7, 3, 1]) == "sha256:" + hashlib.sha256(data).hexdigest()
    )
    one = score_key(ident, PROMPTS, 3, [7, 7, 3, 1])
    assert score_key(ident, PROMPTS, 3, (7, 7, 3, 1)) == one  # identical replies share it
    other_build = identity_digest({**IDENTITY, "build": "sha256:" + "d" * 64})
    assert len({one, score_key(other_build, PROMPTS, 3, [7, 7, 3, 1]),
                score_key(ident, PROMPTS, 4, [7, 7, 3, 1]),
                score_key(ident, PROMPTS, 3, [7, 7, 3, 2])}) == 4  # fmt: skip


def test_a_start_token_is_one_more_part_of_the_key() -> None:
    """§3.2, §7.4: a reply proved after a start token is scored on that prompt, so its key holds
    the token; a key without one is the key of every other set, unchanged."""
    ident = identity_digest(IDENTITY)
    plain = (ident.encode(), PROMPTS.encode(), b"3", b"[7,7,3,1]")
    data = b"\x00".join((*plain, b"start:200000"))
    started = score_key(ident, PROMPTS, 3, [7, 7, 3, 1], 200000)
    assert started == "sha256:" + hashlib.sha256(data).hexdigest()
    assert score_key(ident, PROMPTS, 3, [7, 7, 3, 1], None) == score_key(
        ident, PROMPTS, 3, [7, 7, 3, 1]
    ) == "sha256:" + hashlib.sha256(b"\x00".join(plain)).hexdigest()  # fmt: skip
    assert score_key(ident, PROMPTS, 3, [7, 7, 3, 1], 1) != started
    replies = [[7, 7, 3, 1]]
    tops = {score_key(ident, PROMPTS, 0, replies[0], 200000): [7, 2, 3, 1]}
    assert set_figure("row", replies, tops, ident, PROMPTS).cause is not None
    found = set_figure("row", replies, tops, ident, PROMPTS, 200000)
    assert [s.fresh_matches for s in found.scores] == [3]


def test_interval_of_equal_scores_and_of_one_score() -> None:
    half = ReplyScore(fresh_matches=100, fresh=200, matches=256, positions=512)
    assert percent_interval("a", [half] * 15) == [50.0, 50.0]
    assert percent_interval("a", [half]) is None


def _write(folder: Path, name: str, lines: list[object]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text("".join(json.dumps(x) + "\n" for x in lines))


def test_read_scores_refuses_a_key_stored_with_other_tops(tmp_path: Path) -> None:
    key = "sha256:" + "1" * 64
    _write(tmp_path, "scores-a.jsonl", [{"key": key, "top": [7, 7, 3, 1]}])
    _write(tmp_path, "scores-b.jsonl", [{"key": key, "top": [7, 7, 3, 1]}])
    assert read_scores(tmp_path, 4) == {key: (7, 7, 3, 1)}
    _write(tmp_path, "scores-c.jsonl", [{"key": key, "top": [7, 7, 3, 2]}])
    with pytest.raises(IProofsError, match="other top tokens"):
        read_scores(tmp_path, 4)


@pytest.mark.parametrize(
    "line",
    [{"key": "sha256:" + "1" * 64, "top": [7, 7, 3, 1, 1]},
     {"key": "sha256:" + "1" * 64, "top": []}, {"key": "x", "top": [7, 7, 3, 1]},
     {"key": "sha256:" + "1" * 64, "top": [7, 7, 3, -1]}],
)  # fmt: skip
def test_read_scores_refuses_a_line_that_is_not_a_score(tmp_path: Path, line: object) -> None:
    _write(tmp_path, "scores-a.jsonl", [line])
    with pytest.raises(IProofsError, match="not a key"):
        read_scores(tmp_path, 4)


def test_a_reply_that_ended_early_is_scored_over_its_own_positions(tmp_path: Path) -> None:
    """§3.1, §7.4: a reply of 3 tokens under a request of 4 stores 3 tops and is scored over
    them: tops 5, 6, 0 on reply 5, 6, 9 match at positions 0 and 1, all 3 fresh, so 2 / 3."""
    key = "sha256:" + "2" * 64
    _write(tmp_path, "scores-a.jsonl", [{"key": key, "top": [5, 6, 0]}])
    top = read_scores(tmp_path, 4)[key]
    found = score(top, [5, 6, 9])
    assert found == ReplyScore(fresh_matches=2, fresh=3, matches=2, positions=3)
    assert reply_agreement(found) == Fraction(2, 3)


def test_runs_oldest_first_by_start(tmp_path: Path) -> None:
    _write(tmp_path, "run-a.json", [])
    (tmp_path / "run-a.json").write_text(json.dumps({"started": "2026-12-09T10:00:00Z"}))
    (tmp_path / "run-b.json").write_text(json.dumps({"started": "2026-12-08T10:00:00Z"}))
    assert [n for n, _ in runs(tmp_path)] == ["run-b.json", "run-a.json"]


def test_set_figure_needs_every_reply_scored_at_the_identity() -> None:
    ident = identity_digest(IDENTITY)
    replies = [[7, 7, 3, 1], [1, 2, 3, 4], [7, 7, 3, 1]]
    tops = {score_key(ident, PROMPTS, 0, replies[0]): [7, 2, 3, 1],
            score_key(ident, PROMPTS, 1, replies[1]): [1, 2, 3, 4]}  # fmt: skip
    missing = set_figure("q2_k", replies, tops, ident, PROMPTS)
    assert missing.cause is not None
    assert "2 of 3 replies" in missing.cause
    tops[score_key(ident, PROMPTS, 2, replies[2])] = [0, 0, 0, 0]
    found = set_figure("q2_k", replies, tops, ident, PROMPTS)
    # 4 tokens hold one 4-gram: every position is fresh; 3 + 4 + 0 of 12 match, 58.33 %
    assert [s.fresh_matches for s in found.scores] == [3, 4, 0]
    assert found.record()["percent"] == pytest.approx(700 / 12)
    other = identity_digest({**IDENTITY, "dtype": "f32"})
    assert set_figure("q2_k", replies, tops, other, PROMPTS).cause is not None


def test_a_row_is_scored_over_its_accepted_replies() -> None:
    """§5.1, §7.4: a row with no accepted reply on prompt 1 is scored on prompts 0 and 2, each
    keyed by its own prompt index: 3 + 0 of 8 fresh positions match, n = 2."""
    ident = identity_digest(IDENTITY)
    replies: list[list[int] | None] = [[7, 7, 3, 1], None, [7, 7, 3, 1]]
    tops = {score_key(ident, PROMPTS, 0, [7, 7, 3, 1]): [7, 2, 3, 1],
            score_key(ident, PROMPTS, 2, [7, 7, 3, 1]): [0, 0, 0, 0]}  # fmt: skip
    found = set_figure("row", replies, tops, ident, PROMPTS)
    assert [s.fresh_matches for s in found.scores] == [3, 0]
    assert (found.record()["n"], found.record()["percent"]) == (2, 300 / 8)
    assert set_figure("row", [None, None], tops, ident, PROMPTS).cause is not None


def _run(folder: Path, name: str, day: int, files: dict[str, str], release: str,
         replies: list[list[int]]) -> None:  # fmt: skip
    """A stored run whose reference lists `files` and whose identity names `release`, with every
    reply's top tokens its own (100 % agreement)."""
    ident = {**IDENTITY, "release": release}
    digest = identity_digest(ident)
    (folder / f"run-{name}.json").write_text(json.dumps({
        "started": f"2026-12-{day:02d}T10:00:00Z", "prompts_digest": PROMPTS, "identity": ident,
        "identity_digest": digest, "reference": {"files": files}}))  # fmt: skip
    (folder / f"scores-{name}.jsonl").write_text("".join(
        json.dumps({"key": score_key(digest, PROMPTS, i, r), "top": r}) + "\n"
        for i, r in enumerate(replies)))  # fmt: skip


def test_two_downloads_of_one_release_are_one_reference(tmp_path: Path) -> None:
    """§7.4: runs whose release files are equal are one reference, whatever the downloader wrote
    beside them, so a set scored by the older one keeps its figure; a run on other weights is
    another reference, and a set takes no score from it."""
    weights = {"model.safetensors": "sha256:" + "1" * 64}
    first = {**weights, ".cache/huggingface/m.metadata": "sha256:" + "2" * 64}
    second = {**weights, ".cache/huggingface/m.metadata": "sha256:" + "3" * 64}
    assert release_digest(first) == release_digest(second) == release_digest(weights)
    other = {"model.safetensors": "sha256:" + "4" * 64}
    _run(tmp_path, "a", 8, other, "sha256:" + "a" * 64, [[5, 6, 7]])
    _run(tmp_path, "b", 9, first, "sha256:" + "b" * 64, [[1, 2, 3]])
    _run(tmp_path, "c", 10, second, "sha256:" + "c" * 64, [[7, 8, 9]])
    scored = rung_scores(tmp_path, 512, PROMPTS)
    assert scored is not None
    assert scored.figure("new", [[7, 8, 9]]).record()["percent"] == 100
    assert scored.figure("old", [[1, 2, 3]]).record()["percent"] == 100
    assert scored.figure("elsewhere", [[5, 6, 7]]).cause is not None
