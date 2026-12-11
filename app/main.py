from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import httpx

from app.api.v1.endpoints import chat, analytics, auth
from app.middlewares.pii_middleware import PIIMaskingMiddleware
from app.middlewares.rate_limit_middleware import RateLimitMiddleware
from app.db.mongo import connect_to_mongo, close_mongo_connection
import logging

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    force=True,   # overwrite uvicorn default config
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Share the upstream HTTP connection pool for the lifetime of the app."""
    app.state.http_client = httpx.AsyncClient(
        limits=httpx.Limits(
            max_connections=100,
            max_keepalive_connections=20
        )
    )

    await connect_to_mongo()

    yield

    await app.state.http_client.aclose()
    await close_mongo_connection()


app = FastAPI(
    title="OpenRouter Chat Gateway",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Starlette runs the last registered middleware first. Rate-limit chat before masking.
app.add_middleware(PIIMaskingMiddleware)
app.add_middleware(RateLimitMiddleware)


@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "provider": "openrouter"
    }


app.include_router(chat.router, prefix="/api/v1/chat", tags=["Chat"])
app.include_router(analytics.router, prefix="/api/v1/analytics", tags=["Analytics"])
app.include_router(auth.router, prefix="/api/v1/auth", tags=["Authentication"])
