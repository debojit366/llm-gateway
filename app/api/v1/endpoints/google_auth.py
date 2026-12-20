import base64
import hashlib
import secrets
from datetime import datetime, timezone
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse

from app.core.config import settings
from app.core.web_session import (
    SESSION_COOKIE, SESSION_PATH, SESSION_TTL, create_session, frontend_origin,
    require_frontend_origin, revoke_session, session_store, session_user_id,
)
from app.db.mongo import db_helper

router = APIRouter()
STATE_COOKIE = "gateway_google_state"
CALLBACK_PATH = "/api/v1/auth/google/callback"
STATE_TTL = 600
PRIVATE_HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


def google_enabled() -> bool:
    return bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)


@router.get("/session")
async def get_session(request: Request, response: Response):
    response.headers.update(PRIVATE_HEADERS)
    user_id = await session_user_id(request)
    user = await db_helper.db.users.find_one({"_id": user_id, "is_active": True}) if user_id else None
    return {
        "google_sign_in": f"{frontend_origin()}/api/v1/auth/google/start" if google_enabled() else None,
        "user": {"name": user["username"]} if user else None,
    }


@router.post("/logout", status_code=204)
async def logout(request: Request):
    require_frontend_origin(request)
    await revoke_session(request)
    response = Response(status_code=204, headers=PRIVATE_HEADERS)
    response.delete_cookie(SESSION_COOKIE, path=SESSION_PATH)
    return response


@router.get("/google/start")
async def start_google():
    if not google_enabled():
        raise HTTPException(status_code=503, detail="Google sign-in is not configured.")
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    async with session_store() as redis:
        await redis.set(f"google-state:{state}", verifier, ex=STATE_TTL)
    query = urlencode({
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": settings.GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })
    response = RedirectResponse(f"https://accounts.google.com/o/oauth2/v2/auth?{query}", headers=PRIVATE_HEADERS)
    response.set_cookie(
        STATE_COOKIE, state, max_age=STATE_TTL, path=CALLBACK_PATH,
        httponly=True, secure=frontend_origin().startswith("https://"), samesite="lax",
    )
    return response


async def google_profile(request: Request, code: str, verifier: str) -> dict:
    client = request.app.state.http_client
    token = await client.post("https://oauth2.googleapis.com/token", data={
        "client_id": settings.GOOGLE_CLIENT_ID,
        "client_secret": settings.GOOGLE_CLIENT_SECRET,
        "redirect_uri": settings.GOOGLE_REDIRECT_URI,
        "grant_type": "authorization_code",
        "code": code,
        "code_verifier": verifier,
    })
    token.raise_for_status()
    profile = await client.get("https://openidconnect.googleapis.com/v1/userinfo", headers={
        "Authorization": f"Bearer {token.json()['access_token']}",
    })
    profile.raise_for_status()
    return profile.json()


@router.get("/google/callback")
async def finish_google(request: Request, state: str = "", code: str = ""):
    origin = frontend_origin()
    response = RedirectResponse(f"{origin}/?login_error=google", headers=PRIVATE_HEADERS)
    response.delete_cookie(STATE_COOKIE, path=CALLBACK_PATH)
    expected = request.cookies.get(STATE_COOKIE, "")
    if not google_enabled() or not state or not secrets.compare_digest(state.encode(), expected.encode()):
        return response
    async with session_store() as redis:
        verifier = await redis.getdel(f"google-state:{state}")
    if not verifier or not code:
        return response
    try:
        profile = await google_profile(request, code, verifier)
    except (httpx.HTTPError, ValueError, KeyError):
        return response
    subject = profile.get("sub")
    email = profile.get("email")
    if not subject or not email or profile.get("email_verified") is not True:
        return response

    # Google accounts are keyed by Google's stable subject, independent of legacy key accounts.
    user_id = f"google:{subject}"
    user = await db_helper.db.users.find_one_and_update(
        {"_id": user_id},
        {"$setOnInsert": {"is_active": True, "created_at": datetime.now(timezone.utc)},
         "$set": {"email": email, "username": profile.get("name") or email}},
        upsert=True, return_document=True,
    )
    if not user["is_active"]:
        return response
    token = await create_session(user_id, request.cookies.get(SESSION_COOKIE))
    response.headers["location"] = f"{origin}/"
    response.set_cookie(
        SESSION_COOKIE, token, max_age=SESSION_TTL, path=SESSION_PATH,
        httponly=True, secure=origin.startswith("https://"), samesite="lax",
    )
    return response
