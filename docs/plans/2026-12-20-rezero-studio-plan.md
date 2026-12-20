# Re:Zero Studio Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build `rezero-studio/`, a self-hosted web translation and editorial studio for the `rezeroturkce.com` team powered by the existing `ReZero_APKv3` Syosetu + Gemini + Glossary Python engine.

**Architecture:** A single-service Python FastAPI backend (`backend/`) serving both REST/SSE APIs and the compiled React+TypeScript+Tailwind SPA (`frontend/dist`), backed by SQLite (WAL mode) and local `data/uploads/`. All code, seeds, and runtime state stay strictly inside `rezero-studio/` with zero modifications to `ReZero_APKv3`.

**Tech Stack:** Python 3.11+, FastAPI, Uvicorn, SQLAlchemy 2.x (SQLite WAL), Pydantic v2, Cryptography (Fernet), Passlib/Argon2 or Bcrypt, PyJWT, HTTPX; React 19, TypeScript, Vite, Tailwind CSS; Docker + Docker Compose.

**Spec:** `rezero-studio/docs/specs/2026-12-20-rezero-studio-design.md`

## Global Constraints

- All files live under `rezero-studio/`; never modify existing `ReZero_APKv3` source files, tests, or git config.
- Do not push to GitHub or initialize remote tracking in `ReZero_APKv3`.
- Four matte character themes copied verbatim from `EMTTheme.kt`: `Emilia` (`#15141B`/`#1E1C26`/`#A698D9`), `Rem` (`#14181F`/`#1C222C`/`#7FAFD4`), `Beatrice` (`#EFEAE0`/`#E5DFD3`/`#8C5A2B`), `Subaru` (`#171619`/`#201E23`/`#D99866`).
- Chapter keys are strings supporting non-integers (`"0"`, `"11.5"`, `"75B"`).
- Approving a speaker suggestion updates ONLY that single block — never bulk-approves other blocks with the same character.
- Seed glossary filters `ReZero_APKv3/glossary.json` to Japanese keys only (~1,447 terms).
- API keys and WordPress Application Passwords are Fernet-encrypted at rest and never returned in plaintext by any endpoint.
- WordPress integration creates/updates `status="draft"` only (never publishes directly) and enforces HTTPS-only configured URL.

## Review Focus

- **Raw HTML / XSS inside `translated_tr` or `image_credit_url`:** Editor text containing `<script>` or `javascript:` URLs must be escaped/rejected so `gutenberg.py` and the reader preview never emit unsafe HTML. (Pinned in Task 6 tests.)
- **Concurrent edits on the same block:** Two editors saving the same `chapter_block` with stale `version` must return HTTP `409 Conflict` with current server content instead of silently overwriting. (Pinned in Task 4 tests.)
- **Same character speaking multiple times in one chapter:** Approving block #10 for `"Subaru"` must leave block #14 (`"Subaru"`) in `speaker_status="pending"` with empty `speaker_name`. (Pinned in Task 5 tests.)
- **Malformed/partial Gemini JSON during speaker tagging:** Truncated or markdown-fenced JSON from Gemini must degrade cleanly without crashing or corrupting already-translated blocks. (Pinned in Task 5 tests.)
- **Standalone Gutenberg export with locally uploaded images:** Exporting HTML without WP push must never emit private `/api/uploads/...` URLs; it must emit an explicit placeholder and return a non-empty `local_images_warning` list. (Pinned in Task 6 tests.)

---

### Task 1: Backend Foundation, SQLite WAL Models, Security & JP Glossary Seed

**Files:**
- Create: `rezero-studio/backend/requirements.txt`
- Create: `rezero-studio/backend/app/__init__.py`
- Create: `rezero-studio/backend/app/config.py`
- Create: `rezero-studio/backend/app/db.py`
- Create: `rezero-studio/backend/app/models.py`
- Create: `rezero-studio/backend/app/security.py`
- Create: `rezero-studio/backend/app/seeds/seed_loader.py`
- Copy Seed: `ReZero_APKv3/glossary.json` → `rezero-studio/backend/seeds/glossary.json`
- Copy Seed: `ReZero_APKv3/character_voices.json` → `rezero-studio/backend/seeds/character_voices.json`
- Test: `rezero-studio/backend/tests/test_db_and_security.py`

**Interfaces:**
- Produces: `Settings` (`get_settings()`), `Base`, `init_db(db_url: str)`, `get_db()` generator, ORM models (`User`, `Invite`, `ApiKey`, `ModelConfig`, `Chapter`, `ChapterBlock`, `BlockRevision`, `GlossaryTerm`, `AppSetting`), `hash_password(plain: str) -> str`, `verify_password(plain: str, hashed: str) -> bool`, `encrypt_secret(plain: str) -> str`, `decrypt_secret(token: str) -> str`, `mask_secret(plain: str) -> str`, `create_access_token(user_id: int, role: str) -> str`, `decode_access_token(token: str) -> dict`, `seed_initial_data(session: Session) -> dict`.

- [ ] **Step 1: Create Python venv inside `rezero-studio/backend/.venv` and install dependencies from `requirements.txt`**
  - Core packages: `fastapi`, `uvicorn[standard]`, `sqlalchemy`, `pydantic`, `cryptography`, `pyjwt`, `bcrypt`, `httpx`, `python-multipart`, `beautifulsoup4`, `pytest`.
- [ ] **Step 2: Write failing tests in `rezero-studio/backend/tests/test_db_and_security.py`**
  - `test_sqlite_wal_mode_enabled`: verifies `PRAGMA journal_mode` is `wal` and foreign keys are `ON`.
  - `test_password_hash_and_verify`: verifies bcrypt round-trip and rejection of wrong password.
  - `test_fernet_secret_roundtrip_and_mask`: verifies `encrypt_secret`/`decrypt_secret` and `mask_secret("AIzaSy1234567890abcd") == "AIza...abcd"`.
  - `test_seed_loads_japanese_glossary_terms_only`: runs `seed_initial_data(db)` against `seeds/glossary.json`; asserts seeded count is between `1400` and `1500` (all containing CJK/kana characters, zero pure-ASCII English keys), `status == "unverified"`, and idempotent on second call; also asserts default `model_configs` rows are seeded.
- [ ] **Step 3: Run pytest to verify tests fail**
  - Run: `rezero-studio/backend/.venv/bin/pytest rezero-studio/backend/tests/test_db_and_security.py -v`
- [ ] **Step 4: Implement `config.py`, `db.py`, `models.py`, `security.py`, and `seeds/seed_loader.py`**
  - `config.py` auto-generates `data/.secret_key` (mode `0600`) if `APP_SECRET_KEY` env var is unset.
  - `models.py` defines all 9 tables from Spec §5 with indexes on `(chapter_id, position)` and `jp_term`.
  - `seed_loader.py` filters `glossary.json` via CJK/Hiragana/Katakana regex `[\u3040-\u30ff\u3400-\u9fff]` and inserts idempotently.
- [ ] **Step 5: Run pytest and verify all pass**
  - Run: `rezero-studio/backend/.venv/bin/pytest rezero-studio/backend/tests/test_db_and_security.py -v` — Expected: PASS.

---

### Task 2: Auth, Bootstrap Setup, Role Matrix, Invites & Hybrid API Keys

**Files:**
- Create: `rezero-studio/backend/app/schemas.py`
- Create: `rezero-studio/backend/app/deps.py`
- Create: `rezero-studio/backend/app/routers/auth.py`
- Create: `rezero-studio/backend/app/routers/users.py`
- Create: `rezero-studio/backend/app/routers/api_keys.py`
- Create: `rezero-studio/backend/app/main.py`
- Test: `rezero-studio/backend/tests/test_auth_and_keys.py`

**Interfaces:**
- Consumes: Task 1 ORM models, `get_db`, `security.*`.
- Produces: `app` (FastAPI instance), `get_current_user`, `require_roles(*roles)`, `resolve_api_keys_for_user(db: Session, user: User, mode: str = "auto") -> list[str]` (returns decrypted keys ordered by hybrid preference: personal first when enabled, then active shared pool), endpoints `/api/auth/*`, `/api/users/*`, `/api/api-keys/*`, `/api/models/*`.

- [ ] **Step 1: Write failing tests in `rezero-studio/backend/tests/test_auth_and_keys.py`**
  - `test_bootstrap_setup_once_only`: `/api/auth/status` returns `needs_setup=True`; `POST /api/auth/setup` creates first Admin and sets HttpOnly cookie; second `POST /api/auth/setup` returns `403`.
  - `test_invite_registration_and_role_permissions`: Admin creates invite for `translator`; invitee registers via `/api/auth/register-invite`; same invite token fails on reuse (`400`); translator gets `403` on `GET /api/users` and `POST /api/api-keys` with `scope="shared"`, succeeds on `scope="personal"`.
  - `test_api_keys_never_return_plaintext`: Admin adds shared key, translator adds personal key; `GET /api/api-keys` never contains plaintext key string, only `key_masked`; `resolve_api_keys_for_user` returns `[personal, shared]` when `use_personal_keys_first=True` and `[shared]` when `mode="shared"`.
- [ ] **Step 2: Run pytest to verify failure**
- [ ] **Step 3: Implement `schemas.py`, `deps.py`, `routers/auth.py`, `routers/users.py`, `routers/api_keys.py`, and `main.py`**
  - Enforce CSRF header (`X-Requested-With: XMLHttpRequest` or same-origin check) on cookie-authenticated mutations (configurable/test-friendly via standard header).
  - Never expose `encrypted_key` or plaintext in responses.
- [ ] **Step 4: Run pytest and verify PASS**

---

### Task 3: Python Translation Engine Port, Syosetu Scraping & Background SSE Jobs

**Files:**
- Copy & adapt from `ReZero_APKv3/src/` into `rezero-studio/backend/app/engine/`:
  - `scraper.py`, `translator.py`, `glossary.py`, `character_voices.py`, `translation_qa.py`, `gemini_client.py`, `api_manager.py`, `tls.py`, `http_pool.py`
- Create: `rezero-studio/backend/app/services/glossary_matcher.py`
- Create: `rezero-studio/backend/app/services/translation_job.py`
- Create: `rezero-studio/backend/app/routers/chapters.py`
- Test: `rezero-studio/backend/tests/test_translation_pipeline.py`

**Interfaces:**
- Consumes: Task 1–2 models, `resolve_api_keys_for_user`, `require_roles`.
- Produces: `find_glossary_matches(jp_text: str, tr_text: str, terms: list[GlossaryTerm]) -> list[dict]`, `TranslationJobManager` (start/cancel/resume/subscribe SSE), endpoints `GET/POST /api/chapters`, `GET /api/chapters/{id}`, `PATCH /api/chapters/{id}`, `DELETE /api/chapters/{id}`, `POST /api/chapters/fetch-syosetu`, `GET /api/syosetu/toc`, `POST /api/chapters/{id}/translate`, `POST /api/chapters/{id}/cancel`, `GET /api/chapters/{id}/events` (SSE).

- [ ] **Step 1: Write failing tests in `rezero-studio/backend/tests/test_translation_pipeline.py`**
  - `test_create_chapter_from_manual_jp_and_translate_with_glossary_matches`: Creates chapter (`chapter_key="11.5"`), mocks Gemini response, runs translation job; asserts `ChapterBlock` rows created in order, `status == "translated"`, and `glossary_matches_json` records matched JP→TR term IDs for each paragraph.
  - `test_cancel_and_resume_skips_completed_paragraphs`: Simulates cancellation mid-chapter; verifies completed paragraphs stay saved in DB and resume only translates remaining empty blocks.
  - `test_chapter_status_permissions`: Translator cannot set status to `"ready"` (`403`); Editor and Admin can (`200`).
- [ ] **Step 2: Run pytest to verify failure**
- [ ] **Step 3: Port engine modules into `backend/app/engine/` (keeping zero imports from parent `ReZero_APKv3`), implement `glossary_matcher.py`, `translation_job.py`, and `routers/chapters.py`**
  - `SyosetuScraper` fetches TOC and chapter HTML; manual JP paste splits paragraphs and detects `△▼△▼△▼△` / `※` scene breaks cleanly.
  - Dialogue detection marks `is_dialogue=True` when `source_jp` starts with `「`/`『` or `translated_tr` starts with `“`/`"`.
- [ ] **Step 4: Run pytest and verify PASS**

---

### Task 4: Block Editor, Revision Diff, Optimistic Lock, Image Upload & Glossary Management

**Files:**
- Create: `rezero-studio/backend/app/routers/editor.py`
- Create: `rezero-studio/backend/app/routers/glossary.py`
- Test: `rezero-studio/backend/tests/test_editor_and_glossary.py`

**Interfaces:**
- Consumes: Task 1–3 models and deps.
- Produces:
  - Editor endpoints: `GET /api/chapters/{id}/blocks`, `PATCH /api/blocks/{id}` (requires `version`, logs `BlockRevision`), `POST /api/chapters/{id}/blocks` (insert `paragraph | scene_break | image | translator_note` at `after_block_id`), `DELETE /api/blocks/{id}`, `POST /api/chapters/{id}/lock`, `GET /api/chapters/{id}/revisions`, `POST /api/revisions/{id}/restore`, `POST /api/chapters/{id}/uploads`, `GET /api/uploads/{filename}` (auth-protected).
  - Glossary endpoints: `GET /api/glossary` (search, status/category filter, pagination), `POST /api/glossary`, `PATCH /api/glossary/{id}` (with optional `apply_to_chapter_id`), `POST /api/glossary/{id}/verify`, `DELETE /api/glossary/{id}` (Admin only), `GET /api/glossary/export`, `POST /api/glossary/import` (Admin only).

- [ ] **Step 1: Write failing tests in `rezero-studio/backend/tests/test_editor_and_glossary.py`**
  - `test_block_edit_creates_revision_and_enforces_optimistic_version`: Editing block increments `version`, writes `BlockRevision(old_text, new_text, user_id)`; stale `version` returns `409 Conflict` with current server block.
  - `test_restore_revision_reverts_text`: `POST /api/revisions/{id}/restore` restores prior text and logs a `restore` revision.
  - `test_insert_image_scene_break_and_note_blocks`: Inserts `image`, `scene_break`, and `translator_note` between paragraphs and verifies ordering.
  - `test_image_upload_validates_mime_and_size`: Accepts valid PNG/WEBP/JPG, rejects `.svg`/`.exe` with `400`, serves file only to authenticated users.
  - `test_glossary_verify_edit_and_apply_to_chapter`: Verifying changes status to `verified`; editing with `apply_to_chapter_id` updates both `glossary_terms` and matching text in that chapter's blocks (logging revisions); translator cannot `DELETE` (`403`).
- [ ] **Step 2: Run pytest to verify failure**
- [ ] **Step 3: Implement `routers/editor.py` and `routers/glossary.py` and register in `main.py`**
- [ ] **Step 4: Run pytest and verify PASS**

---

### Task 5: AI Speaker Tagger & Per-Dialogue Individual Approval

**Files:**
- Create: `rezero-studio/backend/app/services/speaker_tagger.py`
- Modify: `rezero-studio/backend/app/routers/editor.py` (add speaker endpoints)
- Test: `rezero-studio/backend/tests/test_speaker_tagger.py`

**Interfaces:**
- Consumes: Task 1–4 models, `resolve_api_keys_for_user`, `engine/gemini_client.py`.
- Produces: `suggest_speakers_for_chapter(db: Session, chapter_id: int, api_keys: list[str], models: list[str]) -> dict`, endpoints `POST /api/chapters/{id}/suggest-speakers`, `POST /api/blocks/{id}/speaker` (`action: "approve" | "change" | "reject"`, optional `speaker_name`).

- [ ] **Step 1: Write failing tests in `rezero-studio/backend/tests/test_speaker_tagger.py`**
  - `test_suggest_speakers_populates_pending_suggestions_only`: Mocks Gemini returning suggestions for two Subaru dialogue blocks and one `???` block; asserts `speaker_status == "pending"` and `speaker_name == ""` (never auto-applies).
  - `test_approving_one_subaru_does_not_approve_other_subaru`: Calls `POST /api/blocks/{b1}/speaker` with `{"action": "approve"}`; asserts `b1.speaker_name == "Subaru"` and `b1.speaker_status == "approved"`, while `b2.speaker_name == ""` and `b2.speaker_status == "pending"`. Also asserts `BlockRevision` logged.
  - `test_change_and_reject_speaker`: Verifies `change` sets custom speaker (`"???"` or `"Emilia"`) and `reject` clears `speaker_name` and sets `speaker_status == "rejected"`.
  - `test_malformed_gemini_json_degrades_gracefully`: Mocks truncated/fenced JSON from Gemini; verifies no crash, valid items parsed, invalid ones skipped safely.
- [ ] **Step 2: Run pytest to verify failure**
- [ ] **Step 3: Implement `speaker_tagger.py` and speaker endpoints in `routers/editor.py`**
- [ ] **Step 4: Run pytest and verify PASS**

---

### Task 6: `rezeroturkce.com` Gutenberg HTML Exporter & Optional WordPress REST Draft Push

**Files:**
- Create: `rezero-studio/backend/app/services/gutenberg.py`
- Create: `rezero-studio/backend/app/services/wordpress.py`
- Create: `rezero-studio/backend/app/routers/publish.py`
- Test: `rezero-studio/backend/tests/test_gutenberg_and_wp.py`

**Interfaces:**
- Consumes: Task 1–5 models, `encrypt_secret`/`decrypt_secret`, `require_roles`.
- Produces: `render_gutenberg_html(chapter: Chapter, blocks: list[ChapterBlock], *, media_url_map: dict[int, tuple[str, int]] | None = None) -> dict` (returns `{"html": str, "local_images_warning": list[dict]}`), `WordPressClient.push_draft(...)`, endpoints `GET /api/chapters/{id}/export/gutenberg`, `GET /api/chapters/{id}/export/images.zip`, `POST /api/chapters/{id}/publish/wordpress`, `GET/PUT /api/settings/wordpress` (Admin only).

- [ ] **Step 1: Write failing tests in `rezero-studio/backend/tests/test_gutenberg_and_wp.py`**
  - `test_gutenberg_renders_all_rezeroturkce_formats`: Verifies:
    - Approved speaker paragraph → `<!-- wp:paragraph -->\n<p><strong>Subaru:</strong> “Merhaba.”</p>\n<!-- /wp:paragraph -->`
    - Light markdown (`**Natsumi:** “EMT!”`, `*zonbi*`, `__altı__`) → `<strong>`, `<em>`, `<u>`
    - Scene break → `<!-- wp:paragraph {"align":"center"} -->\n<p class="has-text-align-center">△▼△▼△▼△</p>\n<!-- /wp:paragraph -->`
    - External image + credit → `wp:image` + `aligncenter size-large` + `<figcaption class="wp-element-caption"><a href="...">Görsel Sahibi</a></figcaption>`
    - Inline `Ç.N.` → `<p><em>(<strong>Ç.N:</strong> ...)</em></p>` and footer note → `<p># ...</p>`
  - `test_gutenberg_escapes_xss_and_blocks_javascript_urls`: `<script>alert(1)</script>` is HTML-escaped; `javascript:` credit URL is stripped.
  - `test_local_image_export_emits_placeholder_and_warning`: Locally uploaded image without WP push produces placeholder `src="YUKLENECEK_GORSEL_..."` and non-empty `local_images_warning`.
  - `test_wordpress_push_uploads_media_and_creates_draft_only`: Mocks `httpx` WP endpoints; verifies media upload, `status="draft"` payload, `wp_post_id` persistence, update on second push, and rejection of non-HTTPS WP URL (`400`).
- [ ] **Step 2: Run pytest to verify failure**
- [ ] **Step 3: Implement `gutenberg.py`, `wordpress.py`, and `routers/publish.py`**
- [ ] **Step 4: Run pytest and verify PASS**

---

### Task 7: React + TypeScript + Tailwind Matte Frontend (4 Themes & 5 Screens)

**Files:**
- Create: `rezero-studio/frontend/package.json`, `vite.config.ts`, `tsconfig.json`, `index.html`, `src/main.tsx`, `src/index.css`
- Create: `rezero-studio/frontend/src/theme/themes.ts` (Emilia, Rem, Beatrice, Subaru palettes from `EMTTheme.kt`)
- Create: `rezero-studio/frontend/src/api/client.ts` (typed REST + SSE helpers)
- Create: `rezero-studio/frontend/src/context/AuthContext.tsx`
- Create: `rezero-studio/frontend/src/components/Layout.tsx` (clean desktop sidebar + mobile bottom nav, theme switcher)
- Create: `rezero-studio/frontend/src/pages/AuthPage.tsx` (Bootstrap Setup, Login, Invite Registration)
- Create: `rezero-studio/frontend/src/pages/ChaptersPage.tsx` (Dashboard with status filters, speaker progress, last editor)
- Create: `rezero-studio/frontend/src/pages/TranslatePage.tsx` (Syosetu URL / TOC picker / Manual JP + live SSE progress & log)
- Create: `rezero-studio/frontend/src/pages/EditorPage.tsx` (Paragraph block editor, JP toggle, clickable matte glossary highlights + popover, per-dialogue speaker approval bar, `+ Görsel / Sahne Ayırıcı / Ç.N.`, Revision Diff drawer, Gutenberg/WP Export modal)
- Create: `rezero-studio/frontend/src/pages/GlossaryPage.tsx` (1,447+ JP terms search, filter, quick verify/edit, JSON export/import)
- Create: `rezero-studio/frontend/src/pages/SettingsPage.tsx` (Theme, personal API key, Admin shared keys + models + team invites + WordPress config)
- Modify: `rezero-studio/backend/app/main.py` (serve `frontend/dist` static files & SPA fallback)

**Interfaces:**
- Consumes: All `/api/*` endpoints from Tasks 2–6.
- Produces: Compiled `rezero-studio/frontend/dist/` served cleanly by FastAPI on a single port.

- [ ] **Step 1: Scaffold Vite + React + TypeScript + Tailwind project in `rezero-studio/frontend/`**
- [ ] **Step 2: Implement matte theme tokens (`themes.ts`), API client (`client.ts`), Auth context, and responsive `Layout.tsx`**
- [ ] **Step 3: Implement `AuthPage`, `ChaptersPage`, `TranslatePage`, `GlossaryPage`, and `SettingsPage`**
- [ ] **Step 4: Implement `EditorPage` with all core editorial components**
  - `GlossaryHighlightText`: renders light markdown + clickable matte underlines for `glossary_matches` opening inline popover (`JP → TR`, Verify, Edit & Apply).
  - `SpeakerSuggestionBar`: per-dialogue `Onayla ✓` / `Değiştir` / `Reddet ✕` (never bulk-approves).
  - `InsertBlockBar`: between-block `+ Görsel`, `+ Sahne Ayırıcı`, `+ Ç.N.`.
  - `RevisionDrawer`: chronological word-level diff & restore button.
  - `ExportModal`: Gutenberg HTML copy/download, `rezeroturkce.com`-style dark preview, local image warning + zip download, optional WP Draft push button.
- [ ] **Step 5: Build frontend and wire SPA static serving in `backend/app/main.py`**
  - Run: `cd rezero-studio/frontend && npm run build` — Expected: `0` TypeScript errors, `dist/` built cleanly.

---

### Task 8: Self-Host Docker Compose, Configuration, Documentation & End-to-End Verification

**Files:**
- Create: `rezero-studio/Dockerfile` (multi-stage: `node:22-alpine` frontend build → `python:3.12-slim` runtime)
- Create: `rezero-studio/docker-compose.yml`
- Create: `rezero-studio/.env.example`
- Create: `rezero-studio/.gitignore`
- Create: `rezero-studio/README.md` (Turkish self-host, team roles, and WordPress setup guide)

**Interfaces:**
- Consumes: Completed `backend/` and `frontend/`.
- Produces: Ready-to-run self-hosted package inside `rezero-studio/`.

- [ ] **Step 1: Write `Dockerfile`, `docker-compose.yml`, `.env.example`, `.gitignore`, and `README.md`**
- [ ] **Step 2: Run full backend test suite**
  - Run: `rezero-studio/backend/.venv/bin/pytest rezero-studio/backend/tests -v` — Expected: all tests PASS, 0 failures.
- [ ] **Step 3: Run frontend production build & live local server smoke test**
  - Start FastAPI via uvicorn on a test port, verify `/` serves SPA HTML, `/api/auth/status` returns JSON, and verify `git status` in `ReZero_APKv3` shows zero modifications to existing project files.
