"""Регистрация по коду приглашения, блокировка и дневной лимит вопросов.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-20
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TABLES = """
-- Сам код нигде не хранится, только его хеш SHA-256.
CREATE TABLE invite_codes (
    id         integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code_hash  char(64)    NOT NULL UNIQUE,
    uses_left  integer     NOT NULL CHECK (uses_left >= 0),
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- У тех, кто пользовался ботом до появления регистрации, invite_code_id пустой.
ALTER TABLE users
    ADD COLUMN invite_code_id integer REFERENCES invite_codes (id) ON DELETE SET NULL,
    ADD COLUMN is_blocked     boolean     NOT NULL DEFAULT false,
    ADD COLUMN last_seen_at   timestamptz NOT NULL DEFAULT now();

CREATE INDEX ix_users_invite_code_id ON users (invite_code_id);

-- Счётчик отдельно от messages: иначе лимит обнулялся бы при очистке истории.
CREATE TABLE daily_usage (
    user_id   integer NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    day       date    NOT NULL DEFAULT CURRENT_DATE,
    questions integer NOT NULL CHECK (questions > 0),
    PRIMARY KEY (user_id, day)
);
"""

# Коды создаёт только владелец схемы, бот может лишь списать одно использование.
# В users бот меняет отдельные столбцы: подменить telegram_id он не может.
GRANTS = """
GRANT SELECT, UPDATE (uses_left) ON invite_codes TO dnd_bot;
GRANT SELECT, INSERT, UPDATE ON daily_usage TO dnd_bot;
REVOKE UPDATE ON users FROM dnd_bot;
GRANT UPDATE (first_name, edition, is_blocked, last_seen_at) ON users TO dnd_bot;
"""


def upgrade() -> None:
    op.execute(TABLES)
    # Последнее обращение и счётчики прежних учеников восстанавливаются по их сообщениям.
    op.execute(
        """
        UPDATE users u
        SET last_seen_at = COALESCE(
            (SELECT MAX(m.created_at)
             FROM messages m
             JOIN chat_sessions s ON s.id = m.session_id
             WHERE s.user_id = u.id),
            u.created_at)
        """
    )
    op.execute(
        """
        INSERT INTO daily_usage (user_id, day, questions)
        SELECT s.user_id, m.created_at::date, COUNT(*)
        FROM messages m
        JOIN chat_sessions s ON s.id = m.session_id
        WHERE m.role = 'user'
        GROUP BY s.user_id, m.created_at::date
        """
    )
    op.execute(GRANTS)


def downgrade() -> None:
    op.execute("DROP TABLE daily_usage")
    op.execute(
        "ALTER TABLE users DROP COLUMN invite_code_id, DROP COLUMN is_blocked, "
        "DROP COLUMN last_seen_at"
    )
    op.execute("DROP TABLE invite_codes")
    op.execute("GRANT UPDATE ON users TO dnd_bot")
