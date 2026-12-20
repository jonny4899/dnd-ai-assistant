"""Логика ассистента: поиск по правилам, сборка промпта, вызов модели, сохранение ответа."""

import re
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import EDITIONS, ChatSession, Document, Message, MessageSource, Topic, User
from app.services import access, llm, progress, users
from app.services.search import search_documents
from app.services.topic_check import is_about_game

# Модель маленькая (2 млрд параметров), поэтому инструкции короткие и прямые:
# длинный промпт она выполняет хуже.
SYSTEM_PROMPT = """\
Ты помощник по Dungeons & Dragons для новичков. Отвечай только по фрагментам книг \
правил из контекста. Если в контексте нет ответа, так и скажи и предложи \
переформулировать вопрос. Не придумывай правила, числа, заклинания и умения.

Как отвечать:
- Пиши по-русски простыми словами. Игровой термин при первом упоминании поясняй.
- На простой вопрос отвечай в 2-5 предложениях и приводи пример.
- Порядок действий (создание персонажа, ход в бою) расписывай нумерованными шагами.
- После каждого правила ставь номер фрагмента в квадратных скобках, например [2].
- Используй Markdown: короткие абзацы, списки, **жирный** для терминов. Заголовки не нужны."""

# Повторяет требование о ссылках в самом конце запроса: если оно стоит только
# в системном промпте, модель пропускает номера почти в половине ответов.
REFERENCE_REMINDER = (
    "Ответь по фрагментам выше. После каждого правила поставь номер фрагмента, например [2]."
)

EDITION_RULE = (
    "Ученик играет по правилам редакции {edition} года. Контекст взят только из этой "
    "редакции, правила других редакций не упоминай."
)

COMPARE_RULE = """\
Ученик просит сравнить редакции 2014 и 2024. У каждого фрагмента в контексте указана \
редакция. Сначала дай вывод в 1-2 предложениях, потом таблицу «Аспект | 2014 | 2024» \
с короткими ячейками, потом совет новичку. Если по одной из редакций подходящих \
фрагментов нет, напиши об этом и не додумывай."""

LESSON_RULE = """\
Проведи мини-урок по теме «{topic}». План: 1) что это и зачем нужно в игре; \
2) главные правила по шагам; 3) короткий пример из игровой ситуации; 4) в конце \
один вопрос для самопроверки. Урок должен уместиться на одном экране телефона."""

REFERENCE_RE = re.compile(r" ?\[(\d+)\]")


class OffTopicError(Exception):
    """Вопрос не относится к D&D."""


class NothingFoundError(Exception):
    """В книгах нет подходящих фрагментов."""


@dataclass
class Reply:
    """Ответ ассистента в виде простых данных, без привязки к сессии базы."""

    message_id: int
    content: str
    mode: str
    source_count: int
    # Тема, мини-урок по которой бот предлагает пройти: (id, название).
    suggestion: tuple[int, str] | None = None


def _learner_profile(db: Session, user: User) -> str:
    items = progress.get_progress(db, user)
    completed = [p.topic.title for p in items if p.status == "completed"]
    in_progress = [p.topic.title for p in items if p.status == "in_progress"]

    lines = ["Сведения об ученике:"]
    lines.append("- Пройденные темы: " + (", ".join(completed) or "пока нет") + ".")
    if in_progress:
        lines.append("- Изучает сейчас: " + ", ".join(in_progress) + ".")

    if completed:
        lines.append(
            "Опирайся на понятия из пройденных тем и коротко напоминай о них, например: "
            "«Помнишь, при создании персонажа мы записали модификатор Силы?»"
        )
    else:
        lines.append("Ученик совсем новичок, не считай, что он знает термины.")
    return "\n".join(lines)


def _format_context(documents: list[Document], with_edition: bool = False) -> str:
    if not documents:
        return "(подходящих фрагментов не найдено)"
    parts = []
    for number, document in enumerate(documents, start=1):
        header = f"[{number}] {document.source.title}, {document.pages_label}"
        if document.section:
            header += f", раздел «{document.section}»"
        if with_edition:
            header += f" (редакция {document.source.edition})"
        parts.append(f"{header}\n{document.content_chunk}")
    return "\n\n---\n\n".join(parts)


def _previous_question(session: ChatSession) -> str | None:
    questions = [m.content for m in session.messages if m.role == "user"]
    return questions[-1] if questions else None


def _history(session: ChatSession) -> list[dict]:
    recent = session.messages[-settings.history_size :]
    return [{"role": m.role, "content": m.content} for m in recent]


def _retrieve(db: Session, query: str, edition: str, mode: str) -> list[Document]:
    if mode == "compare":
        per_edition = max(2, settings.search_limit // 2)
        documents = []
        for ed in EDITIONS:
            documents += search_documents(db, query, ed, per_edition)
        return documents
    return search_documents(db, query, edition, settings.search_limit)


def _drop_wrong_references(answer: str, count: int) -> str:
    """Убирает ссылки на фрагменты, которых модель не получала: иногда она их выдумывает."""
    return REFERENCE_RE.sub(
        lambda match: match.group(0) if 1 <= int(match.group(1)) <= count else "", answer
    )


def _save_answer(
    db: Session,
    session: ChatSession,
    content: str,
    mode: str,
    edition: str,
    documents: list[Document],
) -> Message:
    message = Message(
        session=session, role="assistant", content=content, mode=mode, edition=edition
    )
    for rank, document in enumerate(documents, start=1):
        message.sources.append(MessageSource(document=document, rank=rank))
    db.add(message)
    return message


def _lesson_hint(db: Session, user: User) -> Topic | None:
    """Каждые N вопросов бот предлагает мини-урок по следующей непройденной теме."""
    asked = db.scalar(
        select(func.count(Message.id))
        .join(ChatSession)
        .where(ChatSession.user_id == user.id, Message.role == "user")
    )
    if asked and asked % settings.lesson_hint_every == 0:
        return progress.next_topic(db, user)
    return None


def ask(db: Session, user: User, question: str, mode: str) -> Reply:
    """Отвечает на вопрос в текущем диалоге. При LLMError в базу ничего не пишется."""
    access.count_question(db, user)
    session = users.current_session(db, user)
    edition = user.edition
    previous = _previous_question(session)
    if not is_about_game(question, previous):
        # Отказ в диалог не попадает, но попытка засчитывается в дневной лимит.
        db.commit()
        raise OffTopicError

    documents = _retrieve(db, question, edition, mode)
    if not documents and previous:
        # «А можно пример?» само ничего не найдёт, ищем по прошлому вопросу.
        documents = _retrieve(db, previous, edition, mode)
    if not documents:
        # Без фрагментов модель отвечала бы из своей памяти, поэтому она не вызывается.
        db.commit()
        raise NothingFoundError

    system = [SYSTEM_PROMPT, _learner_profile(db, user)]
    system.append(COMPARE_RULE if mode == "compare" else EDITION_RULE.format(edition=edition))
    context = _format_context(documents, with_edition=mode == "compare")
    messages = [
        {"role": "system", "content": "\n\n".join(system)},
        *_history(session),
        {
            "role": "user",
            "content": f"Контекст из правил:\n{context}\n\nВопрос новичка: {question}\n\n"
            f"{REFERENCE_REMINDER}",
        },
    ]
    answer = _drop_wrong_references(llm.complete(messages), len(documents))

    db.add(Message(session=session, role="user", content=question, mode=mode, edition=edition))
    message = _save_answer(db, session, answer, mode, edition, documents)

    topic = progress.detect_topic(db, question)
    if topic is not None:
        progress.touch(db, user, topic)
    db.flush()
    suggestion = _lesson_hint(db, user)
    db.commit()
    return Reply(
        message_id=message.id,
        content=answer,
        mode=mode,
        source_count=len(documents),
        suggestion=(suggestion.id, suggestion.title) if suggestion else None,
    )


def give_lesson(db: Session, user: User, topic: Topic) -> Reply:
    access.count_question(db, user)
    session = users.current_session(db, user)
    edition = user.edition
    documents = search_documents(db, topic.lesson_query, edition, settings.search_limit)

    system = "\n\n".join(
        [
            SYSTEM_PROMPT,
            _learner_profile(db, user),
            EDITION_RULE.format(edition=edition),
            LESSON_RULE.format(topic=topic.title),
        ]
    )
    context = _format_context(documents)
    request = f"Контекст из правил:\n{context}\n\nПроведи урок по теме «{topic.title}»."
    answer = llm.complete(
        [{"role": "system", "content": system}, {"role": "user", "content": request}]
    )
    answer = _drop_wrong_references(answer, len(documents))

    db.add(
        Message(
            session=session,
            role="user",
            content=f"Мини-урок: {topic.title}",
            mode="lesson",
            edition=edition,
        )
    )
    message = _save_answer(db, session, answer, "lesson", edition, documents)
    progress.touch(db, user, topic)
    db.commit()
    return Reply(message_id=message.id, content=answer, mode="lesson", source_count=len(documents))
