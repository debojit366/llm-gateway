import json
from app.services.analytics_service import save_request_analytics
from app.services.cache_service import save_to_semantic_cache

class OpenRouterParser:
    """Forward SSE events and collect the completed text and usage for background tasks."""
    async def parse(
        self,
        upstream_response,
        background_tasks,
        last_prompt,
        model_name,
        cacheable,
        user_id,
        client_ip,
        http_client,
        routing=None,
    ):
        full_text = ""
        complete = False
        usage = {}
        try:
            async for line in upstream_response.aiter_lines():
                if not line or not line.startswith("data:"):
                    continue

                data_str = line[len("data:"):].strip()

                if data_str == "[DONE]":
                    complete = True
                    yield b"data: [DONE]\n\n"
                    break

                try:
                    chunk = json.loads(data_str)
                    # The final usage event can contain an empty choices array.
                    usage = chunk.get("usage") or usage
                    if chunk.get("error"):
                        yield f"data: {data_str}\n\n".encode("utf-8")
                        break
                    delta = chunk["choices"][0]["delta"]
                    content = delta.get("content", "")
                    if content:
                        full_text += content
                except (KeyError, IndexError, json.JSONDecodeError):
                    pass

                yield f"data: {data_str}\n\n".encode("utf-8")
        finally:
            await upstream_response.aclose()
            # A disconnected or errored stream can contain partial text. Cache only completed streams.
            if complete and cacheable and last_prompt and full_text:
                background_tasks.add_task(
                    save_to_semantic_cache, last_prompt, full_text, model=model_name, client=http_client
                )
            background_tasks.add_task(
                save_request_analytics,
                user_id, client_ip, model_name, last_prompt, False,
                usage.get("total_tokens", len(full_text) // 4),
                usage.get("prompt_tokens", 0),
                usage.get("completion_tokens", 0),
                usage.get("cost"),
                routing=routing,
            )
