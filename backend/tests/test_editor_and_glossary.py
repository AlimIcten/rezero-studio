from app.db import SessionLocal
from app.models import GlossaryTerm


def _setup_admin_with_chapter(client):
    client.post(
        "/api/auth/setup",
        json={"username": "admin", "display_name": "Admin", "password": "StrongPassword1!"},
    )
    ch = client.post(
        "/api/chapters",
        json={
            "arc_number": 10,
            "chapter_key": "29",
            "raw_jp_text": "スバルは歩いていた。\n\n魔獣が現れた。",
        },
    ).json()
    return ch["id"]


def test_block_edit_creates_revision_and_enforces_optimistic_version(studio_client):
    ch_id = _setup_admin_with_chapter(studio_client)
    blocks = studio_client.get(f"/api/chapters/{ch_id}/blocks").json()
    assert len(blocks) == 2
    b0 = blocks[0]

    # First edit succeeds
    upd = studio_client.patch(
        f"/api/blocks/{b0['id']}",
        json={"translated_tr": "Subaru yürüyordu.", "version": b0["version"]},
    )
    assert upd.status_code == 200
    assert upd.json()["version"] == 2
    assert upd.json()["translated_tr"] == "Subaru yürüyordu."

    # Stale version edit must return 409 Conflict
    stale = studio_client.patch(
        f"/api/blocks/{b0['id']}",
        json={"translated_tr": "Eski sürümden ezme denemesi.", "version": 1},
    )
    assert stale.status_code == 409
    assert stale.json()["detail"]["current"]["translated_tr"] == "Subaru yürüyordu."

    # Revisions recorded and restorable
    revs = studio_client.get(f"/api/chapters/{ch_id}/revisions").json()
    assert len(revs) >= 1
    assert revs[0]["new_text"] == "Subaru yürüyordu."

    # Edit again then restore
    studio_client.patch(
        f"/api/blocks/{b0['id']}",
        json={"translated_tr": "Subaru koşuyordu.", "version": 2},
    )
    revs2 = studio_client.get(f"/api/chapters/{ch_id}/revisions").json()
    restored = studio_client.post(f"/api/revisions/{revs2[0]['id']}/restore")
    assert restored.status_code == 200
    assert restored.json()["translated_tr"] == "Subaru yürüyordu."


def test_insert_image_scene_break_and_note_blocks(studio_client):
    ch_id = _setup_admin_with_chapter(studio_client)
    blocks = studio_client.get(f"/api/chapters/{ch_id}/blocks").json()
    first_id = blocks[0]["id"]

    sb = studio_client.post(
        f"/api/chapters/{ch_id}/blocks",
        json={"after_block_id": first_id, "block_type": "scene_break"},
    )
    assert sb.status_code == 200
    assert sb.json()["translated_tr"] == "△▼△▼△▼△"

    img = studio_client.post(
        f"/api/chapters/{ch_id}/blocks",
        json={
            "after_block_id": sb.json()["id"],
            "block_type": "image",
            "image_url": "https://example.com/art.webp",
            "image_credit_url": "https://x.com/artist/status/1",
            "image_credit_label": "Görsel Sahibi",
        },
    )
    assert img.status_code == 200

    note = studio_client.post(
        f"/api/chapters/{ch_id}/blocks",
        json={
            "after_block_id": img.json()["id"],
            "block_type": "translator_note",
            "translated_tr": "Japoncada kelime oyunu var.",
            "note_style": "inline",
        },
    )
    assert note.status_code == 200

    after = studio_client.get(f"/api/chapters/{ch_id}/blocks").json()
    assert [b["block_type"] for b in after] == [
        "paragraph",
        "scene_break",
        "image",
        "translator_note",
        "paragraph",
    ]


def test_image_upload_validates_mime_and_requires_auth(studio_client):
    ch_id = _setup_admin_with_chapter(studio_client)
    # Minimal valid PNG header
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32

    bad = studio_client.post(
        f"/api/chapters/{ch_id}/uploads",
        files={"file": ("evil.svg", b"<svg></svg>", "image/svg+xml")},
    )
    assert bad.status_code == 400

    ok = studio_client.post(
        f"/api/chapters/{ch_id}/uploads",
        files={"file": ("scene.png", png_bytes, "image/png")},
    )
    assert ok.status_code == 200
    filename = ok.json()["filename"]

    # Authenticated user can fetch it
    assert studio_client.get(f"/api/uploads/{filename}").status_code == 200

    # Logged-out user cannot fetch it
    studio_client.post("/api/auth/logout")
    assert studio_client.get(f"/api/uploads/{filename}").status_code == 401


def test_glossary_verify_edit_and_apply_to_chapter(studio_client):
    ch_id = _setup_admin_with_chapter(studio_client)
    blocks = studio_client.get(f"/api/chapters/{ch_id}/blocks").json()
    studio_client.patch(
        f"/api/blocks/{blocks[1]['id']}",
        json={"translated_tr": "Bir Şeytan Canavarı belirdi.", "version": 1},
    )

    with SessionLocal() as db:
        term = GlossaryTerm(jp_term="魔獣", tr_term="Şeytan Canavarı", category="creatures", status="unverified")
        db.add(term)
        db.commit()
        term_id = term.id

    ver = studio_client.post(f"/api/glossary/{term_id}/verify")
    assert ver.status_code == 200
    assert ver.json()["status"] == "verified"

    upd = studio_client.patch(
        f"/api/glossary/{term_id}",
        json={"tr_term": "İblis Canavarı", "apply_to_chapter_id": ch_id},
    )
    assert upd.status_code == 200
    assert upd.json()["term"]["tr_term"] == "İblis Canavarı"
    assert upd.json()["updated_blocks"] == 1

    blocks_after = studio_client.get(f"/api/chapters/{ch_id}/blocks").json()
    assert blocks_after[1]["translated_tr"] == "Bir İblis Canavarı belirdi."
