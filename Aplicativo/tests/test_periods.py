from datetime import date

from financas.services import periods as p

SALARIES = [date(2026, 9, 5), date(2026, 10, 6), date(2026, 11, 5)]


def test_calendar_month_handles_february_and_december():
    feb = p.calendar_month(date(2028, 2, 10))
    assert (feb.start, feb.end, feb.label, feb.days) == (
        date(2028, 2, 1), date(2028, 2, 29), "fev/2028", 29,
    )  # fmt: skip
    assert p.calendar_month(date(2026, 12, 31)).end == date(2026, 12, 31)


def test_salary_cycle_uses_detected_dates():
    cycle = p.salary_cycle(date(2026, 10, 20), SALARIES)
    assert (cycle.start, cycle.end) == (date(2026, 10, 6), date(2026, 11, 4))
    assert cycle.label == "06/10–04/11/2026"


def test_open_cycle_after_last_salary_ends_before_fallback_day():
    cycle = p.salary_cycle(date(2026, 11, 25), SALARIES)
    assert (cycle.start, cycle.end) == (date(2026, 11, 5), date(2026, 12, 5))


def test_fallback_day_when_no_or_stale_salary():
    assert p.salary_cycle(date(2026, 3, 3), []).start == date(2026, 2, 6)
    stale = p.salary_cycle(date(2027, 3, 20), SALARIES)
    assert (stale.start, stale.end) == (date(2027, 3, 6), date(2027, 4, 5))


def test_series_and_year_to_date():
    months = p.series("mes", date(2026, 3, 15), 3, [])
    assert [m.label for m in months] == ["jan/2026", "fev/2026", "mar/2026"]
    cycles = p.series("ciclo", date(2026, 11, 25), 3, SALARIES)
    assert [c.start for c in cycles] == [date(2026, 9, 5), date(2026, 10, 6), date(2026, 11, 5)]
    assert cycles[0].end == date(2026, 10, 5)
    ytd = p.year_to_date("mes", date(2026, 3, 15), [])
    assert len(ytd) == 3 and ytd[0].start == date(2026, 1, 1)


def test_custom_range_split_by_month():
    parts = p.custom_months(date(2026, 1, 20), date(2026, 3, 10))
    assert [(x.start.day, x.end.day) for x in parts] == [(20, 31), (1, 28), (1, 10)]
