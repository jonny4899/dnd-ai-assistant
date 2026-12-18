"""Служебные команды проекта.

python manage.py migrate   - создать или обновить схему базы данных
python manage.py index     - проиндексировать документы из docs/
python manage.py prepare   - миграции и индексация, если книги ещё не проиндексированы
python manage.py runbot    - запустить Telegram-бота
"""

import argparse
import sys

from alembic import command
from alembic.config import Config
from sqlalchemy import func, select

from app.config import BASE_DIR
from app.database import OwnerSession
from app.models import Document
from app.services.indexer import index_all


def migrate(_args) -> None:
    command.upgrade(Config(str(BASE_DIR / "alembic.ini")), "head")
    print("Схема базы данных обновлена.")


def index(_args) -> None:
    with OwnerSession() as db:
        index_all(db)
    print("Индексация завершена.")


def prepare(args) -> None:
    migrate(args)
    with OwnerSession() as db:
        indexed = db.scalar(select(func.count(Document.id)))
    if not indexed:
        index(args)


def runbot(_args) -> None:
    from app.bot.main import run

    run()


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="Управление проектом «D&D Наставник»")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("migrate", help="применить миграции").set_defaults(func=migrate)
    commands.add_parser("index", help="проиндексировать docs/").set_defaults(func=index)
    commands.add_parser("prepare", help="подготовить базу к запуску").set_defaults(func=prepare)
    commands.add_parser("runbot", help="запустить Telegram-бота").set_defaults(func=runbot)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
