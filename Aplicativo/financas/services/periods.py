"""Reporting periods: calendar month or salary cycle (pure).

A salary cycle starts on the date of a "Salário Completo" income and ends the day before
the next one. Where no salary date is known (or the last one is stale), the cycle starts
on a fallback day of the month (default 6).
"""

from dataclasses import dataclass
from datetime import date, timedelta

MONTHS = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
PRESETS = {"atual": 1, "3": 3, "6": 6, "12": 12}
STALE_DAYS = 40


@dataclass(frozen=True)
class Period:
    start: date
    end: date
    label: str

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1


def _add_months(d: date, months: int, day: int | None = None) -> date:
    index = d.year * 12 + d.month - 1 + months
    year, month = divmod(index, 12)
    target = day or d.day
    for candidate in (target, 30, 29, 28):
        try:
            return date(year, month + 1, candidate)
        except ValueError:
            continue
    raise ValueError("invalid date")


def calendar_month(d: date) -> Period:
    start = d.replace(day=1)
    end = _add_months(start, 1) - timedelta(days=1)
    return Period(start, end, f"{MONTHS[d.month - 1]}/{d.year}")


def _cycle_label(start: date, end: date) -> str:
    return f"{start:%d/%m}–{end:%d/%m/%Y}"


def _fallback_cycle(d: date, day: int) -> Period:
    start = d.replace(day=day) if d.day >= day else _add_months(d, -1, day)
    end = _add_months(start, 1, day) - timedelta(days=1)
    return Period(start, end, _cycle_label(start, end))


def salary_cycle(d: date, salary_dates: list[date], fallback_day: int = 6) -> Period:
    starts = sorted(set(salary_dates))
    before = [s for s in starts if s <= d]
    if before and (d - before[-1]).days <= STALE_DAYS:
        start = before[-1]
        later = [s for s in starts if s > start]
        end = (
            later[0] - timedelta(days=1)
            if later
            else _add_months(start, 1, fallback_day) - timedelta(days=1)
        )
        if end >= d:
            return Period(start, end, _cycle_label(start, end))
    return _fallback_cycle(d, fallback_day)


def period_for(mode: str, d: date, salary_dates: list[date], fallback_day: int = 6) -> Period:
    if mode == "ciclo":
        return salary_cycle(d, salary_dates, fallback_day)
    return calendar_month(d)


def series(
    mode: str, today: date, count: int, salary_dates: list[date], fallback_day: int = 6
) -> list[Period]:
    """The `count` periods ending with the one containing `today`, oldest first."""
    out = [period_for(mode, today, salary_dates, fallback_day)]
    while len(out) < count:
        out.append(period_for(mode, out[-1].start - timedelta(days=1), salary_dates, fallback_day))
    return list(reversed(out))


def year_to_date(
    mode: str, today: date, salary_dates: list[date], fallback_day: int = 6
) -> list[Period]:
    current = period_for(mode, today, salary_dates, fallback_day)
    out = [current]
    while True:
        prev = period_for(mode, out[-1].start - timedelta(days=1), salary_dates, fallback_day)
        if prev.start.year != today.year:
            break
        out.append(prev)
    return list(reversed(out))


def custom_months(start: date, end: date) -> list[Period]:
    """Calendar months touching a custom range, clipped to it."""
    out, cursor = [], start.replace(day=1)
    while cursor <= end:
        month = calendar_month(cursor)
        out.append(Period(max(month.start, start), min(month.end, end), month.label))
        cursor = _add_months(cursor, 1)
    return out
