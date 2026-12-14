"""
Google login + cookie sessions.

Flow:
  1. Frontend gets an ID token from the "Sign in with Google" button.
  2. POST /api/auth/google {credential} -> we verify it with Google's library,
     save/update the user, and set an httpOnly `session` cookie (7 days).
  3. The browser sends that cookie automatically on every request, so the user
     stays logged in. `get_current_user` reads it on protected routes.
"""
import os
from datetime import datetime, timedelta, timezone

import jwt
from dotenv import load_dotenv
from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from pydantic import BaseModel

from database import get_conn

load_dotenv()

SESSION_COOKIE = "session"
SESSION_DAYS = 7
JWT_ALGORITHM = "HS256"
USER_COLUMNS = "id, email, name, picture"  # what we send to the frontend

router = APIRouter(prefix="/api/auth", tags=["auth"])


class GoogleLoginBody(BaseModel):
    credential: str  # ID token from the Google button


def _session_secret() -> str:
    return os.environ["SESSION_SECRET"]


def verify_google_token(credential: str) -> dict:
    """Check the token is signed by Google, not expired, and made for OUR client id."""
    try:
        return id_token.verify_oauth2_token(
            credential, google_requests.Request(), os.environ["GOOGLE_CLIENT_ID"]
        )
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid Google token")


def set_session_cookie(response: Response, user_id: int) -> None:
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + timedelta(days=SESSION_DAYS)},
        _session_secret(),
        algorithm=JWT_ALGORITHM,
    )
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=SESSION_DAYS * 24 * 60 * 60,  # kept by the browser even after closing it
        httponly=True,                          # JS can't read it (protects against XSS)
        samesite="lax",                         # not sent on cross-site POSTs (CSRF)
        secure=os.environ.get("COOKIE_SECURE", "false").lower() == "true",  # HTTPS-only in prod
        path="/",
    )


@router.post("/google")
def login_with_google(body: GoogleLoginBody, response: Response):
    info = verify_google_token(body.credential)
    if not info.get("email_verified"):
        raise HTTPException(status_code=401, detail="Google email not verified")

    with get_conn() as conn:
        user = conn.execute(
            f"""
            INSERT INTO users (google_sub, email, name, picture)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (google_sub) DO UPDATE
              SET email = EXCLUDED.email, name = EXCLUDED.name, picture = EXCLUDED.picture
            RETURNING {USER_COLUMNS}
            """,
            (info["sub"], info["email"], info.get("name"), info.get("picture")),
        ).fetchone()

    set_session_cookie(response, user["id"])
    return user


def get_current_user(session: str | None = Cookie(default=None)) -> dict:
    """FastAPI dependency: `user = Depends(get_current_user)` on any protected route."""
    if not session:
        raise HTTPException(status_code=401, detail="Not logged in")
    try:
        payload = jwt.decode(session, _session_secret(), algorithms=[JWT_ALGORITHM])
        user_id = int(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, ValueError):  # expired, tampered, or malformed
        raise HTTPException(status_code=401, detail="Session expired or invalid")

    with get_conn() as conn:
        user = conn.execute(
            f"SELECT {USER_COLUMNS} FROM users WHERE id = %s", (user_id,)
        ).fetchone()
    if not user:
        raise HTTPException(status_code=401, detail="User no longer exists")
    return user


@router.get("/me")
def me(user: dict = Depends(get_current_user)):
    return user


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}
