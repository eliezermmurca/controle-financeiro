from financas.web import emoji


def test_category_emoji_ignores_accents_and_case():
    assert emoji.category("Alimentação") == emoji.category("alimentacao") == "🍔"
    assert emoji.category(None) == "❔"
    assert emoji.category("Categoria Nova") == "🏷️"
