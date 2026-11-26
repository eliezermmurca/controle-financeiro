"""Turn parsed statement lines into staged rows: ignore rules, transfers, IOF merge,
installments, refunds, dedup keys and categorization. Pure functions (no SQL).

Ported from the legacy `sistema/importar.py`.
"""

import difflib
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date

from financas.money import format_brl
from financas.parsers.statement import ParsedStatement, StatementLine

AMOUNT_TOLERANCE = 15  # milli-reais (legacy ±0.015)
DATE_WINDOW = {"card": (-4, 1), "checking": (-2, 1)}  # history date - statement date
SIMILARITY = 0.82

_INSTALLMENT_RE = re.compile(r"\s*-\s*Parcela\s+(\d+)\s*/\s*(\d+)\s*$", re.I)
_NUPAY_RE = re.compile(r"\s*-\s*NuPay\s*$", re.I)
_REFUND_RE = re.compile(r'^Estorno de "(.+?)"', re.I)
_IOF_RE = re.compile(r'^IOF de "(.+)"$')
_INVEST_RE = re.compile(r"^(Aplicação|Resgate)\b\s*(?:-\s*)?(.*)$", re.I)
_IGNORE_BY_KIND = {
    "card": [
        (r"^pagamento (recebido|efetuado|de fatura)", "Pagamento da fatura (entrada no cartão)")
    ],
    "checking": [
        (r"^pagamento de fatura", "Pagamento da fatura (os gastos vêm do extrato do cartão)"),
    ],
}
_IGNORE_BY_FORMAT = {
    "nubank_account": [(r"^cr[eé]dito em conta$", "Crédito automático/rendimento")],
}


def normalize_key(text: str) -> str:
    """Uppercase, no accents, non-alphanumerics to spaces, collapsed spaces."""
    plain = "".join(
        c for c in unicodedata.normalize("NFKD", str(text)) if not unicodedata.combining(c)
    )
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9 ]", " ", plain.upper())).strip()


@dataclass
class Staged:
    file_name: str
    format: str
    account: str
    account_kind: str
    line: StatementLine
    dedup_key: str
    rule_key: str
    name: str
    date: str
    amount_milli: int
    payment_method: str
    kind: str
    installment_number: int | None = None
    installment_total: int | None = None
    grp: str = "new"
    action: str = "import"
    item: str | None = None
    category: str | None = None
    description: str | None = None
    motive: str | None = None
    confidence: str = "review"
    notes: list[str] = field(default_factory=list)
    match_entry_ids: list[int] = field(default_factory=list)
    refund_of: str | None = None
    iof_target: str | None = None
    is_self: bool = False
    needs_review: bool = False

    @property
    def is_card(self) -> bool:
        return self.account_kind == "card"

    def skip(self, grp: str, note: str) -> None:
        self.grp, self.action = grp, "skip"
        self.notes.append(note)


@dataclass(frozen=True)
class KnownEntry:
    """An entry already in the DB, used for matching and suggestions."""

    id: int
    label: str  # e.g. "linha 1806 da planilha" or "lançamento 42"
    date: date
    item: str
    category: str | None
    description: str | None
    motive: str | None
    payment_method: str | None
    installment_number: int | None
    installment_total: int | None
    amount_milli: int


@dataclass(frozen=True)
class Rule:
    item: str
    category: str | None
    description: str | None
    motive: str | None
    payment_method: str | None


# ------------------------------------------------------------------ line classification
def stage_statement(parsed: ParsedStatement, file_name: str, aliases: set[str]) -> list[Staged]:
    occurrences: Counter = Counter()
    out = []
    for line in parsed.lines:
        if parsed.account_kind == "card":
            occurrences[(line.date, line.amount_milli, line.text)] += 1
            out.append(_stage_card(parsed, file_name, line, occurrences))
        else:
            out.append(_stage_account(parsed, file_name, line, aliases))
    return out


def _fingerprint(parsed: ParsedStatement, line: StatementLine, occurrence: int) -> str:
    return (
        f"fp:{parsed.account_name}|{line.date}|{line.amount_milli}|"
        f"{normalize_key(line.text)}|{occurrence}"
    )


def _stage_card(parsed, file_name, line: StatementLine, occurrences: Counter) -> Staged:
    title = line.text
    name, number, total = title, None, None
    match = _INSTALLMENT_RE.search(title)
    if match:
        number, total = int(match.group(1)), int(match.group(2))
        name = title[: match.start()]
    name = _NUPAY_RE.sub("", name)
    refund = _REFUND_RE.match(name)
    if refund:
        name = refund.group(1)
    occurrence = occurrences[(line.date, line.amount_milli, line.text)]
    staged = Staged(
        file_name=file_name,
        format=parsed.format,
        account=parsed.account_name,
        account_kind=parsed.account_kind,
        line=line,
        dedup_key=_fingerprint(parsed, line, occurrence),
        rule_key="CARTAO: " + normalize_key(name),
        name=name.strip(),
        date=line.date,
        amount_milli=line.amount_milli,
        payment_method="Crédito",
        kind="income" if line.amount_milli > 0 else "expense",
        installment_number=number,
        installment_total=total,
        refund_of=refund.group(1) if refund else None,
    )
    iof = _IOF_RE.match(title)
    if iof:
        staged.iof_target = iof.group(1)
    _apply_ignore(staged)
    return staged


def _account_name(text: str) -> str:
    parts = text.split(" - ", 1)
    name = parts[1] if len(parts) > 1 else text
    name = re.split(r" - | \(", name)[0]
    return re.sub(r"\s+\d{6,}$", "", name).strip()


def _account_operation(text: str) -> tuple[str, str]:
    low = text.lower()
    if "pix" in low and "recebida" in low:
        return "PIX RECEBIDO", "PIX"
    if "pix" in low:
        return "PIX ENVIADO", "PIX"
    if low.startswith(("compra no débito", "compra no debito")):
        return "DEBITO", "Débito"
    if "boleto" in low:
        return "BOLETO", "Boleto"
    if "transfer" in low:
        return "TRANSFERENCIA", "Transferência"
    return "CONTA", "PIX"


def _bank_key(parsed: ParsedStatement, line: StatementLine) -> str:
    """Dedup key from the bank's own id; Nubank keeps its original key format."""
    if not line.bank_id:
        return _fingerprint(parsed, line, 1)
    if parsed.format == "nubank_account":
        return f"nubank:{line.bank_id}"
    return f"id:{parsed.account_name}|{line.bank_id}|{line.date}|{line.amount_milli}"


def _stage_account(parsed, file_name, line: StatementLine, aliases: set[str]) -> Staged:
    text = line.text
    base = dict(
        file_name=file_name,
        format=parsed.format,
        account=parsed.account_name,
        account_kind=parsed.account_kind,
        line=line,
        dedup_key=_bank_key(parsed, line),
        date=line.date,
        amount_milli=line.amount_milli,
    )
    invest = _INVEST_RE.match(text)
    if invest:
        target = invest.group(2).strip() or invest.group(1)
        staged = Staged(
            **base,
            rule_key="INVEST: " + normalize_key(target),
            name=target,
            payment_method="Transferência",
            kind="transfer",
        )
        staged.grp = "transfer"
        staged.notes.append(f"{invest.group(1)} em investimento: transferência entre suas contas")
        return staged

    op, method = _account_operation(text)
    name = _account_name(text)
    staged = Staged(
        **base,
        rule_key=f"{op}: {normalize_key(name)}",
        name=name,
        payment_method=method,
        kind="income" if line.amount_milli > 0 else "expense",
    )
    staged.is_self = normalize_key(name) in aliases
    if staged.is_self and line.amount_milli < 0:
        staged.kind, staged.grp = "transfer", "transfer"
        staged.notes.append("Pix para você mesmo: escolha para qual investimento/conta foi")
    _apply_ignore(staged)
    return staged


def _apply_ignore(staged: Staged) -> None:
    patterns = _IGNORE_BY_KIND[staged.account_kind] + _IGNORE_BY_FORMAT.get(staged.format, [])
    for pattern, reason in patterns:
        if re.search(pattern, staged.line.text, re.I):
            staged.skip("ignored", reason)
            return


# ------------------------------------------------------------------ cross-line steps
def merge_iof(rows: list[Staged]) -> None:
    """IOF of an international purchase is added to the purchase (same date and title).

    Run after skip_repeated_keys and before match_history (history stores the merged value).
    """
    for iof in [r for r in rows if r.iof_target and r.action == "import"]:
        purchase = next(
            (
                r
                for r in rows
                if r is not iof
                and r.file_name == iof.file_name
                and r.is_card
                and r.line.text == iof.iof_target
                and r.date == iof.date
            ),
            None,
        )
        if purchase is None:
            iof.notes.append("IOF sem compra correspondente neste arquivo")
            continue
        if purchase.action == "skip":
            iof.skip("ignored", f"IOF da compra '{iof.iof_target}', que não será importada")
            continue
        purchase.amount_milli += iof.amount_milli
        purchase.notes.append(f"inclui IOF de {format_brl(abs(iof.amount_milli))}")
        iof.skip("ignored", f"IOF somado à compra '{iof.iof_target}'")


def skip_repeated_keys(rows: list[Staged], known_keys: dict[str, str]) -> None:
    """Drop lines already imported before or repeated in another file of this upload."""
    seen: dict[str, str] = {}
    for row in rows:
        if row.dedup_key in known_keys:
            row.skip("ignored", f"já importado antes ({known_keys[row.dedup_key]})")
        elif row.dedup_key in seen:
            row.skip("ignored", f"repetido no arquivo {seen[row.dedup_key]}")
        else:
            seen[row.dedup_key] = row.file_name


def _group_ok(row: Staged, entry: KnownEntry) -> bool:
    return (entry.payment_method == "Crédito") == row.is_card


def _in_window(row: Staged, entry: KnownEntry) -> bool:
    low, high = DATE_WINDOW[row.account_kind]
    return low <= (entry.date - date.fromisoformat(row.date)).days <= high


def match_history(rows: list[Staged], history: list[KnownEntry]) -> None:
    """Mark lines already typed into the spreadsheet as 'existing' (1:1, then split pairs)."""
    used: set[int] = set()
    pending = sorted((r for r in rows if r.action == "import"), key=lambda r: r.date)
    unmatched = []
    for row in pending:
        candidates = [
            e
            for e in history
            if e.id not in used
            and _group_ok(row, e)
            and abs(e.amount_milli - row.amount_milli) <= AMOUNT_TOLERANCE
            and _in_window(row, e)
        ]
        if not candidates:
            unmatched.append(row)
            continue
        best = min(
            candidates,
            key=lambda e: (abs((e.date - date.fromisoformat(row.date)).days + 0.5), e.id),
        )
        used.add(best.id)
        _mark_existing(row, [best])
    for row in unmatched:
        candidates = [
            e
            for e in history
            if e.id not in used
            and _group_ok(row, e)
            and _in_window(row, e)
            and (e.amount_milli > 0) == (row.amount_milli > 0)
        ]
        pair = next(
            (
                (a, b)
                for i, a in enumerate(candidates)
                for b in candidates[i + 1 :]
                if a.date == b.date
                and abs(a.amount_milli + b.amount_milli - row.amount_milli) <= AMOUNT_TOLERANCE
            ),
            None,
        )
        if pair:
            used.update(e.id for e in pair)
            _mark_existing(row, list(pair))


def _mark_existing(row: Staged, entries: list[KnownEntry]) -> None:
    labels = ", ".join(f"{e.label} ({e.item}, {format_brl(e.amount_milli)})" for e in entries)
    row.match_entry_ids = [e.id for e in entries]
    row.item = entries[0].item
    row.skip("existing", f"já lançado: {labels}")


def flag_installments(rows: list[Staged], entries: list[KnownEntry]) -> dict[int, KnownEntry]:
    """Find the previous installment (copied later) and flag possible duplicates."""
    previous: dict[int, KnownEntry] = {}
    for idx, row in enumerate(rows):
        if row.action != "import" or not row.installment_total or row.installment_total < 2:
            continue
        row_date = date.fromisoformat(row.date)
        close = [
            e
            for e in entries
            if _group_ok(row, e)
            and e.installment_total == row.installment_total
            and abs(e.amount_milli - row.amount_milli) <= abs(row.amount_milli) * 3 // 100
        ]
        before = [
            e
            for e in close
            if e.installment_number == (row.installment_number or 0) - 1
            and 0 < (row_date - e.date).days <= 45
        ]
        if before:
            previous[idx] = max(before, key=lambda e: e.date)
        for e in close:
            if abs((e.date - row_date).days) <= 10:
                row.needs_review = True
                row.notes.append(
                    f"POSSÍVEL DUPLICATA de {e.label} ({e.item}, "
                    f"{e.installment_number}/{e.installment_total}, {format_brl(e.amount_milli)})"
                )
    return previous


def pair_refunds(rows: list[Staged]) -> None:
    for refund in [r for r in rows if r.refund_of and r.action == "import"]:
        purchase = next(
            (
                r
                for r in rows
                if r is not refund
                and r.is_card
                and r.name == refund.refund_of
                and abs(r.amount_milli + refund.amount_milli) <= AMOUNT_TOLERANCE
            ),
            None,
        )
        if purchase:
            msg = "compra e estorno se anulam (se não quiser lançar, marque as duas para pular)"
            purchase.notes.append(msg)
            refund.notes.append(msg)
            refund.rule_key = purchase.rule_key
        else:
            refund.notes.append(f"estorno de '{refund.refund_of}': compra original não encontrada")


# ------------------------------------------------------------------ suggestions
def item_profiles(entries: list[KnownEntry]) -> dict[str, Counter]:
    profiles: dict[str, Counter] = defaultdict(Counter)
    for e in sorted(entries, key=lambda e: e.date)[-1500:]:
        profiles[e.item][(e.category, e.description, e.motive)] += 1
    return profiles


def most_similar(name: str, options) -> tuple[str | None, float]:
    target = normalize_key(name).replace(" ", "")
    best, score = None, 0.0
    for option in options:
        candidate = normalize_key(option).replace(" ", "")
        if not candidate or not target:
            continue
        ratio = difflib.SequenceMatcher(None, target, candidate).ratio()
        if len(candidate) >= 5 and (candidate in target or target in candidate):
            ratio = max(ratio, 0.9)
        if ratio > score:
            best, score = option, ratio
    return best, score


def suggest(
    row: Staged,
    rules: dict[str, Rule],
    profiles: dict[str, Counter],
    previous: KnownEntry | None,
    salary: Rule | None,
) -> None:
    """Fill Item/Categoria/Descrição/Motivo and the confidence level."""
    rule = rules.get(row.rule_key)
    if previous is not None:
        _fill(row, previous.item, previous.category, previous.description, previous.motive)
        row.confidence = "rule"
        row.notes.append(f"igual à parcela anterior ({previous.label})")
    elif rule is not None:
        _fill(row, rule.item, rule.category, rule.description, rule.motive)
        if rule.payment_method:
            row.payment_method = rule.payment_method
        row.confidence = "rule"
    else:
        _suggest_fuzzy(row, rules, profiles)
    if row.is_self and row.amount_milli > 0:
        _suggest_salary(row, salary)
    if row.kind == "transfer":
        row.category = row.motive = None
        if row.is_self and rule is None:
            row.item = None
    if row.is_card and row.amount_milli > 0:
        row.notes.insert(0, "estorno/crédito no cartão")
        row.needs_review = True
    if row.needs_review or row.item is None:
        row.confidence = "review"


def _fill(row: Staged, item, category, description, motive) -> None:
    row.item, row.category, row.description, row.motive = item, category, description, motive


def _suggest_fuzzy(row: Staged, rules: dict[str, Rule], profiles: dict[str, Counter]) -> None:
    prefix = row.rule_key.split(":")[0] + ":"
    by_name = {k.split(": ", 1)[1]: v for k, v in rules.items() if k.startswith(prefix)}
    rule_name, rule_score = most_similar(row.name, by_name)
    item_name, item_score = most_similar(row.name, profiles)
    if rule_name is not None and rule_score >= SIMILARITY and rule_score >= item_score:
        r = by_name[rule_name]
        _fill(row, r.item, r.category, r.description, r.motive)
        row.confidence = "suggestion"
        row.notes.append(f"parecido com a regra '{rule_name}'")
    elif item_name is not None and item_score >= SIMILARITY:
        (category, description, motive), _ = profiles[item_name].most_common(1)[0]
        _fill(row, item_name, category, description, motive)
        row.confidence = "suggestion"
        row.notes.append(f"parecido com '{item_name}' do histórico")
    else:
        if row.kind != "transfer":
            row.item = row.name.title()
        elif not row.is_self:
            row.item = row.name
        row.confidence = "review"
        row.notes.append("sem regra: preencha Categoria/Descrição/Motivo")


def _suggest_salary(row: Staged, salary: Rule | None) -> None:
    if salary is not None and row.confidence != "rule":
        _fill(row, salary.item, salary.category, None, salary.motive)
        row.payment_method = salary.payment_method or row.payment_method
        row.notes = [n for n in row.notes if not n.startswith(("sem regra", "parecido"))]
    day = date.fromisoformat(row.date).day
    if day <= 10:
        row.description = "Salário Completo"
    elif day <= 25:
        row.description = "Salário Parcial"
    row.needs_review = True
    row.notes.append(
        "recebido de você mesmo: salário? Confirme a Descrição (Completo/Parcial/PLR/13º)"
    )


def salary_profile(entries: list[KnownEntry]) -> Rule | None:
    """Most common classification of past salary entries (from the user's own history)."""
    combos = Counter(
        (e.item, e.category, e.motive, e.payment_method)
        for e in entries
        if e.amount_milli > 0 and (e.description or "").startswith("Salário")
    )
    if not combos:
        return None
    (item, category, motive, method), _ = combos.most_common(1)[0]
    return Rule(item, category, None, motive, method)
