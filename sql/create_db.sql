-- Роли и базы. Запускается один раз под суперпользователем:
--   psql -U postgres -h localhost -v owner_password=... -v bot_password=... -f sql/create_db.sql
-- Таблицы потом создаёт python manage.py migrate.

-- Пароли храним только хешем, не открытым текстом.
SET password_encryption = 'scram-sha-256';

-- Владелец таблиц, под ним идут миграции и загрузка книг.
CREATE ROLE dnd_owner LOGIN PASSWORD :'owner_password';
-- Под этой ролью работает бот. Права на таблицы ей даёт миграция 0001.
CREATE ROLE dnd_bot LOGIN PASSWORD :'bot_password';

CREATE DATABASE dnd OWNER dnd_owner ENCODING 'UTF8' TEMPLATE template0;
-- Для тестов отдельная база, чтобы не портить рабочую.
CREATE DATABASE dnd_test OWNER dnd_owner ENCODING 'UTF8' TEMPLATE template0;

-- Без этого к базе может подключиться любая роль на сервере.
REVOKE CONNECT ON DATABASE dnd, dnd_test FROM PUBLIC;
GRANT CONNECT ON DATABASE dnd, dnd_test TO dnd_bot;
