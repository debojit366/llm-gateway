import asyncio
import logging
from uuid import uuid4

import psycopg
from langgraph.types import Command
from psycopg.types.json import Jsonb

from app.agents.graph import SYSTEM_PROMPT
from app.agents.mcp_client import ToolExecutionError
from app.providers.openrouter.agent_client import AgentModelError


logger = logging.getLogger(__name__)

CREATE_RUNS = """
CREATE TABLE IF NOT EXISTS agent_runs (
    id uuid PRIMARY KEY,
    owner text NOT NULL,
    request_id uuid,
    order_id text NOT NULL,
    prompt text NOT NULL,
    status text NOT NULL DEFAULT 'queued',
    approval jsonb,
    decision text,
    result jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (owner, request_id)
)
"""

PUBLIC_FIELDS = "id AS run_id, order_id, status, approval, decision, result"


class AgentRuns:
    def __init__(self, pool, graph):
        self.pool = pool
        self.graph = graph

    async def start(self, owner, order_id, prompt, request_id):
        async with self.pool.connection() as conn:
            inserted = await conn.execute(
                f"""INSERT INTO agent_runs (id, owner, request_id, order_id, prompt)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (owner, request_id) DO NOTHING RETURNING {PUBLIC_FIELDS}""",
                (uuid4(), owner, request_id, order_id, prompt),
            )
            run = await inserted.fetchone()
            if run is not None:
                return run
            existing = await conn.execute(
                f"""SELECT {PUBLIC_FIELDS} FROM agent_runs
                    WHERE owner = %s AND request_id = %s AND order_id = %s AND prompt = %s""",
                (owner, request_id, order_id, prompt),
            )
            return await existing.fetchone()

    async def get(self, owner, run_id):
        async with self.pool.connection() as conn:
            result = await conn.execute(
                f"SELECT {PUBLIC_FIELDS} FROM agent_runs WHERE owner = %s AND id = %s",
                (owner, run_id),
            )
            return await result.fetchone()

    async def decide(self, owner, run_id, approval_id, decision):
        async with self.pool.connection() as conn:
            result = await conn.execute(
                f"""UPDATE agent_runs SET status = 'queued', decision = %s
                    WHERE owner = %s AND id = %s AND status = 'awaiting_approval' AND approval->>'id' = %s
                    RETURNING {PUBLIC_FIELDS}""",
                (decision, owner, run_id, approval_id),
            )
            return await result.fetchone()

    async def process_next(self):
        async with self.pool.connection() as conn, conn.transaction():
            result = await conn.execute(
                """SELECT * FROM agent_runs WHERE status = 'queued' ORDER BY created_at
                   LIMIT 1 FOR UPDATE SKIP LOCKED"""
            )
            run = await result.fetchone()
            if run is None:
                return False

            config = {"configurable": {"thread_id": str(run["id"])}}
            try:
                await self.advance(run, config)
                snapshot = await self.graph.aget_state(config)
                if snapshot.interrupts:
                    pending = snapshot.interrupts[0]
                    await conn.execute(
                        "UPDATE agent_runs SET status = 'awaiting_approval', approval = %s WHERE id = %s",
                        (Jsonb({"id": pending.id, **pending.value}), run["id"]),
                    )
                else:
                    await conn.execute(
                        "UPDATE agent_runs SET status = 'completed', result = %s WHERE id = %s",
                        (Jsonb(self.outcome(snapshot)), run["id"]),
                    )
            except psycopg.Error:
                raise
            except Exception as exc:
                snapshot = await self.graph.aget_state(config)
                if isinstance(exc, (AgentModelError, ToolExecutionError)):
                    message = str(exc)
                else:
                    logger.error("Agent run %s failed (%s)", run["id"], type(exc).__name__)
                    message = "Agent workflow failed"
                error = {"error": message, **self.outcome(snapshot)}
                await conn.execute(
                    "UPDATE agent_runs SET status = 'failed', result = %s WHERE id = %s",
                    (Jsonb(error), run["id"]),
                )
            return True

    async def advance(self, run, config):
        snapshot = await self.graph.aget_state(config)
        if snapshot.created_at is None:
            request = {
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": run["prompt"]},
                ],
                "run_id": str(run["id"]),
                "order_id": run["order_id"],
                "owner": run["owner"],
            }
        elif snapshot.interrupts:
            pending = snapshot.interrupts[0]
            if not run["decision"] or pending.id != run["approval"]["id"]:
                return
            request = Command(resume={pending.id: run["decision"]})
        elif snapshot.next:
            request = None
        else:
            return

        await self.graph.ainvoke(request, config, durability="sync", version="v2")

    @staticmethod
    def outcome(snapshot):
        return {
            "summary": snapshot.values.get("result"),
            "ticket_id": snapshot.values.get("ticket_id"),
        }

    async def work(self):
        while True:
            try:
                if await self.process_next():
                    continue
            except psycopg.Error as exc:
                logger.warning("Agent queue database operation failed (%s)", type(exc).__name__)
            await asyncio.sleep(0.5)
