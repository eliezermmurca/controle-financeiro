"""Money conversion. Amounts are integer milli-reais (1 real = 1000); never float arithmetic."""

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

MILLI = Decimal(1000)
_CENT = Decimal("0.01")


def to_milli(value: int | float | Decimal | str) -> int:
    """Convert to integer milli-reais. Floats go through repr() so 19.25 stays 19.25.

    Raises ValueError for anything that is not an exact multiple of 0.001.
    """
    if value is None or isinstance(value, bool):
        raise ValueError(f"valor inválido: {value!r}")
    if isinstance(value, float):
        value = repr(value)
    try:
        dec = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"valor inválido: {value!r}") from exc
    if not dec.is_finite():
        raise ValueError(f"valor inválido: {value!r}")
    scaled = dec * MILLI
    if scaled != scaled.to_integral_value():
        raise ValueError(f"valor com mais de 3 casas decimais: {value!r}")
    return int(scaled)


_BRL_RE = re.compile(r"^-?\d{1,3}(\.\d{3})*(,\d{1,3})?$|^-?\d+(,\d{1,3})?$")
_DOT_RE = re.compile(r"^-?\d+(\.\d{1,3})?$")


def parse_brl(text: str) -> int:
    """Parse pt-BR money text ('21,40', '- 1.234,56', 'R$ -38,615') into milli-reais."""
    compact = re.sub(r"\s+", "", text.replace("R$", ""))
    if not _BRL_RE.match(compact):
        raise ValueError(f"valor em formato inválido: {text!r}")
    return to_milli(compact.replace(".", "").replace(",", "."))


def parse_dot_decimal(text: str) -> int:
    """Parse dot-decimal money text ('-240.00') into milli-reais."""
    compact = text.strip()
    if not _DOT_RE.match(compact):
        raise ValueError(f"valor em formato inválido: {text!r}")
    return to_milli(compact)


_THOUSANDS_DOT_RE = re.compile(r"^\d{1,3}(\.\d{3})+$")
_PLAIN_RE = re.compile(r"^\d+([.,]\d{1,3})?$")


def parse_bank_amount(text: str) -> int:
    """Parse amounts as banks export them into milli-reais.

    Accepts pt-BR ('-1.234,56') and dot-decimal ('-1234.56', '1,234.56') styles, 'R$',
    a trailing D/C (debit/credit) or minus sign, and parentheses for negatives. A lone dot
    followed by exactly three digits ('1.500') is a thousands separator.
    """
    compact = re.sub(r"\s+", "", text.replace("R$", ""))  # \s also matches NBSP
    negative = False
    if compact[-1:].upper() in ("D", "C"):
        negative = compact[-1].upper() == "D"
        compact = compact[:-1]
    if compact.startswith("(") and compact.endswith(")"):
        negative, compact = True, compact[1:-1]
    if compact.endswith("-"):
        negative, compact = True, compact[:-1]
    if compact[:1] in ("-", "+"):
        negative, compact = negative or compact[0] == "-", compact[1:]
    if "," in compact and "." in compact:
        decimal_sep = "," if compact.rfind(",") > compact.rfind(".") else "."
        thousands = "." if decimal_sep == "," else ","
        compact = compact.replace(thousands, "").replace(decimal_sep, ".")
    elif _THOUSANDS_DOT_RE.match(compact):
        compact = compact.replace(".", "")
    compact = compact.replace(",", ".")
    if not _PLAIN_RE.match(compact):
        raise ValueError(f"valor em formato inválido: {text!r}")
    milli = to_milli(compact)
    return -milli if negative else milli


def milli_to_decimal(milli: int) -> Decimal:
    return Decimal(milli) / MILLI


def format_input(milli: int) -> str:
    """Editable pt-BR form value: '-1234,56', keeping a third decimal only when present."""
    text = f"{milli_to_decimal(milli):.3f}"
    if text.endswith("0"):
        text = text[:-1]
    return text.replace(".", ",")


def format_brl(milli: int) -> str:
    """Format as pt-BR currency, rounding half-up (away from zero) to cents."""
    cents = milli_to_decimal(abs(milli)).quantize(_CENT, rounding=ROUND_HALF_UP)
    integer, frac = f"{cents:.2f}".split(".")
    grouped = f"{int(integer):,}".replace(",", ".")
    sign = "-" if milli < 0 and cents != 0 else ""
    return f"{sign}R$ {grouped},{frac}"
