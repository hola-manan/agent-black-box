"""Gemini on Vertex AI (express mode, API key) for the Black Box engine.

Plain REST over the standard library, so the package gains no dependency. The JSON
schema is sent as `responseJsonSchema`, which Vertex enforces on the reply.
"""
from __future__ import annotations

import json
import random
import sys
import time
import urllib.error
import urllib.request
from typing import Callable, Optional

ENDPOINT = "https://aiplatform.googleapis.com/v1/publishers/google/models/{model}:generateContent"
MAX_OUTPUT_TOKENS = 65535
MAX_ATTEMPTS = 8
REQUEST_TIMEOUT_S = 600
RETRY_STATUS = {408, 429, 500, 502, 503, 504}
MAX_BACKOFF_S = 60.0
# Gemini 3 takes a thinking level, not an effort; low stays low, everything else thinks hard.
THINKING_LEVELS = {"low": "LOW"}
DEFAULT_THINKING_LEVEL = "HIGH"
REFUSAL_REASONS = {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION", "IMAGE_SAFETY"}
STOP_REASONS = {"STOP": "end_turn", "MAX_TOKENS": "max_tokens"}

Post = Callable[[str, bytes, dict], dict]   # (url, body, headers) -> parsed JSON reply


class GeminiError(RuntimeError):
    """A request that failed after retries, or was rejected outright."""


def gemini_complete(model: str, effort: str, api_key: str, post: Optional[Post] = None):
    """Return a Complete function: (system, user, schema) -> Completion."""
    from .blackbox import Completion   # imported here to avoid a module cycle

    send = post or http_post

    def complete(system: str, user: str, schema: dict) -> Completion:
        body = json.dumps({
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": schema,
                "maxOutputTokens": MAX_OUTPUT_TOKENS,
                "thinkingConfig": {"thinkingLevel": THINKING_LEVELS.get(effort, DEFAULT_THINKING_LEVEL)},
            },
        }).encode()
        headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
        reply = with_retries(lambda: send(ENDPOINT.format(model=model), body, headers))
        return to_completion(reply, model, Completion)

    return complete


def to_completion(reply: dict, model: str, completion_type):
    usage = reply.get("usageMetadata", {})
    cached = usage.get("cachedContentTokenCount", 0) or 0
    usage_out = {
        "input_tokens": (usage.get("promptTokenCount", 0) or 0) - cached,
        "output_tokens": (usage.get("candidatesTokenCount", 0) or 0) + (usage.get("thoughtsTokenCount", 0) or 0),
        "cache_read_input_tokens": cached,
        "cache_creation_input_tokens": 0,
    }
    version = reply.get("modelVersion", model)
    if reply.get("promptFeedback", {}).get("blockReason"):
        return completion_type(text="", stop_reason="refusal", model=version, usage=usage_out)
    candidates = reply.get("candidates") or [{}]
    candidate = candidates[0]
    parts = candidate.get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    reason = candidate.get("finishReason", "")
    stop = "refusal" if reason in REFUSAL_REASONS else STOP_REASONS.get(reason, reason.lower() or "unknown")
    return completion_type(text=text, stop_reason=stop, model=version, usage=usage_out)


def with_retries(send: Callable[[], dict]) -> dict:
    """Retry rate limits, server errors and dropped connections with backoff."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return send()
        except urllib.error.HTTPError as e:
            if e.code not in RETRY_STATUS or attempt == MAX_ATTEMPTS:
                raise GeminiError(f"HTTP {e.code}: {error_message(e)}") from None
            wait = retry_after(e) or backoff(attempt)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if attempt == MAX_ATTEMPTS:
                raise GeminiError(f"{type(e).__name__}: {e}") from None
            wait = backoff(attempt)
        print(f"[gemini] busy or unreachable, retry {attempt}/{MAX_ATTEMPTS - 1} in {wait:.0f}s",
              file=sys.stderr)
        time.sleep(wait)
    raise GeminiError("unreachable")   # the loop always returns or raises


def http_post(url: str, body: bytes, headers: dict) -> dict:
    request = urllib.request.Request(url, data=body, method="POST", headers=headers)
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_S) as response:
        return json.load(response)


def backoff(attempt: int) -> float:
    return min(MAX_BACKOFF_S, 2 ** attempt) + random.uniform(0, 1)


def retry_after(error: urllib.error.HTTPError) -> Optional[float]:
    value = error.headers.get("Retry-After") if error.headers else None
    try:
        return min(MAX_BACKOFF_S, float(value)) if value else None
    except ValueError:
        return None


def error_message(error: urllib.error.HTTPError) -> str:
    """The API's own message; never the request URL or headers, which could carry the key."""
    try:
        return json.loads(error.read() or b"{}").get("error", {}).get("message", "")[:300]
    except (ValueError, AttributeError):
        return ""
