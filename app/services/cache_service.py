"""Look up cached responses in Redis and Qdrant."""

import redis.asyncio as aioredis
import hashlib
import uuid
import asyncio
from app.core.config import settings
from app.services.embedding_service import get_embedding
from app.db.qdrant_client import qdrant_client, COLLECTION_NAME, VECTOR_SIZE
from qdrant_client.http.exceptions import UnexpectedResponse
from qdrant_client.models import Distance, PointStruct, VectorParams

redis_client = aioredis.from_url(
    settings.REDIS_URL,
    encoding="utf-8",
    decode_responses=True
)

def get_prompt_hash(prompt: str) -> str:
    return hashlib.md5(prompt.strip().lower().encode("utf-8")).hexdigest()

def get_point_id(prompt_hash: str) -> str:
    """Reuse the same Qdrant UUID when updating an existing prompt."""
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, prompt_hash))

async def check_semantic_cache(prompt: str, threshold: float = 0.88, *, model: str = settings.CHAT_MODEL):
    """Return a cached response and similarity score, or a miss with score zero."""
    prompt_clean = prompt.strip().lower()
    prompt_hash = get_prompt_hash(prompt_clean)
    namespace = settings.model_cache_namespace(model)
    collection = f"semantic_cache_{namespace}"

    # Redis handles normalized exact matches without an embedding request.
    try:
        cached_response = await redis_client.get(f"cache:{namespace}:exact:{prompt_hash}")
        if cached_response:
            print("🔥 [REDIS EXACT CACHE HIT]")
            return cached_response, 1.0
    except Exception as e:
        print(f"⚠️ Redis read error: {e}")


    try:
        query_vector = await get_embedding(prompt_clean)
        if not query_vector:
            print("⚠️ Embedding generation failed, skipping semantic cache.")
            return None, 0.0


        # Qdrant uses a synchronous client. Run its I/O off the event loop.
        loop = asyncio.get_running_loop()
        results = await loop.run_in_executor(
            None,
            lambda: qdrant_client.query_points(
                collection_name=collection,
                query=query_vector,
                limit=1,
                with_payload=True
            ).points
        )

        if results:
            best_match = results[0]
            score = best_match.score

            if score >= threshold:
                cached_text = best_match.payload.get("response_text")

                # Promote a semantic match so a repeated prompt can use Redis.
                try:
                    await redis_client.setex(f"cache:{namespace}:exact:{prompt_hash}", 86400, cached_text)
                except Exception:
                    pass

                print(f"🧠 [QDRANT SEMANTIC HIT] Score: {score:.4f} | Prompt: '{best_match.payload.get('prompt')}'")
                return cached_text, score

    except UnexpectedResponse as e:
        if e.status_code != 404:
            print(f"Semantic cache lookup failed: {e}")
    except Exception as e:
        print(f"⚠️ Semantic Cache Lookup Error: {e}")

    return None, 0.0


def upsert_cache_point(collection: str, point: PointStruct):
    if collection != COLLECTION_NAME and not qdrant_client.collection_exists(collection):
        try:
            qdrant_client.create_collection(
                collection_name=collection,
                vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE),
            )
        except UnexpectedResponse as error:
            if error.status_code != 409:
                raise
    qdrant_client.upsert(collection_name=collection, points=[point])


async def save_to_semantic_cache(prompt: str, response_text: str, *, model: str = settings.CHAT_MODEL):
    """Write a completed response to Redis and store its prompt vector in Qdrant."""
    if not prompt.strip() or not response_text.strip():
        return

    prompt_clean = prompt.strip().lower()
    prompt_hash = get_prompt_hash(prompt_clean)
    point_id = get_point_id(prompt_hash)
    namespace = settings.model_cache_namespace(model)

    try:
        await redis_client.setex(f"cache:{namespace}:exact:{prompt_hash}", 86400, response_text)
        print(f"💾 [REDIS CACHE SAVED] Hash: {prompt_hash}")

        embedding = await get_embedding(prompt_clean)

        if embedding:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(
                None,
                upsert_cache_point,
                f"semantic_cache_{namespace}",
                PointStruct(
                    id=point_id,
                    vector=embedding,
                    payload={"prompt": prompt, "prompt_hash": prompt_hash, "response_text": response_text},
                ),
            )
            print(f"💾 [QDRANT CACHE SAVED] Prompt: '{prompt}'")
        else:
            print("❌ Failed to save semantic cache — empty embedding.")

    except Exception as e:
        print(f"⚠️ Error while saving cache layer: {e}")
