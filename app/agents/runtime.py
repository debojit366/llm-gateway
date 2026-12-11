import asyncio
from contextlib import asynccontextmanager, suppress

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app.agents.graph import build_graph
from app.agents.mcp_client import OrderMCPClient
from app.agents.worker import AgentRuns, CREATE_RUNS
from app.core.config import settings
from app.providers.openrouter.agent_client import OpenRouterAgentClient
from app.utils.pii_masker import mask_pii_data


@asynccontextmanager
async def agent_runtime(http_client):
    if not settings.AGENT_MODEL:
        yield None
        return
    if not settings.AGENT_DATABASE_URL or not settings.OPENROUTER_API_KEY:
        raise RuntimeError("Agent runs require AGENT_DATABASE_URL and OPENROUTER_API_KEY")

    async with AsyncConnectionPool(
        settings.AGENT_DATABASE_URL,
        min_size=2,
        max_size=8,
        kwargs={"autocommit": True, "row_factory": dict_row, "prepare_threshold": 0},
        open=False,
    ) as pool:
        saver = AsyncPostgresSaver(pool)
        async with pool.connection() as conn, conn.transaction():
            await conn.execute("SELECT pg_advisory_xact_lock(82827301)")
            await conn.execute(CREATE_RUNS)
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS agent_queue_idx ON agent_runs (created_at) WHERE status = 'queued'"
            )
            await saver.setup()

        model = OpenRouterAgentClient(
            http_client, settings.OPENROUTER_BASE_URL, settings.OPENROUTER_API_KEY, settings.AGENT_MODEL
        )
        graph = build_graph(model, OrderMCPClient(), saver, mask_pii_data)
        runs = AgentRuns(pool, graph)
        worker = asyncio.create_task(runs.work())
        try:
            yield runs
        finally:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker
