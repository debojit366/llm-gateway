import asyncio
from datetime import datetime, timezone
from hashlib import scrypt
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr
from pymongo.errors import DuplicateKeyError

from app.core.security import api_key_digest
from app.core.web_session import require_frontend_origin, session_user_id, set_session_cookie
from app.db.mongo import db_helper
from app.services.rate_limiter import check_rate_limit

router = APIRouter()
password_workers = asyncio.Semaphore(2)


class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_]+$")
    password: SecretStr


def checked_password(credentials: Credentials) -> str:
    password = credentials.password.get_secret_value()
    if not 12 <= len(password) <= 128:
        raise HTTPException(400, "Use a password with 12–128 characters.")
    return password


async def password_digest(password: str, salt: bytes) -> bytes:
    async with password_workers:
        return await asyncio.to_thread(
            scrypt, password.encode(), salt=salt, n=2**15, r=8, p=3,
            maxmem=64 * 1024 * 1024, dklen=64,
        )


async def start_session(request: Request, response: Response, user: dict, origin: str):
    response.headers["Cache-Control"] = "no-store"
    await set_session_cookie(request, response, user["_id"], secure=origin.startswith("https://"))
    return {"name": user["username"]}


@router.post("/accounts", status_code=201)
async def create_account(credentials: Credentials, request: Request, response: Response):
    origin = require_frontend_origin(request)
    password = checked_password(credentials)
    client = request.client.host if request.client else "unknown"
    await check_rate_limit(key=f"account-create:{client}", limit=15, window=600)
    salt = secrets.token_bytes(16)
    user = {
        "_id": f"local:{credentials.username.lower()}",
        "username": credentials.username,
        "password_salt": salt,
        "password_hash": await password_digest(password, salt),
        "is_active": True,
        "created_at": datetime.now(timezone.utc),
    }
    try:
        await db_helper.db.users.insert_one(user)
    except DuplicateKeyError:
        raise HTTPException(409, "That username is already in use.") from None
    return await start_session(request, response, user, origin)


@router.post("/login")
async def login(credentials: Credentials, request: Request, response: Response):
    origin = require_frontend_origin(request)
    password = checked_password(credentials)
    client = request.client.host if request.client else "unknown"
    user_id = f"local:{credentials.username.lower()}"
    await check_rate_limit(key=f"account-login:{client}", limit=40, window=60)
    await check_rate_limit(key=f"account-login:{client}:{user_id}", limit=10, window=300)
    user = await db_helper.db.users.find_one({"_id": user_id, "is_active": True})
    salt = user["password_salt"] if user else bytes(16)
    expected = user["password_hash"] if user else bytes(64)
    digest = await password_digest(password, salt)
    if not secrets.compare_digest(digest, expected) or user is None:
        raise HTTPException(401, "Incorrect username or password.")
    return await start_session(request, response, user, origin)


async def browser_user(request: Request) -> dict:
    user_id = await session_user_id(request)
    user = await db_helper.db.users.find_one({"_id": user_id, "is_active": True}) if user_id else None
    if user is None:
        raise HTTPException(401, "Sign in to manage your API key.")
    return user


def key_filter(user: dict) -> dict:
    return {"_id": user["_id"], "is_active": True}


@router.get("/api-key")
async def get_api_key(response: Response, user: dict = Depends(browser_user)):
    response.headers["Cache-Control"] = "no-store"
    return {"active": bool(user.get("api_key_hash") or user.get("api_key"))}


@router.post("/api-key", status_code=201)
async def create_api_key(request: Request, response: Response, user: dict = Depends(browser_user)):
    require_frontend_origin(request)
    key = f"gw_{secrets.token_urlsafe(32)}"
    result = await db_helper.db.users.update_one(
        {**key_filter(user), "api_key_hash": {"$exists": False}, "api_key": {"$exists": False}},
        {"$set": {"api_key_hash": api_key_digest(key)}},
    )
    if not result.modified_count:
        raise HTTPException(409, "An API key already exists. Revoke it before creating another.")
    response.headers["Cache-Control"] = "no-store"
    return {"key": key}


@router.delete("/api-key", status_code=204)
async def revoke_api_key(request: Request, user: dict = Depends(browser_user)):
    require_frontend_origin(request)
    await db_helper.db.users.update_one(key_filter(user), {"$unset": {"api_key_hash": "", "api_key": ""}})
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
