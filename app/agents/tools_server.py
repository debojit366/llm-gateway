import logging
import os
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx
from mcp.server.fastmcp import Context, FastMCP
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from pymongo.errors import DuplicateKeyError

from app.agents.contracts import OrderId, TicketReason, TrackingNumber
from app.db.mongo import DEFAULT_MONGO_URL


@dataclass
class ToolResources:
    db: AsyncIOMotorDatabase
    http: httpx.AsyncClient
    carrier_url: str
    carrier_token: str


@asynccontextmanager
async def open_resources(_server: FastMCP):
    mongo = AsyncIOMotorClient(
        os.getenv("MONGODB_URL", DEFAULT_MONGO_URL), serverSelectionTimeoutMS=5000
    )
    try:
        async with httpx.AsyncClient(timeout=8) as http:
            yield ToolResources(
                mongo.get_default_database(),
                http,
                os.getenv("AGENT_CARRIER_URL", ""),
                os.getenv("AGENT_CARRIER_TOKEN", ""),
            )
    finally:
        mongo.close()


mcp = FastMCP("order-support", lifespan=open_resources)
SHIPPING_STATUSES = {"pending", "shipped", "in_transit", "out_for_delivery", "delivered", "delayed", "exception"}


@mcp.tool()
async def get_order(owner: str, order_id: OrderId, ctx: Context) -> dict[str, str | None]:
    resources: ToolResources = ctx.request_context.lifespan_context
    order = await resources.db.orders.find_one(
        {"owner_id": owner, "order_id": order_id},
        {"_id": 0, "tracking_number": 1},
    )
    if order is None:
        return {"error": "Order not found"}
    return {"order_id": order_id, "tracking_number": order.get("tracking_number")}


@mcp.tool()
async def get_shipping_status(
    owner: str, order_id: OrderId, tracking_number: TrackingNumber, ctx: Context
) -> dict[str, str]:
    resources: ToolResources = ctx.request_context.lifespan_context
    order = await resources.db.orders.find_one(
        {"owner_id": owner, "order_id": order_id, "tracking_number": tracking_number},
        {"_id": 1},
    )
    if order is None:
        return {"error": "Tracking number not found for this order"}
    if not resources.carrier_url:
        return {"error": "Carrier integration is not configured"}
    headers = {"Authorization": f"Bearer {resources.carrier_token}"} if resources.carrier_token else {}
    try:
        response = await resources.http.get(
            resources.carrier_url, params={"tracking_number": tracking_number}, headers=headers
        )
        response.raise_for_status()
        status = response.json()["status"]
        if not isinstance(status, str) or status not in SHIPPING_STATUSES:
            raise ValueError("Unknown carrier status")
    except (ValueError, TypeError, KeyError, httpx.HTTPError):
        return {"error": "Carrier status unavailable"}
    return {"status": status}


@mcp.tool()
async def create_support_ticket(
    owner: str, order_id: OrderId, reason: TicketReason, run_id: str, ctx: Context
) -> dict[str, str]:
    resources: ToolResources = ctx.request_context.lifespan_context
    order = await resources.db.orders.find_one({"owner_id": owner, "order_id": order_id}, {"_id": 1})
    if order is None:
        return {"error": "Order not found"}
    ticket = {"_id": run_id, "owner_id": owner, "order_id": order_id, "reason": reason}
    try:
        await resources.db.support_tickets.insert_one(ticket)
    except DuplicateKeyError:
        existing = await resources.db.support_tickets.find_one(ticket, {"_id": 1})
        if existing is None:
            raise ValueError("Ticket already exists with different details") from None
    return {"ticket_id": run_id}


if __name__ == "__main__":
    logging.getLogger("httpx").setLevel(logging.WARNING)
    mcp.run(transport="stdio")
