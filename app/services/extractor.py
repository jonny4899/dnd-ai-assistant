import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from app.services.text import clean_text

HEADER_ZONE = 0.045
FOOTER_ZONE = 0.94
SPANNING_WIDTH = 0.6
HEADING_SCALE = 1.3


@dataclass
class Block:
    page: int
    kind: str
    text: str
    section: str


def _normalize_title(title: str) -> str:
    return re.sub(r"[^a-zа-яё0-9]", "", clean_text(title).lower())


def _body_font_size(doc: pymupdf.Document) -> float:
    sizes: Counter = Counter()
    step = max(1, doc.page_count // 40)
    for page in doc.pages(0, doc.page_count, step):
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                for span in line["spans"]:
                    sizes[round(span["size"], 1)] += len(span["text"])
    return sizes.most_common(1)[0][0] if sizes else 10.0


def _is_heading(text: str, size: float, body_size: float) -> bool:
    letters = [c for c in text if c.isalpha()]
    if len(letters) < 3 or len(text) > 90 or text.endswith("-"):
        return False
    if size >= body_size * HEADING_SCALE:
        return True
    is_upper = all(c.isupper() for c in letters)
    return is_upper and len(letters) >= 6 and not text.rstrip().endswith((".", ","))


def _page_blocks(page: pymupdf.Page, body_size: float) -> list[tuple[str, str]]:
    width, height = page.rect.width, page.rect.height
    raw_blocks = []
    for block in page.get_text("dict")["blocks"]:
        if block["type"] != 0:
            continue
        x0, y0, x1, y1 = block["bbox"]
        if y0 > height * FOOTER_ZONE or y1 < height * HEADER_ZONE:
            continue
        spanning = (x1 - x0) > width * SPANNING_WIDTH
        column = 0 if spanning or (x0 + x1) / 2 < width / 2 else 1
        raw_blocks.append((column, y0, block))
    raw_blocks.sort(key=lambda item: (item[0], item[1]))

    result: list[tuple[str, str]] = []
    for _, _, block in raw_blocks:
        paragraph: list[str] = []
        for line in block["lines"]:
            spans = line["spans"]
            text = "".join(span["text"] for span in spans)
            if not text.strip():
                continue
            size = max(span["size"] for span in spans)
            if _is_heading(text.strip(), size, body_size):
                if paragraph:
                    result.append(("text", "\n".join(paragraph)))
                    paragraph = []
                result.append(("heading", text))
            else:
                paragraph.append(text)
        if paragraph:
            result.append(("text", "\n".join(paragraph)))

    cleaned = []
    for kind, text in result:
        text = " ".join(clean_text(text).split())
        if text:
            if kind == "heading":
                text = text[0].upper() + text[1:].lower() if text.isupper() else text
            cleaned.append((kind, text))
    return _merge_split_headings(cleaned)


def _merge_split_headings(blocks: list[tuple[str, str]]) -> list[tuple[str, str]]:
    merged: list[tuple[str, str]] = []
    for kind, text in blocks:
        if kind == "heading" and merged and merged[-1][0] == "heading":
            previous = merged[-1][1]
            if len(previous) + len(text) < 80 and not previous.endswith((".", ":")):
                merged[-1] = ("heading", f"{previous} {text[0].lower()}{text[1:]}")
                continue
        merged.append((kind, text))
    return merged


def _set_section(path: list[str], level: int, title: str) -> None:
    del path[level - 1 :]
    path.extend([""] * (level - 1 - len(path)))
    path.append(title)


def extract_pdf(path: Path) -> tuple[int, Iterator[Block]]:
    doc = pymupdf.open(path)
    body_size = _body_font_size(doc)
    toc: dict[int, list[tuple[int, str]]] = {}
    for level, title, page, *_ in doc.get_toc():
        title = " ".join(clean_text(title).split())
        if title and page > 0:
            toc.setdefault(page, []).append((level, title))

    def blocks() -> Iterator[Block]:
        section: list[str] = []
        try:
            for index, page in enumerate(doc):
                number = index + 1
                page_blocks = _page_blocks(page, body_size)
                headings = {_normalize_title(t) for kind, t in page_blocks if kind == "heading"}
                # Раздел, заголовок которого есть на странице, начинается с этого заголовка,
                # а текст над ним остаётся в предыдущем разделе. Остальные разделы
                # из оглавления начинаются с начала страницы.
                waiting = []
                for level, title in toc.get(number, []):
                    if _normalize_title(title) in headings:
                        waiting.append((level, title))
                    else:
                        _set_section(section, level, title)
                for kind, text in page_blocks:
                    if kind == "heading":
                        for item in waiting:
                            if _normalize_title(item[1]) == _normalize_title(text):
                                _set_section(section, *item)
                                waiting.remove(item)
                                break
                    yield Block(number, kind, text, " › ".join(p for p in section if p))
        finally:
            doc.close()

    return doc.page_count, blocks()


def render_page(path: Path, page_number: int, target: Path, dpi: int = 110) -> Path:
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        with pymupdf.open(path) as doc:
            doc[page_number - 1].get_pixmap(dpi=dpi).save(target)
    return target


def split_pdf(path: Path, parts: int, target_dir: Path) -> list[Path]:
    targets = [target_dir / f"{path.stem} ({i} из {parts}).pdf" for i in range(1, parts + 1)]
    if all(target.exists() for target in targets):
        return targets
    target_dir.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(path) as doc:
        step = -(-doc.page_count // parts)
        for i, target in enumerate(targets):
            with pymupdf.open() as part:
                last = min((i + 1) * step, doc.page_count) - 1
                part.insert_pdf(doc, from_page=i * step, to_page=last)
                part.save(target, garbage=3, deflate=True)
    return targets
