"""Run ON YOUR MACHINE: one real LLM call with a fixed question and two tiny FAKE chunks.
Reads LLM_BASE_URL / LLM_API_KEY / LLM_MODEL from the environment or the repo-root .env. Never prints the key.
From backend/:  python -m scripts.llm_smoke"""

import asyncio

from app.core.config import get_settings
from app.services.llm.service import generate_answer, trace_fields

QUESTION = "How many days do customers have to return a product?"
CHUNKS = [
    {"chunk_id": "smoke-1", "document_name": "Sample Returns Policy", "section": "Returns",
     "text": "Customers may return a product within 30 days of delivery for a full refund."},
    {"chunk_id": "smoke-2", "document_name": "Sample Shipping Guide", "page": 2,
     "text": "Standard shipping takes 3 to 5 business days. Express shipping takes 1 day."},
]


async def main() -> None:
    s = get_settings()
    print(f"base_url set: {bool(s.llm_base_url)} | model: {s.llm_model or '(not set)'} | key: "
          f"{'set' if s.llm_api_key.get_secret_value() else 'not set'}")
    result = await generate_answer(QUESTION, CHUNKS)
    trace = trace_fields(result)
    print(f"used_llm: {result.used_llm}")
    print(f"citations: {result.citations} (valid, 1-based; dropped invalid: {result.dropped_citations})")
    print(f"fallback_reason: {result.fallback_reason}")
    print(f"latency_ms: {result.generation_ms}")
    print(f"model: {result.model}")
    print(f"trace status: {trace['status']} | trace error: {trace['error']} | trace models: {trace['models']}")
    print(f"answer: {result.answer[:300]}")


if __name__ == "__main__":
    asyncio.run(main())
