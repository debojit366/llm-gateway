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
