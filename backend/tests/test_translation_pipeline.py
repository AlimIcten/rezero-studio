from app.db import SessionLocal
from app.models import Chapter, ChapterBlock, GlossaryTerm
from app.services import translation_job


def _setup_admin_and_key(client):
    client.post(
        "/api/auth/setup",
        json={"username": "admin", "display_name": "Admin", "password": "StrongPassword1!"},
    )
    client.post(
        "/api/api-keys",
        json={"scope": "shared", "label": "Ortak", "api_key": "AIzaSyMockStudioKey12345"},
    )
    with SessionLocal() as db:
        db.add_all(
            [
                GlossaryTerm(jp_term="スバル", tr_term="Subaru", category="characters", status="verified"),
                GlossaryTerm(jp_term="エミリア", tr_term="Emilia", category="characters", status="unverified"),
                GlossaryTerm(jp_term="魔獣", tr_term="İblis Canavarı", category="creatures", status="unverified"),
            ]
        )
        db.commit()


def test_create_chapter_from_manual_jp_and_translate_with_glossary_matches(studio_client, monkeypatch):
    _setup_admin_and_key(studio_client)

    raw_jp = (
        "スバルは森の中で魔獣を見つけた。\n\n"
        "「エミリア、後ろに下がって！」\n\n"
        "△▼△▼△▼△\n\n"
        "静寂が戻った。"
    )
    created = studio_client.post(
        "/api/chapters",
        json={
            "arc_number": 10,
            "chapter_key": "11.5",
            "source_title_jp": "第十章１１．５ 『試練』",
            "raw_jp_text": raw_jp,
        },
    )
    assert created.status_code == 200
    ch_id = created.json()["id"]
    assert created.json()["chapter_key"] == "11.5"

    def fake_translate_batch(paragraphs, glossary_hint, voice_hint, api_keys, models):
        mapping = {
            "スバルは森の中で魔獣を見つけた。": "Subaru ormanda bir İblis Canavarı gördü.",
            "「エミリア、後ろに下がって！」": "“Emilia, geriye çekil!”",
            "静寂が戻った。": "Sessizlik geri döndü.",
        }
        return [mapping.get(p, p) for p in paragraphs]

    monkeypatch.setattr(translation_job, "translate_batch_with_gemini", fake_translate_batch)
    monkeypatch.setattr(
        translation_job,
        "translate_title_with_gemini",
        lambda title, api_keys, models: "Kısım X, Bölüm 11.5 – “Sınav”",
    )

    res = studio_client.post(f"/api/chapters/{ch_id}/translate", json={"sync": True})
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "translated"

    with SessionLocal() as db:
        ch = db.get(Chapter, ch_id)
        blocks = (
            db.query(ChapterBlock)
            .filter(ChapterBlock.chapter_id == ch_id)
            .order_by(ChapterBlock.position.asc())
            .all()
        )

    assert ch.title_tr == "Kısım X, Bölüm 11.5 – “Sınav”"
    assert len(blocks) == 4
    assert blocks[0].translated_tr == "Subaru ormanda bir İblis Canavarı gördü."
    assert "スバル" in blocks[0].glossary_matches_json
    assert "魔獣" in blocks[0].glossary_matches_json
    assert blocks[1].is_dialogue is True
    assert "エミリア" in blocks[1].glossary_matches_json
    assert blocks[2].block_type == "scene_break"
    assert blocks[3].translated_tr == "Sessizlik geri döndü."


def test_resume_skips_already_translated_blocks(studio_client, monkeypatch):
    _setup_admin_and_key(studio_client)
    created = studio_client.post(
        "/api/chapters",
        json={
            "arc_number": 9,
            "chapter_key": "75B",
            "source_title_jp": "第九章７５Ｂ",
            "raw_jp_text": "スバルは走った。\n\nエミリアが呼んだ。",
        },
    )
    ch_id = created.json()["id"]

    # Pre-fill first paragraph as already translated
    with SessionLocal() as db:
        first_block = (
            db.query(ChapterBlock)
            .filter(ChapterBlock.chapter_id == ch_id)
            .order_by(ChapterBlock.position.asc())
            .first()
        )
        first_block.translated_tr = "Subaru koştu."
        db.commit()

    called_inputs = []

    def fake_translate_batch(paragraphs, glossary_hint, voice_hint, api_keys, models):
        called_inputs.extend(paragraphs)
        return ["Emilia seslendi." for _ in paragraphs]

    monkeypatch.setattr(translation_job, "translate_batch_with_gemini", fake_translate_batch)
    monkeypatch.setattr(translation_job, "translate_title_with_gemini", lambda t, k, m: "Bölüm 75B")

    res = studio_client.post(f"/api/chapters/{ch_id}/translate", json={"sync": True})
    assert res.status_code == 200
    assert called_inputs == ["エミリアが呼んだ。"]


def test_chapter_status_permissions(studio_client):
    _setup_admin_and_key(studio_client)
    created = studio_client.post(
        "/api/chapters",
        json={"arc_number": 10, "chapter_key": "1", "raw_jp_text": "スバル。"},
    )
    ch_id = created.json()["id"]

    # Legacy 'editor' role is no longer accepted
    assert studio_client.post("/api/users/invites", json={"role": "editor"}).status_code == 422

    # Create translator user
    inv = studio_client.post("/api/users/invites", json={"role": "translator"}).json()["token"]
    studio_client.post("/api/auth/logout")
    reg = studio_client.post(
        "/api/auth/register-invite",
        json={"token": inv, "username": "cev1", "display_name": "Çevirmen 1", "password": "StrongPassword1!"},
    )
    assert reg.status_code == 200

    # Translator CAN mark ready/published/in_review and update translation settings,
    # but CANNOT delete chapter or manage users
    assert studio_client.patch(f"/api/chapters/{ch_id}", json={"status": "ready"}).status_code == 200
    assert studio_client.patch(f"/api/chapters/{ch_id}", json={"status": "in_review"}).status_code == 200
    assert studio_client.put(
        "/api/settings/translation",
        json={"batch_chars": 6000, "batch_size": 25, "speaker_window_size": 45, "thinking_mode": "low"},
    ).status_code == 200
    assert studio_client.delete(f"/api/chapters/{ch_id}").status_code == 403
    assert studio_client.get("/api/users").status_code == 403


def test_check_duplicate_chapter_matches_arc_key_and_url(studio_client):
    _setup_admin_and_key(studio_client)
    c1 = studio_client.post(
        "/api/chapters",
        json={
            "arc_number": 10,
            "chapter_key": "20",
            "source_url": "https://ncode.syosetu.com/n2267be/810/",
            "raw_jp_text": "スバル。",
        },
    ).json()

    # Exact arc + key match
    m1 = studio_client.get("/api/chapters/check-duplicate?arc_number=10&chapter_key=20")
    assert m1.status_code == 200
    assert [x["id"] for x in m1.json()] == [c1["id"]]

    # URL match ignoring trailing slash
    m2 = studio_client.get("/api/chapters/check-duplicate?source_url=https://ncode.syosetu.com/n2267be/810")
    assert m2.status_code == 200
    assert [x["id"] for x in m2.json()] == [c1["id"]]

    # Different arc does not match
    m3 = studio_client.get("/api/chapters/check-duplicate?arc_number=9&chapter_key=20")
    assert m3.status_code == 200
    assert m3.json() == []
