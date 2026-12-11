import asyncio
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import httpx
from bson import ObjectId


class StubServices(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def send_json(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path != "/tracking" or parse_qs(url.query) != {"tracking_number": ["TRACK-123"]}:
            self.send_json({"error": "Unexpected tracking request"}, 400)
            return
        self.send_json({"status": "delayed"})

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        messages = [item for item in payload["messages"] if item["role"] == "tool"]
        expected = [
            ("get_order", {}),
            ("get_shipping_status", {"tracking_number": "TRACK-123"}),
            ("create_support_ticket", {"reason": "Delivery is delayed."}),
        ]
        if len(messages) < len(expected):
            name, arguments = expected[len(messages)]
            tools = {tool["function"]["name"] for tool in payload.get("tools", [])}
            if name not in tools:
                self.send_json({"error": f"Missing expected tool {name}"}, 400)
                return
            reply = {"content": None, "tool_calls": [{
                "id": f"call_{len(messages)}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }]}
        else:
            outcome = json.loads(messages[-1]["content"])
            reply = {"content": "Ticket created." if "ticket_id" in outcome else "Ticket rejected."}
        self.send_json({"choices": [{"message": {"role": "assistant", **reply}}]})


@contextmanager
def stub_services():
    with ThreadingHTTPServer(("127.0.0.1", 0), StubServices) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            worker.join()


@unittest.skipUnless(os.getenv("AGENT_TEST_DATABASE_URL"), "Requires a disposable PostgreSQL database")
class AgentWorkflowTest(unittest.IsolatedAsyncioTestCase):
    async def test_approval_survives_restart_and_creates_one_ticket(self):
        from app.core.config import settings
        from app.db.mongo import db_helper
        from app.main import app

        owner_id, other_id = ObjectId(), ObjectId()
        owner = {"X-API-KEY": f"test-{uuid4()}"}
        other = {"X-API-KEY": f"test-{uuid4()}"}
        order = {"order_id": f"ORD-{uuid4()}", "prompt": "Check shipping and open a support ticket."}
        owner_with_request = {**owner, "Idempotency-Key": str(uuid4())}
        path = "/api/v1/agents/runs"

        async def status(client, run_path, expected):
            for _ in range(12):
                response = await client.get(run_path, headers=owner)
                self.assertEqual(response.status_code, 200, response.text)
                run = response.json()
                if run["status"] in {expected, "failed"}:
                    self.assertEqual(run["status"], expected, run)
                    return run
                await asyncio.sleep(1)
            self.fail(f"{run_path} did not reach {expected}: {run}")

        with stub_services() as upstream, patch.multiple(
            settings,
            AGENT_MODEL="test-tool-model",
            AGENT_DATABASE_URL=os.environ["AGENT_TEST_DATABASE_URL"],
            OPENROUTER_BASE_URL=upstream,
            OPENROUTER_API_KEY="test-key",
            AGENT_CARRIER_URL=f"{upstream}/tracking",
        ):
            async with app.router.lifespan_context(app):
                try:
                    await db_helper.db.users.insert_many([
                        {"_id": owner_id, "api_key": owner["X-API-KEY"], "is_active": True},
                        {"_id": other_id, "api_key": other["X-API-KEY"], "is_active": True},
                    ])
                    await db_helper.db.orders.insert_one({
                        "owner_id": str(owner_id), "order_id": order["order_id"], "tracking_number": "TRACK-123",
                    })
                    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://app") as client:
                        first = await client.post(path, json=order, headers=owner_with_request)
                        self.assertEqual(first.status_code, 202, first.text)
                        run_id = first.json()["run_id"]
                        duplicate = await client.post(path, json=order, headers=owner_with_request)
                        self.assertEqual(duplicate.json()["run_id"], run_id)
                        conflict = await client.post(
                            path, json={**order, "prompt": "A different request."}, headers=owner_with_request
                        )
                        self.assertEqual(conflict.status_code, 409)
                        run_path = f"{path}/{run_id}"
                        pending = await status(client, run_path, "awaiting_approval")
                        approval = pending["approval"]
                        self.assertEqual(approval["arguments"], {
                            "order_id": order["order_id"], "reason": "Delivery is delayed.",
                        })
                        self.assertEqual(await db_helper.db.support_tickets.count_documents({"_id": run_id}), 0)
                except Exception:
                    await db_helper.db.users.delete_many({"_id": {"$in": [owner_id, other_id]}})
                    await db_helper.db.orders.delete_many({"owner_id": str(owner_id)})
                    raise

            async with app.router.lifespan_context(app):
                try:
                    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://app") as client:
                        approval_path = f"{run_path}/approvals/{approval['id']}"
                        decision = {"decision": "approve"}
                        hidden = await client.post(approval_path, json=decision, headers=other)
                        self.assertEqual(hidden.status_code, 404)
                        responses = await asyncio.gather(*[
                            client.post(approval_path, json=decision, headers=owner) for _ in range(2)
                        ])
                        self.assertEqual([response.status_code for response in responses], [202, 202])
                        completed = await status(client, run_path, "completed")
                        self.assertEqual(completed["result"]["ticket_id"], run_id)
                        self.assertEqual(await db_helper.db.support_tickets.count_documents({"_id": run_id}), 1)
                        changed = await client.post(approval_path, json={"decision": "reject"}, headers=owner)
                        self.assertEqual(changed.status_code, 409)

                        second = await client.post(path, json=order, headers=owner)
                        self.assertEqual(second.status_code, 202, second.text)
                        second_id = second.json()["run_id"]
                        second_path = f"{path}/{second_id}"
                        pending = await status(client, second_path, "awaiting_approval")
                        rejected = await client.post(
                            f"{second_path}/approvals/{pending['approval']['id']}",
                            json={"decision": "reject"},
                            headers=owner,
                        )
                        self.assertEqual(rejected.status_code, 202, rejected.text)
                        completed = await status(client, second_path, "completed")
                        self.assertIsNone(completed["result"]["ticket_id"])
                        self.assertEqual(await db_helper.db.support_tickets.count_documents({"_id": second_id}), 0)
                finally:
                    await db_helper.db.users.delete_many({"_id": {"$in": [owner_id, other_id]}})
                    await db_helper.db.orders.delete_many({"owner_id": str(owner_id)})
                    await db_helper.db.support_tickets.delete_many({"owner_id": str(owner_id)})
