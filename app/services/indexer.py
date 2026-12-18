"""Индексация документов из папки docs/ в базу данных."""

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import EDITIONS, Document, Source
from app.services.chunker import build_chunks
from app.services.extractor import extract_pdf
from app.services.text import estimate_tokens

MANIFEST_NAME = "sources.toml"


@dataclass
class SourceEntry:
    file: str
    title: str
    edition: str
    page_offset: int = 0
    skip_sections: list[str] = field(default_factory=list)


def read_manifest(docs_dir: Path) -> list[SourceEntry]:
    with open(docs_dir / MANIFEST_NAME, "rb") as f:
        data = tomllib.load(f)
    entries = [SourceEntry(**item) for item in data.get("source", [])]
    for entry in entries:
        if entry.edition not in EDITIONS:
            raise ValueError(f"{entry.file}: неизвестная редакция {entry.edition!r}")
    return entries


def index_source(db: Session, entry: SourceEntry, docs_dir: Path) -> Source:
    path = docs_dir / entry.file
    # Старые фрагменты книги удаляются каскадом вместе с записью источника.
    db.execute(delete(Source).where(Source.filename == entry.file))

    page_count, blocks = extract_pdf(path)
    skipped = set(entry.skip_sections)
    chunks = build_chunks(b for b in blocks if b.section.split(" › ")[0] not in skipped)

    source = Source(
        filename=entry.file,
        source_path=str(path.relative_to(docs_dir.parent)),
        title=entry.title,
        edition=entry.edition,
        page_count=page_count,
    )
    db.add(source)
    db.flush()
    for index, chunk in enumerate(chunks):
        # В базе номера страниц как в книге. У обложки номера нет, ей достаётся 1.
        db.add(
            Document(
                source_id=source.id,
                chunk_index=index,
                section=chunk.section,
                page_start=max(chunk.page_start - entry.page_offset, 1),
                page_end=max(chunk.page_end - entry.page_offset, 1),
                content_chunk=chunk.text,
                token_count=estimate_tokens(chunk.text),
            )
        )
    return source


def index_all(db: Session, docs_dir: Path | None = None, log=print) -> None:
    """Переиндексирует все документы из манифеста и удаляет исчезнувшие из него."""
    docs_dir = docs_dir or settings.docs_dir
    entries = read_manifest(docs_dir)

    listed = [entry.file for entry in entries]
    removed = db.execute(delete(Source).where(Source.filename.not_in(listed)))
    if removed.rowcount:
        log(f"Удалено из индекса книг: {removed.rowcount}")

    for entry in entries:
        if not (docs_dir / entry.file).exists():
            log(f"Файл не найден, пропускаю: {entry.file}")
            continue
        log(f"Индексирую «{entry.title}»…")
        source = index_source(db, entry, docs_dir)
        db.commit()
        count = db.scalar(
            select(func.count()).select_from(Document).where(Document.source_id == source.id)
        )
        log(f"  страниц: {source.page_count}, фрагментов: {count}")
    db.commit()
