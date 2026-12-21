from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session, joinedload

from app.config import BASE_DIR, settings
from app.models import ChatSession, Document, Message, MessageSource, User
from app.services.assistant import Reply
from app.services.extractor import render_page, split_pdf
from app.services.indexer import read_manifest

# Бот может отправить файл не больше 50 МБ, книгу 2024 года приходится делить на части.
MAX_FILE_SIZE = 49 * 1024 * 1024

# Проверка telegram_id не даёт открыть чужой ответ.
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

# Вопрос и ответ сохраняются парой, поэтому вопрос к ответу это предыдущее
# сообщение диалога (LAG). COUNT(*) OVER () считается до LIMIT и даёт общее число ответов.
HISTORY_PAGE = text(
    """
    WITH dialog AS (
        SELECT m.id, m.role, m.mode,
               LAG(m.content) OVER (PARTITION BY m.session_id ORDER BY m.id) AS question
        FROM messages m
        JOIN chat_sessions s ON s.id = m.session_id
        JOIN users u ON u.id = s.user_id
        WHERE u.telegram_id = :telegram_id
    )
    SELECT id, mode, question, COUNT(*) OVER () AS total
    FROM dialog
    WHERE role = 'assistant'
    ORDER BY id DESC
    LIMIT :limit OFFSET :offset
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


def sources(db: Session, telegram_id: int, message_id: int) -> list[Document]:
    return db.scalars(
        select(Document)
        .join(MessageSource)
        .join(Message)
        .join(ChatSession)
        .join(User)
        .where(MessageSource.message_id == message_id, User.telegram_id == telegram_id)
        .options(joinedload(Document.source))
        .order_by(MessageSource.rank)
    ).all()


def question_for_answer(db: Session, telegram_id: int, message_id: int) -> str | None:
    params = {"message_id": message_id, "telegram_id": telegram_id}
    return db.scalar(QUESTION_FOR_ANSWER, params)


def history(db: Session, telegram_id: int, page: int):
    offset = (page - 1) * HISTORY_PAGE_SIZE
    rows = db.execute(
        HISTORY_PAGE, {"telegram_id": telegram_id, "limit": HISTORY_PAGE_SIZE, "offset": offset}
    ).all()
    return rows, rows[0].total if rows else 0


def saved_answer(db: Session, telegram_id: int, message_id: int) -> Reply | None:
    params = {"message_id": message_id, "telegram_id": telegram_id}
    row = db.execute(SAVED_ANSWER, params).one_or_none()
    if row is None:
        return None
    return Reply(
        message_id=message_id, content=row.content, mode=row.mode, source_count=row.source_count
    )


def page_image(db: Session, document_id: int):
    document = db.get(Document, document_id)
    if document is None or not document.source.filename.lower().endswith(".pdf"):
        return None
    source = document.source
    # В базе номер страницы как в книге, а картинка рисуется по номеру страницы в PDF.
    entries = read_manifest(settings.docs_dir)
    offset = next((e.page_offset for e in entries if e.file == source.filename), 0)
    pdf_page = document.page_start + offset
    target = settings.pages_cache_dir / str(source.id) / f"{pdf_page}.png"
    return render_page(BASE_DIR / source.source_path, pdf_page, target), document


def book_files(edition: str) -> list[Path]:
    entry = next(e for e in read_manifest(settings.docs_dir) if e.edition == edition)
    path = settings.docs_dir / entry.file
    size = path.stat().st_size
    if size <= MAX_FILE_SIZE:
        return [path]
    return split_pdf(path, size // MAX_FILE_SIZE + 1, settings.books_cache_dir)
