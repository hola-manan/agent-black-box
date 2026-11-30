"""Gemini client (Vertex AI express mode) and provider selection, with no network calls."""
import email.message
import io
import json
import urllib.error

import pytest

from failattr import config
from failattr.engines import gemini_client
from failattr.engines.blackbox import Completion, parse_response
from failattr.engines.gemini_client import GeminiError, gemini_complete, to_completion

SCHEMA = {"type": "object"}


def reply(text='{"decisions": [], "verdict": {"culprit": "", "ranked": [], "summary": ""}}', reason="STOP"):
    return {"candidates": [{"content": {"parts": [{"text": "thinking...", "thought": True}, {"text": text}]},
                            "finishReason": reason}],
            "usageMetadata": {"promptTokenCount": 1000, "cachedContentTokenCount": 200,
                              "candidatesTokenCount": 300, "thoughtsTokenCount": 700},
            "modelVersion": "gemini-3-flash-preview"}


def http_error(code, retry_after=None):
    headers = email.message.Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError("https://example.invalid", code, "error", headers,
                                  io.BytesIO(b'{"error": {"message": "slow down"}}'))


def test_request_carries_schema_and_key_in_a_header_not_the_url():
    seen = {}

    def post(url, body, headers):
        seen.update(url=url, body=json.loads(body), headers=headers)
        return reply()
    completion = gemini_complete("gemini-3-flash-preview", "high", "SECRET", post)("sys", "user", SCHEMA)
    assert "SECRET" not in seen["url"] and seen["headers"]["x-goog-api-key"] == "SECRET"
    config_sent = seen["body"]["generationConfig"]
    assert config_sent["responseJsonSchema"] == SCHEMA and config_sent["thinkingConfig"]["thinkingLevel"] == "HIGH"
    assert seen["body"]["systemInstruction"]["parts"][0]["text"] == "sys"
    parse_response(completion)   # usable: thought parts were left out of the text


def test_usage_counts_thinking_as_output_and_splits_cached_input():
    c = to_completion(reply(), "m", Completion)
    assert c.usage == {"input_tokens": 800, "output_tokens": 1000, "cache_read_input_tokens": 200,
                       "cache_creation_input_tokens": 0}
    assert c.stop_reason == "end_turn" and c.model == "gemini-3-flash-preview"


@pytest.mark.parametrize("raw,expected", [
    (reply(reason="SAFETY"), "refusal"),
    (reply(reason="MAX_TOKENS"), "max_tokens"),
    ({"promptFeedback": {"blockReason": "PROHIBITED_CONTENT"}}, "refusal"),
])
def test_finish_reasons_map_to_the_engine_vocabulary(raw, expected):
    assert to_completion(raw, "m", Completion).stop_reason == expected


def test_rate_limits_are_retried_then_succeed(monkeypatch):
    monkeypatch.setattr(gemini_client.time, "sleep", lambda s: None)
    calls = []

    def post(url, body, headers):
        calls.append(1)
        if len(calls) < 3:
            raise http_error(429, retry_after="1")
        return reply()
    gemini_complete("m", "high", "k", post)("s", "u", SCHEMA)
    assert len(calls) == 3


def test_client_errors_fail_fast_with_the_api_message(monkeypatch):
    monkeypatch.setattr(gemini_client.time, "sleep", lambda s: None)
    calls = []

    def post(url, body, headers):
        calls.append(1)
        raise http_error(404)
    with pytest.raises(GeminiError, match="HTTP 404: slow down"):
        gemini_complete("m", "high", "k", post)("s", "u", SCHEMA)
    assert len(calls) == 1


def test_express_key_selects_gemini_unless_told_otherwise(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)   # no .env here
    for name in config.GEMINI_KEY_NAMES + config.ANTHROPIC_KEY_NAMES + ("BLACKBOX_PROVIDER", "BLACKBOX_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("expresskey", "k")
    cfg = config.blackbox_config()
    assert (cfg.provider, cfg.model, cfg.has_credentials) == ("gemini", "gemini-3.5-flash", True)
    monkeypatch.setenv("BLACKBOX_PROVIDER", "anthropic")
    cfg = config.blackbox_config()
    assert (cfg.provider, cfg.model, cfg.has_credentials) == ("anthropic", "claude-opus-5-5", False)
