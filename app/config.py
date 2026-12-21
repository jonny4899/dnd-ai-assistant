import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    admin_telegram_id: int = int(os.getenv("ADMIN_TELEGRAM_ID") or 0)
    daily_question_limit: int = int(os.getenv("DAILY_QUESTION_LIMIT") or 30)

    ollama_url: str = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "qwen3.5:2b")
    # 8 фрагментов с историей не влезают в стандартные 4096 токенов.
    ollama_num_ctx: int = int(os.getenv("OLLAMA_NUM_CTX", "16384"))
    ollama_keep_alive: str = os.getenv("OLLAMA_KEEP_ALIVE", "30m")
    llm_temperature: float = float(os.getenv("LLM_TEMPERATURE", "0.3"))
    llm_timeout: float = float(os.getenv("LLM_TIMEOUT", "180"))

    database_url: str = os.getenv("DATABASE_URL", "")
    owner_database_url: str = os.getenv("OWNER_DATABASE_URL", "")
    docs_dir: Path = BASE_DIR / "docs"
    pages_cache_dir: Path = BASE_DIR / "data" / "pages"
    books_cache_dir: Path = BASE_DIR / "data" / "books"

    search_limit: int = 8
    lesson_hint_every: int = 5
    history_size: int = 6


settings = Settings()
