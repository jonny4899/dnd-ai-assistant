"""Время последнего занятия темой ставит триггер, а не код бота.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-22
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TRIGGER = """
CREATE FUNCTION touch_last_interaction() RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.last_interaction_at := now();
    RETURN NEW;
END;
$$;

-- Срабатывает только при смене статуса: повторная отметка той же темы время не меняет.
CREATE TRIGGER learning_progress_touch
BEFORE UPDATE OF status ON learning_progress
FOR EACH ROW
WHEN (OLD.status IS DISTINCT FROM NEW.status)
EXECUTE FUNCTION touch_last_interaction();
"""


def upgrade() -> None:
    op.execute(TRIGGER)


def downgrade() -> None:
    op.execute("DROP TRIGGER learning_progress_touch ON learning_progress")
    op.execute("DROP FUNCTION touch_last_interaction()")
