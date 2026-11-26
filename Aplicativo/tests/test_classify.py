from datetime import date
from pathlib import Path

from financas.parsers.detect import parse_statement
from financas.services.classify import (
    KnownEntry,
    Rule,
    flag_installments,
    match_history,
    merge_iof,
    normalize_key,
    pair_refunds,
    salary_profile,
    skip_repeated_keys,
    stage_statement,
    suggest,
)

FIXTURES = Path(__file__).parent / "fixtures"
ALIASES = {normalize_key("Fulano de Tal Teste")}


def staged(name):
    parsed = parse_statement(name, (FIXTURES / name).read_bytes())
    return stage_statement(parsed, name, ALIASES)


def entry(id_, day, item, amount, method="Crédito", n=None, total=None, desc=None, cat="Cat"):
    return KnownEntry(id_, f"linha {id_}", day, item, cat, desc, "Mot", method, n, total, amount)


def by_text(rows, text):
    return next(r for r in rows if r.line.text == text)


def test_normalize_key():
    assert normalize_key("Açaí  da Esquina-2!") == "ACAI DA ESQUINA 2"


def test_card_installment_nupay_and_payment_rules():
    rows = staged("card_2026-02.csv")
    parcel = by_text(rows, "Loja Parcelada - Parcela 2/3")
    assert (parcel.installment_number, parcel.installment_total) == (2, 3)
    assert parcel.rule_key == "CARTAO: LOJA PARCELADA"
    assert by_text(rows, "Servico Streaming - NuPay").rule_key == "CARTAO: SERVICO STREAMING"
    payment = by_text(rows, "Pagamento recebido")
    assert (payment.grp, payment.action) == ("ignored", "skip")


def test_identical_purchases_in_one_file_both_survive():
    rows = staged("card_2026-02.csv")
    bakery = [r for r in rows if r.name == "Padaria Exemplo"]
    assert len({r.dedup_key for r in bakery}) == 2
    skip_repeated_keys(rows, {})
    assert all(r.action == "import" for r in bakery)


def test_iof_is_merged_into_purchase():
    rows = staged("card_2026-02.csv")
    merge_iof(rows)
    purchase = by_text(rows, "Paypal *Jogo")
    assert purchase.amount_milli == -51_750
    assert by_text(rows, 'IOF de "Paypal *Jogo"').action == "skip"


def test_refund_is_income_linked_to_purchase():
    rows = staged("card_2026-02.csv")
    pair_refunds(rows)
    refund = next(r for r in rows if r.refund_of)
    assert refund.kind == "income" and refund.amount_milli == 30_000
    assert refund.rule_key == "CARTAO: LOJA X"
    assert any("se anulam" in n for n in refund.notes)


def test_account_transfers_and_ignores():
    rows = staged("account_jan_a.csv") + staged("account_jan_b.csv")
    rdb = by_text(rows, "Aplicação RDB")
    assert (rdb.kind, rdb.grp, rdb.name) == ("transfer", "transfer", "RDB")
    assert by_text(rows, "Aplicação LCA - Banco Exemplo").name == "LCA - Banco Exemplo"
    to_self = next(r for r in rows if r.amount_milli == -4_500_000)
    assert (to_self.kind, to_self.grp, to_self.is_self) == ("transfer", "transfer", True)
    assert by_text(rows, "Pagamento de fatura").grp == "ignored"
    assert by_text(rows, "Crédito em conta").grp == "ignored"
    debit = by_text(rows, "Compra no débito - FARMACIA EXEMPLO")
    assert (debit.payment_method, debit.rule_key) == ("Débito", "DEBITO: FARMACIA EXEMPLO")
    received = next(r for r in rows if r.amount_milli == 1_650_000)
    assert received.is_self and received.kind == "income"


def test_overlapping_account_files_dedup_by_bank_id():
    rows = staged("account_jan_a.csv") + staged("account_jan_b.csv")
    skip_repeated_keys(rows, {"nubank:00000000-0000-0000-0000-000000000001": "lote 1"})
    skipped = [r for r in rows if r.action == "skip" and r.grp == "ignored"]
    reasons = sorted(n for r in skipped for n in r.notes if "repetido" in n or "já importado" in n)
    assert len(reasons) == 3  # id 1 known, ids 3 and 6 repeated in file b


def test_history_match_with_date_window_and_group():
    rows = staged("card_2026-02.csv")
    history = [
        entry(1, date(2026, 1, 3), "Padaria", -21_400),  # day -2: inside card window
        entry(2, date(2026, 1, 6), "Padaria", -21_400, method="PIX"),  # wrong group
        entry(3, date(2026, 1, 20), "Loja X", -30_000),  # outside window
    ]
    match_history(rows, history)
    bakery = [r for r in rows if r.name == "Padaria Exemplo"]
    assert [r.grp for r in bakery] == ["existing", "new"]
    assert bakery[0].match_entry_ids == [1]
    assert by_text(rows, "Loja X").grp == "new"


def test_history_match_split_into_two_rows():
    rows = staged("account_jan_b.csv")
    history = [
        entry(7, date(2026, 1, 9), "Pão", -40_000, method="PIX"),
        entry(8, date(2026, 1, 9), "Bolo", -32_000, method="PIX"),
    ]
    match_history(rows, history)
    padaria = by_text(rows, "Transferência enviada pelo Pix - PADARIA EXEMPLO")
    assert padaria.grp == "existing" and padaria.match_entry_ids == [7, 8]


def test_previous_installment_copied_and_possible_duplicate_flagged():
    rows = staged("card_2026-02.csv")
    entries = [
        entry(1, date(2025, 12, 6), "Loja P", -100_000, n=1, total=3, desc="Sofá"),
        entry(2, date(2026, 1, 1), "Loja P", -99_000, n=2, total=3),
    ]
    previous = flag_installments(rows, entries)
    idx = next(i for i, r in enumerate(rows) if r.installment_total == 3)
    assert previous[idx].id == 1
    suggest(rows[idx], {}, {}, previous[idx], None)
    assert rows[idx].item == "Loja P" and rows[idx].description == "Sofá"
    assert rows[idx].confidence == "review"  # possible duplicate of entry 2
    assert any("POSSÍVEL DUPLICATA de linha 2" in n for n in rows[idx].notes)


def test_rule_fuzzy_and_unknown_confidence():
    rows = staged("account_jan_b.csv")
    rules = {
        "DEBITO: FARMACIA EXEMPLO": Rule("Farmácia", "Saúde", "Remédio", "Saúde", "Débito"),
        "PIX ENVIADO: PADARIA EXEMPLOS": Rule("Padaria", "Alimentação", "Pão", "Necessário", None),
    }
    for r in rows:
        suggest(r, rules, {}, None, None)
    assert by_text(rows, "Compra no débito - FARMACIA EXEMPLO").confidence == "rule"
    padaria = by_text(rows, "Transferência enviada pelo Pix - PADARIA EXEMPLO")
    assert (padaria.confidence, padaria.item) == ("suggestion", "Padaria")
    unknown = by_text(rows, "Transferência enviada pelo Pix por aproximação")
    assert unknown.confidence == "review"


def test_self_transfer_needs_asset_choice_and_salary_prefilled():
    rows = staged("account_jan_a.csv") + staged("account_jan_b.csv")
    history = [entry(1, date(2025, 1, 6), "Empresa", 1_000_000, "Transferência",
                     desc="Salário Completo", cat="Trabalho")]  # fmt: skip
    salary = salary_profile(history)
    for r in rows:
        suggest(r, {}, {}, None, salary)
    to_self = next(r for r in rows if r.amount_milli == -4_500_000)
    assert to_self.item is None and to_self.category is None and to_self.confidence == "review"
    full = next(r for r in rows if r.amount_milli == 1_650_000)
    partial = next(r for r in rows if r.amount_milli == 1_210_000)
    assert (full.item, full.category, full.description) == (
        "Empresa",
        "Trabalho",
        "Salário Completo",
    )
    assert partial.description == "Salário Parcial"
    assert full.confidence == "review"
    rdb = by_text(rows, "Aplicação RDB")
    assert rdb.item == "RDB" and rdb.category is None
