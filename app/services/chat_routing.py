import asyncio
import logging
import math
import re
from time import perf_counter

import httpx
import numpy as np

from app.core.config import settings

logger = logging.getLogger(__name__)
CHECKPOINT = (
    "https://huggingface.co/routellm/mf_gpt4_augmented/resolve/"
    "5eb3dc745cbe7cb16ca342ceb83b7f6ecf8c77c5/model.safetensors"
)
SIMPLE_TASK = re.compile(
    r"^\s*(rewrite|extract|classify|summari[sz]e|translate|turn|shorten)\b", re.I
)
_projection = None
_checkpoint_lock = asyncio.Lock()


async def mf_score(prompt: str, client: httpx.AsyncClient) -> float:
    global _projection
    if _projection is None:
        async with _checkpoint_lock:
            if _projection is None:
                from safetensors.numpy import load

                weights = await client.get(CHECKPOINT, follow_redirects=True, timeout=5)
                weights.raise_for_status()
                tensors = load(weights.content)
                # The checkpoint uses GPT-4 and Mixtral as reference models for scoring.
                strong, weak = tensors["P.weight"][[24, 36]]
                contrast = strong / np.linalg.norm(strong) - weak / np.linalg.norm(weak)
                _projection = (tensors["classifier.0.weight"][0] * contrast) @ tensors["text_proj.0.weight"]
    response = await client.post(
        f"{settings.OPENROUTER_BASE_URL.rstrip('/')}/embeddings",
        headers={"Authorization": f"Bearer {settings.OPENROUTER_API_KEY}"},
        json={"model": "openai/text-embedding-3-small", "input": prompt, "dimensions": 1536},
        timeout=4,
    )
    response.raise_for_status()
    vector = np.asarray(response.json()["data"][0]["embedding"], dtype=np.float32)
    logit = float(_projection @ vector)
    if not math.isfinite(logit):
        raise ValueError("Invalid RouteLLM score")
    return 1 / (1 + math.exp(-max(-700, min(700, logit))))


async def route_chat(messages: list[dict], client: httpx.AsyncClient) -> tuple[str, dict | None]:
    default = settings.CHAT_MODEL
    if settings.ROUTING_MODE == "off":
        return default, None

    started = perf_counter()
    score = None
    selected = default
    reason = "conversation_context"
    if len(messages) == 1 and messages[0]["role"] == "user":
        prompt = messages[0]["content"]
        try:
            if settings.ROUTING_METHOD == "mf":
                # Bound the input sent to the embedding endpoint.
                if not 0 < len(prompt) <= 6000:
                    reason = "prompt_size"
                else:
                    score = await mf_score(prompt, client)
                    selected = default if score >= settings.ROUTING_THRESHOLD else settings.ROUTING_LIGHT_MODEL
                    reason = "threshold"
            elif len(prompt) <= 400 and SIMPLE_TASK.match(prompt) and "```" not in prompt:
                selected = settings.ROUTING_LIGHT_MODEL
                reason = "short_transformation"
            else:
                reason = "general_request"
        except Exception as error:
            logger.warning("RouteLLM scoring failed (%s)", type(error).__name__)
            reason = "router_unavailable"

    served = selected if settings.ROUTING_MODE == "live" else default
    return served, {
        "mode": settings.ROUTING_MODE,
        "method": settings.ROUTING_METHOD,
        "score": score,
        "selected_model": selected,
        "served_model": served,
        "reason": reason,
        "fallback": None,
        "latency_ms": round((perf_counter() - started) * 1000, 2),
    }
