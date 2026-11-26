"""Emoji decoration for the UI (presentation only; data never contains emojis)."""

import unicodedata

CATEGORY = {
    "alimentacao": "🍔", "transporte": "🚗", "lazer": "🎮", "casa": "🏠", "saude": "💊",
    "internet": "📶", "vestuario": "👕", "beleza": "💄", "higiene": "🧼", "trabalho": "💼",
    "presente": "🎁", "aluguel": "🏢", "veiculo": "🚙", "besteira": "🍫", "estudo": "📚",
    "eletronico": "🔌", "computador": "💻", "animal": "🐾", "loteria": "🎲", "outros": "📦",
    "doacao": "🤝", "documentos": "📄", "acidentes": "🩹", "condominio": "🏘️", "vale": "🎟️",
    "sem categoria": "❔",
}  # fmt: skip
ASSET_CLASS = {
    "Conta": "💳", "Reserva": "🛟", "Renda fixa com prazo": "🏛️", "Renda variável": "📈",
    "Cripto": "₿",
}  # fmt: skip
KPI = {
    "Receitas": "💵", "Gastos": "🧾", "Resultado": "📈", "Taxa de poupança": "🐷",
    "Patrimônio total": "🏦", "Rendimento no período": "🌱", "Gasto médio por dia": "🔥",
    "Reserva cobre": "⏳", "Recorrentes por mês": "🔁", "Reserva de emergência": "🛟",
    "Lançamentos": "📋", "Ganhos": "💵", "Transferências": "🔄",
}  # fmt: skip
QUALITY = {
    "exact_duplicate": "👯", "rejected_row": "⛔", "missing_category": "🏷️",
    "missing_motive": "❓", "missing_description": "📝", "missing_payment_method": "💳",
    "tipo_mismatch": "🔀", "invalid_installment": "🔢", "sub_cent_value": "🪙",
    "name_variant": "✏️", "skipped_row": "⏭️",
}  # fmt: skip
CONFIDENCE = {"rule": "✅ Regra", "suggestion": "💡 Sugestão", "review": "🔍 Revisar"}


def _key(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in plain if not unicodedata.combining(c)).strip().lower()


def category(name: str | None) -> str:
    return CATEGORY.get(_key(name or "sem categoria"), "🏷️")


def register(app) -> None:
    app.jinja_env.filters["cat_emoji"] = category
    app.jinja_env.filters["class_emoji"] = lambda c: ASSET_CLASS.get(c, "💼")
    app.jinja_env.filters["kpi_emoji"] = lambda label: KPI.get(label, "")
    app.jinja_env.filters["quality_emoji"] = lambda kind: QUALITY.get(kind, "🧹")
    app.jinja_env.globals["confidence_labels"] = CONFIDENCE
