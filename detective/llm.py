"""LLM integration: native Ollama /api/chat client, retry, hosted fallback.

FR5, FR6, FR10. Section 8.1, 8.4.

Uses the NATIVE endpoint (not /v1/chat/completions, which silently drops
`options` -- see C1 in the context doc). `options.num_ctx` is sent on every
call and is also baked into the `code-detective` Modelfile alias so it holds
even if a call ever omits it.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass

import requests

from detective.config import (
    DETECTIVE_BACKEND,
    DETECTIVE_HOSTED_API_KEY,
    DETECTIVE_MODEL,
    DETECTIVE_NUM_CTX,
    DETECTIVE_TIMEOUT_S,
    OLLAMA_HOST,
)
from detective.models import LLMOutput

_RESPONSE_SCHEMA = LLMOutput.model_json_schema()

_RETRY_INSTRUCTION = (
    'Your previous output was invalid: {error}. Return only valid JSON matching the schema.'
)


@dataclass
class LLMCallResult:
    output: LLMOutput | None
    raw_text: str | None
    backend: str
    attempts: int
    latency_ms: int
    error: dict | None = None


def _post_chat(messages: list[dict], timeout_s: int) -> str:
    body = {
        "model": DETECTIVE_MODEL,
        "stream": False,
        "keep_alive": "30m",
        "options": {"num_ctx": DETECTIVE_NUM_CTX, "temperature": 0, "seed": 42},
        "format": _RESPONSE_SCHEMA,
        "messages": messages,
    }
    resp = requests.post(f"{OLLAMA_HOST}/api/chat", json=body, timeout=timeout_s)
    resp.raise_for_status()
    payload = resp.json()
    return payload.get("message", {}).get("content", "")


def _post_chat_hosted(messages: list[dict], timeout_s: int) -> str:
    """Gemini free-tier fallback (FR10, section 19 default). Transport-failure only."""
    if not DETECTIVE_HOSTED_API_KEY:
        raise RuntimeError("DETECTIVE_HOSTED_API_KEY is not set; cannot use hosted backend")
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"gemini-1.5-flash:generateContent?key={DETECTIVE_HOSTED_API_KEY}"
    )
    system_text = next((m["content"] for m in messages if m["role"] == "system"), "")
    user_text = next((m["content"] for m in messages if m["role"] == "user"), "")
    body = {
        "system_instruction": {"parts": [{"text": system_text}]},
        "contents": [{"role": "user", "parts": [{"text": user_text}]}],
        "generationConfig": {"response_mime_type": "application/json"},
    }
    resp = requests.post(url, json=body, timeout=timeout_s)
    resp.raise_for_status()
    payload = resp.json()
    return payload["candidates"][0]["content"]["parts"][0]["text"]


def _parse_llm_output(raw_text: str) -> LLMOutput:
    data = json.loads(raw_text)
    return LLMOutput.model_validate(data)


def call_llm(system_prompt: str, user_prompt: str) -> LLMCallResult:
    """FR5 (structured output) + FR6 (retry) + FR10 (hosted fallback), section 8.4."""
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    backend = "local"
    start = time.perf_counter()
    attempts = 0
    last_error: str | None = None
    raw_text: str | None = None

    poster = _post_chat
    try:
        for attempt in range(1, 3):
            attempts = attempt
            try:
                if attempt == 1:
                    raw_text = poster(messages, DETECTIVE_TIMEOUT_S)
                else:
                    messages.append(
                        {
                            "role": "user",
                            "content": _RETRY_INSTRUCTION.format(error=last_error),
                        }
                    )
                    raw_text = poster(messages, DETECTIVE_TIMEOUT_S)

                if not raw_text or not raw_text.strip():
                    last_error = "empty response"
                    continue

                output = _parse_llm_output(raw_text)
                latency_ms = int((time.perf_counter() - start) * 1000)
                return LLMCallResult(
                    output=output,
                    raw_text=raw_text,
                    backend=backend,
                    attempts=attempts,
                    latency_ms=latency_ms,
                )
            except (json.JSONDecodeError, ValueError) as exc:
                last_error = f"schema/parse error: {exc}"
                continue
            except (requests.ConnectionError, requests.Timeout) as exc:
                # Transport failure: only source of the hosted fallback (FR10). It
                # never triggers silently -- the run's meta.backend flips visibly.
                if DETECTIVE_BACKEND == "hosted" and backend == "local":
                    backend = "hosted_fallback"
                    poster = _post_chat_hosted
                    last_error = f"transport failure, falling back to hosted: {exc}"
                    continue
                latency_ms = int((time.perf_counter() - start) * 1000)
                code = "TIMEOUT" if isinstance(exc, requests.Timeout) else "MODEL_UNAVAILABLE"
                return LLMCallResult(
                    output=None,
                    raw_text=None,
                    backend=backend,
                    attempts=attempts,
                    latency_ms=latency_ms,
                    error={"code": code, "message": str(exc)},
                )
    except Exception as exc:  # defensive: never silently fabricate a result
        latency_ms = int((time.perf_counter() - start) * 1000)
        return LLMCallResult(
            output=None,
            raw_text=raw_text,
            backend=backend,
            attempts=attempts,
            latency_ms=latency_ms,
            error={"code": "SCHEMA_INVALID", "message": str(exc)},
        )

    latency_ms = int((time.perf_counter() - start) * 1000)
    return LLMCallResult(
        output=None,
        raw_text=raw_text,
        backend=backend,
        attempts=attempts,
        latency_ms=latency_ms,
        error={"code": "SCHEMA_INVALID", "message": last_error or "unknown failure"},
    )
