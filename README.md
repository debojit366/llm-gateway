# OpenRouter Chat Gateway

The async FastAPI gateway serves NVIDIA Nemotron 3.5 Lightning Free (`nvidia/nemotron-3.5-lightning:free`) through OpenRouter at
`POST /api/v1/chat/completions`. Send your messages directly.
Responses stream over SSE. Authenticate gateway requests with `X-API-KEY`.

The gateway masks PII in chat messages, rate-limits requests using Redis, and
stores analytics in MongoDB. Eligible single-message prompts use Redis exact
matching and Qdrant semantic matching with embeddings through OpenRouter. Each chat model has its own cache namespace and collection. Historical analytics remain in MongoDB.

## Run locally

In the root `.env` file, set `OPENROUTER_API_KEY`. Run `docker compose up --build`.
The gateway listens on port 8000. Run `npm install` and `npm run dev -- --host 127.0.0.1 --port 5173 --strictPort` from `llm-gateway-ui`, then open [the login page](http://127.0.0.1:5173/). Sign in with an existing gateway API key or configure Google sign-in below.

## Google sign-in

1. Configure Branding and Audience in [Google Auth Platform](https://console.cloud.google.com/auth/overview). If your audience is External and the app is in Testing, add the Google accounts that should be able to sign in as test users.
2. Create an OAuth client of type **Web application**. Add `http://127.0.0.1:5173/api/v1/auth/google/callback` under **Authorized redirect URIs**. The server-side flow does not require an Authorized JavaScript origin.
3. Set `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, and `GOOGLE_REDIRECT_URI` in the root `.env`. Keep the client secret in the backend environment. Run `docker compose up -d --force-recreate gateway` to apply the settings.
4. Open the login page and select **Continue with Google**. Google sign-in creates its own gateway account. To see history associated with an existing API key, sign in with that key.

For an HTTPS deployment, use the public frontend origin in `GOOGLE_REDIRECT_URI`, keep the `/api/v1/auth/google/callback` path, and add that exact URI to the Google client. The frontend host must proxy the auth, chat, and analytics routes to the gateway, as the Vite dev and preview servers do locally.

## Public demo

Open [the public gateway UI](https://absolve-daylong-deniable.ngrok-free.dev)
and sign in with an existing gateway API key. The gateway URL
is filled in automatically. The tunnel forwards sign-in, chat, analytics, and health
requests to FastAPI on the host PC. To create a key, the host operator can use
`POST /api/v1/auth/register` in the [local API docs](http://localhost:8000/docs).

The frontend, FastAPI, Redis, MongoDB, and Qdrant run on the host PC. The link
is available while the PC is awake and online and Docker, the frontend server,
and ngrok are running. A locked screen is fine. See the
[ngrok Free plan limits](https://ngrok.com/docs/pricing-limits/free-plan-limits)
for usage quotas and the browser warning.

### Start the public demo on Windows

Set up the root `.env` as for local development and configure an
[ngrok agent authtoken](https://ngrok.com/docs/gateway/agent/authtokens).
From the repository root in PowerShell, run:

```powershell
docker compose up -d --build
npm.cmd --prefix llm-gateway-ui ci
npm.cmd --prefix llm-gateway-ui run build
npm.cmd --prefix llm-gateway-ui run preview -- --host 127.0.0.1 --port 5174 --strictPort
```

In another terminal, start ngrok and share the HTTPS URL it prints:

```powershell
ngrok http http://127.0.0.1:5174 --host-header=127.0.0.1:5174 --inspect=false
```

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
