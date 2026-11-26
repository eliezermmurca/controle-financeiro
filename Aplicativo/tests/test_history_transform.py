from datetime import datetime

from financas.parsers.master_sheet import SheetRow
from financas.services.history import find_exact_duplicates, to_entry

MAPPINGS = {
    ("payment_method", "Pix"): "PIX",
    ("category", "Vestuario"): "Vestuário",
}


def row(n=3, **over):
    cells = {
        "Data": datetime(2025, 3, 10),
        "Item": "Mercado Exemplo",
        "Categoria": "Alimentação",
        "Descrição": "Compras",
        "Motivo": "Necessário",
        "Forma": "Crédito",
        "Tipo": "Gasto",
        "Parcela": 1,
        "Parcela paga": 1,
        "Valor": -83.27,
        "Valor Total": -83.27,
        "Soma final": 0.0,
        "Dia da Semana": "segunda-feira",
    }
    cells.update(over)
    return SheetRow(n, cells)


def kinds(issues):
    return sorted(i.kind for i in issues)


def test_expense_row_becomes_entry_in_milli():
    entry, issues = to_entry(row(), MAPPINGS)
    assert entry.date == "2025-03-10"
    assert entry.amount_milli == -83_270
    assert entry.kind == "expense"
    assert (entry.installment_number, entry.installment_total) == (1, 1)
    assert issues == []


def test_income_kind_comes_from_sign():
    entry, issues = to_entry(row(Valor=2481, Tipo="Ganho"), MAPPINGS)
    assert entry.kind == "income"
    assert entry.amount_milli == 2_481_000
    assert issues == []


def test_tipo_disagreeing_with_sign_is_flagged_not_fixed():
    entry, issues = to_entry(row(Valor=50, Tipo="Gasto"), MAPPINGS)
    assert entry.kind == "income"
    assert kinds(issues) == ["tipo_mismatch"]


def test_three_decimal_value_is_kept_and_flagged():
    entry, issues = to_entry(row(Valor=-38.615), MAPPINGS)
    assert entry.amount_milli == -38_615
    assert kinds(issues) == ["sub_cent_value"]


def test_variants_are_normalized_and_reported():
    entry, issues = to_entry(row(Forma="Pix", Categoria="Vestuario"), MAPPINGS)
    assert entry.payment_method == "PIX"
    assert entry.category == "Vestuário"
    assert kinds(issues) == ["name_variant", "name_variant"]
    assert {i.group_key for i in issues} == {"category:Vestuario", "payment_method:Pix"}


def test_missing_fields_become_alerts_and_stay_empty():
    entry, issues = to_entry(row(Categoria=None, Motivo="  ", **{"Descrição": None}), MAPPINGS)
    assert entry.category is None and entry.motive is None and entry.description is None
    assert kinds(issues) == ["missing_category", "missing_description", "missing_motive"]


def test_invalid_date_or_value_rejects_row_with_reason():
    entry, issues = to_entry(row(Data="ontem"), MAPPINGS)
    assert entry is None and kinds(issues) == ["rejected_row"]
    entry, issues = to_entry(row(Valor=0.1 + 0.2), MAPPINGS)
    assert entry is None and kinds(issues) == ["rejected_row"]
    assert "linha 3" in issues[0].detail


def test_exact_duplicates_grouped_by_date_item_value_and_form():
    drafts = [
        to_entry(row(3, Valor=2481, Tipo="Ganho"), MAPPINGS)[0],
        to_entry(row(4, Valor=2481, Tipo="Ganho"), MAPPINGS)[0],
        to_entry(row(5, Valor=2481, Tipo="Ganho", Forma="PIX"), MAPPINGS)[0],
        to_entry(row(6), MAPPINGS)[0],
    ]
    assert find_exact_duplicates(drafts) == [[3, 4]]


def test_pix_variants_count_as_same_form_for_duplicates():
    drafts = [
        to_entry(row(3, Forma="Pix"), MAPPINGS)[0],
        to_entry(row(4, Forma="PIX"), MAPPINGS)[0],
    ]
    assert find_exact_duplicates(drafts) == [[3, 4]]


def test_same_value_with_different_description_is_not_a_duplicate():
    drafts = [
        to_entry(row(3, **{"Descrição": "Fone"}), MAPPINGS)[0],
        to_entry(row(4, **{"Descrição": "Capa"}), MAPPINGS)[0],
    ]
    assert find_exact_duplicates(drafts) == []
