from fastapi import APIRouter, Request, Body, BackgroundTasks, Depends
from pydantic import BaseModel, Field
from typing import List
from app.core.security import verify_api_key
from app.providers.openrouter.provider import OpenRouterProvider


router = APIRouter()
provider = OpenRouterProvider()

class ChatMessage(BaseModel):
    role: str = Field(..., description="Role of the message author")
    content: str = Field(..., description="The contents of the message")

class OpenRouterCompletionRequest(BaseModel):
    messages: List[ChatMessage] = Field(..., description="A list of messages comprising the conversation")
    temperature: float | None = Field(None, description="What sampling temperature to use")
    stream: bool = Field(True, description="Enable streaming response")

    class Config:
        json_schema_extra = {
            "example": {
                "messages": [{"role": "user", "content": "write your message here"}],
                "temperature": 0.7
            }
        }

@router.post("/completions")
async def proxy_completions(
    request: Request,
    background_tasks: BackgroundTasks,
    payload: OpenRouterCompletionRequest = Body(...),
    current_user: dict = Depends(verify_api_key),
):

    return await provider.chat(
        request=request,
        payload=payload,
        background_tasks=background_tasks,
        current_user=current_user,
    )