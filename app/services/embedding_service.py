import logging

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


async def get_embedding(text: str) -> list[float] | None:
    """Generate a prompt vector for Qdrant. An upstream failure becomes a cache miss."""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(
                f"{settings.OPENROUTER_BASE_URL.rstrip('/')}/embeddings",
                headers={"Authorization": f"Bearer {settings.OPENROUTER_API_KEY}"},
                # Match the vector dimension configured for the Qdrant collection.
                json={"model": "openai/text-embedding-3-small", "input": text, "dimensions": 768},
            )
            response.raise_for_status()
            return response.json()["data"][0]["embedding"]
    except (httpx.HTTPError, ValueError, KeyError, IndexError):
        logger.warning("OpenRouter embedding request failed")
        return None
