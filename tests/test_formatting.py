from app.bot.formatting import split_message, to_telegram_html


def test_markdown_becomes_telegram_html():
    html = to_telegram_html(
        "## Атака\n\nБросьте **к20** и прибавьте *модификатор* [1][3].\n\n"
        "1. Шаг один\n2. Шаг <два>\n\n- пункт"
    )
    assert html == (
        "<b>Атака</b>\n\n"
        "Бросьте <b>к20</b> и прибавьте <i>модификатор</i> [1, 3].\n\n"
        "1. Шаг один\n2. Шаг &lt;два&gt;\n\n• пункт"
    )


def test_heading_without_blank_line_and_nested_list():
    html = to_telegram_html("### Отдых\nКороткий отдых:\n- длится час\n  - можно лечиться")
    assert html == "<b>Отдых</b>\n\nКороткий отдых:\n\n• длится час\n  • можно лечиться"


def test_table_becomes_cards():
    html = to_telegram_html(
        "| Аспект | 2014 | 2024 |\n|---|---|---|\n"
        "| Длительность отдыха | Не меньше 1 часа | Не меньше 1 часа |\n"
        "| Прерывание | Бросок инициативы | Бросок инициативы или урон |"
    )
    assert "<pre>" not in html
    assert html == (
        "<b>Длительность отдыха</b>\n2014: Не меньше 1 часа\n2024: Не меньше 1 часа\n\n"
        "<b>Прерывание</b>\n2014: Бросок инициативы\n2024: Бросок инициативы или урон"
    )


def test_long_answer_is_split_by_paragraphs():
    paragraph = "слово " * 300
    parts = split_message("\n\n".join([paragraph] * 5), limit=4000)
    assert len(parts) > 1
    assert all(len(part) <= 4000 for part in parts)
