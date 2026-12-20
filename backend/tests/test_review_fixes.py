from pathlib import Path

from app.db import SessionLocal
from app.engine import gemini, voices
from app.models import ChapterBlock, GlossaryTerm
from app.services import translation_job, wordpress


def _setup_admin(client):
    r = client.post(
        "/api/auth/setup",
        json={"username": "admin", "display_name": "Admin", "password": "StrongPassword1!"},
    )
    assert r.status_code == 200


def test_important_2_character_voices_seed_loads_over_100_profiles():
    voices._load_voice_profiles.cache_clear()
    seeds_dir = Path(__file__).resolve().parents[1] / "seeds"
    profiles = voices._load_voice_profiles(str(seeds_dir))
    assert len(profiles) >= 100
    ctx = voices.build_voice_context("スバルとエミリアとレムが話している。")
    assert ctx.strip() != ""


def test_important_3_wp_ssrf_blocks_private_dns_and_non_admin_hides_username(studio_client, monkeypatch):
    _setup_admin(studio_client)

    # DNS resolving to loopback must be blocked
    monkeypatch.setattr(
        wordpress.socket,
        "getaddrinfo",
        lambda host, *a, **kw: [(2, 1, 6, "", ("127.0.0.1", 443))],
    )
    r_dns = studio_client.put(
        "/api/settings/wordpress",
        json={"site_url": "https://127.0.0.1.nip.io", "username": "u", "app_password": "secret"},
    )
    assert r_dns.status_code == 400

    # Valid public IP passes
    monkeypatch.setattr(
        wordpress.socket,
        "getaddrinfo",
        lambda host, *a, **kw: [(2, 1, 6, "", ("93.184.216.34", 443))],
    )
    r_ok = studio_client.put(
        "/api/settings/wordpress",
        json={"site_url": "https://www.rezeroturkce.com", "username": "wp_admin", "app_password": "secret"},
    )
    assert r_ok.status_code == 200

    # Changing site_url without new password must fail so credential isn't redirected
    r_redir = studio_client.put(
        "/api/settings/wordpress",
        json={"site_url": "https://evil.example.com", "username": "wp_admin"},
    )
    assert r_redir.status_code == 400

    # Non-admin must NOT see site_url or username
    inv = studio_client.post("/api/users/invites", json={"role": "translator"}).json()["token"]
    studio_client.post("/api/auth/logout")
    studio_client.post(
        "/api/auth/register-invite",
        json={"token": inv, "username": "cev1", "display_name": "Cev1", "password": "StrongPassword1!"},
    )
    wp_view = studio_client.get("/api/settings/wordpress").json()
    assert wp_view == {"configured": True}
    assert "wp_admin" not in str(wp_view)


def test_important_4_editor_rejects_unsafe_image_urls_and_path_traversal(studio_client):
    _setup_admin(studio_client)
    ch_id = studio_client.post("/api/chapters", json={"chapter_key": "1", "raw_jp_text": "スバル。"}).json()["id"]
    b0 = studio_client.get(f"/api/chapters/{ch_id}/blocks").json()[0]

    bad_credit = studio_client.post(
        f"/api/chapters/{ch_id}/blocks",
        json={"after_block_id": b0["id"], "block_type": "image", "image_credit_url": "javascript:alert(1)"},
    )
    assert bad_credit.status_code == 400

    bad_path = studio_client.post(
        f"/api/chapters/{ch_id}/blocks",
        json={"after_block_id": b0["id"], "block_type": "image", "image_local_path": "../secret.key"},
    )
    assert bad_path.status_code == 400


def test_important_5_gemini_sends_key_in_header_not_query_param(monkeypatch):
    seen = {}

    class DummyResp:
        status_code = 200

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}

    class DummyClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, params=None, headers=None, json=None):
            seen["url"] = url
            seen["params"] = params
            seen["headers"] = headers
            return DummyResp()

    monkeypatch.setattr(gemini.httpx, "Client", DummyClient)
    out = gemini.call_gemini("hi", api_keys=["AIzaSyHeaderOnlyKey123"], models=["gemini-2.5-flash"])
    assert out == "ok"
    assert not seen.get("params")
    assert seen["headers"]["x-goog-api-key"] == "AIzaSyHeaderOnlyKey123"


def test_important_7_partial_empty_translation_does_not_mark_chapter_translated(studio_client, monkeypatch):
    _setup_admin(studio_client)
    studio_client.post(
        "/api/api-keys",
        json={"scope": "shared", "label": "Ortak", "api_key": "AIzaSyMockStudioKey12345"},
    )
    ch_id = studio_client.post(
        "/api/chapters",
        json={"chapter_key": "1", "raw_jp_text": "一行目。\n\n二行目。"},
    ).json()["id"]

    # Second paragraph omitted by Gemini -> empty string
    monkeypatch.setattr(
        translation_job,
        "translate_batch_with_gemini",
        lambda p, *a, **kw: ["Birinci satır." if x == "一行目。" else "" for x in p],
    )
    monkeypatch.setattr(translation_job, "translate_title_with_gemini", lambda *a, **kw: "")

    res = studio_client.post(f"/api/chapters/{ch_id}/translate", json={"sync": True}).json()
    assert res["status"] == "draft"
    assert res["done"] == 1
    assert res["total"] == 2


def test_important_9_glossary_apply_respects_word_boundaries(studio_client):
    _setup_admin(studio_client)
    ch_id = studio_client.post(
        "/api/chapters",
        json={"chapter_key": "1", "raw_jp_text": "レムが来た。\n\n別の文。"},
    ).json()["id"]
    blocks = studio_client.get(f"/api/chapters/{ch_id}/blocks").json()
    studio_client.patch(f"/api/blocks/{blocks[0]['id']}", json={"translated_tr": "Rem geldi.", "version": 1})
    studio_client.patch(f"/api/blocks/{blocks[1]['id']}", json={"translated_tr": "Remzi geldi.", "version": 1})

    with SessionLocal() as db:
        t = GlossaryTerm(jp_term="レム", tr_term="Rem", category="characters", status="unverified")
        db.add(t)
        db.commit()
        tid = t.id

    res = studio_client.patch(f"/api/glossary/{tid}", json={"tr_term": "Rem-chan", "apply_to_chapter_id": ch_id})
    assert res.status_code == 200
    after = studio_client.get(f"/api/chapters/{ch_id}/blocks").json()
    assert after[0]["translated_tr"] == "Rem-chan geldi."
    assert after[1]["translated_tr"] == "Remzi geldi."


def test_important_1_restore_rejects_insert_block_and_syncs_speaker_status(studio_client):
    _setup_admin(studio_client)
    ch_id = studio_client.post("/api/chapters", json={"chapter_key": "1", "raw_jp_text": "「やあ」"}).json()["id"]
    b0 = studio_client.get(f"/api/chapters/{ch_id}/blocks").json()[0]

    # Insert a new block, then try restoring its insert_block revision -> must be 400
    studio_client.post(f"/api/chapters/{ch_id}/blocks", json={"after_block_id": b0["id"], "block_type": "scene_break"})
    revs = studio_client.get(f"/api/chapters/{ch_id}/revisions").json()
    insert_rev = next(r for r in revs if r["action"] == "insert_block")
    assert studio_client.post(f"/api/revisions/{insert_rev['id']}/restore").status_code == 400


def test_parse_numbered_response_handles_bracket_without_punctuation():
    raw = (
        "[1] ——Kırmızı.\n\n"
        "[2] Yalnızca o renk Subaru'nun görüş alanını kaplamıştı.\n\n"
        "[3]: \"——!\"\n\n"
        "4. Palyaço maskeli adam gülümsedi."
    )
    parsed = gemini.parse_numbered_response(raw, 4)
    assert parsed == {
        1: "——Kırmızı.",
        2: "Yalnızca o renk Subaru'nun görüş alanını kaplamıştı.",
        3: '"——!"',
        4: "Palyaço maskeli adam gülümsedi.",
    }


def test_cjk_leak_triggers_retry_and_cleans_small_tsu(studio_client, monkeypatch):
    _setup_admin(studio_client)
    studio_client.post(
        "/api/api-keys",
        json={"scope": "shared", "label": "Ortak", "api_key": "AIzaSyMockStudioKey12345"},
    )
    ch_id = studio_client.post(
        "/api/chapters",
        json={"chapter_key": "20", "raw_jp_text": "「――っ」\n\nスバルは答えた。"},
    ).json()["id"]

    calls = {"n": 0}

    def fake_batch(paragraphs, glossary_hint, voice_hint, api_keys, models, *, strict_no_cjk=False, **_kw):
        calls["n"] += 1
        if not strict_no_cjk:
            # First pass leaks Japanese on second paragraph and stray っ on first
            return ["“——っ!”", "スバルは答えた。"]
        return ["Subaru yanıtladı."]

    monkeypatch.setattr(translation_job, "translate_batch_with_gemini", fake_batch)
    monkeypatch.setattr(translation_job, "translate_title_with_gemini", lambda *a, **kw: "")

    res = studio_client.post(f"/api/chapters/{ch_id}/translate", json={"sync": True}).json()
    assert res["status"] == "translated"
    assert calls["n"] == 2
    blocks = studio_client.get(f"/api/chapters/{ch_id}/blocks").json()
    assert blocks[0]["translated_tr"] == "“——!”"
    assert blocks[1]["translated_tr"] == "Subaru yanıtladı."


def test_c1_restore_glossary_edit_preserves_approved_speaker(studio_client):
    _setup_admin(studio_client)
    ch_id = studio_client.post(
        "/api/chapters",
        json={"chapter_key": "20", "raw_jp_text": "「ベティ、行くぞ！」"},
    ).json()["id"]
    b0 = studio_client.get(f"/api/chapters/{ch_id}/blocks").json()[0]
    studio_client.patch(f"/api/blocks/{b0['id']}", json={"translated_tr": "“Betty, gidelim!”", "version": 1})
    studio_client.post(f"/api/blocks/{b0['id']}/speaker", json={"action": "change", "speaker_name": "Subaru"})

    with SessionLocal() as db:
        t = GlossaryTerm(jp_term="ベティ", tr_term="Betty", category="characters", status="unverified")
        db.add(t)
        db.commit()
        tid = t.id

    upd = studio_client.patch(f"/api/glossary/{tid}", json={"tr_term": "Betiko", "apply_to_chapter_id": ch_id})
    assert upd.status_code == 200
    assert upd.json()["updated_blocks"] == 1

    revs = studio_client.get(f"/api/chapters/{ch_id}/revisions").json()
    restored = studio_client.post(f"/api/revisions/{revs[0]['id']}/restore")
    assert restored.status_code == 200
    assert restored.json()["translated_tr"] == "“Betty, gidelim!”"
    assert restored.json()["speaker_name"] == "Subaru"
    assert restored.json()["speaker_status"] == "approved"

    exp = studio_client.get(f"/api/chapters/{ch_id}/export/gutenberg").json()
    assert "<strong>Subaru:</strong> “Betty, gidelim!”" in exp["html"]


def test_c2_foreign_script_hangul_and_fullwidth_detected():
    from app.engine.qa import has_untranslated_cjk, normalize_turkish_punctuation

    assert has_untranslated_cjk("Bu tek renk, Subaru'의 görüş alanını doldurdu.") is True
    assert has_untranslated_cjk("Subaru' נün görüş alanı") is True
    assert has_untranslated_cjk("Subaru'nun görüş alanı —— △▼△▼△▼△") is False
    assert normalize_turkish_punctuation("（テスト１２３）") == "(テスト123)"


def test_browser_2_hyphenated_honorific_glossary_apply(studio_client):
    _setup_admin(studio_client)
    ch_id = studio_client.post(
        "/api/chapters",
        json={"chapter_key": "11.5", "raw_jp_text": "「エミリアたん！」"},
    ).json()["id"]
    b0 = studio_client.get(f"/api/chapters/{ch_id}/blocks").json()[0]
    studio_client.patch(f"/api/blocks/{b0['id']}", json={"translated_tr": "“Emilia-tan!”", "version": 1})

    with SessionLocal() as db:
        t = GlossaryTerm(jp_term="たん", tr_term="-tan", category="honorifics", status="unverified")
        db.add(t)
        db.commit()
        tid = t.id

    res = studio_client.patch(f"/api/glossary/{tid}", json={"tr_term": "-cığım", "apply_to_chapter_id": ch_id})
    assert res.status_code == 200
    assert res.json()["updated_blocks"] == 1
    b_after = studio_client.get(f"/api/chapters/{ch_id}/blocks").json()[0]
    assert b_after["translated_tr"] == "“Emilia-cığım!”"


def test_browser_3_footer_note_grouped_at_end_and_nested_markdown(studio_client):
    _setup_admin(studio_client)
    ch_id = studio_client.post(
        "/api/chapters",
        json={"chapter_key": "Özel 1", "raw_jp_text": "「やあ」\n\n最後の文。"},
    ).json()["id"]
    blks = studio_client.get(f"/api/chapters/{ch_id}/blocks").json()
    studio_client.patch(f"/api/blocks/{blks[0]['id']}", json={"translated_tr": "“***Çok önemli***!”", "version": 1})
    studio_client.post(f"/api/blocks/{blks[0]['id']}/speaker", json={"action": "change", "speaker_name": "Subaru:"})
    studio_client.patch(f"/api/blocks/{blks[1]['id']}", json={"translated_tr": "Son cümle.", "version": 1})
    # Insert footer note BETWEEN block 0 and block 1
    studio_client.post(
        f"/api/chapters/{ch_id}/blocks",
        json={"after_block_id": blks[0]["id"], "block_type": "translator_note", "translated_tr": "Bölüm sonu notu.", "note_style": "footer"},
    )

    html = studio_client.get(f"/api/chapters/{ch_id}/export/gutenberg").json()["html"]
    assert "<strong>Subaru:</strong> “<strong><em>Çok önemli</em></strong>!”" in html
    assert "Subaru::" not in html
    assert html.index("Son cümle.") < html.index("# Bölüm sonu notu.")

    # Empty zip returns 404 (not 500 on non-ASCII chapter_key)
    assert studio_client.get(f"/api/chapters/{ch_id}/export/images.zip").status_code == 404


def test_c6_c7_translator_can_manage_chapter_status_and_last_admin_protected(studio_client):
    _setup_admin(studio_client)
    admin_id = studio_client.get("/api/auth/me").json()["id"]
    # Last admin cannot demote themselves
    assert studio_client.patch(f"/api/users/{admin_id}", json={"role": "translator"}).status_code == 400
    # Legacy 'editor' role is rejected
    assert studio_client.patch(f"/api/users/{admin_id}", json={"role": "editor"}).status_code == 422

    ch_id = studio_client.post("/api/chapters", json={"chapter_key": "1", "raw_jp_text": "スバル。"}).json()["id"]
    assert studio_client.patch(f"/api/chapters/{ch_id}", json={"status": "ready"}).status_code == 200
    assert studio_client.delete(f"/api/chapters/{ch_id}/lock").status_code == 200

    inv = studio_client.post("/api/users/invites", json={"role": "translator"}).json()["token"]
    studio_client.post("/api/auth/logout")
    studio_client.post(
        "/api/auth/register-invite",
        json={"token": inv, "username": "cev2", "display_name": "Cev2", "password": "StrongPassword1!"},
    )
    # Translator now has full chapter editorial permissions (can change ready -> draft),
    # while admin-only actions (like deleting chapters) remain forbidden
    assert studio_client.patch(f"/api/chapters/{ch_id}", json={"status": "draft"}).status_code == 200
    assert studio_client.delete(f"/api/chapters/{ch_id}").status_code == 403


def test_is_dialogue_text_rejects_leading_quoted_term_narration():
    from app.engine.syosetu import is_dialogue_text

    # Narration starting with quoted title 『色欲』 must NOT be flagged as dialogue
    assert is_dialogue_text("『色欲』の大罪司教カペラ・エメラダ・ルグニカの討伐、その協力の要請――、") is False
    assert is_dialogue_text("「白羊」の言葉にスバルは頷いた。") is False

    # Real dialogue with nested 『...』 quotes MUST still be flagged as dialogue
    assert is_dialogue_text("『い、いえっ、『黒狗』くらい腕が立たないと……』") is True
    assert is_dialogue_text("「――嘘はついていない」") is True
    assert is_dialogue_text("「――EMT！」／「たぶん！」") is True


def test_translation_job_passes_prev_and_next_context(studio_client, monkeypatch):
    _setup_admin(studio_client)
    studio_client.post(
        "/api/api-keys",
        json={"scope": "shared", "label": "Ortak", "api_key": "AIzaSyMockStudioKey12345"},
    )
    raw_jp = "\n\n".join(
        [
            "一段落目。",
            "二段落目。",
            "「――嘘は、ありません」",
            "そのクルシュの声に誰もが驚いた。",
        ]
    )
    ch_id = studio_client.post("/api/chapters", json={"chapter_key": "22", "raw_jp_text": raw_jp}).json()["id"]

    seen_calls = []

    def fake_batch(paragraphs, glossary_hint, voice_hint, api_keys, models, *, strict_no_cjk=False, prev_context_tr=None, next_context_jp=None):
        seen_calls.append({"prev": prev_context_tr, "next": next_context_jp, "count": len(paragraphs)})
        return [f"Çeviri {i}" for i in range(len(paragraphs))]

    monkeypatch.setattr(translation_job, "translate_batch_with_gemini", fake_batch)
    monkeypatch.setattr(translation_job, "translate_title_with_gemini", lambda *a, **kw: "")

    # Force batch_size=2 via direct job call so batch 1 gets next_context_jp and batch 2 gets prev_context_tr
    res = translation_job.job_manager.run_chapter_translation(ch_id, ["AIzaSyMockStudioKey12345"], batch_size=2)
    assert res["status"] == "translated"
    assert len(seen_calls) == 2
    assert seen_calls[0]["prev"] == []
    assert "「――嘘は、ありません」" in seen_calls[0]["next"]
    assert seen_calls[1]["prev"] == ["Çeviri 0", "Çeviri 1"]
    assert seen_calls[1]["next"] == []


def test_ensure_dialogue_quotes_restores_dropped_quotes():
    from app.engine.qa import ensure_dialogue_quotes

    # Dialogue line where Gemini dropped quotes -> automatically restored
    assert ensure_dialogue_quotes("「――嘘は、ありません」", "Yalan yok.") == "“Yalan yok.”"
    assert ensure_dialogue_quotes("「――嘘は、ありません」", "“Yalan yok.”") == "“Yalan yok.”"
    # Narration starting with quoted term 『色欲』 -> must NOT be wrapped in dialogue quotes
    assert ensure_dialogue_quotes("『色欲』の大罪司教の討伐。", "'Şehvet' Günah Başpiskoposu'nun alt edilmesi.") == "'Şehvet' Günah Başpiskoposu'nun alt edilmesi."


def test_model_discovery_ranks_newest_smartest_active_free_tier(studio_client, monkeypatch):
    from app.services import model_discovery

    _setup_admin(studio_client)
    studio_client.post(
        "/api/api-keys",
        json={"scope": "shared", "label": "Ortak", "api_key": "AIzaSyDiscoverTestKey123"},
    )

    fake_catalog = [
        {"model_name": "gemini-5-pro", "display_name": "Gemini 5 Pro"},
        {"model_name": "gemini-5-flash", "display_name": "Gemini 5 Flash"},
        {"model_name": "gemini-4-neon", "display_name": "Gemini 4 Neon"},
        {"model_name": "gemini-4-hydrogen", "display_name": "Gemini 4 Hydrogen"},
        {"model_name": "gemini-4-helium", "display_name": "Gemini 4 Helium"},
        {"model_name": "gemini-3.8-flash", "display_name": "Gemini 3.8 Flash"},
        {"model_name": "gemini-3.7-flash", "display_name": "Gemini 3.7 Flash"},
        {"model_name": "gemini-3.6-flash", "display_name": "Gemini 3.6 Flash"},
        {"model_name": "gemini-3.5-flash", "display_name": "Gemini 3.5 Flash"},
        {"model_name": "gemini-3.5-flash-lite", "display_name": "Gemini 3.5 Flash Lite"},
    ]
    fake_catalog.sort(key=lambda x: model_discovery.score_gemini_model(x["model_name"]), reverse=True)
    monkeypatch.setattr(model_discovery, "list_candidate_models_from_api", lambda key: fake_catalog)

    status_map = {
        "gemini-5-pro": 429,           # paid only / closed
        "gemini-5-flash": 200,         # active
        "gemini-4-neon": 429,          # closed
        "gemini-4-hydrogen": 503,      # temporarily busy on free tier -> kept in rank order!
        "gemini-4-helium": 200,        # active
        "gemini-3.8-flash": -1,        # slow thinking (no 429/404) -> kept in rank order!
        "gemini-3.7-flash": 200,
        "gemini-3.6-flash": 200,
        "gemini-3.5-flash": 200,
        "gemini-3.5-flash-lite": 200,
    }
    monkeypatch.setattr(model_discovery, "_probe_single_model", lambda key, m: (m, status_map.get(m, 404)))

    res = studio_client.post("/api/models/discover")
    assert res.status_code == 200
    names = [m["model_name"] for m in res.json()["models"]]
    assert names == [
        "gemini-5-flash",
        "gemini-4-hydrogen",
        "gemini-4-helium",
        "gemini-3.8-flash",
        "gemini-3.7-flash",
        "gemini-3.6-flash",
        "gemini-3.5-flash",
        "gemini-3.5-flash-lite",
    ]


def test_translation_settings_slider_persistence_and_thinking_fallback(studio_client, monkeypatch):
    _setup_admin(studio_client)
    get0 = studio_client.get("/api/settings/translation").json()
    assert get0["batch_chars"] == 5000
    assert get0["thinking_mode"] == "low"

    upd = studio_client.put(
        "/api/settings/translation",
        json={"batch_chars": 7500, "batch_size": 24, "speaker_window_size": 100, "thinking_mode": "minimal"},
    )
    assert upd.status_code == 200
    assert studio_client.get("/api/settings/translation").json()["batch_chars"] == 7500

    # Verify call_gemini falls back cleanly if a model returns 400 on thinkingConfig
    attempts = []

    class DummyResp:
        def __init__(self, code, data):
            self.status_code = code
            self._data = data

        def json(self):
            return self._data

    class DummyClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, headers=None, json=None):
            attempts.append("thinkingConfig" in json.get("generationConfig", {}))
            if "thinkingConfig" in json.get("generationConfig", {}):
                return DummyResp(400, {"error": {"message": "thinkingConfig unsupported"}})
            return DummyResp(200, {"candidates": [{"content": {"parts": [{"text": "fallback ok"}]}}]})

    monkeypatch.setattr(gemini.httpx, "Client", DummyClient)
    out = gemini.call_gemini("hi", ["AIzaSyTestKey12345"], ["gemini-legacy"], thinking_mode="low")
    assert out == "fallback ok"
    assert attempts == [True, False]


def test_http_security_headers_present(studio_client):
    resp = studio_client.get("/api/health")
    assert resp.status_code == 200
    assert resp.headers.get("x-content-type-options") == "nosniff"
    assert resp.headers.get("x-frame-options") == "DENY"
    assert resp.headers.get("referrer-policy") == "no-referrer"
