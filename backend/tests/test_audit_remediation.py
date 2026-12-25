from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import threading
from pathlib import Path

import httpx
import pytest
from sqlalchemy import event

from app.db import SessionLocal, get_engine, init_db
from app.engine import syosetu
from app.models import Chapter, ChapterBlock, GlossaryTerm, User
from app.services import glossary_matcher, translation_job, wordpress
from app.services.glossary_matcher import (
    find_glossary_matches,
    get_cached_glossary_terms,
    invalidate_glossary_cache,
)


def _setup_admin(client):
    r = client.post(
        "/api/auth/setup",
        json={"username": "admin", "display_name": "Admin", "password": "StrongPassword1!"},
    )
    assert r.status_code == 200
    return r.json()["user"]


# ---------------------------------------------------------------------------
# 1. Docker entrypoint script
# ---------------------------------------------------------------------------


def test_docker_entrypoint_script_valid_and_runs_as_non_root(tmp_path):
    repo_root = Path(__file__).resolve().parents[2]
    entrypoint = repo_root / "backend" / "entrypoint.sh"
    assert entrypoint.exists()
    assert os.access(entrypoint, os.X_OK), "entrypoint.sh must be executable"

    raw = entrypoint.read_bytes()
    assert b"\r\n" not in raw, "entrypoint.sh must use LF line endings"

    # Syntax check via POSIX sh
    syntax = subprocess.run(["sh", "-n", str(entrypoint)], capture_output=True, text=True)
    assert syntax.returncode == 0, syntax.stderr

    # Functional check as current non-root user
    data_dir = tmp_path / "data"
    env = {**os.environ, "DATA_DIR": str(data_dir)}
    run = subprocess.run(
        [str(entrypoint), "sh", "-c", "printf ok"],
        env=env,
        capture_output=True,
        text=True,
    )
    assert run.returncode == 0, run.stderr
    assert run.stdout == "ok"
    assert (data_dir / "uploads").is_dir()


# ---------------------------------------------------------------------------
# 2. Translation job error rollback & cancel on chapter delete
# ---------------------------------------------------------------------------


def test_translation_job_rolls_back_and_recovers_after_db_error(studio_client, monkeypatch):
    _setup_admin(studio_client)
    ch_id = studio_client.post(
        "/api/chapters",
        json={"arc_number": 10, "chapter_key": "50", "raw_jp_text": "スバルは走った。"},
    ).json()["id"]

    from sqlalchemy.exc import OperationalError

    monkeypatch.setattr(translation_job, "translate_title_with_gemini", lambda *a, **kw: "")

    orig_session_local = translation_job.SessionLocal
    commit_calls = {"n": 0}

    class FailingSecondCommitSession:
        def __init__(self, inner):
            self._inner = inner
            self.rolled_back = False

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return self._inner.__exit__(*exc)

        def commit(self):
            commit_calls["n"] += 1
            if commit_calls["n"] == 2:
                # Simulate failed SQL commit leaving session needing rollback
                raise OperationalError("UPDATE chapters", {}, Exception("database is locked"))
            return self._inner.commit()

        def rollback(self):
            self.rolled_back = True
            return self._inner.rollback()

        def __getattr__(self, name):
            return getattr(self._inner, name)

    sessions = []

    def session_factory():
        s = FailingSecondCommitSession(orig_session_local())
        sessions.append(s)
        return s

    monkeypatch.setattr(translation_job, "SessionLocal", session_factory)
    monkeypatch.setattr(translation_job, "translate_batch_with_gemini", lambda p, *a, **kw: ["Subaru koştu."])

    res = translation_job.job_manager.run_chapter_translation(ch_id, ["AIzaSyTestKey123456"])
    assert res["status"] == "error"
    assert sessions[0].rolled_back is True
    assert translation_job.job_manager.get_last_error(ch_id) != ""

    with orig_session_local() as db:
        ch = db.get(Chapter, ch_id)
        assert ch is not None
        assert ch.status == "draft"


def test_translation_job_handles_deleted_chapter_without_crashing(studio_client, monkeypatch):
    _setup_admin(studio_client)
    ch_id = studio_client.post(
        "/api/chapters",
        json={"arc_number": 10, "chapter_key": "51", "raw_jp_text": "スバルは走った。"},
    ).json()["id"]

    def delete_chapter_mid_flight(*args, **kwargs):
        with SessionLocal() as db:
            ch = db.get(Chapter, ch_id)
            if ch:
                db.delete(ch)
                db.commit()
        raise RuntimeError("Bölüm silindi")

    monkeypatch.setattr(translation_job, "translate_batch_with_gemini", delete_chapter_mid_flight)
    monkeypatch.setattr(translation_job, "translate_title_with_gemini", lambda *a, **kw: "")

    res = translation_job.job_manager.run_chapter_translation(ch_id, ["AIzaSyTestKey123456"])
    assert res["status"] == "error"
    assert "Bölüm silindi" in res["error"]


def test_delete_chapter_cancels_active_translation_job(studio_client, monkeypatch):
    _setup_admin(studio_client)
    ch_id = studio_client.post(
        "/api/chapters",
        json={"arc_number": 10, "chapter_key": "52", "raw_jp_text": "スバル。"},
    ).json()["id"]

    cancelled_ids: list[int] = []
    orig_cancel = translation_job.job_manager.cancel

    def spy_cancel(cid: int) -> bool:
        cancelled_ids.append(cid)
        return orig_cancel(cid)

    monkeypatch.setattr(translation_job.job_manager, "cancel", spy_cancel)

    res = studio_client.delete(f"/api/chapters/{ch_id}")
    assert res.status_code == 200
    assert cancelled_ids == [ch_id]


# ---------------------------------------------------------------------------
# 3. N+1 query elimination in GET /api/chapters & SQL check-duplicate
# ---------------------------------------------------------------------------


def test_list_chapters_uses_batched_queries_not_n_plus_1(studio_client):
    _setup_admin(studio_client)
    created_ids = []
    for i in range(1, 9):
        ch = studio_client.post(
            "/api/chapters",
            json={
                "arc_number": 10,
                "chapter_key": str(i),
                "raw_jp_text": f"「セリフ{i}」\n\n地の文{i}。",
            },
        ).json()
        created_ids.append(ch["id"])
        blocks = studio_client.get(f"/api/chapters/{ch['id']}/blocks").json()
        if i % 2 == 0:
            studio_client.post(
                f"/api/blocks/{blocks[0]['id']}/speaker",
                json={"action": "change", "speaker_name": "Subaru"},
            )

    # Lock one chapter to verify locker batch lookup too
    studio_client.post(f"/api/chapters/{created_ids[0]}/lock")

    statements: list[str] = []

    def _on_sql(_conn, _cursor, statement, _params, _ctx, _execmany):
        statements.append(statement)

    engine = get_engine()
    event.listen(engine, "before_cursor_execute", _on_sql)
    try:
        resp = studio_client.get("/api/chapters")
    finally:
        event.remove(engine, "before_cursor_execute", _on_sql)

    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) == 8

    # Expect <= 5 SQL statements total (1 auth user + 1 chapters + 1 GROUP BY blocks + 1 users IN),
    # regardless of having 8 chapters (previously 1 + 8*3 = 25+ queries!)
    assert len(statements) <= 5, f"Too many SQL queries ({len(statements)}): {statements}"
    assert any("GROUP BY" in s.upper() for s in statements)

    by_key = {r["chapter_key"]: r for r in rows}
    assert by_key["2"]["dialogue_total"] == 1
    assert by_key["2"]["dialogue_approved"] == 1
    assert by_key["1"]["dialogue_total"] == 1
    assert by_key["1"]["dialogue_approved"] == 0
    assert by_key["1"]["translator_name"] == "Admin"
    assert by_key["1"]["locked_by_name"] == "Admin"


def test_check_duplicate_filters_in_sql(studio_client):
    _setup_admin(studio_client)
    c1 = studio_client.post(
        "/api/chapters",
        json={
            "arc_number": 10,
            "chapter_key": "20A",
            "source_url": "https://ncode.syosetu.com/n2267be/901/",
            "raw_jp_text": "スバル。",
        },
    ).json()
    studio_client.post(
        "/api/chapters",
        json={
            "arc_number": 9,
            "chapter_key": "20A",
            "source_url": "https://ncode.syosetu.com/n2267be/902/",
            "raw_jp_text": "エミリア。",
        },
    )

    statements: list[str] = []

    def _on_sql(_conn, _cursor, statement, _params, _ctx, _execmany):
        statements.append(statement)

    engine = get_engine()
    event.listen(engine, "before_cursor_execute", _on_sql)
    try:
        r_url = studio_client.get(
            "/api/chapters/check-duplicate?source_url=HTTPS://ncode.syosetu.com/n2267be/901"
        )
        r_key = studio_client.get("/api/chapters/check-duplicate?arc_number=10&chapter_key=20a")
        r_none = studio_client.get("/api/chapters/check-duplicate?arc_number=8&chapter_key=20a")
    finally:
        event.remove(engine, "before_cursor_execute", _on_sql)

    assert [x["id"] for x in r_url.json()] == [c1["id"]]
    assert [x["id"] for x in r_key.json()] == [c1["id"]]
    assert r_none.json() == []

    chapter_queries = [s for s in statements if "FROM chapters" in s]
    assert chapter_queries
    assert all("WHERE" in q.upper() for q in chapter_queries), chapter_queries


# ---------------------------------------------------------------------------
# 4. Password change requires current_password + JWT token_version revocation
# ---------------------------------------------------------------------------


def test_legacy_sqlite_db_migrates_token_version_column(tmp_path):
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username VARCHAR(64) NOT NULL UNIQUE,
            display_name VARCHAR(120) NOT NULL,
            password_hash VARCHAR(255) NOT NULL,
            role VARCHAR(20) NOT NULL DEFAULT 'translator',
            is_active BOOLEAN NOT NULL DEFAULT 1,
            preferred_theme VARCHAR(20) NOT NULL DEFAULT 'emilia',
            use_personal_keys_first BOOLEAN NOT NULL DEFAULT 1,
            created_at DATETIME
        )
        """
    )
    conn.execute(
        "INSERT INTO users (username, display_name, password_hash, role) VALUES ('legacy', 'Legacy', 'hash', 'admin')"
    )
    conn.commit()
    conn.close()

    # Running init_db twice must be safe and idempotent
    init_db(f"sqlite:///{db_path}")
    init_db(f"sqlite:///{db_path}")

    with SessionLocal() as db:
        u = db.query(User).filter(User.username == "legacy").first()
        assert u is not None
        assert u.token_version == 0


def test_logout_revokes_jwt_server_side_and_sets_delete_cookie_flags(studio_client, monkeypatch):
    _setup_admin(studio_client)

    stolen_token = studio_client.cookies.get("rezero_studio_session")
    assert stolen_token

    # Token works before logout
    assert studio_client.get("/api/auth/me").status_code == 200

    # Enable COOKIE_SECURE to verify delete_cookie passes Secure, HttpOnly, SameSite=lax
    monkeypatch.setenv("COOKIE_SECURE", "true")
    logout_resp = studio_client.post("/api/auth/logout")
    assert logout_resp.status_code == 200
    set_cookie = logout_resp.headers.get("set-cookie", "").lower()
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie
    assert "secure" in set_cookie

    # Replaying the pre-logout JWT via Authorization header or cookie MUST fail with 401
    replay_bearer = studio_client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {stolen_token}"},
    )
    assert replay_bearer.status_code == 401

    monkeypatch.setenv("COOKIE_SECURE", "false")
    studio_client.cookies.set("rezero_studio_session", stolen_token)
    replay_cookie = studio_client.get("/api/auth/me")
    assert replay_cookie.status_code == 401


def test_password_change_requires_current_password_and_revokes_old_tokens(studio_client):
    _setup_admin(studio_client)
    old_token = studio_client.cookies.get("rezero_studio_session")
    assert old_token

    # Missing current_password -> 400
    r_missing = studio_client.patch("/api/auth/me", json={"new_password": "NewStrongPassword2!"})
    assert r_missing.status_code == 400

    # Wrong current_password -> 400
    r_wrong = studio_client.patch(
        "/api/auth/me",
        json={"current_password": "WrongPassword9!", "new_password": "NewStrongPassword2!"},
    )
    assert r_wrong.status_code == 400

    # Correct current_password -> 200, refreshes cookie, revokes old token
    r_ok = studio_client.patch(
        "/api/auth/me",
        json={"current_password": "StrongPassword1!", "new_password": "NewStrongPassword2!"},
    )
    assert r_ok.status_code == 200
    new_token = studio_client.cookies.get("rezero_studio_session")
    assert new_token and new_token != old_token

    # Current session remains logged in with the fresh cookie
    assert studio_client.get("/api/auth/me").status_code == 200

    # Old token is revoked server-side!
    studio_client.cookies.clear()
    assert (
        studio_client.get("/api/auth/me", headers={"Authorization": f"Bearer {old_token}"}).status_code
        == 401
    )
    # New token works as Bearer too
    assert (
        studio_client.get("/api/auth/me", headers={"Authorization": f"Bearer {new_token}"}).status_code
        == 200
    )

    # Login with old password fails, new password succeeds
    assert (
        studio_client.post("/api/auth/login", json={"username": "admin", "password": "StrongPassword1!"}).status_code
        == 401
    )
    assert (
        studio_client.post("/api/auth/login", json={"username": "admin", "password": "NewStrongPassword2!"}).status_code
        == 200
    )


# ---------------------------------------------------------------------------
# 5. WordPress SSRF DNS Rebinding (TOCTOU) protection
# ---------------------------------------------------------------------------


def test_wordpress_pins_validated_ip_preventing_dns_rebinding(monkeypatch):
    dns_calls = {"count": 0}

    def rebinding_dns(host, *args, **kwargs):
        dns_calls["count"] += 1
        if dns_calls["count"] == 1:
            return [(2, 1, 6, "", ("93.184.216.34", 443))]
        # Second lookup would rebind to loopback if TOCTOU existed!
        return [(2, 1, 6, "", ("127.0.0.1", 443))]

    monkeypatch.setattr(wordpress.socket, "getaddrinfo", rebinding_dns)

    captured_connect: list[tuple[str, int]] = []

    def fake_super_connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        captured_connect.append((host, port))
        raise RuntimeError("pinned_tcp_reached")

    monkeypatch.setattr(wordpress.httpcore.SyncBackend, "connect_tcp", fake_super_connect_tcp)

    with pytest.raises(RuntimeError, match="pinned_tcp_reached"):
        wordpress.push_draft_to_wordpress(
            "https://www.rezeroturkce.com",
            "bot",
            "pass",
            title="Test",
            content_html="<p>Hi</p>",
        )

    # DNS resolved only ONCE, TCP connected directly to the pinned public IP (never 127.0.0.1 or hostname)
    assert dns_calls["count"] == 1
    assert captured_connect == [("93.184.216.34", 443)]

    # Backend refuses unexpected hostnames
    backend = wordpress._PinnedIPBackend("www.rezeroturkce.com", ["93.184.216.34"])
    with pytest.raises(ValueError, match="engellendi"):
        backend.connect_tcp("evil.example.com", 443)


# ---------------------------------------------------------------------------
# 6. Syosetu multi-page TOC errors, page-leading interludes, & atomic cache
# ---------------------------------------------------------------------------


def _make_eplist_html(entries_html: str, *, last_page: int = 1, has_next: bool = False) -> str:
    pager = ""
    if last_page > 1:
        pager += f'<a class="c-pager__item--last" href="/n2267be/?p={last_page}">Last</a>'
    if has_next:
        pager += '<a class="c-pager__item--next" href="/n2267be/?p=2">Next</a>'
    return f'<html><body><div class="p-eplist">{entries_html}</div>{pager}</body></html>'


def test_syosetu_toc_raises_on_http_error_and_does_not_cache_empty(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))

    page1 = _make_eplist_html(
        '<div class="p-eplist__chapter-title">第一章</div>'
        '<div class="p-eplist__sublist"><a class="p-eplist__subtitle" href="/n2267be/1/">第一章１</a></div>',
        last_page=2,
        has_next=True,
    )

    class FailingClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url):
            req = httpx.Request("GET", url)
            if "p=2" in url:
                return httpx.Response(503, request=req, text="Service Unavailable")
            return httpx.Response(200, request=req, text=page1)

    monkeypatch.setattr(syosetu.httpx, "Client", FailingClient)

    with pytest.raises(httpx.HTTPStatusError):
        syosetu.fetch_syosetu_arc_chapters(9, force_refresh=True)

    assert not syosetu._toc_cache_path().exists()


def test_syosetu_reverse_scan_preserves_page_leading_interlude(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))

    page1 = _make_eplist_html(
        '<div class="p-eplist__chapter-title">第八章</div>'
        '<div class="p-eplist__sublist"><a class="p-eplist__subtitle" href="/n2267be/700/">第八章７５</a></div>',
        last_page=3,
        has_next=True,
    )
    page2 = _make_eplist_html(
        '<div class="p-eplist__chapter-title">第八章</div>'
        '<div class="p-eplist__sublist"><a class="p-eplist__subtitle" href="/n2267be/750/">第八章７６</a></div>'
        '<div class="p-eplist__chapter-title">第九章</div>'
        '<div class="p-eplist__sublist"><a class="p-eplist__subtitle" href="/n2267be/751/">第九章１ 『始まり』</a></div>',
        last_page=3,
        has_next=True,
    )
    # Page 3 starts with an interlude whose title has NO arc number — must inherit Arc 9 from page 2!
    page3 = _make_eplist_html(
        '<div class="p-eplist__sublist"><a class="p-eplist__subtitle" href="/n2267be/752/">幕間『静かな夜』</a></div>'
        '<div class="p-eplist__sublist"><a class="p-eplist__subtitle" href="/n2267be/753/">第九章２ 『続き』</a></div>'
        '<div class="p-eplist__chapter-title">第十章</div>'
        '<div class="p-eplist__sublist"><a class="p-eplist__subtitle" href="/n2267be/754/">第十章１ 『新章』</a></div>',
        last_page=3,
        has_next=False,
    )

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url):
            req = httpx.Request("GET", url)
            if "p=3" in url:
                return httpx.Response(200, request=req, text=page3)
            if "p=2" in url:
                return httpx.Response(200, request=req, text=page2)
            return httpx.Response(200, request=req, text=page1)

    monkeypatch.setattr(syosetu.httpx, "Client", FakeClient)

    arc9 = syosetu.fetch_syosetu_arc_chapters(9, force_refresh=True)
    titles = [it["title_jp"] for it in arc9]
    assert titles == ["第九章１ 『始まり』", "幕間『静かな夜』", "第九章２ 『続き』"]
    assert [it["chapter_key"] for it in arc9] == ["1", "1.5", "2"]


def test_syosetu_toc_cache_concurrent_saves_are_atomic(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    errors: list[Exception] = []

    def worker(i: int):
        try:
            for j in range(10):
                syosetu._update_toc_cache_arc(str(i), {"fetched_at": float(j), "items": [{"index": j}]})
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    saved = json.loads(syosetu._toc_cache_path().read_text(encoding="utf-8"))
    assert set(saved["arcs"].keys()) == {"0", "1", "2", "3", "4", "5"}
    # No stray .tmp files left behind
    assert list(tmp_path.glob("*.tmp")) == []


# ---------------------------------------------------------------------------
# 7. install.ps1 writes BOM-less UTF-8
# ---------------------------------------------------------------------------


def test_install_ps1_uses_utf8_without_bom():
    repo_root = Path(__file__).resolve().parents[2]
    ps1 = (repo_root / "install.ps1").read_text(encoding="utf-8")
    assert "Set-Content -Path" not in ps1
    assert "UTF8Encoding]::new($false)" in ps1
    assert 'Write-Utf8NoBom ".env"' in ps1
    assert 'Write-Utf8NoBom "Caddyfile"' in ps1
    assert 'Write-Utf8NoBom "docker-compose.caddy.yml"' in ps1


# ---------------------------------------------------------------------------
# 8. Glossary cache, invalidation, & editor skip on Turkish-only edits
# ---------------------------------------------------------------------------


def test_glossary_cache_avoids_repeated_queries_and_invalidates_on_mutations(studio_client):
    _setup_admin(studio_client)
    invalidate_glossary_cache()

    r1 = studio_client.post(
        "/api/glossary",
        json={"jp_term": "スバル", "tr_term": "Subaru", "category": "characters"},
    )
    assert r1.status_code == 200
    r2 = studio_client.post(
        "/api/glossary",
        json={"jp_term": "ナツキ・スバル", "tr_term": "Natsuki Subaru", "category": "characters"},
    )
    assert r2.status_code == 200
    term_id = r1.json()["id"]

    engine = get_engine()
    glossary_queries: list[str] = []

    def _on_sql(_conn, _cursor, statement, _params, _ctx, _execmany):
        if "FROM glossary_terms" in statement:
            glossary_queries.append(statement)

    event.listen(engine, "before_cursor_execute", _on_sql)
    try:
        with SessionLocal() as db:
            first = get_cached_glossary_terms(db)
            second = get_cached_glossary_terms(db)
    finally:
        event.remove(engine, "before_cursor_execute", _on_sql)

    assert len(glossary_queries) == 1
    assert first is second
    # Pre-sorted longest jp_term first
    assert [t.jp_term for t in first] == ["ナツキ・スバル", "スバル"]
    matches = find_glossary_matches("ナツキ・スバルは叫んだ。", first, presorted=True)
    assert [m["jp"] for m in matches] == ["ナツキ・スバル", "スバル"]

    # Mutating via API invalidates cache cleanly
    studio_client.patch(f"/api/glossary/{term_id}", json={"tr_term": "Barusu"})
    with SessionLocal() as db:
        refreshed = get_cached_glossary_terms(db)
    assert {t.jp_term: t.tr_term for t in refreshed}["スバル"] == "Barusu"

    # Deleting via API invalidates cache cleanly
    studio_client.delete(f"/api/glossary/{term_id}")
    with SessionLocal() as db:
        after_del = get_cached_glossary_terms(db)
    assert [t.jp_term for t in after_del] == ["ナツキ・スバル"]


def test_update_block_skips_glossary_query_when_source_jp_not_modified(studio_client):
    _setup_admin(studio_client)
    studio_client.post(
        "/api/glossary",
        json={"jp_term": "エミリア", "tr_term": "Emilia", "category": "characters"},
    )
    ch_id = studio_client.post(
        "/api/chapters",
        json={"arc_number": 10, "chapter_key": "99", "raw_jp_text": "エミリアが笑った。"},
    ).json()["id"]
    b0 = studio_client.get(f"/api/chapters/{ch_id}/blocks").json()[0]
    assert b0["glossary_matches"] == []

    engine = get_engine()
    glossary_queries: list[str] = []

    def _on_sql(_conn, _cursor, statement, _params, _ctx, _execmany):
        if "glossary_terms" in statement:
            glossary_queries.append(statement)

    invalidate_glossary_cache()
    event.listen(engine, "before_cursor_execute", _on_sql)
    try:
        # Turkish-only edit must NOT query glossary_terms or recompute matches
        r_tr = studio_client.patch(
            f"/api/blocks/{b0['id']}",
            json={"translated_tr": "Emilia gülümsedi.", "version": 1},
        )
        assert r_tr.status_code == 200
        assert glossary_queries == []
        assert r_tr.json()["glossary_matches"] == []

        # Editing source_jp DOES recompute glossary_matches using cached terms
        r_jp = studio_client.patch(
            f"/api/blocks/{b0['id']}",
            json={"source_jp": "エミリアが微笑んだ。", "version": 2},
        )
        assert r_jp.status_code == 200
        assert len(glossary_queries) == 1
        assert [m["jp"] for m in r_jp.json()["glossary_matches"]] == ["エミリア"]
    finally:
        event.remove(engine, "before_cursor_execute", _on_sql)
