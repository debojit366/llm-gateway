"""Send cache operations to a Pinecone index."""

import httpx

from app.core.config import settings

VECTOR_SIZE = 768


def pinecone_enabled() -> bool:
    return bool(settings.PINECONE_INDEX_HOST.strip() and settings.PINECONE_API_KEY.strip())


async def pinecone_post(client: httpx.AsyncClient, path: str, payload: dict) -> dict:
    host = settings.PINECONE_INDEX_HOST.strip().rstrip("/")
    if "://" not in host:
        host = f"https://{host}"
    url = httpx.URL(host)
    if url.scheme != "https" or not url.host or url.path != "/" or url.query or url.fragment or url.userinfo:
        raise ValueError("PINECONE_INDEX_HOST must be an HTTPS index origin")
    response = await client.post(
        url.copy_with(path=path),
        headers={
            "Api-Key": settings.PINECONE_API_KEY.strip(),
            "X-Pinecone-Api-Version": "2025-10",
        },
        json=payload,
        timeout=5,
    )
    response.raise_for_status()
    return response.json()
