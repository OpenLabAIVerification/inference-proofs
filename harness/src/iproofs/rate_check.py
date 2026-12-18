"""The rate check of a rung job (STANDARD.md §10): its first unit against the plan's estimate.

A rung job's plan entry (`reference/<release>-plan.yaml`, `rate_check`) gives `load_s`, the
seconds from its call's start before the first unit starts (the model load), and `unit_s`, the
seconds of each unit after (a scored reply). The job watches the units its call saves, as they
are saved (§10.5), and stops the call when:

- no unit is saved `FACTOR` times `load_s + unit_s` after the call started (the load and the
  first unit); or
- the units of its second save took more than `FACTOR` times their count times `unit_s` after
  the first save, or that save has not come when that many units of the first save's size
  would have taken that long.

A call that saves its units in batches (the vLLM image saves 32 scored replies at once) is
judged on its first batch and on the batch after it: the second measures the rate without the
load. After the second save the call runs on its own limits (§10.2).
"""

from collections.abc import Sequence
from dataclasses import dataclass

FACTOR = 2  # §10: the work stops when its rate is more than 2 times below the estimate


@dataclass(frozen=True, slots=True)
class Save:
    """One save the call made: the seconds since the call started, and the units saved by then."""

    seconds: float
    units: int


@dataclass(frozen=True, slots=True)
class RateCheck:
    load_s: float
    unit_s: float

    def late(self, now: float, saves: Sequence[Save], requested: int) -> str | None:
        """Why the call stops at `now` seconds after its start, given its first saves (at most
        two are read) and the units it was asked for; None while it keeps to the estimate."""
        first = self.load_s + self.unit_s
        head = saves[0] if saves else None
        if head is None or head.seconds > FACTOR * first:
            seen = now if head is None else head.seconds
            if seen <= FACTOR * first:
                return None
            what = "no unit saved" if head is None else "the first save came"
            return (f"{what} {seen:.1f} s after the call started, more than {FACTOR} x the "
                    f"estimate of the load and the first unit, {first:.1f} s (STANDARD.md "
                    "§10)")  # fmt: skip
        if len(saves) == 1:
            count = min(head.units, requested - head.units)  # the next save, sized as the first
            took = now - head.seconds
            if count <= 0 or took <= FACTOR * count * self.unit_s:
                return None
            what = "no second save"
        else:
            count, took = saves[1].units - head.units, saves[1].seconds - head.seconds
            if took <= FACTOR * count * self.unit_s:
                return None
            what = "the second save"
        return (f"{what} {took:.1f} s after the first, for {count} units: more than {FACTOR} x "
                f"the estimate of {self.unit_s:g} s each (STANDARD.md §10)")  # fmt: skip

    def settled(self, saves: Sequence[Save], requested: int) -> bool:
        """Whether nothing is left to judge: two saves, or a first that holds every unit."""
        return len(saves) >= 2 or (len(saves) == 1 and saves[0].units >= requested)
