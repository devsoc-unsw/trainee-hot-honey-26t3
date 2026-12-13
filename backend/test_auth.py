"""
Tests for Google login + cookie sessions.

Google itself is faked: `fake_google` replaces google-auth's
verify_oauth2_token, so tests need no network or real Google account.
Everything else (our routes, JWT sessions, cookies, Postgres) is real.
"""
import os
from datetime import datetime, timedelta, timezone

import jwt
import pytest

import auth
from database import get_conn

GOOD_TOKEN = "good-google-token"


def google_user(**overrides):
    user = {
        "sub": "google-sub-123",
        "email": "tester@example.com",
        "email_verified": True,
        "name": "Tester",
        "picture": "https://example.com/pic.png",
    }
    user.update(overrides)
    return user


@pytest.fixture
def fake_google(monkeypatch):
    """Pretend to be Google. Set `fake_google.user` to change who logs in."""

    class FakeGoogle:
        user = google_user()
        calls = []

        def verify(self, token, request, audience):
            self.calls.append({"token": token, "audience": audience})
            if token != GOOD_TOKEN:
                raise ValueError("Wrong number of segments in token")
            return self.user

    fake = FakeGoogle()
    monkeypatch.setattr(auth.id_token, "verify_oauth2_token", fake.verify)
    return fake


def login(client, token=GOOD_TOKEN):
    return client.post("/api/auth/google", json={"credential": token})


def use_cookie(client, value):
    """Replace whatever session cookie the client has (like editing it in DevTools)."""
    client.cookies.clear()
    client.cookies.set("session", value)


def make_session(user_id, expires_in):
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + expires_in},
        os.environ["SESSION_SECRET"],
        algorithm="HS256",
    )


# ---------- not logged in ----------


def test_me_without_cookie_is_401(client):
    res = client.get("/api/auth/me")
    assert res.status_code == 401


# ---------- POST /api/auth/google ----------


def test_login_rejects_invalid_google_token(client, fake_google):
    res = login(client, token="garbage")
    assert res.status_code == 401
    assert "session" not in res.cookies


def test_login_checks_token_was_issued_for_our_client_id(client, fake_google):
    login(client)
    assert fake_google.calls[0]["audience"] == os.environ["GOOGLE_CLIENT_ID"]


def test_login_rejects_unverified_email(client, fake_google):
    fake_google.user = google_user(email_verified=False)
    res = login(client)
    assert res.status_code == 401
    assert "session" not in res.cookies


def test_login_requires_credential_field(client, fake_google):
    res = client.post("/api/auth/google", json={})
    assert res.status_code == 422


def test_login_returns_user_and_saves_to_db(client, fake_google):
    res = login(client)

    assert res.status_code == 200
    body = res.json()
    assert body["email"] == "tester@example.com"
    assert body["name"] == "Tester"
    assert isinstance(body["id"], int)
    assert "google_sub" not in body  # internal id stays on the server

    with get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE google_sub = %s", ("google-sub-123",)).fetchone()
    assert row["email"] == "tester@example.com"


def test_login_sets_secure_session_cookie(client, fake_google):
    res = login(client)

    cookie = res.headers["set-cookie"].lower()
    assert cookie.startswith("session=")
    assert "httponly" in cookie            # JS cannot read it
    assert "samesite=lax" in cookie        # CSRF protection
    assert "max-age=604800" in cookie      # remembered for 7 days
    assert "path=/" in cookie


def test_logging_in_again_updates_same_user_instead_of_duplicating(client, fake_google):
    first = login(client).json()

    fake_google.user = google_user(name="New Name", email="new@example.com")
    second = login(client).json()

    assert second["id"] == first["id"]
    assert second["name"] == "New Name"
    with get_conn() as conn:
        count = conn.execute("SELECT count(*) AS n FROM users").fetchone()["n"]
    assert count == 1


def test_different_google_accounts_get_different_users(client, fake_google):
    a = login(client).json()
    fake_google.user = google_user(sub="someone-else", email="other@example.com")
    b = login(client).json()
    assert a["id"] != b["id"]


# ---------- GET /api/auth/me (staying logged in) ----------


def test_me_returns_user_after_login(client, fake_google):
    user = login(client).json()

    res = client.get("/api/auth/me")  # TestClient resends the cookie, like a browser

    assert res.status_code == 200
    assert res.json() == user


def test_me_rejects_tampered_cookie(client):
    use_cookie(client, "not-a-real-token")
    assert client.get("/api/auth/me").status_code == 401


def test_me_rejects_cookie_signed_with_wrong_secret(client, fake_google):
    user_id = login(client).json()["id"]
    forged = jwt.encode({"sub": str(user_id), "exp": datetime.now(timezone.utc) + timedelta(days=1)},
                        "attacker-secret-that-is-long-enough-for-hs256", algorithm="HS256")
    use_cookie(client, forged)
    assert client.get("/api/auth/me").status_code == 401


def test_me_rejects_expired_session(client, fake_google):
    user_id = login(client).json()["id"]
    use_cookie(client, make_session(user_id, expires_in=timedelta(seconds=-1)))
    assert client.get("/api/auth/me").status_code == 401


def test_me_accepts_session_still_within_7_days(client, fake_google):
    user_id = login(client).json()["id"]
    use_cookie(client, make_session(user_id, expires_in=timedelta(days=6)))
    assert client.get("/api/auth/me").status_code == 200


def test_me_rejects_session_for_deleted_user(client, fake_google):
    user_id = login(client).json()["id"]
    with get_conn() as conn:
        conn.execute("DELETE FROM users WHERE id = %s", (user_id,))
    assert client.get("/api/auth/me").status_code == 401


# ---------- POST /api/auth/logout ----------


def test_logout_ends_session(client, fake_google):
    login(client)
    assert client.get("/api/auth/me").status_code == 200

    res = client.post("/api/auth/logout")

    assert res.status_code == 200
    assert client.get("/api/auth/me").status_code == 401


# ---------- get_current_user protects other routes ----------


def test_get_current_user_dependency_protects_routes(client, fake_google):
    from fastapi import Depends

    from main import app

    @app.get("/api/_test_protected")
    def protected(user=Depends(auth.get_current_user)):
        return {"hello": user["email"]}

    assert client.get("/api/_test_protected").status_code == 401
    login(client)
    assert client.get("/api/_test_protected").json() == {"hello": "tester@example.com"}
