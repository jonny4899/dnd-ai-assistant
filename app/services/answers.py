"""Сведения об уже данных ответах: источники, исходный вопрос, страницы книги."""

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session, joinedload

from app.config import BASE_DIR, settings
from app.models import ChatSession, Document, Message, MessageSource, User
from app.services.assistant import Reply
from app.services.extractor import render_page
from app.services.indexer import read_manifest

# Вопрос, на который был дан ответ: ближайшее предыдущее сообщение ученика
# в том же диалоге. Проверка telegram_id не даёт открыть чужой ответ.
QUESTION_FOR_ANSWER = text(
    """
    SELECT q.content
    FROM messages a
    JOIN chat_sessions s ON s.id = a.session_id
    JOIN users u ON u.id = s.user_id
    JOIN messages q ON q.session_id = a.session_id
                   AND q.role = 'user'
                   AND q.id < a.id
    WHERE a.id = :message_id
      AND a.role = 'assistant'
      AND u.telegram_id = :telegram_id
    ORDER BY q.id DESC
    LIMIT 1
    """
)


HISTORY_PAGE_SIZE = 5

# Ответы ученика вместе с вопросом, на который они даны, новые сначала.
# Вопрос берётся коррелированным подзапросом, страницы задаются LIMIT и OFFSET.
HISTORY_PAGE = text(
    """
    SELECT a.id,
           a.mode,
           (SELECT q.content FROM messages q
             WHERE q.session_id = a.session_id AND q.role = 'user' AND q.id < a.id
             ORDER BY q.id DESC
             LIMIT 1) AS question
    FROM messages a
    JOIN chat_sessions s ON s.id = a.session_id
    JOIN users u ON u.id = s.user_id
    WHERE u.telegram_id = :telegram_id AND a.role = 'assistant'
    ORDER BY a.id DESC
    LIMIT :limit OFFSET :offset
    """
)

HISTORY_COUNT = text(
    """
    SELECT COUNT(*)
    FROM messages a
    JOIN chat_sessions s ON s.id = a.session_id
    JOIN users u ON u.id = s.user_id
    WHERE u.telegram_id = :telegram_id AND a.role = 'assistant'
    """
)

SAVED_ANSWER = text(
    """
    SELECT a.content,
           a.mode,
           (SELECT COUNT(*) FROM message_sources ms WHERE ms.message_id = a.id) AS source_count
    FROM messages a
    JOIN chat_sessions s ON s.id = a.session_id
    JOIN users u ON u.id = s.user_id
    WHERE a.id = :message_id AND a.role = 'assistant' AND u.telegram_id = :telegram_id
    """
)


@dataclass
class HistoryItem:
    message_id: int
    mode: str
    question: str


@dataclass
class HistoryPage:
    items: list[HistoryItem]
    page: int
    pages: int
    total: int


@dataclass
class SourceRef:
    document_id: int
    title: str
    pages: str
    section: str


@dataclass
class PageImage:
    path: Path
    title: str
    page: int
    section: str


def sources(db: Session, telegram_id: int, message_id: int) -> list[SourceRef]:
    """Фрагменты книг, которые получила модель для ответа, в порядке их номеров."""
    rows = db.scalars(
        select(MessageSource)
        .join(Message)
        .join(ChatSession)
        .join(User)
        .where(MessageSource.message_id == message_id, User.telegram_id == telegram_id)
        .options(joinedload(MessageSource.document).joinedload(Document.source))
        .order_by(MessageSource.rank)
    ).all()
    return [
        SourceRef(
            document_id=row.document_id,
            title=row.document.source.title,
            pages=row.document.pages_label,
            section=row.document.section,
        )
        for row in rows
    ]


def question_for_answer(db: Session, telegram_id: int, message_id: int) -> str | None:
    params = {"message_id": message_id, "telegram_id": telegram_id}
    return db.scalar(QUESTION_FOR_ANSWER, params)


def history(db: Session, telegram_id: int, page: int) -> HistoryPage:
    """Страница истории ответов, новые сначала."""
    total = db.scalar(HISTORY_COUNT, {"telegram_id": telegram_id})
    pages = max(1, (total + HISTORY_PAGE_SIZE - 1) // HISTORY_PAGE_SIZE)
    page = min(max(page, 1), pages)
    rows = db.execute(
        HISTORY_PAGE,
        {
            "telegram_id": telegram_id,
            "limit": HISTORY_PAGE_SIZE,
            "offset": (page - 1) * HISTORY_PAGE_SIZE,
        },
    )
    items = [HistoryItem(row.id, row.mode, row.question or "") for row in rows]
    return HistoryPage(items=items, page=page, pages=pages, total=total)


def saved_answer(db: Session, telegram_id: int, message_id: int) -> Reply | None:
    """Сохранённый ответ ученика, чтобы показать его ещё раз."""
    params = {"message_id": message_id, "telegram_id": telegram_id}
    row = db.execute(SAVED_ANSWER, params).one_or_none()
    if row is None:
        return None
    return Reply(
        message_id=message_id, content=row.content, mode=row.mode, source_count=row.source_count
    )


def page_image(db: Session, document_id: int) -> PageImage | None:
    """Картинка первой страницы фрагмента. Готовые картинки кешируются в data/pages."""
    document = db.get(Document, document_id)
    if document is None or not document.source.filename.lower().endswith(".pdf"):
        return None
    source = document.source
    # В базе номер страницы как в книге, а картинка рисуется по номеру страницы в PDF.
    entries = read_manifest(settings.docs_dir)
    offset = next((e.page_offset for e in entries if e.file == source.filename), 0)
    pdf_page = document.page_start + offset
    target = settings.pages_cache_dir / str(source.id) / f"{pdf_page}.png"
    path = render_page(BASE_DIR / source.source_path, pdf_page, target)
    return PageImage(
        path=path, title=source.title, page=document.page_start, section=document.section
    )
