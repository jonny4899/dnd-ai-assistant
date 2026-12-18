"""Перевод Markdown-ответа модели в HTML, который понимает Telegram.

Telegram поддерживает только несколько тегов (b, i, code, pre и др.), списков,
заголовков и таблиц в нём нет. Поэтому ответ разбирается построчно: заголовок
становится жирной строкой, пункт списка получает маркер «•», таблица выводится
карточками. Текст сначала экранируется, так что теги из ответа модели не могут
сломать сообщение.
"""

import re
from html import escape

# Telegram принимает до 4096 символов, запас оставлен под закрывающие теги.
MAX_MESSAGE = 3800

BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
ITALIC_RE = re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])")
CODE_RE = re.compile(r"`([^`]+)`")
HEADING_RE = re.compile(r"^#{1,6}\s+(.*)$")
BULLET_RE = re.compile(r"^(\s*)[-*+]\s+(.*)$")
NUMBERED_RE = re.compile(r"^(\s*)(\d+)[.)]\s+(.*)$")
CITATIONS_RE = re.compile(r"(?:\[\d{1,2}\])+")


def _inline(text: str) -> str:
    """Жирный, курсив и код внутри строки."""
    text = escape(text, quote=False)
    text = CODE_RE.sub(r"<code>\1</code>", text)
    text = BOLD_RE.sub(r"<b>\1</b>", text)
    return ITALIC_RE.sub(r"<i>\1</i>", text)


def _table(lines: list[str]) -> str:
    """Строка таблицы становится карточкой: первая ячейка жирным, дальше «2014: 1 час»."""
    rows = []
    for line in lines:
        # Строку-разделитель вида |---|---| пропускаем.
        if re.fullmatch(r"[\s|:-]+", line):
            continue
        cells = line.strip().strip("|").split("|")
        rows.append([escape(cell.replace("**", "").strip(), quote=False) for cell in cells])

    header, *body = rows
    cards = []
    for row in body:
        card = [f"<b>{row[0]}</b>"]
        for title, cell in zip(header[1:], row[1:], strict=False):
            if cell:
                card.append(f"{title}: {cell}")
        cards.append("\n".join(card))
    return "\n\n".join(cards)


def to_telegram_html(text: str) -> str:
    lines = (text or "").strip().split("\n")
    result = []
    in_list = False
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        stripped = line.strip()
        is_item = bool(BULLET_RE.match(line) or NUMBERED_RE.match(line))
        # Список, который идёт сразу за текстом, отделяется от него пустой строкой.
        if is_item and not in_list and result and result[-1]:
            result.append("")
        in_list = is_item or (in_list and not stripped)

        if stripped.startswith("```"):
            code = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            result.append("<pre>" + escape("\n".join(code), quote=False) + "</pre>")
        elif stripped.startswith("|"):
            table = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                table.append(lines[i])
                i += 1
            result += ["", _table(table), ""]
            continue
        elif HEADING_RE.match(stripped):
            result += ["", "<b>" + _inline(HEADING_RE.match(stripped).group(1)) + "</b>", ""]
        elif BULLET_RE.match(line):
            indent, item = BULLET_RE.match(line).groups()
            result.append(" " * len(indent) + "• " + _inline(item))
        elif NUMBERED_RE.match(line):
            indent, number, item = NUMBERED_RE.match(line).groups()
            result.append(f"{' ' * len(indent)}{number}. {_inline(item)}")
        elif stripped in ("---", "***", "___"):
            result.append("──────────")
        else:
            # Цитата «> текст» выводится обычной строкой.
            result.append(_inline(stripped.removeprefix(">").strip()))
        i += 1

    # Пустые строки между абзацами схлопываются до одной.
    html = re.sub(r"\n{3,}", "\n\n", "\n".join(result)).strip()
    # Номера фрагментов «[1][3]» превращаются в «[1, 3]».
    return CITATIONS_RE.sub(lambda m: "[" + ", ".join(re.findall(r"\d+", m.group(0))) + "]", html)


def split_message(html: str, limit: int = MAX_MESSAGE) -> list[str]:
    """Делит длинный ответ на сообщения по границам абзацев."""
    # Теги не пересекают границы абзацев, поэтому каждая часть остаётся корректным HTML.
    parts: list[str] = []
    current = ""
    for block in html.split("\n\n"):
        # Абзац длиннее лимита режется по строкам.
        pieces = [block] if len(block) <= limit else block.split("\n")
        for piece in pieces:
            candidate = f"{current}\n\n{piece}" if current else piece
            if len(candidate) <= limit:
                current = candidate
                continue
            if current:
                parts.append(current)
            current = piece[:limit]
    if current:
        parts.append(current)
    return parts or [""]
