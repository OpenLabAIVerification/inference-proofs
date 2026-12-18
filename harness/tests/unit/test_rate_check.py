"""The rate check of a rung job (STANDARD.md §10) on hand-computed cases: Maverick's top-token
estimate, a load of 290.7 s and 0.1108 s a reply, 2,500 replies, saved 32 at a time."""

import pytest

from iproofs.rate_check import RateCheck, Save

CHECK = RateCheck(load_s=290.7, unit_s=0.1108)
N = 2500


def test_the_first_save_may_take_twice_the_load_and_one_reply() -> None:
    # 2 x (290.7 + 0.1108) = 581.6216 s
    assert CHECK.late(581.6, [], N) is None
    assert "no unit saved 581.7 s" in str(CHECK.late(581.7, [], N))
    assert CHECK.late(581.7, [Save(581.6, 32)], N) is None
    assert "the first save came 581.7 s" in str(CHECK.late(581.7, [Save(581.7, 32)], N))


def test_the_second_save_is_held_to_twice_the_reply_rate() -> None:
    first = Save(300.0, 32)
    # the next 32 replies may take 2 x 32 x 0.1108 = 7.0912 s
    assert CHECK.late(307.09, [first], N) is None
    assert "no second save 7.1 s after the first, for 32 units" in str(
        CHECK.late(307.1, [first], N)
    )
    assert CHECK.late(310.0, [first, Save(307.09, 64)], N) is None
    late = CHECK.late(310.0, [first, Save(307.1, 64)], N)
    assert "the second save 7.1 s after the first, for 32 units" in str(late)
    # a last save of fewer replies is given their time only: 2 x 8 x 0.1108 = 1.7728 s
    assert CHECK.late(301.77, [Save(300.0, 32)], 40) is None
    assert CHECK.late(301.78, [Save(300.0, 32)], 40) is not None


@pytest.mark.parametrize(
    ("saves", "requested", "settled"),
    [([], N, False), ([Save(300.0, 32)], N, False), ([Save(300.0, 32)], 32, True),
     ([Save(300.0, 32), Save(304.0, 64)], N, True)],
)  # fmt: skip
def test_the_check_ends_after_two_saves_or_every_reply(
    saves: list[Save], requested: int, settled: bool
) -> None:
    assert CHECK.settled(saves, requested) is settled
    if settled and len(saves) == 1:
        assert CHECK.late(10_000.0, saves, requested) is None
