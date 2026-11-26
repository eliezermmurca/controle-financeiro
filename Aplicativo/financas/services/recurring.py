"""Subscription / recurring charge detection (pure).

A charge is recurring when the same item *and description* appear in at least 3
consecutive calendar months with a stable value (each month's average charge within 15%
of the others), and the last charge is in the reference month or the one before.
It counts as charged twice only when the same value repeats inside one month.
"""

from dataclasses import dataclass
from decimal import Decimal

MIN_STREAK = 3
MAX_VARIATION = Decimal("0.15")


@dataclass(frozen=True)
class MonthCharges:
    count: int
    total_milli: int
    same_value_repeats: int = 1  # largest number of charges with an identical value

    @property
    def average(self) -> int:
        return abs(self.total_milli) // max(self.count, 1)


@dataclass(frozen=True)
class Recurring:
    item: str
    streak: int
    last_month: str
    monthly_milli: int  # spending in the last charged month (negative)
    charges_last_month: int
    same_value_repeats: int = 1

    @property
    def yearly_milli(self) -> int:
        return self.monthly_milli * 12

    @property
    def duplicated(self) -> bool:
        return self.same_value_repeats > 1


def _month_index(month: str) -> int:
    year, m = month.split("-")
    return int(year) * 12 + int(m) - 1


def _stable(values: list[int]) -> bool:
    low, high = min(values), max(values)
    return high == 0 or Decimal(high - low) / Decimal(high) <= MAX_VARIATION


def detect(monthly: dict[tuple[str, str], MonthCharges], reference_month: str) -> list[Recurring]:
    """`monthly` maps (label, 'YYYY-MM') to that month's charges for the label."""
    by_item: dict[str, dict[int, MonthCharges]] = {}
    for (item, month), value in monthly.items():
        by_item.setdefault(item, {})[_month_index(month)] = value
    ref = _month_index(reference_month)
    out = []
    for item, months in by_item.items():
        past = [m for m in months if m <= ref]
        if not past or ref - max(past) > 1:
            continue
        last = max(past)
        streak = 1
        while last - streak in months:
            streak += 1
        window = [months[last - k].average for k in range(streak)]
        if streak >= MIN_STREAK and _stable(window):
            charges = months[last]
            label = f"{last // 12}-{last % 12 + 1:02d}"
            out.append(
                Recurring(item, streak, label, charges.total_milli, charges.count,
                          charges.same_value_repeats)
            )  # fmt: skip
    return sorted(out, key=lambda r: r.monthly_milli)
