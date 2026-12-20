import json

from app.services import speaker_tagger


def _setup_chapter_with_dialogues(client):
    client.post(
        "/api/auth/setup",
        json={"username": "admin", "display_name": "Admin", "password": "StrongPassword1!"},
    )
    client.post(
        "/api/api-keys",
        json={"scope": "shared", "label": "Ortak", "api_key": "AIzaSySpeakerTestKey9999"},
    )
    ch = client.post(
        "/api/chapters",
        json={
            "arc_number": 10,
            "chapter_key": "30",
            "raw_jp_text": (
                "スバルは息を呑んだ。\n\n"
                "「待ってくれ、エミリア！」\n\n"
                "「何が起きたの？」\n\n"
                "「今説明する！」"
            ),
        },
    ).json()
    blocks = client.get(f"/api/chapters/{ch['id']}/blocks").json()
    tr_texts = [
        "Subaru nefesini tuttu.",
        "“Bekle beni, Emilia!”",
        "“Ne oldu?”",
        "“Şimdi açıklayacağım!”",
    ]
    for blk, txt in zip(blocks, tr_texts):
        client.patch(f"/api/blocks/{blk['id']}", json={"translated_tr": txt, "version": blk["version"]})
    return ch["id"], client.get(f"/api/chapters/{ch['id']}/blocks").json()


def test_approving_one_subaru_does_not_approve_other_subaru(studio_client, monkeypatch):
    ch_id, blocks = _setup_chapter_with_dialogues(studio_client)
    b_subaru_1 = blocks[1]["id"]
    b_emilia = blocks[2]["id"]
    b_subaru_2 = blocks[3]["id"]

    mock_json = json.dumps(
        [
            {"block_id": b_subaru_1, "speaker": "Subaru", "confidence": 0.95, "reason": "Önceki satırda Subaru"},
            {"block_id": b_emilia, "speaker": "Emilia", "confidence": 0.90, "reason": "Emilia yanıt veriyor"},
            {"block_id": b_subaru_2, "speaker": "Subaru", "confidence": 0.93, "reason": "Subaru açıklıyor"},
        ],
        ensure_ascii=False,
    )
    monkeypatch.setattr(speaker_tagger, "call_gemini", lambda *a, **kw: f"```json\n{mock_json}\n```")

    res = studio_client.post(f"/api/chapters/{ch_id}/suggest-speakers")
    assert res.status_code == 200
    assert res.json()["suggested_count"] == 3

    # Verify suggestions are pending and NOT auto-applied
    after_suggest = {b["id"]: b for b in studio_client.get(f"/api/chapters/{ch_id}/blocks").json()}
    assert after_suggest[b_subaru_1]["speaker_status"] == "pending"
    assert after_suggest[b_subaru_1]["speaker_name"] == ""
    assert after_suggest[b_subaru_2]["speaker_status"] == "pending"
    assert after_suggest[b_subaru_2]["speaker_name"] == ""

    # Approve ONLY the first Subaru dialogue
    ok = studio_client.post(f"/api/blocks/{b_subaru_1}/speaker", json={"action": "approve"})
    assert ok.status_code == 200
    assert ok.json()["speaker_name"] == "Subaru"
    assert ok.json()["speaker_status"] == "approved"

    # Second Subaru dialogue MUST remain pending and unapproved
    after_one = {b["id"]: b for b in studio_client.get(f"/api/chapters/{ch_id}/blocks").json()}
    assert after_one[b_subaru_1]["speaker_name"] == "Subaru"
    assert after_one[b_subaru_1]["speaker_status"] == "approved"
    assert after_one[b_subaru_2]["speaker_name"] == ""
    assert after_one[b_subaru_2]["speaker_status"] == "pending"

    # Change Emilia block to ??? and reject second Subaru block
    ch_res = studio_client.post(
        f"/api/blocks/{b_emilia}/speaker",
        json={"action": "change", "speaker_name": "???"},
    )
    assert ch_res.status_code == 200
    assert ch_res.json()["speaker_name"] == "???"
    assert ch_res.json()["speaker_status"] == "approved"

    rej_res = studio_client.post(f"/api/blocks/{b_subaru_2}/speaker", json={"action": "reject"})
    assert rej_res.status_code == 200
    assert rej_res.json()["speaker_name"] == ""
    assert rej_res.json()["speaker_status"] == "rejected"


def test_malformed_gemini_json_degrades_gracefully(studio_client, monkeypatch):
    ch_id, blocks = _setup_chapter_with_dialogues(studio_client)
    b1 = blocks[1]["id"]
    broken = f'```json\n[{{"block_id": {b1}, "speaker": "Subaru", "confidence": 0.88, "reason": "ok"}}, {{"block_id": 999'
    monkeypatch.setattr(speaker_tagger, "call_gemini", lambda *a, **kw: broken)

    res = studio_client.post(f"/api/chapters/{ch_id}/suggest-speakers")
    assert res.status_code == 200
    assert res.json()["suggested_count"] == 1
