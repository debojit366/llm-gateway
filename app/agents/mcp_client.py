import asyncio
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app.core.config import settings
from app.db.mongo import DEFAULT_MONGO_URL


class ToolExecutionError(RuntimeError):
    pass


class OrderMCPClient:
    def __init__(self):
        self.server = StdioServerParameters(
            command=sys.executable,
            args=["-m", "app.agents.tools_server"],
            cwd=Path(__file__).resolve().parents[2],
            env={
                "MONGODB_URL": os.getenv("MONGODB_URL", DEFAULT_MONGO_URL),
                "AGENT_CARRIER_URL": settings.AGENT_CARRIER_URL,
                "AGENT_CARRIER_TOKEN": settings.AGENT_CARRIER_TOKEN,
            },
        )

    async def call(self, name: str, arguments: dict) -> dict:
        try:
            async with asyncio.timeout(20):
                async with stdio_client(self.server) as (read, write):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        result = await session.call_tool(name, arguments)
        except Exception:
            raise ToolExecutionError(f"{name} could not reach the MCP server") from None
        if result.isError or not isinstance(result.structuredContent, dict):
            raise ToolExecutionError(f"{name} failed on the MCP server")
        return result.structuredContent
