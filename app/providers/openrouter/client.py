import httpx
from fastapi import HTTPException
from app.core.config import settings

class OpenRouterClient:
    """Open the upstream chat stream and handle HTTP errors before SSE begins."""
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.base_url = settings.OPENROUTER_BASE_URL.rstrip("/")

    async def generate(self, http_client: httpx.AsyncClient, payload: dict):
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        req = http_client.build_request(
            "POST",
            f"{self.base_url}/chat/completions",
            headers=headers,
            json=payload,
        )
        try:
            response = await http_client.send(req, stream=True)
        except httpx.RequestError as exc:
            raise HTTPException(502, "OpenRouter request failed") from exc
        if response.is_error:
            await response.aclose()
            status = response.status_code
            if status in (401, 403):
                raise HTTPException(502, "OpenRouter rejected the gateway credentials")
            raise HTTPException(status, "OpenRouter rejected the request")
        return response
