from app.services import wordpress


def _setup_admin(client):
    client.post(
        "/api/auth/setup",
        json={"username": "admin", "display_name": "Admin", "password": "StrongPassword1!"},
    )


def test_gutenberg_renders_all_rezeroturkce_formats_and_escapes_xss(studio_client):
    _setup_admin(studio_client)
    ch = studio_client.post(
        "/api/chapters",
        json={
            "arc_number": 10,
            "chapter_key": "29",
            "title_tr": "Kısım X, Bölüm 29 – “Gri Yıldız Görevi”",
            "raw_jp_text": "「やあ」\n\nテスト",
        },
    ).json()
    ch_id = ch["id"]
    blocks = studio_client.get(f"/api/chapters/{ch_id}/blocks").json()

    # Dialogue with approved speaker
    studio_client.patch(
        f"/api/blocks/{blocks[0]['id']}",
        json={"translated_tr": "“Merhaba *__zonbi__*!”", "version": 1},
    )
    studio_client.post(
        f"/api/blocks/{blocks[0]['id']}/speaker",
        json={"action": "change", "speaker_name": "Subaru"},
    )

    # XSS attempt in second paragraph + dual speaker markdown
    studio_client.patch(
        f"/api/blocks/{blocks[1]['id']}",
        json={"translated_tr": "<script>alert(1)</script> **Natsumi:** “EMT!”", "version": 1},
    )

    # Scene break + external image + inline Ç.N. + footer note
    sb = studio_client.post(
        f"/api/chapters/{ch_id}/blocks",
        json={"after_block_id": blocks[1]["id"], "block_type": "scene_break"},
    ).json()
    img = studio_client.post(
        f"/api/chapters/{ch_id}/blocks",
        json={
            "after_block_id": sb["id"],
            "block_type": "image",
            "image_url": "https://www.rezeroturkce.com/wp-content/uploads/2026/12/art.webp",
            "image_credit_url": "https://x.com/artist/status/1",
            "image_credit_label": "Görsel Sahibi",
            "image_alt": "Bölüm çizimi",
        },
    ).json()
    note_inline = studio_client.post(
        f"/api/chapters/{ch_id}/blocks",
        json={
            "after_block_id": img["id"],
            "block_type": "translator_note",
            "translated_tr": "Japoncada kelime oyunu var.",
            "note_style": "inline",
        },
    ).json()
    studio_client.post(
        f"/api/chapters/{ch_id}/blocks",
        json={
            "after_block_id": note_inline["id"],
            "block_type": "translator_note",
            "translated_tr": "Bir bölümün daha sonuna geldik!",
            "note_style": "footer",
        },
    )

    exp = studio_client.get(f"/api/chapters/{ch_id}/export/gutenberg")
    assert exp.status_code == 200
    html = exp.json()["html"]
    assert exp.json()["local_images_warning"] == []
    assert "<!-- wp:paragraph -->" in html
    assert "<p><strong>Subaru:</strong> “Merhaba <em><u>zonbi</u></em>!”</p>" in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<script>" not in html
    assert "<strong>Natsumi:</strong> “EMT!”" in html
    assert '<p class="has-text-align-center">△▼△▼△▼△</p>' in html
    assert '<figure class="wp-block-image aligncenter size-large">' in html
    assert '<figcaption class="wp-element-caption"><a href="https://x.com/artist/status/1">Görsel Sahibi</a></figcaption>' in html
    assert "<p><em>(<strong>Ç.N:</strong> Japoncada kelime oyunu var.)</em></p>" in html
    assert "<p># Bir bölümün daha sonuna geldik!</p>" in html


def test_local_image_export_emits_placeholder_and_warning(studio_client):
    _setup_admin(studio_client)
    ch_id = studio_client.post(
        "/api/chapters",
        json={"arc_number": 10, "chapter_key": "31", "raw_jp_text": "スバル。"},
    ).json()["id"]
    blocks = studio_client.get(f"/api/chapters/{ch_id}/blocks").json()

    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    up = studio_client.post(
        f"/api/chapters/{ch_id}/uploads",
        files={"file": ("art1.png", png_bytes, "image/png")},
    ).json()
    studio_client.post(
        f"/api/chapters/{ch_id}/blocks",
        json={
            "after_block_id": blocks[0]["id"],
            "block_type": "image",
            "image_local_path": up["filename"],
        },
    )

    exp = studio_client.get(f"/api/chapters/{ch_id}/export/gutenberg").json()
    assert len(exp["local_images_warning"]) == 1
    assert "/api/uploads/" not in exp["html"]
    assert "YUKLENECEK_GORSEL_" in exp["html"]
    assert "javascript:" not in exp["html"]

    zip_res = studio_client.get(f"/api/chapters/{ch_id}/export/images.zip")
    assert zip_res.status_code == 200
    assert zip_res.headers["content-type"] == "application/zip"


def test_wordpress_settings_ssrf_and_draft_push(studio_client, monkeypatch):
    _setup_admin(studio_client)
    monkeypatch.setattr(
        wordpress.socket,
        "getaddrinfo",
        lambda host, *a, **kw: [(2, 1, 6, "", ("93.184.216.34", 443))],
    )
    # Non-HTTPS must be rejected
    bad_wp = studio_client.put(
        "/api/settings/wordpress",
        json={"site_url": "http://localhost:8080", "username": "admin", "app_password": "abcd 1234"},
    )
    assert bad_wp.status_code == 400

    ok_wp = studio_client.put(
        "/api/settings/wordpress",
        json={
            "site_url": "https://www.rezeroturkce.com",
            "username": "editor_bot",
            "app_password": "xxxx yyyy zzzz",
        },
    )
    assert ok_wp.status_code == 200
    assert "xxxx yyyy zzzz" not in ok_wp.text

    ch_id = studio_client.post(
        "/api/chapters",
        json={"arc_number": 10, "chapter_key": "32", "title_tr": "Kısım X, Bölüm 32", "raw_jp_text": "テスト"},
    ).json()["id"]
    blocks = studio_client.get(f"/api/chapters/{ch_id}/blocks").json()
    studio_client.patch(f"/api/blocks/{blocks[0]['id']}", json={"translated_tr": "Deneme paragrafı.", "version": 1})

    captured = {}

    def fake_push(site_url, username, app_password, *, title, content_html, existing_post_id=None, local_files=None):
        captured["site_url"] = site_url
        captured["status_check"] = True
        captured["content_html"] = content_html
        captured["existing_post_id"] = existing_post_id
        return {"post_id": existing_post_id or 10555, "post_url": "https://www.rezeroturkce.com/?p=10555&preview=true"}

    monkeypatch.setattr(wordpress, "push_draft_to_wordpress", fake_push)

    r1 = studio_client.post(f"/api/chapters/{ch_id}/publish/wordpress")
    assert r1.status_code == 200
    assert r1.json()["wp_post_id"] == 10555
    assert captured["existing_post_id"] is None

    # Second push updates existing draft
    r2 = studio_client.post(f"/api/chapters/{ch_id}/publish/wordpress")
    assert r2.status_code == 200
    assert captured["existing_post_id"] == 10555
