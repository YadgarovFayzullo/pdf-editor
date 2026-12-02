# Выкладка на Railway

Выкладка не выполнялась автоматически: нужны аккаунты владельца, а публикация видна снаружи. Ниже — точная последовательность.

## 1. Хранилище: Cloudflare R2

1. R2 → Create bucket → имя `pdf-editor-files`, **приватный** (публичный доступ и r2.dev не включать).
2. **Lifecycle-правило не создавать**: владелец решил, что документы никогда не удаляются автоматически.
3. R2 → Manage API tokens → Create API token → права Object Read & Write только на этот бакет. Запишите Access Key ID, Secret Access Key и endpoint вида `https://<account_id>.r2.cloudflarestorage.com`.

## 2. Проект Railway `pdf-editor`

Создайте проект и три сервиса. Регион — тот же, что у остальных проектов владельца (EU West).

### `db`
Add → Database → PostgreSQL (обычный Postgres, расширения не нужны).

### `api`
Add → GitHub repo (этот репозиторий). Settings → Build: Builder = Dockerfile, Dockerfile Path = `Dockerfile.backend`, Root Directory — корень репозитория. Публичный домен не нужен: `web` ходит к нему по внутренней сети.

Переменные:

| Переменная | Значение |
|---|---|
| `DATABASE_URL` | `postgresql+psycopg://${{db.PGUSER}}:${{db.PGPASSWORD}}@${{db.PGHOST}}:${{db.PGPORT}}/${{db.PGDATABASE}}` — именно со схемой `postgresql+psycopg://`, готовая `DATABASE_URL` Railway не подходит |
| `SECRET_KEY` | **обязательна**: без неё при `COOKIE_SECURE=true` бэкенд падает на старте (crash-loop). Длинная случайная строка (`openssl rand -hex 32`); менять нельзя без выхода всех из системы |
| `COOKIE_SECURE` | `true` (по умолчанию) |
| `STORAGE` | `r2` |
| `R2_ENDPOINT` | `https://<account_id>.r2.cloudflarestorage.com` |
| `R2_BUCKET` | `pdf-editor-files` |
| `R2_ACCESS_KEY` | Access Key ID из шага 1 |
| `R2_SECRET_KEY` | Secret Access Key из шага 1 |
| `PORT` | `8000` (закрепить: `web` обращается именно к этому порту) |
| `PDF_WORKERS` | `2` |
| `WORK_DIR` | `/data/work` (подключите Volume `/data`, иначе рабочие копии теряются при каждом перезапуске; при потере документы восстанавливаются из R2) |
| `PUBLIC_BASE_URL` | публичный адрес `web`, например `https://pdf.example.com` |
| `WORK_DIR_MAX_MB` | `2048` (по умолчанию). В `WORK_DIR` лежит локальная копия каждого открытого документа, и без предела каталог только растёт. Сверх лимита давно не открывавшиеся копии удаляются (LRU) и при следующем открытии скачиваются из R2 заново. Держите лимит заметно меньше размера Volume |
| `PDF_TASK_TIMEOUT_SECONDS` | `90` (по умолчанию). Задача обработки PDF дольше этого прерывается, процесс-воркер перезапускается, клиент получает 503 и предложение повторить |

Миграции выполняются при каждом старте (`alembic upgrade head` в `CMD`). Порт Railway задаёт переменной `PORT`, образ его читает.

### `web`
Add → тот же репозиторий. Builder = Dockerfile, Dockerfile Path = `Dockerfile.frontend`.

Переменные:

| Переменная | Значение |
|---|---|
| `BACKEND_URL` | внутренний адрес `api`: `http://${{api.RAILWAY_PRIVATE_DOMAIN}}:8000` |

`BACKEND_URL` вшивается при сборке: Railway передаёт переменные сервиса как build-аргументы, но `ARG BACKEND_URL` объявлен в Dockerfile, так что значение подхватится. После смены переменной нужна пересборка. Порт `PORT` Railway задаёт сам. Generate Domain (или свой домен) — только у `web`; он должен совпадать с `PUBLIC_BASE_URL` у `api`.

Бэкенд слушает и IPv4, и IPv6 (`python -m app.serve`): частная сеть Railway может быть только IPv6. Образы работают не от root; если к `api` подключён Volume (`WORK_DIR` / `LOCAL_STORAGE_DIR`), он монтируется с владельцем root — задайте у `api` переменную `RAILWAY_RUN_UID=0` или выдайте каталогу права пользователю 10001.

## 3. Первый администратор

После успешного деплоя `api`:

```bash
railway link            # выбрать проект pdf-editor
railway ssh --service api
python -m app.cli create-org-admin --org "<название офиса>"
```

Команда печатает ссылку-приглашение вида `https://<PUBLIC_BASE_URL>/invite/<токен>` (действует 7 дней). Отправьте её владельцу офиса: он задаёт почту и пароль и дальше сам приглашает сотрудников. (`--password` в проде не работает — только при `ENV=test`.)

## 4. Проверка

1. `https://<домен web>/login` открывается.
2. Войти по приглашению, загрузить PDF, изменить фрагмент, скачать, отменить Ctrl+Z.
3. `https://<домен web>/api/auth/me` отвечает 401 (прокси `web` → `api` работает; 502 — неверный `BACKEND_URL`/порт).
4. В логах `api` нет ошибок хранилища; в бакете появились объекты.

## 5. Лицензия PyMuPDF

PyMuPDF — AGPL-3.0 (или коммерческая лицензия Artifex). Для внутреннего использования организацией это допустимо, но **до открытия сервиса публике нужно принять решение**: купить коммерческую лицензию либо опубликовать исходный код сервиса под AGPL.

## 6. Резервные копии

Автоматического удаления нет, поэтому R2 растёт. Бэкап базы — стандартный Railway-бэкап Postgres (или `pg_dump` по расписанию в отдельный бакет); файлы в R2 хранятся с собственной избыточностью.
