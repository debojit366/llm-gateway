# OpenRouter Chat Gateway

The async FastAPI gateway serves Meta Muse Ember 1.1 Free (`meta/muse-ember-1.1:free`) through OpenRouter at
`POST /api/v1/chat/completions`. Send your messages directly.
Responses stream over SSE. Authenticate gateway requests with `X-API-KEY`.

The gateway masks PII in chat messages, rate-limits requests using Redis, and
stores analytics in MongoDB. Eligible single-message prompts use Redis exact
matching and Qdrant semantic matching with embeddings through OpenRouter. Each chat model has its own cache namespace and collection. Historical analytics remain in MongoDB.

## Run locally

In the root `.env` file, set `OPENROUTER_API_KEY`. Run `docker compose up --build`.
The gateway listens on port 8000. Run `npm install` and `npm run dev` from `llm-gateway-ui` to open the chat and analytics frontend. Enter your gateway API key in Connection.

## Order support agent

Set `AGENT_MODEL` in `.env` to an OpenRouter model that supports tool calls. Set
`AGENT_CARRIER_URL` to a tracking endpoint that accepts
`GET ?tracking_number=...` and returns JSON such as `{"status":"in_transit"}`.
Supported statuses are `pending`, `shipped`, `in_transit`, `out_for_delivery`,
`delivered`, `delayed`, and `exception`. Set `AGENT_CARRIER_TOKEN` if the endpoint
expects Bearer authentication. If the carrier uses a different contract, adapt
`get_shipping_status` in `app/agents/tools_server.py`.

Run `docker compose --profile agents up --build`. The profile adds PostgreSQL for
the run queue and LangGraph checkpoints. Compose supplies a connection string
for local development. Set `AGENT_DATABASE_URL` to use your own PostgreSQL
instance. Agent routes return 503 while `AGENT_MODEL` is unset.

Add an order to the gateway's MongoDB `orders` collection using the registered
user's MongoDB `_id` as a **string** for `owner_id`:

```javascript
db.orders.insertOne({
  owner_id: "<registered user ObjectId as a string>",
  order_id: "ORD-123",
  tracking_number: "<carrier tracking number>"
})
```

Send each request with the owner's `X-API-KEY` header. Set
`Content-Type: application/json` on POST requests.

| Request | Body or result |
| --- | --- |
| `POST /api/v1/agents/runs` | `{"order_id":"ORD-123","prompt":"Check shipping and create a support ticket about the delay."}` |
| `GET /api/v1/agents/runs/{run_id}` | Returns the queued, awaiting approval, completed, or failed status. |
| `POST /api/v1/agents/runs/{run_id}/approvals/{approval_id}` | `{"decision":"approve"}` or `{"decision":"reject"}`. Use the pending `approval.id` from the status response. |

The worker uses a local MCP subprocess to query MongoDB and contact the carrier.
Once a run is awaiting approval, its owner can review the exact proposed ticket
arguments. An approved ticket goes into MongoDB's `support_tickets` collection
with the run ID as its unique `_id`. The same run endpoint accepts submissions
from a scheduler or webhook consumer. Send a UUID as the optional
`Idempotency-Key` header and reuse it when retrying the same submission.
