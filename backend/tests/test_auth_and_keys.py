from app.db import SessionLocal
from app.models import User
from app.routers.api_keys import resolve_api_keys_for_user


def test_bootstrap_setup_once_only(studio_client):
    st = studio_client.get("/api/auth/status")
    assert st.status_code == 200
    assert st.json()["needs_setup"] is True

    res = studio_client.post(
        "/api/auth/setup",
        json={"username": "admin", "display_name": "Yönetici", "password": "StrongPassword1!"},
    )
    assert res.status_code == 200
    assert res.json()["user"]["role"] == "admin"

    me = studio_client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["username"] == "admin"

    again = studio_client.post(
        "/api/auth/setup",
        json={"username": "admin2", "display_name": "İkinci", "password": "StrongPassword1!"},
    )
    assert again.status_code == 403


def test_invite_registration_and_role_permissions(studio_client):
    studio_client.post(
        "/api/auth/setup",
        json={"username": "admin", "display_name": "Admin", "password": "StrongPassword1!"},
    )

    inv = studio_client.post("/api/users/invites", json={"role": "translator", "expires_hours": 24})
    assert inv.status_code == 200
    token = inv.json()["token"]
    assert token

    # Logout admin and register translator with invite
    studio_client.post("/api/auth/logout")
    reg = studio_client.post(
        "/api/auth/register-invite",
        json={
            "token": token,
            "username": "cev1",
            "display_name": "Çevirmen 1",
            "password": "StrongPassword1!",
        },
    )
    assert reg.status_code == 200
    assert reg.json()["user"]["role"] == "translator"

    # Reusing invite token must fail
    reuse = studio_client.post(
        "/api/auth/register-invite",
        json={
            "token": token,
            "username": "cev2",
            "display_name": "Çevirmen 2",
            "password": "StrongPassword1!",
        },
    )
    assert reuse.status_code == 400

    # Translator cannot list users or add shared API key
    assert studio_client.get("/api/users").status_code == 403
    assert (
        studio_client.post(
            "/api/api-keys",
            json={"scope": "shared", "label": "Ortak", "api_key": "AIzaSySharedKey123456"},
        ).status_code
        == 403
    )

    # Translator CAN add personal API key
    pk = studio_client.post(
        "/api/api-keys",
        json={"scope": "personal", "label": "Kişisel", "api_key": "AIzaSyPersonalKey9876"},
    )
    assert pk.status_code == 200
    assert "AIzaSyPersonalKey9876" not in pk.text
    assert pk.json()["key_masked"] == "AIza...9876"


def test_api_keys_never_return_plaintext_and_hybrid_order(studio_client):
    studio_client.post(
        "/api/auth/setup",
        json={"username": "admin", "display_name": "Admin", "password": "StrongPassword1!"},
    )
    shared_secret = "AIzaSySharedPoolKey1111"
    personal_secret = "AIzaSyPersonalKey2222"

    r1 = studio_client.post(
        "/api/api-keys",
        json={"scope": "shared", "label": "Ekip Havuzu", "api_key": shared_secret},
    )
    assert r1.status_code == 200
    r2 = studio_client.post(
        "/api/api-keys",
        json={"scope": "personal", "label": "Kendi Anahtarım", "api_key": personal_secret},
    )
    assert r2.status_code == 200

    listing = studio_client.get("/api/api-keys")
    assert listing.status_code == 200
    assert shared_secret not in listing.text
    assert personal_secret not in listing.text

    with SessionLocal() as db:
        admin = db.query(User).filter(User.username == "admin").first()
        auto_keys = resolve_api_keys_for_user(db, admin, mode="auto")
        shared_only = resolve_api_keys_for_user(db, admin, mode="shared")
        personal_only = resolve_api_keys_for_user(db, admin, mode="personal")

    assert auto_keys == [personal_secret, shared_secret]
    assert shared_only == [shared_secret]
    assert personal_only == [personal_secret]
