import secrets
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from redis.asyncio import Redis

from app.core.config import settings

SESSION_COOKIE = "gateway_session"
SESSION_PATH = "/api/v1"
SESSION_TTL = 8 * 60 * 60


def frontend_origin() -> str:
    uri = urlsplit(settings.GOOGLE_REDIRECT_URI)
    return f"{uri.scheme}://{uri.netloc}"


def require_frontend_origin(request: Request) -> None:
    if request.headers.get("origin") != frontend_origin():
        raise HTTPException(status_code=403, detail="Invalid request origin")


def session_store() -> Redis:
    return Redis.from_url(settings.REDIS_URL, decode_responses=True)


async def create_session(user_id: str, previous_token: str | None) -> str:
    token = secrets.token_urlsafe(32)
    async with session_store() as redis:
        async with redis.pipeline() as pipe:
            if previous_token:
                pipe.delete(f"web-session:{previous_token}")
            pipe.set(f"web-session:{token}", user_id, ex=SESSION_TTL)
            await pipe.execute()
    return token


async def session_user_id(request: Request) -> str | None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        async with session_store() as redis:
            return await redis.get(f"web-session:{token}")
    return None


async def revoke_session(request: Request) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        async with session_store() as redis:
            await redis.delete(f"web-session:{token}")
