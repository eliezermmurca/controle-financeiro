"""Validation of user-edited entry fields (import review and entry editing)."""

from datetime import date, datetime

from financas.money import parse_brl

KINDS = {"income", "expense", "transfer"}
TEXT_FIELDS = ("item", "category", "description", "motive", "payment_method")


def clean(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


def parse_date(text: str) -> str:
    text = (text or "").strip()
    try:
        if "/" in text:
            return datetime.strptime(text, "%d/%m/%Y").date().isoformat()
        return date.fromisoformat(text).isoformat()
    except ValueError as exc:
        raise ValueError(f"data inválida: {text!r}") from exc


def optional_int(text: str | None) -> int | None:
    text = (text or "").strip()
    if not text:
        return None
    if not text.isdigit() or int(text) < 1:
        raise ValueError(f"parcela inválida: {text!r}")
    return int(text)


def parse_entry_fields(form: dict[str, str]) -> tuple[dict, list[str]]:
    """Parse text, date, amount, kind and installment fields. Unparseable values become None."""
    errors: list[str] = []
    values: dict = {k: clean(form.get(k)) for k in TEXT_FIELDS}
    values["kind"] = form.get("kind", "")
    for key, parse in (("date", parse_date), ("amount_milli", parse_brl)):
        try:
            values[key] = parse(form.get(key, ""))
        except ValueError as exc:
            errors.append(str(exc))
            values[key] = None
    for key in ("installment_number", "installment_total"):
        try:
            values[key] = optional_int(form.get(key))
        except ValueError as exc:
            errors.append(str(exc))
            values[key] = None
    return values, errors


def entry_rules(v: dict) -> list[str]:
    """Business rules an entry must satisfy (mirrors the entry table CHECKs)."""
    errors = []
    if not v["item"]:
        errors.append("Item é obrigatório")
    if v["kind"] not in KINDS:
        errors.append("Tipo inválido")
    elif (
        v["amount_milli"] is not None
        and v["kind"] != "transfer"
        and (v["kind"] == "income") != (v["amount_milli"] > 0)
    ):
        errors.append("Ganho precisa de valor positivo e Gasto de valor negativo")
    number, total = v["installment_number"], v["installment_total"]
    if (number is None) != (total is None) or (number and total and number > total):
        errors.append("parcela precisa de número e total, com número ≤ total")
    return errors
