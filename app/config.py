"""Настройки приложения. Значения читаются из файла .env в корне проекта."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    # Telegram ID администратора: ему открыта команда /admin.
    admin_telegram_id: int = int(os.getenv("ADMIN_TELEGRAM_ID") or 0)
    daily_question_limit: int = int(os.getenv("DAILY_QUESTION_LIMIT") or 30)

    # Локальная языковая модель, запущенная в Ollama.
    ollama_url: str = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "qwen3.5:2b")
    # Размер контекста в токенах. Восемь фрагментов книги вместе с историей диалога
    # не помещаются в стандартные для Ollama 4096 токенов.
    ollama_num_ctx: int = int(os.getenv("OLLAMA_NUM_CTX", "16384"))
    # Сколько времени модель остаётся в видеопамяти после последнего запроса.
    ollama_keep_alive: str = os.getenv("OLLAMA_KEEP_ALIVE", "30m")
    # Чем ниже температура, тем реже модель придумывает несуществующие правила.
    llm_temperature: float = float(os.getenv("LLM_TEMPERATURE", "0.3"))
    llm_timeout: float = float(os.getenv("LLM_TIMEOUT", "180"))

    # Бот подключается ролью dnd_bot, миграции и индексация книг идут от владельца схемы.
    database_url: str = os.getenv("DATABASE_URL", "")
    owner_database_url: str = os.getenv("OWNER_DATABASE_URL", "")
    docs_dir: Path = BASE_DIR / "docs"
    pages_cache_dir: Path = BASE_DIR / "data" / "pages"

    # Сколько фрагментов правил передаётся модели в одном запросе.
    search_limit: int = 8
    # Через сколько вопросов бот предлагает следующий мини-урок.
    lesson_hint_every: int = 5
    # Сколько последних сообщений диалога модель видит как историю.
    history_size: int = 6


settings = Settings()
