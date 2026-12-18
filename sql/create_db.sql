-- Роли и базы данных проекта. Выполняется один раз от имени суперпользователя:
--   psql -U postgres -h localhost -v owner_password=... -v bot_password=... -f sql/create_db.sql
-- Таблицы создаются уже потом, миграциями (python manage.py migrate).

-- Пароли хранятся в pg_authid только в виде хеша SCRAM-SHA-256.
SET password_encryption = 'scram-sha-256';

-- Владелец схемы: от его имени выполняются миграции и индексация книг.
CREATE ROLE dnd_owner LOGIN PASSWORD :'owner_password';
-- Роль, под которой работает бот. Права на таблицы выдаёт миграция 0001.
CREATE ROLE dnd_bot LOGIN PASSWORD :'bot_password';

CREATE DATABASE dnd OWNER dnd_owner ENCODING 'UTF8' TEMPLATE template0;
-- Отдельная база для автотестов, чтобы тесты не трогали рабочие данные.
CREATE DATABASE dnd_test OWNER dnd_owner ENCODING 'UTF8' TEMPLATE template0;

-- По умолчанию подключаться к новой базе может любая роль кластера.
REVOKE CONNECT ON DATABASE dnd, dnd_test FROM PUBLIC;
GRANT CONNECT ON DATABASE dnd, dnd_test TO dnd_bot;
