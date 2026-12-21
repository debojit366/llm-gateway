from hashlib import sha256
from fastapi import Security, HTTPException, Request, status
from fastapi.security.api_key import APIKeyHeader
from app.db.mongo import db_helper
from typing import Dict, Any
from app.core.web_session import require_frontend_origin, session_user_id
from app.services.rate_limiter import check_rate_limit

API_KEY_HEADER = APIKeyHeader(name="X-API-KEY", auto_error=False)

def api_key_digest(key: str) -> str:
    return sha256(key.encode()).hexdigest()

async def verify_api_key(request: Request, api_key_header: str = Security(API_KEY_HEADER)) -> Dict[str, Any]:
    """Resolve the caller's gateway key or browser session and apply their quota."""
    if api_key_header is not None:
        if not 0 < len(api_key_header) <= 256:
            raise HTTPException(status_code=403, detail="Invalid credentials or deactivated account.")
        identity = {"$or": [{"api_key_hash": api_key_digest(api_key_header)}, {"api_key": api_key_header}]}
    else:
        user_id = await session_user_id(request)
        if not user_id:
            raise HTTPException(status_code=401, detail="Sign in or provide an X-API-KEY header.")
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            require_frontend_origin(request)
        identity = {"_id": user_id}
    db = getattr(db_helper, "db", None)
    if db is None:
        raise HTTPException(status_code=500, detail="Database connection error")

    user = await db.users.find_one({**identity, "is_active": True})

    if not user:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid credentials or deactivated account."
        )
    await check_rate_limit(
        key=f"user:{user['_id']}",
        limit=30,
        window=60,
    )

    return user
