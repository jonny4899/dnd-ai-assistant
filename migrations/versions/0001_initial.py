"""Схема базы данных PostgreSQL.

Revision ID: 0001
Revises:
Create Date: 2026-12-06
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TABLES = """
CREATE TABLE users (
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    telegram_id bigint      NOT NULL UNIQUE,
    first_name  varchar(64) NOT NULL DEFAULT '',
    edition     varchar(4)  NOT NULL DEFAULT '2024' CHECK (edition IN ('2014', '2024')),
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE sources (
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    filename    varchar(255) NOT NULL UNIQUE,
    source_path varchar(500) NOT NULL,
    title       varchar(200) NOT NULL,
    edition     varchar(4)   NOT NULL CHECK (edition IN ('2014', '2024')),
    page_count  integer      NOT NULL DEFAULT 0,
    indexed_at  timestamptz  NOT NULL DEFAULT now()
);

CREATE TABLE documents (
    id            integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id     integer      NOT NULL REFERENCES sources (id) ON DELETE CASCADE,
    chunk_index   integer      NOT NULL,
    section       varchar(500) NOT NULL DEFAULT '',
    page_start    integer      NOT NULL,
    page_end      integer      NOT NULL,
    content_chunk text         NOT NULL,
    token_count   integer      NOT NULL,
    -- Поисковый вектор база считает сама при вставке. Название раздела получает
    -- вес A, текст вес D, поэтому совпадение в названии ценится выше.
    -- Буква ё заменяется на е: в книгах она стоит не везде.
    search_vector tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('russian', translate(section, 'Ёё', 'Ее')), 'A') ||
        setweight(to_tsvector('russian', translate(content_chunk, 'Ёё', 'Ее')), 'D')
    ) STORED,
    CHECK (page_start <= page_end)
);

CREATE TABLE chat_sessions (
    id         integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id    integer     NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    started_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE messages (
    id         integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_id integer     NOT NULL REFERENCES chat_sessions (id) ON DELETE CASCADE,
    role       varchar(10) NOT NULL CHECK (role IN ('user', 'assistant')),
    content    text        NOT NULL,
    -- question - обычный вопрос, compare - сравнение редакций, lesson - мини-урок.
    mode       varchar(10) NOT NULL DEFAULT 'question'
               CHECK (mode IN ('question', 'compare', 'lesson')),
    edition    varchar(4)  CHECK (edition IN ('2014', '2024')),
    created_at timestamptz NOT NULL DEFAULT now()
);

-- Какие фрагменты книг получила модель для ответа.
CREATE TABLE message_sources (
    message_id  integer NOT NULL REFERENCES messages (id) ON DELETE CASCADE,
    document_id integer NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    rank        integer NOT NULL,
    PRIMARY KEY (message_id, document_id)
);

CREATE TABLE topics (
    id           integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    position     integer      NOT NULL UNIQUE,
    title        varchar(100) NOT NULL,
    description  varchar(300) NOT NULL,
    -- Поисковый запрос для подбора материала к мини-уроку.
    lesson_query varchar(300) NOT NULL
);

-- Фразы, по которым вопрос ученика относится к теме курса.
CREATE TABLE topic_keywords (
    topic_id integer      NOT NULL REFERENCES topics (id) ON DELETE CASCADE,
    phrase   varchar(100) NOT NULL,
    PRIMARY KEY (topic_id, phrase)
);

CREATE TABLE learning_progress (
    user_id             integer     NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    topic_id            integer     NOT NULL REFERENCES topics (id) ON DELETE CASCADE,
    status              varchar(12) NOT NULL DEFAULT 'not_started'
                        CHECK (status IN ('not_started', 'in_progress', 'completed')),
    last_interaction_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, topic_id)
);

CREATE TABLE dice_rolls (
    id         integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id    integer      NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    -- Бросок в записи D&D, например «2к6+3» или «к20 с преимуществом».
    expression varchar(40)  NOT NULL,
    total      integer      NOT NULL,
    -- Выпавшие значения через запятую.
    details    varchar(200) NOT NULL,
    -- Значение на к20, которое пошло в зачёт. У остальных бросков NULL.
    d20_face   integer CHECK (d20_face BETWEEN 1 AND 20),
    created_at timestamptz  NOT NULL DEFAULT now()
);
"""

# Внешние ключи PostgreSQL сам не индексирует, а по ним идут соединения и каскадное удаление.
INDEXES = """
CREATE INDEX ix_documents_source_id ON documents (source_id);
CREATE INDEX ix_documents_search ON documents USING gin (search_vector);
CREATE INDEX ix_chat_sessions_user_id ON chat_sessions (user_id);
CREATE INDEX ix_messages_session_id ON messages (session_id);
CREATE INDEX ix_message_sources_document_id ON message_sources (document_id);
CREATE INDEX ix_dice_rolls_user_id ON dice_rolls (user_id);
"""

# Статистика для экрана «Профиль». Сообщения считаются одним подзапросом
# с GROUP BY, остальное коррелированными подзапросами, чтобы соединения
# не размножали строки.
USER_STATS_VIEW = """
CREATE VIEW v_user_stats AS
SELECT
    u.id AS user_id,
    u.created_at AS registered_at,
    (SELECT COUNT(*) FROM chat_sessions s WHERE s.user_id = u.id) AS dialogs,
    COALESCE(m.questions, 0) AS questions,
    COALESCE(m.comparisons, 0) AS comparisons,
    COALESCE(m.lessons, 0) AS lessons,
    (SELECT COUNT(*) FROM learning_progress p
        WHERE p.user_id = u.id AND p.status = 'completed') AS topics_completed,
    (SELECT COUNT(*) FROM dice_rolls r WHERE r.user_id = u.id) AS dice_rolls,
    (SELECT COUNT(*) FROM dice_rolls r WHERE r.user_id = u.id AND r.d20_face = 20) AS natural_20,
    (SELECT COUNT(*) FROM dice_rolls r WHERE r.user_id = u.id AND r.d20_face = 1) AS natural_1
FROM users u
LEFT JOIN (
    SELECT
        s.user_id,
        COUNT(*) FILTER (WHERE msg.mode = 'question') AS questions,
        COUNT(*) FILTER (WHERE msg.mode = 'compare') AS comparisons,
        COUNT(*) FILTER (WHERE msg.mode = 'lesson') AS lessons
    FROM messages msg
    JOIN chat_sessions s ON s.id = msg.session_id
    WHERE msg.role = 'user'
    GROUP BY s.user_id
) m ON m.user_id = u.id
"""

# Удаляет все диалоги ученика и возвращает их количество. Сообщения и ссылки
# на источники удаляются каскадом. Прогресс курса и броски кубиков остаются.
CLEAR_HISTORY = """
CREATE PROCEDURE clear_history(p_user_id integer, INOUT deleted integer DEFAULT NULL)
LANGUAGE plpgsql
AS $$
BEGIN
    DELETE FROM chat_sessions WHERE user_id = p_user_id;
    GET DIAGNOSTICS deleted = ROW_COUNT;
END;
$$
"""

# Права роли бота. Она не владеет таблицами, поэтому не может менять схему.
# Книги и темы курса бот только читает, а из данных учеников удаляет одни
# диалоги (очистка истории). Сообщения при этом удаляет каскад внешнего
# ключа, отдельное право DELETE на них не нужно. SELECT нужен и для записи:
# после INSERT SQLAlchemy читает id новой строки через RETURNING.
GRANTS = """
GRANT USAGE ON SCHEMA public TO dnd_bot;
GRANT SELECT ON sources, documents, topics, topic_keywords, v_user_stats TO dnd_bot;
GRANT SELECT, INSERT ON messages, message_sources, dice_rolls TO dnd_bot;
GRANT SELECT, INSERT, UPDATE ON users, learning_progress TO dnd_bot;
GRANT SELECT, INSERT, DELETE ON chat_sessions TO dnd_bot;
REVOKE EXECUTE ON PROCEDURE clear_history FROM PUBLIC;
GRANT EXECUTE ON PROCEDURE clear_history TO dnd_bot;
"""

TOPICS = [
    {
        "title": "Создание персонажа",
        "description": "Класс, происхождение, предыстория и шесть характеристик.",
        "lesson_query": "создание персонажа выбор класса предыстория значения характеристик",
        "keywords": (
            "персонаж, создать, создание, класс, раса, вид, предыстория, характеристика, "
            "сила, ловкость, телосложение, интеллект, мудрость, харизма, модификатор, "
            "снаряжение"
        ),
    },
    {
        "title": "Броски атаки",
        "description": "Как попасть по врагу: к20, модификаторы и защита цели.",
        "lesson_query": "бросок атаки модификатор бонус владения класс доспеха попадание",
        "keywords": (
            "атака, атаковать, попадание, попасть, бросок атаки, к20, класс доспеха, кд, "
            "класс защиты, кз, преимущество, помеха, оружие, ближний бой, дальнобойная"
        ),
    },
    {
        "title": "Урон и хиты",
        "description": "Хиты, броски урона, критические попадания и падение до 0 хитов.",
        "lesson_query": "хиты броски урона критическое попадание спасброски от смерти",
        "keywords": (
            "урон, хиты, хит, здоровье, критическое, смерть, спасбросок от смерти, "
            "лечение, временные хиты, без сознания"
        ),
    },
    {
        "title": "Заклинания",
        "description": "Ячейки заклинаний, заговоры, концентрация и сотворение.",
        "lesson_query": "сотворение заклинаний ячейки заклинаний заговоры концентрация",
        "keywords": (
            "заклинание, магия, заговор, ячейка, концентрация, сотворение, колдовать, "
            "чародей, волшебник, жрец, компонент"
        ),
    },
    {
        "title": "Отдых",
        "description": "Короткий и продолжительный отдых, кости хитов.",
        "lesson_query": "короткий отдых продолжительный отдых кости хитов восстановление",
        "keywords": (
            "отдых, короткий отдых, продолжительный отдых, долгий отдых, восстановление, "
            "кости хитов, сон"
        ),
    },
]


def upgrade() -> None:
    op.execute(TABLES)
    op.execute(INDEXES)
    op.execute(USER_STATS_VIEW)
    op.execute(CLEAR_HISTORY)
    op.execute(GRANTS)

    add_topic = sa.text(
        "INSERT INTO topics (position, title, description, lesson_query) "
        "VALUES (:position, :title, :description, :lesson_query) RETURNING id"
    )
    add_keyword = sa.text(
        "INSERT INTO topic_keywords (topic_id, phrase) VALUES (:topic_id, :phrase)"
    )
    connection = op.get_bind()
    for position, topic in enumerate(TOPICS, start=1):
        topic_id = connection.scalar(
            add_topic,
            {
                "position": position,
                "title": topic["title"],
                "description": topic["description"],
                "lesson_query": topic["lesson_query"],
            },
        )
        for phrase in topic["keywords"].split(", "):
            connection.execute(add_keyword, {"topic_id": topic_id, "phrase": phrase})


def downgrade() -> None:
    op.execute("DROP PROCEDURE clear_history")
    op.execute("DROP VIEW v_user_stats")
    op.execute(
        "DROP TABLE dice_rolls, learning_progress, topic_keywords, topics, message_sources, "
        "messages, chat_sessions, documents, sources, users"
    )
