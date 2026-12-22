from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import httpx

from app.agents.runtime import agent_runtime
from app.api.v1.endpoints import accounts, agents, chat, analytics, auth, google_auth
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
    async with httpx.AsyncClient(
        limits=httpx.Limits(max_connections=100, max_keepalive_connections=20)
    ) as http_client:
        app.state.http_client = http_client
        await connect_to_mongo()
        try:
            async with agent_runtime(http_client) as runs:
                app.state.agent_runs = runs
                yield
        finally:
            await close_mongo_connection()


app = FastAPI(
    title="OpenRouter Chat Gateway",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Gateway-Model", "X-Gateway-Routing"],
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
app.include_router(accounts.router, prefix="/api/v1/auth", tags=["Authentication"])
app.include_router(google_auth.router, prefix="/api/v1/auth", tags=["Authentication"])
app.include_router(agents.router, prefix="/api/v1/agents", tags=["Agents"])

frontend = Path(__file__).resolve().parent.parent / "frontend"
if (frontend / "index.html").is_file():
    app.mount("/assets", StaticFiles(directory=frontend / "assets"), name="frontend-assets")

    @app.get("/", include_in_schema=False)
    @app.get("/create-account", include_in_schema=False)
    async def frontend_page():
        return FileResponse(frontend / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/favicon.svg", include_in_schema=False)
    async def favicon():
        return FileResponse(frontend / "favicon.svg")
