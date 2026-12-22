"""Show routing decisions and optionally compare free models on harder prompts."""

import argparse
import asyncio
import csv
import sys
from time import perf_counter

import httpx

from app.core.config import settings
from app.services.chat_routing import route_chat

PROMPTS = (
    ("Rewrite 'Send me the report today' as a polite Slack message.", "light"),
    ("Extract the order ID, delivery date, and status as JSON from 'A14 arrives Friday and has shipped'.", "light"),
    ("Classify 'I was charged twice' as billing, shipping, or technical support.", "light"),
    ("Summarize in one bullet: We released analytics. Reports load faster. Exports now include model names. Feedback is open.", "light"),
    ("Turn these notes into a checklist: confirm launch date, verify the logs, send the announcement.", "light"),
    ("Explain semantic caching to a junior developer using an example from an LLM gateway.", "default"),
    ("Explain why Google OAuth needs both a redirect URI and a state value.", "default"),
    ("Compare Redis exact matching and Pinecone semantic matching for a chat gateway.", "default"),
    ("Write a Python function that groups transactions by category and totals their amounts.", "default"),
    ("Explain when a frontend should retry an HTTP 429 and how to use Retry-After.", "default"),
    ("Diagnose why an SSE parser loses messages when a network chunk splits an event.", "compare"),
    ("Design cache keys for three models so a model change cannot serve another model's response.", "compare"),
    ("Trace a race where two workers retry the same approved support ticket and propose an idempotent fix.", "compare"),
    ("Analyze how retrying after streaming has started can duplicate text or corrupt the response.", "compare"),
    ("A router sends 20% to model B at threshold 0.7 and 45% at 0.5. Choose a threshold under a 25% cap and discuss quality trade-offs.", "compare"),
)


async def compare_models(client: httpx.AsyncClient):
    writer = csv.writer(sys.stdout)
    writer.writerow(("prompt", "model", "http_status", "latency_ms", "answer"))
    for prompt, target in PROMPTS:
        if target != "compare":
            continue
        for model in (settings.CHAT_MODEL, settings.ROUTING_EVAL_MODEL):
            started = perf_counter()
            try:
                response = await client.post(
                    f"{settings.OPENROUTER_BASE_URL.rstrip('/')}/chat/completions",
                    headers={"Authorization": f"Bearer {settings.OPENROUTER_API_KEY}"},
                    json={"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": 600},
                    timeout=30,
                )
                status = response.status_code
                answer = response.json()["choices"][0]["message"]["content"] if response.is_success else ""
            except (httpx.RequestError, ValueError, KeyError, IndexError) as error:
                status, answer = type(error).__name__, ""
            writer.writerow((prompt, model, status, round((perf_counter() - started) * 1000), answer))
            sys.stdout.flush()


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", action="store_true", help="Compare the default and evaluation models on the five harder prompts.")
    args = parser.parse_args()
    if args.compare:
        async with httpx.AsyncClient() as client:
            await compare_models(client)
        return

    writer = csv.writer(sys.stdout)
    writer.writerow(("prompt", "evaluation_target", "method", "score", "selected_model", "planned_model", "reason"))
    targets = {
        "light": settings.ROUTING_LIGHT_MODEL,
        "default": settings.CHAT_MODEL,
        "compare": settings.ROUTING_EVAL_MODEL,
    }
    async with httpx.AsyncClient() as client:
        for prompt, target in PROMPTS:
            planned, decision = await route_chat([{"role": "user", "content": prompt}], client)
            decision = decision or {"method": "off", "selected_model": planned, "score": None, "reason": "off"}
            writer.writerow((prompt, targets[target], decision["method"], decision["score"],
                             decision["selected_model"], planned, decision["reason"]))


if __name__ == "__main__":
    asyncio.run(main())
