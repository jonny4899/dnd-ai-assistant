import pymupdf

from app.services.chunker import MAX_TOKENS, build_chunks
from app.services.extractor import Block, split_pdf
from app.services.text import clean_text, estimate_tokens, to_search_query

SOFT_HYPHEN = chr(0x00AD)
NARROW_NBSP = chr(0x202F)


def test_clean_text_joins_hyphenated_words():
    assert clean_text(f"Трудно{SOFT_HYPHEN}\nпроходимой") == "Труднопроходимой"
    assert clean_text("двига-\nются") == "двигаются"
    assert clean_text(f"на{NARROW_NBSP}сетке") == "на сетке"


def test_query_drops_stop_words_and_adds_synonyms():
    query = to_search_query("Что такое d20 и HP?").split(" | ")
    assert "к20" in query
    assert "хиты" in query
    assert "такое" not in query


def test_long_words_are_searched_by_prefix():
    assert to_search_query("Как спрятаться?") == "как | спрятаться:*"


def test_chunks_respect_size_and_sections():
    paragraph = "Персонаж совершает бросок к20 и прибавляет модификатор. " * 12
    blocks = [Block(1, "heading", "Броски атаки", "Сражение")]
    blocks += [Block(1 + i // 4, "text", paragraph, "Сражение") for i in range(12)]
    blocks += [Block(9, "heading", "Отдых", "Приключения")]
    blocks += [Block(9, "text", "Короткий отдых длится 1 час.", "Приключения")]

    chunks = build_chunks(blocks)

    assert len(chunks) > 2
    assert all(estimate_tokens(c.text) <= MAX_TOKENS + 150 for c in chunks)
    assert chunks[-1].section == "Приключения › Отдых"
    assert all("Короткий отдых" not in c.text for c in chunks[:-1])
    assert chunks[1].text.startswith("### Броски атаки (продолжение)")


def test_big_pdf_is_split_into_parts(tmp_path):
    source = pymupdf.open()
    for _ in range(5):
        source.new_page()
    source.save(tmp_path / "book.pdf")

    parts = split_pdf(tmp_path / "book.pdf", 2, tmp_path / "parts")

    assert [p.name for p in parts] == ["book (1 из 2).pdf", "book (2 из 2).pdf"]
    assert [pymupdf.open(p).page_count for p in parts] == [3, 2]
