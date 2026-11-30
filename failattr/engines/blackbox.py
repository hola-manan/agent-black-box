"""The Black Box engine: extract decisions from a failed run and name the culprit.

One Claude call per run (see docs/architecture/blackbox.md). Usable responses are
cached on disk; every response is memoised for the life of the engine so a refusal
is never paid for twice in one command. Quotes are checked against the trace by code,
and only decisions that pass are used for blame.
"""
from __future__ import annotations

import hashlib
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Optional

from ..config import BlackboxConfig, blackbox_config, gemini_api_key
from ..decisions import Decision, check_decisions
from ..schema import Attribution, Run, Suspect
from .base import Engine, register
from .blackbox_prompt import SYSTEM_PROMPT, build_user_message, output_schema
from .shared import safe_float, write_atomically

MAX_OUTPUT_TOKENS = 64000
MAX_API_RETRIES = 8          # many parallel long prompts hit rate limits on low-tier accounts
FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_RANKED = 5
# USD per million tokens (input, output). Claude: first-party API rates. Gemini: approximate
# Vertex list prices, unconfirmed; express-mode quota may also make calls free. Check before quoting.
PRICES = {"claude-opus-5-5": (4.00, 20.00), "claude-sonnet-5-5": (2.00, 10.00),
          "gemini-3-flash-preview": (0.50, 3.00), "gemini-2.5-flash": (0.30, 2.50)}
CACHE_WRITE_MULTIPLIER = 1.25
CACHE_READ_MULTIPLIER = 0.1
CHARS_PER_TOKEN = 4
ESTIMATED_OUTPUT_TOKENS = 8000   # thinking + JSON, per run; refine after a real run


@dataclass
class Completion:
    text: str
    stop_reason: str
    model: str
    usage: dict = field(default_factory=dict)


Complete = Callable[[str, str, dict], Completion]   # (system, user, schema) -> Completion


class BlackboxError(RuntimeError):
    """The model's response can't be used (refusal, truncation, invalid JSON)."""


@register("blackbox")
class BlackBox(Engine):
    def __init__(self, complete: Optional[Complete] = None, config: Optional[BlackboxConfig] = None,
                 cache_dir: Optional[str] = None):
        self.config = config or blackbox_config()
        if complete is None:
            if not self.config.has_credentials:
                raise RuntimeError("blackbox needs a model key in the environment or .env file: "
                                   "expresskey (Gemini on Vertex AI) or ANTHROPIC_API_KEY (Claude)")
            complete = make_client(self.config)
        self.complete = complete
        self.cache = Path(cache_dir or self.config.cache_dir)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.schema = output_schema()
        self._memo: dict[Path, Completion] = {}
        self._lock = threading.Lock()

    # ---- public ---------------------------------------------------------

    def attribute(self, run: Run) -> Attribution:
        completion: Optional[Completion] = None
        try:
            completion = self.completion_for(run)
            return build_attribution(run, parse_response(completion), completion, self.name)
        except Exception as e:   # any failure is recorded on this run; the batch keeps going
            message = str(e) if isinstance(e, BlackboxError) else f"{type(e).__name__}: {e}"
            print(f"[blackbox] {run.id}: {message}", file=sys.stderr)
            meta = {"error": message, "model": self.config.model,
                    "usage": completion.usage if completion else {}}
            return Attribution(run.id, self.name, [], meta=meta)

    def prefetch(self, runs: Iterable[Run], workers: int = 8) -> list[tuple[str, str]]:
        """Fill the cache in parallel. Returns (run_id, problem) for runs without a usable answer."""
        pending = [r for r in runs if not self.cache_path(r).exists()]
        errors: list[tuple[str, str]] = []
        pool = ThreadPoolExecutor(max_workers=max(1, workers))
        try:
            futures = {pool.submit(self.completion_for, r): r.id for r in pending}
            for done, future in enumerate(as_completed(futures), 1):
                run_id = futures[future]
                problem = usability_problem(future)
                if problem:
                    errors.append((run_id, problem))
                print(f"[blackbox] {done}/{len(pending)} {run_id}: {problem or 'ok'}", file=sys.stderr)
        except KeyboardInterrupt:
            pool.shutdown(wait=False, cancel_futures=True)   # stop queued calls from spending
            raise
        pool.shutdown()
        return errors

    def completion_for(self, run: Run) -> Completion:
        path = self.cache_path(run)
        with self._lock:
            if path in self._memo:
                return self._memo[path]
        if path.exists():
            completion = Completion(**json.loads(path.read_text(encoding="utf-8")))
        else:
            completion = self.complete(SYSTEM_PROMPT, build_user_message(run), self.schema)
            if is_usable(completion):
                write_atomically(path, json.dumps(asdict(completion), ensure_ascii=False))
        with self._lock:
            self._memo[path] = completion
        return completion

    def cache_path(self, run: Run) -> Path:
        key = "\n".join([self.config.model, self.config.effort, SYSTEM_PROMPT,
                         json.dumps(self.schema, sort_keys=True), build_user_message(run)])
        return self.cache / f"{hashlib.sha256(key.encode()).hexdigest()}.json"


def usability_problem(future) -> str:
    try:
        parse_response(future.result())
        return ""
    except BlackboxError as e:
        return str(e)
    except Exception as e:
        return f"{type(e).__name__}: {e}"


def is_usable(completion: Completion) -> bool:
    try:
        parse_response(completion)
        return True
    except BlackboxError:
        return False


# ---- response -> Attribution ---------------------------------------------

def parse_response(completion: Completion) -> dict:
    if completion.stop_reason == "refusal":
        raise BlackboxError("the model declined this request (stop_reason=refusal)")
    if completion.stop_reason == "max_tokens":
        raise BlackboxError("output hit the model's output-token limit")
    try:
        data = json.loads(completion.text)
    except json.JSONDecodeError as e:
        raise BlackboxError(f"response is not valid JSON: {e}") from e
    if not isinstance(data, dict) or "decisions" not in data or not isinstance(data.get("verdict"), dict):
        raise BlackboxError("response is missing 'decisions' or 'verdict'")
    return data


def build_attribution(run: Run, data: dict, completion: Completion, engine_name: str) -> Attribution:
    decisions = [Decision.from_dict(d) for d in data["decisions"] if isinstance(d, dict)]
    checked = check_decisions(run, decisions)
    kept = {d.id: d for d in checked.kept}
    verdict = data["verdict"]
    ranked, culprit, culprit_fallback = rank_kept(verdict, kept)
    meta = {
        "decisions": [d.to_dict() for d in checked.kept],
        "rejected": [{**d.to_dict(), "problems": problems} for d, problems in checked.rejected],
        "verdict": {"culprit": culprit, "model_culprit": verdict.get("culprit"),
                    "culprit_fallback": culprit_fallback, "ranked": ranked,
                    "summary": verdict.get("summary", "")},
        "model": completion.model,
        "usage": completion.usage,
    }
    return Attribution(run.id, engine_name, suspects_from(ranked, kept), meta=meta)


def rank_kept(verdict: dict, kept: dict[str, Decision]) -> tuple[list[dict], Optional[str], bool]:
    """Keep ranked entries that point at kept decisions; put the culprit first."""
    ranked = [r for r in verdict.get("ranked", []) if isinstance(r, dict) and r.get("decision") in kept]
    model_culprit = verdict.get("culprit")
    if model_culprit in kept:
        ranked.sort(key=lambda r: r["decision"] != model_culprit)
        if not ranked or ranked[0]["decision"] != model_culprit:
            ranked.insert(0, {"decision": model_culprit, "confidence": 0.0, "why": ""})
        return ranked[:MAX_RANKED], model_culprit, False
    culprit = ranked[0]["decision"] if ranked else None
    return ranked[:MAX_RANKED], culprit, True


def suspects_from(ranked: list[dict], kept: dict[str, Decision]) -> list[Suspect]:
    suspects: list[Suspect] = []
    seen_steps: set[int] = set()
    for entry in ranked:
        d = kept[entry["decision"]]
        if d.step in seen_steps:
            continue
        seen_steps.add(d.step)
        evidence = sorted({int(ref[1:]) for ref in d.based_on if ref.startswith("s")} | {d.step})
        suspects.append(Suspect(agent=d.agent, step=d.step, confidence=safe_float(entry.get("confidence")),
                                category=d.kind, evidence=evidence,
                                explanation=f"{d.id}: {entry.get('why', '')}".strip()))
    return suspects


# ---- cost ------------------------------------------------------------------

def price_for(model: str) -> Optional[tuple[float, float]]:
    """Exact id first, then a prefix match, so dated or suffixed ids still price."""
    if model in PRICES:
        return PRICES[model]
    return next((p for name, p in PRICES.items() if model.startswith(name)), None)


def estimate_cost(runs: Iterable[Run], model: str) -> dict:
    runs = list(runs)
    input_tokens = sum(len(SYSTEM_PROMPT) + len(build_user_message(r)) for r in runs) // CHARS_PER_TOKEN
    output_tokens = ESTIMATED_OUTPUT_TOKENS * len(runs)
    price = price_for(model)
    usd = None if price is None else (input_tokens * price[0] + output_tokens * price[1]) / 1e6
    return {"runs": len(runs), "input_tokens": input_tokens, "output_tokens": output_tokens, "usd": usd}


def actual_cost(attributions: Iterable[Attribution], model: str) -> Optional[float]:
    """Cost of the calls behind these attributions, from the usage the API reported."""
    price = price_for(model)
    if price is None:
        return None
    price_in, price_out = price
    total = 0.0
    for a in attributions:
        u = a.meta.get("usage", {}) or {}
        total += ((u.get("input_tokens", 0) or 0) * price_in
                  + (u.get("cache_creation_input_tokens", 0) or 0) * price_in * CACHE_WRITE_MULTIPLIER
                  + (u.get("cache_read_input_tokens", 0) or 0) * price_in * CACHE_READ_MULTIPLIER
                  + (u.get("output_tokens", 0) or 0) * price_out) / 1e6
    return total


# ---- model clients ---------------------------------------------------------

def make_client(config: BlackboxConfig) -> Complete:
    if config.provider == "gemini":
        from .gemini_client import gemini_complete
        return gemini_complete(config.model, config.effort, gemini_api_key())
    return anthropic_complete(config)


def anthropic_complete(config: BlackboxConfig) -> Complete:
    import anthropic   # optional dependency, only needed for real calls

    client = anthropic.Anthropic(max_retries=MAX_API_RETRIES)
    fallbacks = {"on": config.use_fallbacks}

    def complete(system: str, user: str, schema: dict) -> Completion:
        request = dict(
            model=config.model,
            max_tokens=MAX_OUTPUT_TOKENS,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user}],
            thinking={"type": "adaptive"},
            output_config={"effort": config.effort, "format": {"type": "json_schema", "schema": schema}},
        )
        if fallbacks["on"]:
            try:
                return to_completion(client.beta.messages.stream(
                    **request, betas=[FALLBACK_BETA], extra_body={"fallbacks": "default"}))
            except anthropic.BadRequestError as e:
                if "fallback" not in str(e).lower():
                    raise
                # The API refused the fallback option itself; drop it for this and later calls.
                print(f"[blackbox] server-side fallback not accepted ({e}); continuing without it",
                      file=sys.stderr)
                fallbacks["on"] = False
        return to_completion(client.messages.stream(**request))

    return complete


def to_completion(stream_manager) -> Completion:
    with stream_manager as stream:
        message = stream.get_final_message()
    text = "".join(b.text for b in message.content if b.type == "text")
    usage = {k: getattr(message.usage, k, 0) or 0 for k in
             ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")}
    return Completion(text=text, stop_reason=message.stop_reason or "", model=message.model, usage=usage)
