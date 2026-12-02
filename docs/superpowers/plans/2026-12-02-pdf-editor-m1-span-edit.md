# PDF-редактор, веха 1 (точечная правка) — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Онлайн-сервис, где пользователь по приглашению загружает электронный PDF, кликает по фрагменту текста, правит его на месте тем же шрифтом и скачивает результат; браузер только показывает картинки страниц.

**Architecture:** FastAPI-бэкенд держит всю работу с PDF (PyMuPDF) в отдельных процессах-воркерах с привязкой документа к воркеру; документ = оригинал в хранилище + список операций в Postgres. Next.js-фронт показывает серверные картинки страниц и невидимые рамки фрагментов поверх них; запросы идут на `/api/*`, который Next проксирует на бэкенд (один origin, без CORS).

**Tech Stack:** Python 3.12, FastAPI, PyMuPDF (≥1.24), Pillow (WebP), SQLAlchemy 2 + Alembic, Postgres (тесты — SQLite), boto3 (R2), argon2-cffi, itsdangerous, pytest; Next.js 15 (App Router), TypeScript, Tailwind v4, Vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-02-pdf-editor-design.md`

## Global Constraints

- Только электронные PDF; распознанные сканы и пустые страницы не редактируются.
- Лимиты по умолчанию (поля организации): 50 МБ на файл, 500 страниц.
- Горизонтальное сжатие нового текста — не ниже 0.85.
- Документы автоматически не удаляются (решение владельца 2026-12-02) — только вручную пользователем.
- Языки нового текста: узбекская латиница (`oʻ gʻ`, U+02BB), узбекская кириллица (`ў қ ғ ҳ`), русский, английский — запасные шрифты обязаны их покрывать.
- PyMuPDF — только в процессах-воркерах, никогда в потоке веб-сервера.
- В браузере нет библиотек отрисовки PDF (pdf.js и т. п.); first-load JS страницы редактора ≤ 120 КБ gzip (по выводу `next build`).
- Регистрации нет; учётка создаётся только по приглашению. Чужой документ — всегда 404.
- Содержимое документов не пишется в логи.
- Интерфейс v1 на русском; все строки — в `frontend/src/strings.ts`.
- Отдельный репозиторий `~/pdf-editor`; ничего общего с researcher.uz.

## Review Focus

1. Правка фрагмента рядом с другим фрагментом той же строки — соседний текст остаётся целым (redaction не задевает соседей). → тест в Task 4.
2. Новый текст с буквами, которых нет в урезанном встроенном шрифте (`ў`, `ʻ`), — никаких «квадратиков», выводится запасным шрифтом, `font_replaced=True`. → тест в Task 4.
3. Под редактируемым текстом картинка или линии таблицы — после правки они на месте. → тест в Task 4.
4. Несколько правок → отмена → новая правка: «повторить» больше недоступно, скачанный файл совпадает с тем, что на экране. → тест в Task 8.
5. Запрос к чужому документу по любому из эндпоинтов — 404, а не 403/500. → тест в Task 8.

---

## Структура файлов

```
backend/
  pyproject.toml
  alembic.ini, alembic/                 миграции
  fonts/                                Noto Sans/Serif {Regular,Bold,Italic,BoldItalic}.ttf, NotoSansMono {Regular,Bold}.ttf + OFL.txt
  app/
    config.py        Settings (pydantic-settings)
    db.py            engine, SessionLocal, Base, get_db
    models.py        Organization, User, Invite, Document, Operation
    storage.py       Storage protocol, LocalStorage, R2Storage
    auth.py          хеши паролей, cookie-сессия, current_user / require_admin
    pdf/
      types.py       SpanInfo, PageLayout, SpanEdit, EditResult, EditError, PdfError
      inspect.py     open_pdf, classify_page, is_garbled, inspect_upload
      layout.py      page_layout
      fonts.py       FontRegistry, resolve_font
      edit.py        apply_span_edit
      render.py      render_page_webp
      replay.py      WorkingDocs (кэш рабочих копий в процессе-воркере)
      tasks.py       top-level функции для воркеров
    workers.py       PdfWorkers (пул процессов с привязкой по doc_id)
    api/
      auth.py  invites.py  documents.py
    cleanup.py       purge_expired + фоновый цикл
    cli.py           create-org-admin
    main.py          create_app()
  tests/
    fixtures/pdfs.py генераторы тестовых PDF
    test_*.py
frontend/
  next.config.ts     rewrites /api/* → BACKEND_URL
  src/strings.ts
  src/lib/api.ts     типизированные вызовы бэкенда
  src/lib/geometry.ts  перевод координат PDF ↔ экран
  src/app/login/page.tsx, src/app/invite/[token]/page.tsx,
  src/app/page.tsx (список + загрузка), src/app/d/[id]/page.tsx (редактор),
  src/app/admin/page.tsx (приглашения)
  src/components/editor/{PageView,SpanOverlay,SpanInput,Toolbar}.tsx
  tests/geometry.test.ts, e2e/edit.spec.ts
Dockerfile.backend, Dockerfile.frontend, docker-compose.yml (dev: postgres)
```

---

### Task 1: Каркас бэкенда, конфиг, модели, хранилище

**Files:**
- Create: `backend/pyproject.toml`, `backend/app/{config,db,models,storage}.py`, `backend/alembic/…` (первая миграция), `docker-compose.yml`, `.gitignore`
- Test: `backend/tests/test_storage.py`, `backend/tests/test_models.py`, `backend/tests/conftest.py`

**Interfaces:**
- Produces:
  - `Settings`: `database_url: str`, `secret_key: str`, `storage: Literal["local","r2"]`, `local_storage_dir: Path`, `r2_endpoint/r2_bucket/r2_access_key/r2_secret_key: str|None`, `pdf_workers: int = 2` (0 = выполнять в процессе, для тестов), `work_dir: Path` (локальные копии оригиналов), `doc_ttl_hours: int = 24`, `cookie_secure: bool = True`. `get_settings() -> Settings` (lru_cache).
  - Модели: `Organization(id:int, name:str, plan:str="office", max_file_mb:int=50, max_pages:int=500)`; `User(id:int, org_id, email:str unique lower-case, password_hash:str, role:Literal["admin","user"], created_at)`; `Invite(id, org_id, token_hash:str unique, role, created_by:int|None, expires_at, used_at:datetime|None)`; `Document(id:uuid str, owner_id, filename:str, page_count:int, page_kinds:JSON list[str], original_key:str, revision:int=0, created_at, last_opened_at)`; `Operation(id:int, document_id, seq:int, payload:JSON, undone:bool=False)`, unique `(document_id, seq)`.
  - `Storage` protocol: `put(key:str, data:bytes) -> None`, `get(key:str) -> bytes`, `delete(key:str) -> None`; `LocalStorage(root: Path)`, `R2Storage(settings)`; `get_storage() -> Storage`.
  - `tests/conftest.py`: фикстуры `db` (SQLite in-memory, схема из `Base.metadata`), `storage` (LocalStorage в tmp_path), `settings` (pdf_workers=0).

- [ ] **Step 1: Write the failing tests**

```python
def test_local_storage_roundtrip(tmp_path):
    s = LocalStorage(tmp_path)
    s.put("pdfs/a.pdf", b"%PDF-1.7")
    assert s.get("pdfs/a.pdf") == b"%PDF-1.7"
    s.delete("pdfs/a.pdf")
    with pytest.raises(FileNotFoundError):
        s.get("pdfs/a.pdf")

def test_local_storage_rejects_traversal(tmp_path):
    with pytest.raises(ValueError):
        LocalStorage(tmp_path).put("../x", b"")

def test_operation_seq_unique_per_document(db):
    # две Operation с одинаковыми (document_id, seq) → IntegrityError
```

- [ ] **Step 2: Run** `cd backend && pytest tests/test_storage.py tests/test_models.py -v` — Expected: FAIL (модули не существуют).
- [ ] **Step 3: Implement** конфиг, модели, хранилище, первую миграцию Alembic (`alembic revision --autogenerate -m init`). `docker-compose.yml` поднимает только `postgres:16` для разработки.
- [ ] **Step 4: Run** те же тесты — Expected: PASS. Плюс `alembic upgrade head` на docker-postgres проходит.
- [ ] **Step 5: Commit** `git commit -m "feat(backend): каркас, модели, хранилище"`

---

### Task 2: Тестовые PDF и разбор загрузки (`open_pdf`, `classify_page`, `is_garbled`, `inspect_upload`)

**Files:**
- Create: `backend/tests/fixtures/pdfs.py`, `backend/app/pdf/types.py`, `backend/app/pdf/inspect.py`, `backend/fonts/*` (скачать Noto с github.com/notofonts, положить OFL.txt)
- Test: `backend/tests/test_inspect.py`

**Interfaces:**
- Produces (`pdf/types.py`):
  ```python
  PageKind = Literal["text", "scan", "empty"]
  class PdfError(Exception):  # .code: Literal["broken","needs_password","wrong_password","too_many_pages"]
  @dataclass(frozen=True)
  class InspectResult: page_count: int; page_kinds: list[PageKind]; clean_bytes: bytes
  ```
- Produces (`pdf/inspect.py`): `open_pdf(data: bytes, password: str|None = None) -> fitz.Document`; `classify_page(page: fitz.Page) -> PageKind`; `is_garbled(text: str) -> bool`; `inspect_upload(data: bytes, password: str|None, max_pages: int) -> InspectResult` (`clean_bytes` — документ без шифрования, `doc.tobytes(garbage=3, deflate=True)`).
- Produces (`tests/fixtures/pdfs.py`, каждая функция возвращает `bytes`):
  `contract_pdf()` — одна строка из двух фрагментов разного стиля «Договор № 15» (NotoSerif-Bold) и «от 01.03.2026» (NotoSerif-Regular) на y=100, вторая строка «Toshkent shahri» ниже; шрифты встроены урезанными (`doc.subset_fonts()`), так что `ў` и `ʻ` в них отсутствуют.
  `table_pdf()` — текст «Сумма: 1 000 000» внутри прямоугольника, нарисованного линиями, и картинка-логотип (PNG 40×40) слева от текста.
  `base14_pdf()` — «Hello» шрифтом `helv` без встраивания.
  `rotated_pdf()` — «Vertical» с `rotate=90`.
  `ocr_scan_pdf()` — картинка на всю страницу + текст «Скан» c `render_mode=3`.
  `encrypted_pdf(password="1234")`, `empty_pdf()`.

- [ ] **Step 1: Write the failing tests**

```python
def test_text_page_classified_text(): assert classify_page(open_pdf(contract_pdf())[0]) == "text"
def test_ocr_scan_classified_scan():  assert classify_page(open_pdf(ocr_scan_pdf())[0]) == "scan"
def test_empty_page_classified_empty(): assert classify_page(open_pdf(empty_pdf())[0]) == "empty"

def test_garbled_detection():
    assert is_garbled("���ab")
    assert is_garbled("x")
    assert not is_garbled("Договор № 15 от 01.03.2026")
    assert not is_garbled("oʻgʻ ўқғҳ")

def test_encrypted_requires_password():
    with pytest.raises(PdfError) as e: inspect_upload(encrypted_pdf(), None, 500)
    assert e.value.code == "needs_password"
    with pytest.raises(PdfError) as e: inspect_upload(encrypted_pdf(), "bad", 500)
    assert e.value.code == "wrong_password"
    r = inspect_upload(encrypted_pdf(), "1234", 500)
    assert not open_pdf(r.clean_bytes).needs_pass

def test_broken_file(): # b"not a pdf" → PdfError code "broken"
def test_too_many_pages(): # inspect_upload(contract_pdf(), None, max_pages=0) → "too_many_pages"
```

- [ ] **Step 2: Run** `pytest tests/test_inspect.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement.** `classify_page`: `scan`, если в `page.get_texttrace()` есть span с `type == 3` (невидимый текст), ИЛИ картинка из `page.get_image_info()` покрывает ≥ 90 % площади страницы и на странице есть текст; `empty`, если текста нет; иначе `text`. `is_garbled`: доля символов из {U+FFFD, U+E000–U+F8FF, C0-управляющих кроме `\t\n\r`} среди непробельных > 0.3.
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(pdf): разбор загрузки, сканы, нечитаемый текст"`

---

### Task 3: Разметка страницы и шрифты (`page_layout`, `FontRegistry`, `resolve_font`)

**Files:**
- Create: `backend/app/pdf/layout.py`, `backend/app/pdf/fonts.py`
- Test: `backend/tests/test_layout.py`, `backend/tests/test_fonts.py`

**Interfaces:**
- Consumes: `open_pdf`, `classify_page`, `is_garbled`, фикстуры Task 2.
- Produces (`pdf/types.py`):
  ```python
  @dataclass(frozen=True)
  class SpanInfo:
      id: str                      # f"{block}-{line}-{span}", стабилен только внутри одной ревизии
      bbox: tuple[float, float, float, float]
      origin: tuple[float, float]
      text: str; font: str; size: float; color: int; flags: int
      readable: bool               # not is_garbled(text)
      horizontal: bool             # line["dir"] ≈ (1, 0)
  @dataclass(frozen=True)
  class PageLayout: index: int; width: float; height: float; kind: PageKind; spans: list[SpanInfo]
  ```
  `page_layout(doc: fitz.Document, index: int) -> PageLayout` (для `kind != "text"` — `spans=[]`).
- Produces (`pdf/fonts.py`): `FontRegistry(fonts_dir: Path)` с `fallback(flags: int) -> tuple[str, fitz.Font]` (имя файла и шрифт; serif = `flags & 4`, mono = `flags & 8`, bold = `flags & 16`, italic = `flags & 2`); `covers(font: fitz.Font, text: str) -> bool`; `resolve_font(page: fitz.Page, span_font: str, text: str, flags: int, reg: FontRegistry, force_fallback: bool = False) -> tuple[fitz.Font, bool]` — `(шрифт, replaced)`.

- [ ] **Step 1: Write the failing tests**

```python
def test_layout_contract_spans():
    lay = page_layout(open_pdf(contract_pdf()), 0)
    texts = [s.text for s in lay.spans]
    assert "Договор № 15" in texts[0] and "от 01.03.2026" in " ".join(texts)
    assert all(s.horizontal and s.readable for s in lay.spans)

def test_layout_rotated_marked(): assert not page_layout(open_pdf(rotated_pdf()), 0).spans[0].horizontal
def test_layout_scan_has_no_spans(): assert page_layout(open_pdf(ocr_scan_pdf()), 0).spans == []

def test_fallback_fonts_cover_languages(reg):
    for flags in (0, 2, 4, 8, 16, 20):
        _, f = reg.fallback(flags)
        assert reg.covers(f, "oʻgʻ Oʻ Gʻ ўқғҳ ЎҚҒҲ Ёё № Hello 0123")

def test_embedded_subset_reused_when_covers(reg):
    page = open_pdf(contract_pdf())[0]
    f, replaced = resolve_font(page, span_font_of(page, "от 01.03.2026"), "от 02.03.2026", 4, reg)
    assert not replaced

def test_embedded_subset_replaced_when_glyph_missing(reg):
    page = open_pdf(contract_pdf())[0]
    _, replaced = resolve_font(page, span_font_of(page, "Toshkent shahri"), "Toshkent oʻ", 4, reg)
    assert replaced

def test_base14_cyrillic_falls_back(reg):  # 'helv' без встраивания + "Привет" → replaced
```

- [ ] **Step 2: Run** `pytest tests/test_layout.py tests/test_fonts.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement.** `page_layout` — из `page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)`. `resolve_font`: найти в `page.get_fonts(full=True)` шрифт, чей basefont без префикса `XXXXXX+` равен `span_font`; если он встроен и тип не Type3 — `fitz.Font(fontbuffer=doc.extract_font(xref)[3])`; если нет встроенного — `fitz.Font(fontname)` для base14; взять его, только если `covers(...)` и не `force_fallback`, иначе `reg.fallback(flags)`.
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(pdf): разметка страницы и подбор шрифта"`

---

### Task 4: Точечная правка (`apply_span_edit`)

**Files:**
- Create: `backend/app/pdf/edit.py`, `backend/app/pdf/samefont.py`
- Test: `backend/tests/test_edit.py`, `backend/tests/test_samefont.py`

**Interfaces:**
- Consumes: `page_layout`, `resolve_font`, `FontRegistry`.
- Produces (`pdf/types.py`):
  ```python
  @dataclass(frozen=True)
  class SpanEdit:
      page: int; bbox: tuple[float,float,float,float]; origin: tuple[float,float]
      font: str; size: float; color: int; flags: int; readable: bool; new_text: str
      def to_dict(self) -> dict: ...
      @classmethod
      def from_dict(cls, d: dict) -> "SpanEdit": ...
      @classmethod
      def from_span(cls, page: int, s: SpanInfo, new_text: str) -> "SpanEdit": ...
  @dataclass(frozen=True)
  class EditResult: font_replaced: bool; scale: float
  class EditError(Exception):  # .code: Literal["no_room","rotated","not_text_page"]
  ```
  `apply_span_edit(doc: fitz.Document, edit: SpanEdit, reg: FontRegistry) -> EditResult` — изменяет `doc` на месте.

- [ ] **Step 1: Write the failing tests** (хелпер `edit_span(pdf_bytes, old_text, new_text)` ищет фрагмент в `page_layout` и вызывает `apply_span_edit`)

```python
def test_replace_keeps_style_and_text():
    doc, res = edit_span(contract_pdf(), "от 01.03.2026", "от 02.03.2026")
    assert "от 02.03.2026" in doc[0].get_text() and "01.03.2026" not in doc[0].get_text()
    s = find_span(doc, "от 02.03.2026")
    assert abs(s.size - ORIGINAL.size) < 0.01 and s.color == ORIGINAL.color and res.scale == 1.0

def test_neighbor_span_untouched():                        # Review Focus 1
    doc, _ = edit_span(contract_pdf(), "от 01.03.2026", "от 9.9.2026")
    assert "Договор № 15" in doc[0].get_text()

def test_missing_glyph_uses_fallback_no_tofu():            # Review Focus 2
    doc, res = edit_span(contract_pdf(), "Toshkent shahri", "Toshkent oʻgʻ ўқ")
    assert res.font_replaced
    assert "Toshkent oʻgʻ ўқ" in doc[0].get_text()          # извлекается тем же текстом, без U+FFFD

def test_images_and_lines_survive():                        # Review Focus 3
    before = open_pdf(table_pdf())
    doc, _ = edit_span(table_pdf(), "Сумма: 1 000 000", "Сумма: 2 000 000")
    assert len(doc[0].get_images()) == len(before[0].get_images())
    assert len(doc[0].get_drawings()) == len(before[0].get_drawings())

def test_slightly_longer_text_is_compressed():
    # текст на ~10 % шире фрагмента, справа места нет → 0.85 <= res.scale < 1
def test_much_longer_text_refused():
    # текст в 2 раза шире, справа места нет → EditError code "no_room", документ не изменён (tobytes до == после)
def test_rotated_refused(): # EditError "rotated"
def test_unreadable_span_forces_fallback(): # SpanEdit с readable=False → font_replaced=True
def test_empty_text_deletes_span(): # new_text="" → текста фрагмента нет, исключения нет
```

- [ ] **Step 2: Run** `pytest tests/test_edit.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement** по шагам (порядок важен — проверки до любых изменений документа):
  1. страница не `text` → `not_text_page`; фрагмент не горизонтальный → `rotated`;
  2. **Путь «тот же шрифт» (`pdf/samefont.py`)** — урезанные встроенные шрифты почти никогда не имеют unicode-cmap, и `pymupdf.Font` из них рисовать не может (MuPDF молча подставит свой Noto Serif). Поэтому сначала `plan_same_font(page, span_font: str, text: str) -> SameFontPlan | None`: найти ресурс шрифта страницы (`page.get_fonts(full=True)` → имя ресурса `/Fx` и xref), разобрать его `/ToUnicode` CMap (bfchar + bfrange) в обратную карту unicode → код (2 байта для Type0/Identity-H, 1 байт для простых шрифтов), ширины кодов взять из `/W` (Type0) или `/Widths`+`/FirstChar` (простой). Если каждый символ нового текста есть в карте (и `edit.readable`) — план = список кодов + ширина строки. `write_same_font(page, plan, origin, size, color, scale)` дописывает в контент страницы `q BT /Fx size Tf <scale*100> Tz r g b rg x y' Td <hex> Tj ET Q` (y в системе PDF — с учётом высоты страницы и `page.transformation_matrix`; ресурс шрифта в `/Resources` страницы уже есть — если шрифт пришёл из Form XObject, план не строится → None). Тесты: `test_same_font_reuses_embedded_subset` — правка «от 01.03.2026» → «от 03.01.2026» в `contract_pdf()` (все цифры есть в подмножестве): `res.font_replaced is False`, в сохранённом PDF не появилось нового шрифта (`len(page.get_fonts())` не вырос), `get_text()` содержит «от 03.01.2026»; `test_same_font_missing_char_falls_back` — текст с `ў` → путь не используется, `font_replaced=True`.
  3. если плана нет — `resolve_font(..., force_fallback=not edit.readable)` (честный: подмножество без cmap → запасной шрифт, `replaced=True`);
  4. `width` = ширина из плана «тот же шрифт» или `font.text_length(new_text, fontsize=size)`; `available = (x0 ближайшего фрагмента справа на той же строке − 1pt) − bbox.x0`, если справа никого — до `page.rect.x1 − 18pt`; `scale = 1` если влезает, `available/width` если ≥ 0.85, иначе `no_room`;
  5. `page.add_redact_annot(rect, fill=False)`, где `rect` = bbox, ужатый на 0.5pt по горизонтали и 15 % высоты по вертикали; `page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_NONE)`;
  6. по плану — `write_same_font(...)`; иначе `fitz.TextWriter(page.rect, color=rgb(color))` → `append(origin, new_text, font=font, fontsize=size)` → `write_text(page, morph=(origin, fitz.Matrix(scale, 1)))`.
- [ ] **Step 4: Run** — Expected: PASS. Если `test_neighbor_span_untouched` падает — подбирать ужатие rect, а не ослаблять тест.
- [ ] **Step 5: Commit** `git commit -m "feat(pdf): точечная правка фрагмента"`

---

### Task 5: Отрисовка, рабочие копии, воркеры

**Files:**
- Create: `backend/app/pdf/render.py`, `backend/app/pdf/replay.py`, `backend/app/pdf/tasks.py`, `backend/app/workers.py`
- Test: `backend/tests/test_render.py`, `backend/tests/test_replay.py`, `backend/tests/test_workers.py`

**Interfaces:**
- Consumes: `open_pdf`, `page_layout`, `apply_span_edit`, `SpanEdit`.
- Produces:
  - `render_page_webp(doc: fitz.Document, index: int, scale: float) -> bytes` — scale зажимается в [0.5, 3.0], WebP quality 80 через Pillow.
  - `WorkingDocs(max_docs: int = 8)` с `get(doc_id: str, original_path: Path, ops: list[tuple[int, dict]]) -> fitz.Document`; `ops` — `(operation_id, SpanEdit.to_dict())` активных операций по порядку. Если закэшированная копия построена по префиксу `ops` — доприменяет хвост; иначе пересобирает из ближайшего чекпойнта (снимок `tobytes()` каждые 20 операций) или из оригинала. LRU по `doc_id`.
  - `tasks.py` (top-level, вызываются в воркере; каждый использует модульный `WorkingDocs` и `FontRegistry`):
    `task_inspect(data: bytes, password: str|None, max_pages: int) -> InspectResult`
    `task_layout(doc_id, path: str, ops, page: int) -> dict` (`asdict(PageLayout)`)
    `task_render(doc_id, path: str, ops, page: int, scale: float) -> bytes`
    `task_apply(doc_id, path: str, ops, new_op: dict) -> dict` (`asdict(EditResult)`; бросает `EditError`; кэш продвигается только при успехе)
    `task_export(doc_id, path: str, ops) -> bytes` (`tobytes(garbage=3, deflate=True)` после `subset_fonts()` на копии)
  - `PdfWorkers(n: int)`: `async run(doc_id: str|None, fn, *args)` — `n` пулов `ProcessPoolExecutor(max_workers=1)`, пул выбирается `crc32(doc_id) % n` (None → по кругу); при `n == 0` вызывает `fn` в текущем процессе. `shutdown()`. Исключения (`EditError`, `PdfError`) пробрасываются с `.code`.

- [ ] **Step 1: Write the failing tests**

```python
def test_render_returns_webp(): assert render_page_webp(open_pdf(contract_pdf()), 0, 1.5)[:4] == b"RIFF"
def test_render_scale_clamped(): # scale=10 → ширина картинки == ширине при scale=3

def test_replay_incremental_equals_full(tmp_path):
    # 3 операции: get(ops[:2]) затем get(ops[:3]) в одном WorkingDocs
    # == get(ops[:3]) в свежем WorkingDocs (сравнение get_text() всех страниц)
def test_replay_undo_rebuilds(tmp_path):
    # get(ops[:3]) затем get(ops[:1]) → текст как после одной операции
def test_failed_apply_does_not_advance_cache(tmp_path):
    # task_apply с операцией "no_room" бросает EditError; следующий task_layout без неё — текст как до попытки

def test_workers_process_mode_roundtrip():
    # PdfWorkers(2).run("doc-1", task_inspect, contract_pdf(), None, 500) → page_count == 1
def test_workers_propagate_error_code():
    # PdfWorkers(1).run(None, task_inspect, b"x", None, 500) → PdfError code "broken"
```

- [ ] **Step 2: Run** `pytest tests/test_render.py tests/test_replay.py tests/test_workers.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement.** `EditError`/`PdfError` должны пережить pickling (`__reduce__` с `code` и сообщением).
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(pdf): отрисовка, рабочие копии, процессы-воркеры"`

---

### Task 6: Авторизация и приглашения

**Files:**
- Create: `backend/app/auth.py`, `backend/app/api/auth.py`, `backend/app/api/invites.py`, `backend/app/cli.py`, `backend/app/main.py` (create_app с роутерами)
- Test: `backend/tests/test_auth.py`

**Interfaces:**
- Consumes: модели Task 1.
- Produces:
  - `hash_password(p: str) -> str`, `verify_password(p: str, h: str) -> bool` (argon2).
  - Cookie `session` = `itsdangerous.TimestampSigner` от `user_id`, httpOnly, SameSite=Lax, Secure по `settings.cookie_secure`, срок 30 дней.
  - Зависимости: `current_user(request, db) -> User` (401 без сессии), `require_admin(user) -> User` (403).
  - Эндпоинты: `POST /auth/login {email, password}` → 204 + cookie (401 одинаковый для «нет такого» и «не тот пароль»); `POST /auth/logout` → 204; `GET /auth/me` → `{id, email, role, org: {name, max_file_mb, max_pages}}`; `POST /invites {role}` (admin) → `{url}`; `GET /invites/{token}` → `{valid: bool}`; `POST /invites/{token}/accept {email, password}` → 204 + cookie. Токен — `secrets.token_urlsafe(32)`, в базе SHA-256, срок 7 дней, одноразовый. Пароль ≥ 8 символов.
  - `python -m app.cli create-org-admin --org "<name>"` → создаёт организацию и печатает ссылку-приглашение роли admin.
  - `create_app(settings: Settings|None = None) -> FastAPI`; тестовая фикстура `client` (TestClient, pdf_workers=0) и `login_as(role) -> TestClient`.

- [ ] **Step 1: Write the failing tests**

```python
def test_invite_accept_login_me(client, admin_client):
    url = admin_client.post("/invites", json={"role": "user"}).json()["url"]
    token = url.rsplit("/", 1)[1]
    assert client.post(f"/invites/{token}/accept", json={"email": "A@x.uz", "password": "secret123"}).status_code == 204
    assert client.get("/auth/me").json()["email"] == "a@x.uz"

def test_invite_single_use(...):      # второй accept того же токена → 410
def test_invite_expired(...):         # expires_at в прошлом → 410
def test_user_cannot_invite(user_client): assert user_client.post("/invites", json={"role": "user"}).status_code == 403
def test_login_wrong_password_401(...)
def test_me_without_session_401(client)
def test_short_password_422(...)
```

- [ ] **Step 2: Run** `pytest tests/test_auth.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(auth): вход, приглашения, CLI создания админа"`

---

### Task 7: Документы — загрузка, список, удаление, страницы

**Files:**
- Create: `backend/app/api/documents.py` (часть 1)
- Test: `backend/tests/test_documents.py`

**Interfaces:**
- Consumes: `PdfWorkers`, `task_inspect/task_layout/task_render`, `Storage`, `current_user`.
- Produces:
  - `get_owned_document(doc_id, user, db) -> Document` — 404, если нет или чужой; обновляет `last_opened_at`.
  - `active_ops(db, doc) -> list[tuple[int, dict]]`.
  - `local_original(doc, storage, settings) -> Path` — копия оригинала в `work_dir/<id>.pdf`, скачивается при отсутствии.
  - `POST /documents` (multipart `file`, поле `password` опционально) → 201 `{id, filename, page_count, page_kinds, revision}`. Ошибки: 413 `{code:"too_large"}` (размер > `org.max_file_mb` проверяется по потоку, не после чтения всего файла), 422 `{code: "broken"|"needs_password"|"wrong_password"|"too_many_pages"}`. Оригиналом сохраняется `clean_bytes` под ключом `docs/<id>/original.pdf`.
  - `GET /documents` → свои, новые первыми: `[{id, filename, page_count, created_at, last_opened_at}]`.
  - `GET /documents/{id}` → `{id, filename, page_count, page_kinds, revision, can_undo, can_redo}`.
  - `DELETE /documents/{id}` → 204 (объекты хранилища, операции, строка, локальная копия).
  - `GET /documents/{id}/pages/{n}/layout` → `PageLayout` JSON; 404 на `n` вне диапазона.
  - `GET /documents/{id}/pages/{n}/image?scale=&v=` → `image/webp`, `Cache-Control: private, max-age=86400`, когда `v == revision`, иначе `no-store`.

- [ ] **Step 1: Write the failing tests**

```python
def test_upload_and_get(user_client):
    r = user_client.post("/documents", files={"file": ("c.pdf", contract_pdf(), "application/pdf")})
    assert r.status_code == 201 and r.json()["page_kinds"] == ["text"]

def test_upload_scan_marked(user_client):  # ocr_scan_pdf() → page_kinds == ["scan"]
def test_upload_too_large(user_client, org): # org.max_file_mb=0 → 413 code too_large
def test_upload_encrypted_flow(user_client): # без пароля 422 needs_password; с "1234" → 201
def test_layout_and_image(user_client):     # layout содержит "Договор № 15"; image начинается с b"RIFF"
def test_page_out_of_range_404(user_client)
def test_delete_removes_storage(user_client, storage)
```

- [ ] **Step 2: Run** `pytest tests/test_documents.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(api): загрузка документов и страницы"`

---

### Task 8: Правки, отмена/повтор, скачивание

**Files:**
- Modify: `backend/app/api/documents.py` (часть 2)
- Test: `backend/tests/test_edits_api.py`

**Interfaces:**
- Consumes: `get_owned_document`, `active_ops`, `task_apply`, `task_export`, `SpanEdit.from_span`.
- Produces:
  - `POST /documents/{id}/edits {page: int, span: SpanInfo-JSON (как из layout), new_text: str}` → 200 `{revision, font_replaced, scale}`; 422 `{code: "no_room"|"rotated"|"not_text_page"}`; `new_text` ≤ 1000 символов. При успехе: удаляются все `undone` операции документа, добавляется новая с `seq = max+1`, `revision += 1` — в одной транзакции, под блокировкой строки документа (`with_for_update`).
  - `POST /documents/{id}/undo` / `redo` → `{revision, can_undo, can_redo}`; 409 `{code:"nothing_to_undo"|"nothing_to_redo"}`.
  - `GET /documents/{id}/download` → `application/pdf`, `Content-Disposition: attachment; filename*=UTF-8''<имя>-edited.pdf` (имя кодируется, без вставки сырого filename в заголовок).

- [ ] **Step 1: Write the failing tests**

```python
def test_edit_then_download_contains_new_text(user_client, doc_id):
    span = span_by_text(user_client, doc_id, 0, "от 01.03.2026")
    r = user_client.post(f"/documents/{doc_id}/edits", json={"page": 0, "span": span, "new_text": "от 05.03.2026"})
    assert r.status_code == 200 and r.json()["revision"] == 1
    assert "от 05.03.2026" in open_pdf(user_client.get(f"/documents/{doc_id}/download").content)[0].get_text()

def test_undo_then_new_edit_drops_redo(user_client, doc_id):   # Review Focus 4
    # правки A, B → undo → правка C
    # can_redo == False; redo → 409; download содержит A и C, не содержит B;
    # get_text() скачанного == get_text() по layout всех спанов страницы
def test_no_room_returns_422_and_keeps_revision(...)
def test_edit_on_scan_page_422(...)

@pytest.mark.parametrize("method,path", [
    ("get", "/documents/{id}"), ("delete", "/documents/{id}"),
    ("get", "/documents/{id}/pages/0/layout"), ("get", "/documents/{id}/pages/0/image"),
    ("post", "/documents/{id}/edits"), ("post", "/documents/{id}/undo"),
    ("post", "/documents/{id}/redo"), ("get", "/documents/{id}/download"),
])
def test_foreign_document_404(other_user_client, doc_id, method, path):   # Review Focus 5
    assert getattr(other_user_client, method)(path.format(id=doc_id)).status_code == 404
```

- [ ] **Step 2: Run** `pytest tests/test_edits_api.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest -v` (весь набор) — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(api): правки, отмена/повтор, скачивание"`

---

### Task 9: ~~Чистка по сроку~~ ОТМЕНЕНО владельцем — вместо неё только троттлинг записи `last_opened_at`

**Files:**
- Create: `backend/app/cleanup.py`; Modify: `backend/app/main.py` (lifespan запускает цикл раз в час)
- Test: `backend/tests/test_cleanup.py`

**Interfaces:**
- Produces: `purge_expired(db, storage, settings, now: datetime) -> int` — удаляет документы с `last_opened_at < now - doc_ttl_hours` (хранилище, операции, строка, локальная копия), возвращает число удалённых.

- [ ] **Step 1: Write the failing test** — два документа: открытый 25 ч назад и 1 ч назад → `purge_expired(...) == 1`, остался свежий, объект старого в хранилище отсутствует.
- [ ] **Step 2: Run** `pytest tests/test_cleanup.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "feat: удаление документов через 24 часа"`

---

### Task 10: Фронт — каркас, вход, приглашение, список и загрузка

**Files:**
- Create: `frontend/` (`npx create-next-app@15 --ts --tailwind --app --src-dir`), `next.config.ts` (rewrites `/api/:path*` → `${BACKEND_URL}/:path*`), `src/strings.ts`, `src/lib/api.ts`, `src/app/login/page.tsx`, `src/app/invite/[token]/page.tsx`, `src/app/page.tsx`, `src/app/admin/page.tsx`, `src/middleware.ts` (нет cookie `session` → `/login`, кроме `/login` и `/invite/*`)
- Test: `frontend/tests/api.test.ts`

**Interfaces:**
- Consumes: эндпоинты Tasks 6–8.
- Produces (`src/lib/api.ts`): типы `SpanInfo`, `PageLayout`, `DocumentInfo`, `EditResult` — поля 1:1 с бэкендом (snake_case сохраняется); `class ApiError { status: number; code?: string }`; функции `login`, `logout`, `me`, `acceptInvite`, `createInvite`, `listDocuments`, `uploadDocument(file, password?)`, `getDocument`, `deleteDocument`, `getLayout(id, page)`, `pageImageUrl(id, page, scale, revision)`, `applyEdit(id, page, span, newText)`, `undo`, `redo`, `downloadUrl(id)`.
- `strings.ts`: все тексты, включая сообщения по кодам ошибок: `too_large`, `broken`, `needs_password` (показать поле пароля и повторить), `wrong_password`, `too_many_pages`, `no_room` («Текст не помещается в строку. Сократите его.»), `rotated`, `not_text_page`, `scan` («Это скан — правка недоступна»), `font_replaced` («Шрифт заменён на похожий»), `unreadable` («Текст не читается — наберите фрагмент заново»).

- [ ] **Step 1: Write the failing test** — `api.test.ts` с замоканным `fetch`: `uploadDocument` при ответе 422 `{code:"needs_password"}` бросает `ApiError` с `code === "needs_password"`; `pageImageUrl("x", 2, 1.5, 7) === "/api/documents/x/pages/2/image?scale=1.5&v=7"`.
- [ ] **Step 2: Run** `cd frontend && npx vitest run` — Expected: FAIL.
- [ ] **Step 3: Implement** api-клиент и страницы. Загрузка — кнопка + перетаскивание файла на список; после загрузки — переход на `/d/<id>`. `/admin` виден только `role === "admin"`: кнопка «Создать приглашение» + ссылка для копирования.
- [ ] **Step 4: Run** `npx vitest run && npx tsc --noEmit && npm run lint` — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(frontend): вход, приглашения, список и загрузка"`

---

### Task 11: Фронт — редактор

**Files:**
- Create: `src/lib/geometry.ts`, `src/app/d/[id]/page.tsx`, `src/components/editor/{PageView,SpanOverlay,SpanInput,Toolbar}.tsx`
- Test: `frontend/tests/geometry.test.ts`

**Interfaces:**
- Consumes: `api.ts` (Task 10).
- Produces (`geometry.ts`): `pdfRectToScreen(bbox: [number,number,number,number], pageWidth: number, displayWidth: number) -> {left, top, width, height}`; `displayFontSize(size: number, pageWidth: number, displayWidth: number) -> number`.
- Поведение:
  - Страницы — столбцом; `PageView` грузит layout и картинку, только когда страница рядом с экраном (IntersectionObserver, `rootMargin: "100% 0px"`); до загрузки — заглушка нужного соотношения сторон (из layout первой страницы), чтобы не было скачков.
  - Масштаб картинки = `displayWidth / pageWidth × devicePixelRatio`, округлённый до 0.25.
  - `SpanOverlay` — прозрачные рамки по `spans`, подсветка при наведении; нечитаемые — пунктир с подсказкой `unreadable`; страница `scan` — плашка `scan`, рамок нет; фрагменты с `horizontal=false` не кликаются.
  - Клик → `SpanInput` поверх фрагмента (тот же размер шрифта на экране, белый фон), Enter — применить, Esc — отмена; во время запроса поле заблокировано; при 422 — текст ошибки под полем, поле не закрывается.
  - После успеха — перезагрузить layout и картинку этой страницы с новым `revision`; при `font_replaced` — тост `font_replaced`.
  - `Toolbar` (липкий сверху): имя файла, «Отменить» / «Повторить» (Ctrl+Z / Ctrl+Shift+Z, неактивны по `can_undo/can_redo`), масштаб 100/150/200 %, «Скачать».

- [ ] **Step 1: Write the failing test**

```ts
test("pdfRectToScreen scales", () => {
  expect(pdfRectToScreen([100, 50, 300, 70], 600, 900)).toEqual({ left: 150, top: 75, width: 300, height: 30 });
});
test("displayFontSize scales", () => expect(displayFontSize(12, 600, 900)).toBe(18));
```

- [ ] **Step 2: Run** `npx vitest run tests/geometry.test.ts` — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npx vitest run && npx tsc --noEmit && npm run build` — Expected: PASS; в таблице `next build` first-load JS у `/d/[id]` ≤ 120 kB.
- [ ] **Step 5: Commit** `git commit -m "feat(frontend): редактор с точечной правкой"`

---

### Task 12: Сквозной тест, Docker, выкладка

**Files:**
- Create: `frontend/e2e/edit.spec.ts`, `frontend/playwright.config.ts`, `Dockerfile.backend` (python:3.12-slim, `fonts/` внутрь образа, `alembic upgrade head` при старте), `Dockerfile.frontend`, `README.md` (запуск локально, переменные окружения, создание админа)
- Test: `frontend/e2e/edit.spec.ts`

**Interfaces:**
- Consumes: всё выше.

- [ ] **Step 1: Write the e2e test** — поднятые бэкенд (docker-compose postgres + uvicorn) и фронт; сид через `app.cli` создаёт админа с известным паролем (флаг `--password` только при `ENV=test`). Сценарий: вход → загрузка `contract.pdf` (сохраняется генератором из Task 2 в `e2e/fixtures/`) → клик по «от 01.03.2026» → ввод «от 02.03.2026» + Enter → дождаться новой картинки → «Скачать» → в скачанном файле (`pdf-parse` или вызов бэкенд-скрипта) есть «от 02.03.2026». Второй шаг: Ctrl+Z → после скачивания снова «от 01.03.2026».
- [ ] **Step 2: Run** `npx playwright test` — Expected: PASS.
- [ ] **Step 3: Собрать оба образа** `docker build -f Dockerfile.backend .` и `-f Dockerfile.frontend .` — Expected: успешная сборка.
- [ ] **Step 4: Выкладка — только после подтверждения владельца** (нужны его аккаунты): проект Railway `pdf-editor` с сервисами `api`, `web`, `db` (Postgres); закрытый бакет R2 `pdf-editor-files` (без lifecycle-правила); переменные `DATABASE_URL`, `SECRET_KEY`, `STORAGE=r2`, `R2_*`, `BACKEND_URL` (внутренний адрес `api`), `PDF_WORKERS=2`. Затем `railway ssh` → `python -m app.cli create-org-admin --org "<офис>"` → ссылка владельцу.
- [ ] **Step 5: Commit** `git commit -m "chore: e2e, Docker, инструкция выкладки"`

---

## Дальше (не в этом плане)

Веха 2 — абзацный режим (`pdf/paragraph.py`, кнопка «Редактировать абзац») — отдельный план после того, как веха 1 проверена на офисных документах.
