import time
from fastapi import HTTPException
from redis.asyncio import Redis
from app.core.config import settings

r = Redis.from_url(settings.REDIS_URL, decode_responses=True)


async def check_rate_limit(
    key: str,
    limit: int,
    window: int
):
    """Count requests in a sliding window using a Redis sorted set per rate-limit key."""
    current_time = time.time()

    # Remove expired timestamps, count the current request, and refresh the key expiry.
    pipe = r.pipeline()

    pipe.zremrangebyscore(
        key,
        0,
        current_time - window
    )

    pipe.zadd(
        key,
        {str(current_time): current_time}
    )

    pipe.zcard(key)

    pipe.expire(
        key,
        window
    )

    _, _, request_count, _ = await pipe.execute()

    if request_count > limit:
        raise HTTPException(
            status_code=429,
            detail="Too many requests."
        )
