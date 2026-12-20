from datetime import datetime, timezone
from app.db.mongo import db_helper

async def save_request_analytics(
    user_id: str, client_ip: str, model: str, prompt: str, cache_hit: bool = False,
    total_tokens: int = 0, prompt_tokens: int = 0, completion_tokens: int = 0,
    upstream_cost: float | None = None,
    routing: dict | None = None,
):
    """Record usage after the response streams, using upstream cost when available."""
    db = getattr(db_helper, "db", None)
    if db is None:
        print("❌ Analytics Task: DB client missing")
        return

    try:
        if total_tokens == 0:
            total_tokens = len(prompt) // 4

        cost_usd = upstream_cost if upstream_cost is not None else 0.0

        log_entry = {
            "user_id": user_id,
            "client_ip": client_ip,
            "model": model,
            "prompt": prompt,
            "cache_hit": cache_hit,
            "timestamp": datetime.now(timezone.utc),
            "tokens_used": total_tokens,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "cost_usd": cost_usd,
        }

        if routing is not None:
            log_entry["routing"] = routing
        await db.logs.insert_one(log_entry)
        print(f"✅ [ANALYTICS LOGGED] Cache Hit: {cache_hit} | Tokens: {total_tokens} | Cost: ${cost_usd:.8f}")

    except Exception as e:
        print(f"❌ Error while saving request analytics background task: {e}")
