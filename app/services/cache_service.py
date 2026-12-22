"""Look up cached responses in Redis and Pinecone."""

import hashlib
import json
import logging

import httpx
from redis.asyncio import Redis

from app.core.config import settings
from app.db.pinecone_client import pinecone_enabled, pinecone_post
from app.services.embedding_service import get_embedding

logger = logging.getLogger(__name__)
redis_client = Redis.from_url(settings.REDIS_URL, encoding="utf-8", decode_responses=True)
EXACT_TTL = 86400
PINECONE_METADATA_LIMIT = 40 * 1024


def get_prompt_hash(prompt: str) -> str:
    return hashlib.md5(prompt.strip().lower().encode("utf-8")).hexdigest()


async def check_semantic_cache(
    prompt: str,
    threshold: float = 0.88,
    *,
    model: str = settings.CHAT_MODEL,
    client: httpx.AsyncClient,
) -> tuple[str | None, float]:
    """Return a cached response and similarity score, or a miss with score zero."""
    prompt_clean = prompt.strip().lower()
    prompt_hash = get_prompt_hash(prompt_clean)
    namespace = settings.model_cache_namespace(model)
    exact_key = f"cache:{namespace}:exact:{prompt_hash}"

    try:
        cached_response = await redis_client.get(exact_key)
        if cached_response:
            return cached_response, 1.0
    except Exception:
        logger.warning("Redis cache lookup failed")

    if not pinecone_enabled():
        return None, 0.0

    try:
        vector = await get_embedding(prompt_clean)
        if not vector:
            return None, 0.0

        result = await pinecone_post(client, "/query", {
            "namespace": namespace,
            "vector": vector,
            "topK": 1,
            "includeMetadata": True,
        })
        matches = result.get("matches", [])
        if matches:
            match = matches[0]
            score = match["score"]
            cached_text = match.get("metadata", {}).get("response_text")
            if score >= threshold and isinstance(cached_text, str) and cached_text:
                try:
                    await redis_client.setex(exact_key, EXACT_TTL, cached_text)
                except Exception:
                    logger.warning("Redis cache promotion failed")
                return cached_text, score
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
        logger.warning("Pinecone cache lookup failed")

    return None, 0.0


async def save_to_semantic_cache(
    prompt: str,
    response_text: str,
    *,
    model: str = settings.CHAT_MODEL,
    client: httpx.AsyncClient,
) -> None:
    """Write a completed response to Redis and index its embedding in Pinecone."""
    if not prompt.strip() or not response_text.strip():
        return

    prompt_clean = prompt.strip().lower()
    prompt_hash = get_prompt_hash(prompt_clean)
    namespace = settings.model_cache_namespace(model)

    try:
        await redis_client.setex(f"cache:{namespace}:exact:{prompt_hash}", EXACT_TTL, response_text)
    except Exception:
        logger.warning("Redis cache write failed")

    metadata = {"response_text": response_text}
    if not pinecone_enabled() or len(json.dumps(metadata, ensure_ascii=False).encode()) > PINECONE_METADATA_LIMIT:
        return

    try:
        vector = await get_embedding(prompt_clean)
        if vector:
            await pinecone_post(client, "/vectors/upsert", {
                "namespace": namespace,
                "vectors": [{"id": prompt_hash, "values": vector, "metadata": metadata}],
            })
    except (httpx.HTTPError, ValueError):
        logger.warning("Pinecone cache write failed")
