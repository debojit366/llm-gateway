import httpx


class AgentModelError(RuntimeError):
    pass


class OpenRouterAgentClient:
    """Return complete assistant messages, including OpenRouter tool-call metadata."""

    def __init__(self, client: httpx.AsyncClient, base_url: str, api_key: str, model: str):
        self.client = client
        self.url = f"{base_url.rstrip('/')}/chat/completions"
        self.api_key = api_key
        self.model = model

    async def reply(self, messages: list[dict], tools: list[dict]) -> dict:
        payload = {"model": self.model, "messages": messages, "stream": False, "max_tokens": 2048}
        if tools:
            payload.update(tools=tools, parallel_tool_calls=False)

        try:
            response = await self.client.post(
                self.url,
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=payload,
                timeout=30,
            )
            response.raise_for_status()
            message = response.json()["choices"][0]["message"]
            if message["role"] != "assistant":
                raise ValueError("Expected an assistant message")
            return message
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
            raise AgentModelError("Agent model request failed") from None
