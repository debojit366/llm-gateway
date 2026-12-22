from fastapi import HTTPException
import json
from app.providers.base_provider import BaseProvider
import uuid

from fastapi.responses import StreamingResponse

from app.providers.openrouter.client import OpenRouterClient
from app.services.cache_service import check_semantic_cache
from app.providers.openrouter.utils import create_openai_chunk
from app.providers.openrouter.parser import OpenRouterParser
from app.services.analytics_service import save_request_analytics
from app.services.chat_routing import route_chat
from app.core.config import settings


class OpenRouterProvider(BaseProvider):

    async def chat(
        self,
        request,
        payload,
        background_tasks,
        current_user,
    ):
        if not settings.OPENROUTER_API_KEY:
            raise HTTPException(503, "OpenRouter API key is not configured")

        body = payload.model_dump(exclude_none=True)
        body["stream"] = True
        body["usage"] = {"include": True}
        openai_messages = body.get("messages", [])
        http_client = request.app.state.http_client
        model_name, routing = await route_chat(openai_messages, http_client)
        body["model"] = model_name
        last_prompt = openai_messages[-1]["content"] if openai_messages else ""
        # The cache key contains only the prompt. History and custom sampling bypass it.
        cacheable = (
            len(openai_messages) == 1
            and openai_messages[0]["role"] == "user"
            and payload.temperature is None
        )

        user_id = str(current_user["_id"])
        client_ip = request.client.host if request.client else "unknown"
        chunk_id = f"chatcmpl-{uuid.uuid4().hex[:12]}"

        if cacheable and last_prompt:
            cached_text, score = await check_semantic_cache(last_prompt, model=model_name, client=http_client)
            if cached_text:
                # Use the same SSE format for cached and upstream responses.
                async def cached_streamer():
                    yield create_openai_chunk(chunk_id, model_name, cached_text, finish_reason=None).encode("utf-8")
                    yield create_openai_chunk(chunk_id, model_name, "", finish_reason="stop").encode("utf-8")
                    yield b"data: [DONE]\n\n"

                background_tasks.add_task(
                    save_request_analytics, user_id, client_ip, model_name, last_prompt, True, len(cached_text) // 4,
                    routing=routing,
                )
                print(f"⚡ [CACHE STREAMED - OPENROUTER] Match score: {score:.4f}")
                return StreamingResponse(
                    cached_streamer(), media_type="text/event-stream",
                    headers=routing_headers(model_name, routing),
                )

        client = OpenRouterClient(api_key=settings.OPENROUTER_API_KEY)
        try:
            upstream_response = await client.generate(http_client=http_client, payload=body)
        except HTTPException as error:
            if model_name == settings.CHAT_MODEL or error.status_code not in (404, 429, 500, 502, 503, 504):
                raise
            model_name = settings.CHAT_MODEL
            body["model"] = model_name
            routing["served_model"] = model_name
            routing["fallback"] = error.status_code
            upstream_response = await client.generate(http_client=http_client, payload=body)
        parser = OpenRouterParser()

        return StreamingResponse(
            parser.parse(
                upstream_response=upstream_response,
                background_tasks=background_tasks,
                last_prompt=last_prompt,
                model_name=model_name,
                cacheable=cacheable,
                user_id=user_id,
                client_ip=client_ip,
                http_client=http_client,
                routing=routing,
            ),
            status_code=upstream_response.status_code,
            media_type="text/event-stream",
            headers=routing_headers(model_name, routing),
        )


def routing_headers(model: str, routing: dict | None) -> dict:
    headers = {"X-Gateway-Model": model}
    if routing is not None:
        headers["X-Gateway-Routing"] = json.dumps(routing, separators=(",", ":"))
    return headers
