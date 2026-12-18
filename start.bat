@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title D^&D Наставник

REM Запуск Telegram-бота «D&D Наставник».
REM Готовит окружение, проверяет настройки, Ollama и модель, обновляет базу и запускает бота.
REM Файл должен храниться с переводами строк CRLF, иначе cmd читает его со сбоями.

set "PYTHONUTF8=1"
set "PY=.venv\Scripts\python.exe"
REM Модель по умолчанию, как в app/config.py
set "MODEL=qwen3.5:2b"

echo.
echo   ================================================
echo     D^&D Наставник, Telegram-бот
echo   ================================================
echo.

REM --- 1. Python и зависимости ---------------------------------------
if not exist "%PY%" call :create_venv || goto :failed

REM Зависимости ставятся заново, только если requirements.txt изменился.
fc /b requirements.txt .venv\requirements.txt >nul 2>&1
if errorlevel 1 (
    echo   [1/4] Ставлю зависимости...
    "%PY%" -m pip install -r requirements.txt --quiet --disable-pip-version-check || goto :failed
    copy /y requirements.txt .venv\requirements.txt >nul
)
echo   [1/4] Python и зависимости   OK

REM --- 2. Настройки ---------------------------------------------------
if not exist ".env" (
    copy ".env.example" ".env" >nul
    echo   [X] Создан файл .env. Впишите в него TELEGRAM_BOT_TOKEN и запустите снова.
    goto :failed
)
findstr /r /c:"^TELEGRAM_BOT_TOKEN=..*" .env >nul
if errorlevel 1 (
    echo   [X] В файле .env не заполнен TELEGRAM_BOT_TOKEN.
    echo       Токен выдаёт @BotFather в Telegram.
    goto :failed
)
findstr /r /c:"^DATABASE_URL=..*" .env >nul || goto :no_database
findstr /r /c:"^OWNER_DATABASE_URL=..*" .env >nul || goto :no_database
echo   [2/4] Настройки              OK

REM --- 3. Ollama и модель ---------------------------------------------
where ollama >nul 2>&1
if errorlevel 1 (
    echo   [X] Ollama не найдена. Установите её с ollama.com и запустите снова.
    goto :failed
)
ollama list >nul 2>&1
if errorlevel 1 call :start_ollama || goto :failed

ollama list | findstr /b /c:"%MODEL% " >nul
if errorlevel 1 (
    echo   [3/4] Скачиваю модель %MODEL%, это около 2,7 ГБ...
    ollama pull %MODEL% || goto :failed
)
echo   [3/4] Ollama и модель        OK

REM --- 4. База данных -------------------------------------------------
echo   [4/4] База данных и книги...
"%PY%" manage.py prepare || goto :failed

echo.
echo   ------------------------------------------------
echo     Бот запущен. Стоп: закройте окно или Ctrl+C
echo   ------------------------------------------------
echo.

"%PY%" manage.py runbot

echo.
echo   Бот остановлен.
pause
exit /b 0


:create_venv
REM Сначала пробуем лаунчер py, он находит установленный Python даже без PATH.
set "BASE_PY="
py -3 -c "import sys" >nul 2>&1 && set "BASE_PY=py -3"
if not defined BASE_PY python -c "import sys" >nul 2>&1 && set "BASE_PY=python"
if not defined BASE_PY (
    echo   [X] Python не найден. Установите Python 3.11 или новее с python.org
    echo       и отметьте "Add python.exe to PATH".
    exit /b 1
)
%BASE_PY% -c "import sys; sys.exit(sys.version_info < (3, 11))"
if errorlevel 1 (
    echo   [X] Нужен Python 3.11 или новее.
    exit /b 1
)
echo   [1/4] Создаю виртуальное окружение...
%BASE_PY% -m venv .venv || exit /b 1
"%PY%" -m pip install --upgrade pip --quiet --disable-pip-version-check
exit /b 0


:start_ollama
REM Ollama установлена, но не запущена: поднимаем сервер в отдельном окне.
echo   [3/4] Запускаю Ollama...
start "Ollama" /min ollama serve
for /l %%i in (1,1,30) do (
    ping -n 2 127.0.0.1 >nul
    ollama list >nul 2>&1 && exit /b 0
)
echo   [X] Ollama не отвечает. Запустите приложение Ollama вручную и повторите.
exit /b 1


:no_database
echo   [X] В файле .env не заполнены DATABASE_URL и OWNER_DATABASE_URL.
echo       Роли и базы PostgreSQL создаёт sql/create_db.sql, порядок есть в README.
goto :failed


:failed
echo.
pause
exit /b 1
