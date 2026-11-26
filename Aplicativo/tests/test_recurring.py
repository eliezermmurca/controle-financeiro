from financas.services.recurring import MonthCharges as M
from financas.services.recurring import detect


def test_three_stable_months_is_recurring():
    data = {
        ("Streaming · Plano", "2026-08"): M(1, -19_900),
        ("Streaming · Plano", "2026-09"): M(1, -19_900),
        ("Streaming · Plano", "2026-10"): M(1, -21_900),
        ("Mercado", "2026-08"): M(5, -400_000),
        ("Mercado", "2026-10"): M(4, -380_000),  # gap in September
    }
    (r,) = detect(data, "2026-10")
    assert (r.item, r.streak, r.monthly_milli, r.yearly_milli) == (
        "Streaming · Plano", 3, -21_900, -262_800,
    )  # fmt: skip
    assert not r.duplicated


def test_varying_values_are_not_subscriptions():
    data = {
        ("Posto · Gasolina", f"2026-{m:02d}"): M(3, v)
        for m, v in ((8, -300_000), (9, -150_000), (10, -420_000))
    }
    assert detect(data, "2026-10") == []


def test_inactive_and_charged_twice_with_same_value():
    data = {("Old", f"2026-0{m}"): M(1, -10_000) for m in (1, 2, 3)}
    data |= {("Cloud", f"2026-{m:02d}"): M(1, -9_990) for m in (9, 10)}
    data[("Cloud", "2026-11")] = M(2, -19_980, same_value_repeats=2)
    found = {r.item: r for r in detect(data, "2026-11")}
    assert "Old" not in found
    assert found["Cloud"].duplicated and found["Cloud"].last_month == "2026-11"
    assert "Cloud" in {r.item for r in detect(data, "2026-12")}  # last month still counts


def test_two_different_charges_in_a_month_are_not_a_duplicate():
    data = {("Loja · Assinatura", f"2026-{m:02d}"): M(1, -50_000) for m in (9, 10)}
    data[("Loja · Assinatura", "2026-11")] = M(2, -100_000, same_value_repeats=1)
    (r,) = detect(data, "2026-11")
    assert not r.duplicated
