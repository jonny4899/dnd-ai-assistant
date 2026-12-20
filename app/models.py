"""ORM-модели. Таблицы, ограничения и права создают миграции в migrations/versions/."""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

EDITIONS = ("2014", "2024")


class User(Base):
    """Зарегистрированный ученик. Строка появляется после ввода кода приглашения."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger)
    first_name: Mapped[str] = mapped_column(String(64), default="")
    edition: Mapped[str] = mapped_column(String(4), default="2024")
    is_blocked: Mapped[bool] = mapped_column(default=False)
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Source(Base):
    """Исходный файл из папки docs/."""

    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    source_path: Mapped[str] = mapped_column(String(500))
    title: Mapped[str] = mapped_column(String(200))
    edition: Mapped[str] = mapped_column(String(4))
    page_count: Mapped[int] = mapped_column(default=0)


class Document(Base):
    """Фрагмент книги, по которому идёт поиск."""

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"))
    chunk_index: Mapped[int]
    section: Mapped[str] = mapped_column(String(500), default="")
    page_start: Mapped[int]
    page_end: Mapped[int]
    content_chunk: Mapped[str] = mapped_column(Text)
    token_count: Mapped[int]

    source: Mapped[Source] = relationship()

    @property
    def pages_label(self) -> str:
        if self.page_start == self.page_end:
            return f"стр. {self.page_start}"
        return f"стр. {self.page_start}–{self.page_end}"


class ChatSession(Base):
    __tablename__ = "chat_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    messages: Mapped[list["Message"]] = relationship(
        back_populates="session", order_by="Message.id"
    )


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("chat_sessions.id"))
    role: Mapped[str] = mapped_column(String(10))
    content: Mapped[str] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(String(10), default="question")
    edition: Mapped[str | None] = mapped_column(String(4))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    session: Mapped[ChatSession] = relationship(back_populates="messages")
    sources: Mapped[list["MessageSource"]] = relationship(order_by="MessageSource.rank")


class MessageSource(Base):
    """Какие фрагменты книг были переданы модели при генерации ответа."""

    __tablename__ = "message_sources"

    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id"), primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), primary_key=True)
    rank: Mapped[int]

    document: Mapped[Document] = relationship()


class Topic(Base):
    """Тема учебного курса. Список заполняется миграцией."""

    __tablename__ = "topics"

    id: Mapped[int] = mapped_column(primary_key=True)
    position: Mapped[int]
    title: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(String(300))
    lesson_query: Mapped[str] = mapped_column(String(300))


class LearningProgress(Base):
    __tablename__ = "learning_progress"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("topics.id"), primary_key=True)
    status: Mapped[str] = mapped_column(String(12), default="not_started")
    last_interaction_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    topic: Mapped[Topic] = relationship()


class DiceRoll(Base):
    """Бросок кубиков, сделанный в боте. Нужен для статистики в профиле."""

    __tablename__ = "dice_rolls"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    expression: Mapped[str] = mapped_column(String(40))
    total: Mapped[int]
    details: Mapped[str] = mapped_column(String(200))
    d20_face: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
