"""Нарезка извлечённых блоков на фрагменты для поиска.

Фрагмент содержит 500–800 токенов связного текста одного раздела. Новый фрагмент
начинается на заголовке, если текущий уже достаточно большой, или при
превышении максимального размера. Соседние фрагменты перекрываются последним
абзацем, чтобы правило на границе не потеряло контекст.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from app.services.extractor import Block
from app.services.text import estimate_tokens

MIN_TOKENS = 500
MAX_TOKENS = 800
OVERLAP_TOKENS = 120


@dataclass
class Chunk:
    section: str
    page_start: int
    page_end: int
    text: str


def _split_long(text: str) -> list[str]:
    """Делит слишком длинный абзац по границам предложений."""
    sentences = re.split(r"(?<=[.!?…])\s+", text)
    pieces, current = [], ""
    for sentence in sentences:
        if current and estimate_tokens(current + " " + sentence) > MAX_TOKENS:
            pieces.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        pieces.append(current)
    return pieces


def _tokens(parts: list[tuple[int, str]]) -> int:
    return sum(estimate_tokens(text) for _, text in parts)


def _has_body(parts: list[tuple[int, str]]) -> bool:
    """Есть ли во фрагменте что-то кроме заголовков."""
    return any(not text.startswith("### ") for _, text in parts)


def _make_chunk(section: str, parts: list[tuple[int, str]]) -> Chunk:
    """Собирает фрагмент. К пути раздела добавляется первый заголовок внутри фрагмента."""
    headings = [text[4:] for _, text in parts if text.startswith("### ")]
    label = section
    if headings:
        heading = headings[0].removesuffix(" (продолжение)")
        if not section.endswith(heading):
            label = f"{section} › {heading}" if section else heading
    pages = [page for page, _ in parts]
    return Chunk(label, min(pages), max(pages), "\n\n".join(text for _, text in parts))


def build_chunks(blocks: Iterable[Block]) -> list[Chunk]:
    chunks: list[Chunk] = []
    parts: list[tuple[int, str]] = []  # (страница, текст) текущего фрагмента
    section = ""
    heading = ""  # последний заголовок внутри раздела

    for block in blocks:
        if block.section != section:
            if _has_body(parts):
                chunks.append(_make_chunk(section, parts))
                parts = []
            section, heading = block.section, ""

        if block.kind == "heading":
            if _tokens(parts) >= MIN_TOKENS:
                if _has_body(parts):
                    chunks.append(_make_chunk(section, parts))
                parts = []
            heading = block.text
            parts.append((block.page, "### " + block.text))
            continue

        for piece in _split_long(block.text):
            if _has_body(parts) and _tokens(parts) + estimate_tokens(piece) > MAX_TOKENS:
                chunks.append(_make_chunk(section, parts))
                # Следующий фрагмент начинается с заголовка и последнего короткого абзаца,
                # чтобы правило на границе фрагментов не потеряло контекст.
                page, last = parts[-1]
                parts = []
                if heading:
                    parts.append((page, f"### {heading} (продолжение)"))
                if estimate_tokens(last) <= OVERLAP_TOKENS and not last.startswith("### "):
                    parts.append((page, last))
            parts.append((block.page, piece))

    if _has_body(parts):
        chunks.append(_make_chunk(section, parts))
    return chunks
