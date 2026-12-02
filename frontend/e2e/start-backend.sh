#!/bin/sh
# Поднимает бэкенд для сквозного теста: чистая SQLite, локальное хранилище, настоящий процесс-воркер.
set -e
cd "$(dirname "$0")/../../backend"
RUN_DIR="$(pwd)/data/e2e"
rm -rf "$RUN_DIR"
mkdir -p "$RUN_DIR"
export ENV=test
export DATABASE_URL="sqlite:///$RUN_DIR/e2e.db"
export SECRET_KEY=e2e-secret
export STORAGE=local
export LOCAL_STORAGE_DIR="$RUN_DIR/storage"
export WORK_DIR="$RUN_DIR/work"
export COOKIE_SECURE=false
export PDF_WORKERS=1
export PUBLIC_BASE_URL=http://localhost:3100
PY=.venv/bin/python
[ -x "$PY" ] || PY=python
$PY -m alembic upgrade head
$PY -m app.cli create-org-admin --org "E2E" --email admin@e2e.test --password e2e-password-1
exec $PY -m uvicorn --factory app.main:create_app --port 8100
