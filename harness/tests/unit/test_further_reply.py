"""STANDARD.md §4.2 #1 to #11 as the derivation computes them, on hand-computed cases: the cost
of a further reply pooled over sessions, the one-time work and its mark, the
adapter's generation split and the two rates whose ratio is the total multiple."""

import math

import pytest

from iproofs.derive import (
    FORMULAS,
    fixed_seconds,
    further_seconds,
    held_seconds,
    one_time_mark,
    one_time_seconds,
    phases_within,
    pooled_per_reply,
    served_rate,
    whole_phases,
)
from iproofs.errors import IProofsError

NS = 1_000_000_000


def test_pooled_sums_costs_before_dividing() -> None:
    """Two sessions of 100 held seconds over 4 replies and 50 over 1: pooled (100 + 50) / 5 = 30,
    not the mean of 25 and 50 (37.5); the range and the median are the sessions' own."""
    p = pooled_per_reply([(100.0, 4), (50.0, 1)])
    assert (p.value, p.low, p.high, p.median, p.n) == (30.0, 25.0, 50.0, 37.5, 2)
    with pytest.raises(IProofsError):
        pooled_per_reply([(10.0, 0)])


def test_a_further_reply_runs_from_prove_start_to_the_last_reply() -> None:
    """prove starts at 35 s, the last of five replies is released at 140 s, two GPUs:
    (140 - 35) x 2 = 210 held seconds, 42 a reply."""
    times = [int(t * NS) for t in (100, 110, 120, 130, 140)]
    assert held_seconds(35 * NS, times, 2) == 210.0
    with pytest.raises(IProofsError):
        held_seconds(150 * NS, times, 2)


def test_one_time_work_of_a_session() -> None:
    """Commit at 0 s, prove at 35 s, two GPUs: 70 held seconds; restoring a setup in 5 s adds
    10."""
    assert one_time_seconds(0, 35 * NS, 2) == 70.0
    assert one_time_seconds(0, 35 * NS, 2, 5.0) == 80.0
    with pytest.raises(IProofsError):
        one_time_seconds(35 * NS, 0, 2)


def test_the_fixed_work_of_a_start_moves_from_c_to_f() -> None:
    """§4.3: a start of 30 s and an end of 10 s on 8 GPUs: (30 + 10) x 8 = 320 held seconds of
    fixed work; the batch phase is not named. A session held 1,000 GPU-s from prove to its last
    of 5 replies: c = (1,000 - 320) / 5 = 136 GPU-s a reply. Commit at 0 s, prove at 35 s:
    F = 35 x 8 + 320 = 600 GPU-s. F + 5 x c = 600 + 680 = 1,280 = 35 x 8 + 1,000, the session's
    held seconds from commit to its last reply."""
    phases = {"prepare": 2.0, "start": 30.0, "batch": 80.0, "end": 10.0}
    fixed = fixed_seconds(phases, ["start", "end"], 8)
    assert fixed == 320.0
    further = further_seconds(1000.0, fixed)
    assert further / 5 == 136.0
    once = one_time_seconds(0, 35 * NS, 8, fixed=fixed)
    assert once == 600.0
    assert once + 5 * (further / 5) == 35 * 8 + 1000.0
    assert further_seconds(1000.0, 0.0) == 1000.0  # nothing moved: c is charged whole
    with pytest.raises(IProofsError):
        fixed_seconds(phases, ["start", "release"], 8)  # a named phase not reported
    with pytest.raises(IProofsError):
        further_seconds(300.0, fixed)  # more fixed work than held time
    with pytest.raises(IProofsError):
        one_time_seconds(0, 35 * NS, 8, fixed=-1.0)


def test_the_one_time_mark() -> None:
    """F = 0.07 GPU-s, c = 0.042 GPU-s a reply, s = 5 %: ceil(19 x 0.07 / 0.042) = ceil(31.67) = 32,
    and at 32 replies F is at most 5 % of the total, at 31 it is not. At exactly 5 % (F = c =
    0.019, 19 replies) the factor is the rational 19, not a float above it. s = 10 %:
    ceil(9 x 0.07 / 0.042) = 15."""
    assert one_time_mark(0.07, 0.042, 0.05) == 32
    assert 0.07 / (0.07 + 32 * 0.042) <= 0.05 < 0.07 / (0.07 + 31 * 0.042)
    assert one_time_mark(0.019, 0.019, 0.05) == 19
    assert one_time_mark(0.07, 0.042, 0.10) == 15
    for share in (0.0, 1.0):
        with pytest.raises(IProofsError):
            one_time_mark(0.07, 0.042, share)


def test_adapter_phases_must_sum_to_the_prove_call() -> None:
    """Phases of 20 and 80 s against a prove call of 100.5 s are within 1 %; against 110 s
    (9 % apart) they are not; an empty report never is. A part of a phase (`prove__reply`)
    is not counted twice."""
    assert phases_within({"ids": 20.0, "prove": 80.0}, 100.5)
    assert not phases_within({"ids": 20.0, "prove": 80.0}, 110.0)
    assert not phases_within({}, 100.0)
    phases = {"ids": 20.0, "prove": 80.0, "prove__reply": 60.0}
    assert whole_phases(phases) == {"ids": 20.0, "prove": 80.0}
    assert phases_within(whole_phases(phases), 100.0)


def test_served_over_proved_is_the_held_time_ratio() -> None:
    """512 reply tokens: served at 0.5 held seconds a reply is 1,024 per second, proved at 20 is
    25.6; 1,024 / 25.6 = 40 = 20 / 0.5."""
    served, proved = served_rate(512, 0.5), served_rate(512, 20.0)
    assert (served, proved) == (1024.0, 25.6)
    assert math.isclose(served / proved, 20.0 / 0.5)
    with pytest.raises(IProofsError):
        served_rate(512, 0.0)


def test_formula_ids_are_registered() -> None:
    assert {"D-L1-FURTHER", "D-L1-FURTHER-GENERATION", "D-L1-FURTHER-GENERATION-ADAPTER",
            "D-L1-FURTHER-PROVING", "D-L1-FURTHER-PROVING-ADAPTER", "D-L1-MULTIPLE",
            "D-L1-PROVING-MULTIPLE", "D-L1-ONE-TIME-SECONDS",
            "D-L1-ONE-TIME-MARK", "D-L1-BASELINE", "D-L1-FURTHER-TOKENS", "D-L1-SERVED-RATE",
            "D-L1-CPU-PER-REPLY", "D-L1-CPUS-BUSY", "D-L1-HOST-MEMORY",
            "D-L1-VERIFY-PER-REPLY", "D-L1-FURTHER-FIXED-ADAPTER",
            "D-L1-ONE-TIME-SECONDS-FIXED-ADAPTER"} <= set(FORMULAS)  # fmt: skip
