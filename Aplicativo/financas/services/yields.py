"""Investment return between balance snapshots (pure).

gain = end − start − deposits + withdrawals
rate = gain / (start + ½ · (deposits − withdrawals))   (simple Modified Dietz)

Flows dated after the start snapshot and up to the end snapshot belong to the period.
Values are gross of tax (as shown by the institutions).
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class Snapshot:
    date: date
    balance_milli: int


@dataclass(frozen=True)
class Flow:
    date: date
    amount_milli: int  # positive = deposit into the asset, negative = withdrawal


@dataclass(frozen=True)
class Period:
    start_date: date
    end_date: date
    start_milli: int
    end_milli: int
    deposits_milli: int
    withdrawals_milli: int  # positive number
    gain_milli: int
    rate: Decimal | None  # fraction for the period; None when the base is zero or negative
    months: int  # calendar months between the two snapshots

    @property
    def is_monthly(self) -> bool:
        """False when a month is missing: the gain covers the whole gap and has no monthly rate."""
        return self.months <= 1


def months_between(a: date, b: date) -> int:
    return (b.year - a.year) * 12 + b.month - a.month


def periods(snapshots: list[Snapshot], flows: list[Flow]) -> list[Period]:
    ordered = sorted(snapshots, key=lambda s: s.date)
    out = []
    for start, end in zip(ordered, ordered[1:], strict=False):
        inside = [f.amount_milli for f in flows if start.date < f.date <= end.date]
        deposits = sum(a for a in inside if a > 0)
        withdrawals = -sum(a for a in inside if a < 0)
        gain = end.balance_milli - start.balance_milli - deposits + withdrawals
        base = Decimal(start.balance_milli) + Decimal(deposits - withdrawals) / 2
        rate = Decimal(gain) / base if base > 0 else None
        out.append(
            Period(
                start.date,
                end.date,
                start.balance_milli,
                end.balance_milli,
                deposits,
                withdrawals,
                gain,
                rate,
                months_between(start.date, end.date),
            )  # fmt: skip
        )
    return out


def passive_income_by_month(periods_by_asset: dict[int, list[Period]]) -> dict[str, int]:
    """Sum of gains of investment assets, attributed to the month of the period's end."""
    totals: dict[str, int] = defaultdict(int)
    for asset_periods in periods_by_asset.values():
        for p in asset_periods:
            totals[p.end_date.strftime("%Y-%m")] += p.gain_milli
    return dict(sorted(totals.items()))
