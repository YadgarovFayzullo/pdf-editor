# Редактор PDF

Онлайн-редактор текста в PDF: открываете документ, кликаете по фрагменту, меняете текст, скачиваете файл. Правки обратимы (отмена/повтор), исходный файл не изменяется.

- `backend/` — FastAPI + PyMuPDF (рендер, правка, хранилище, пользователи по приглашениям).
- `frontend/` — Next.js 15; запросы `/api/*` проксирует на бэкенд (`BACKEND_URL`).

## Запуск локально

Нужны Python 3.12+, Node 22+, Docker (для Postgres).

```bash
docker compose up -d postgres            # Postgres на localhost:5432

cd backend
python -m venv .venv && .venv/bin/pip install -e '.[dev]'
export SECRET_KEY=dev COOKIE_SECURE=false
.venv/bin/alembic upgrade head
.venv/bin/python -m app.cli create-org-admin --org "Мой офис"   # печатает ссылку-приглашение
.venv/bin/uvicorn --factory app.main:create_app --port 8000

cd ../frontend
npm ci
npm run dev                              # http://localhost:3000
```

Откройте напечатанную ссылку приглашения, задайте почту и пароль — это первый администратор. Остальных сотрудников он приглашает в разделе «Приглашения».

## Переменные окружения

Бэкенд:

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://postgres:postgres@localhost:5432/pdf_editor` | база |
| `SECRET_KEY` | небезопасная заглушка | подпись сессий; при `COOKIE_SECURE=true` с заглушкой бэкенд не стартует |
| `COOKIE_SECURE` | `true` | `false` только для локальной разработки по http |
| `STORAGE` | `local` | `local` или `r2` |
| `LOCAL_STORAGE_DIR` | `./data/storage` | каталог файлов при `STORAGE=local` |
| `R2_ENDPOINT`, `R2_BUCKET`, `R2_ACCESS_KEY`, `R2_SECRET_KEY` | — | Cloudflare R2 при `STORAGE=r2` |
| `PDF_WORKERS` | `2` | процессов-воркеров PDF (0 — в процессе, для тестов) |
| `WORK_DIR` | `./data/work` | рабочие копии документов |
| `PUBLIC_BASE_URL` | `http://localhost:3000` | адрес сайта в ссылках-приглашениях |
| `PORT` | `8000` | порт в Docker-образе |
| `ENV` | — | `test` разрешает `--password` в CLI (только для тестов) |

Фронтенд: `BACKEND_URL` — адрес бэкенда для прокси `/api/*` (по умолчанию `http://localhost:8000`). Значение вшивается при `next build`, поэтому в Docker оно передаётся build-аргументом.

## Тесты

```bash
cd backend && .venv/bin/pytest                  # бэкенд
cd frontend && npm test                         # unit-тесты фронтенда (vitest)
cd frontend && npx playwright install chromium  # один раз
cd frontend && npm run e2e                      # сквозной сценарий
```

Сквозной тест сам поднимает бэкенд (SQLite, локальное хранилище, настоящий процесс-воркер, порт 8100) и фронт (порт 3100); админ создаётся командой `python -m app.cli create-org-admin --org E2E --email … --password …` — флаг `--password` работает только при `ENV=test`.

## Docker

```bash
docker build -f Dockerfile.backend -t pdf-editor-api .
docker build -f Dockerfile.frontend --build-arg BACKEND_URL=http://api:8000 -t pdf-editor-web .
```

Образ бэкенда при старте выполняет `alembic upgrade head`, затем запускает uvicorn на `$PORT`. Образ фронтенда — Next standalone на `$PORT` (3000).

Выкладка на Railway — в [DEPLOY.md](DEPLOY.md).

## Лицензия PyMuPDF

PyMuPDF распространяется под AGPL-3.0 (или коммерческой лицензией Artifex). Пока сервис используется только внутри организации, это не мешает; **перед открытием сервиса публике нужно решить вопрос лицензии** — купить коммерческую лицензию или открыть исходный код сервиса по AGPL.
