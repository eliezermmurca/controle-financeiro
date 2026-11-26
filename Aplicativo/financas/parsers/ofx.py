"""OFX statements ("Money 2000"), the export format offered by the main Brazilian banks.

Reads OFX 1.x (SGML, leaf tags without closing tags) and 2.x (XML). Each <STMTTRN> is one
transaction: DTPOSTED (date), TRNAMT (signed amount, negative = money out), FITID (bank id),
MEMO/NAME (text). Credit card files (<CCSTMTRS>) become a card account.
"""

import re

from financas.money import parse_bank_amount
from financas.parsers.statement import (
    AccountChoice,
    ParsedStatement,
    StatementError,
    StatementLine,
)

FORMAT = "ofx"
BANKS = {  # COMPE codes as they appear in <BANKID>
    "001": "Banco do Brasil", "033": "Santander", "077": "Inter", "104": "Caixa",
    "208": "BTG Pactual", "212": "Banco Original", "237": "Bradesco", "260": "Nubank",
    "290": "PagBank", "323": "Mercado Pago", "336": "C6 Bank", "341": "Itaú", "380": "PicPay",
    "422": "Safra", "655": "Neon", "748": "Sicredi", "756": "Sicoob",
}  # fmt: skip
_TRANSACTION_RE = re.compile(
    r"<STMTTRN>(.*?)(?:</STMTTRN>|(?=<STMTTRN>)|(?=</BANKTRANLIST>))", re.S | re.I
)
_LEAF_RE = re.compile(r"<([A-Z0-9.]+)>([^<\r\n]*)")
_CHARSET_RE = re.compile(r"CHARSET:\s*(\w+)|encoding=\"([\w-]+)\"", re.I)


def looks_like_ofx(data: bytes) -> bool:
    head = data[:2048].upper()
    return b"OFXHEADER" in head or b"<OFX>" in head


def _decode(data: bytes) -> str:
    match = _CHARSET_RE.search(data[:1024].decode("ascii", errors="ignore"))
    declared = (match.group(1) or match.group(2)).lower() if match else ""
    encoding = "cp1252" if declared in ("1252", "windows-1252", "iso-8859-1", "latin1") else ""
    for candidate in filter(None, (encoding, "utf-8-sig", "cp1252")):
        try:
            return data.decode(candidate)
        except UnicodeDecodeError:
            continue
    return data.decode("cp1252", errors="replace")


def _leaves(block: str) -> dict[str, str]:
    return {tag: value.strip() for tag, value in _LEAF_RE.findall(block) if value.strip()}


def _account_name(text: str, card: bool, fallback: AccountChoice) -> str:
    leaves = _leaves(text.split("<STMTTRN>", 1)[0])
    bank = leaves.get("ORG") or BANKS.get(leaves.get("BANKID", "").lstrip("0").zfill(3))
    if not bank:
        return fallback.name
    return f"{bank} {'Cartão' if card else 'Conta'}"


def _iso(stamp: str) -> str:
    digits = stamp[:8]
    if not re.fullmatch(r"\d{8}", digits):
        raise ValueError(f"data inválida: {stamp!r}")
    return f"{digits[:4]}-{digits[4:6]}-{digits[6:]}"


def parse(file_name: str, data: bytes, fallback: AccountChoice) -> ParsedStatement:
    text = _decode(data)
    upper = text.upper()
    if "<STMTRS>" in upper and "<CCSTMTRS>" in upper:
        raise StatementError(f"{file_name}: o arquivo tem conta e cartão juntos; exporte separado")
    card = "<CCSTMTRS>" in upper
    lines, errors = [], []
    for match in _TRANSACTION_RE.finditer(text):
        number = text.count("\n", 0, match.start()) + 1
        cells = _leaves(match.group(1))
        try:
            iso = _iso(cells.get("DTPOSTED", ""))
            amount = parse_bank_amount(cells.get("TRNAMT", ""))
            description = cells.get("MEMO") or cells.get("NAME")
            if not description:
                raise ValueError("sem MEMO/NAME")
        except ValueError as exc:
            errors.append(f"linha {number}: {exc}")
            continue
        lines.append(StatementLine(number, cells, iso, amount, description, cells.get("FITID")))
    if errors:
        raise StatementError(f"{file_name}: " + "; ".join(errors))
    if not lines:
        raise StatementError(f"{file_name}: nenhuma transação <STMTTRN> no arquivo")
    kind = "card" if card else "checking"
    return ParsedStatement(FORMAT, _account_name(text, card, fallback), lines, kind)
