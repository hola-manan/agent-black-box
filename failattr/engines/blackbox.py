"""The Black Box engine: extract decisions from a failed run and name the culprit.

One model call per run, plus a small one that says where the fix belongs (see
docs/architecture/blackbox.md). Usable responses are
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
from .blackbox_fix import FIX_PROMPT, build_fix_message, fix_schema, parse_fix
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
ESTIMATED_FIX_OUTPUT_TOKENS = 2000
ESTIMATED_FIX_EXTRA_CHARS = 2000  # the blamed decision and summary added to the trace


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
        self.fix_schema = fix_schema()
        self._memo: dict[Path, Completion] = {}
        self._lock = threading.Lock()

    # ---- public ---------------------------------------------------------

    def attribute(self, run: Run) -> Attribution:
        completion: Optional[Completion] = None
        try:
            completion = self.completion_for(run)
            attribution = build_attribution(run, parse_response(completion), completion, self.name)
        except Exception as e:   # any failure is recorded on this run; the batch keeps going
            meta = {"error": error_text(e), "model": self.config.model,
                    "usage": completion.usage if completion else {}}
            return Attribution(run.id, self.name, [], meta=meta)
        if self.config.find_fix:
            self.add_fix(run, attribution)
        return attribution

    def add_fix(self, run: Run, attribution: Attribution) -> None:
        """Say where the fix belongs. Any failure here is recorded and never costs the verdict."""
        try:
            inputs = fix_inputs(attribution)
            if inputs is None:
                return   # no verified culprit, so nothing to place
            completion = self.fix_completion_for(run, *inputs)
            attribution.meta["usage"] = added_usage(attribution.meta.get("usage") or {}, completion.usage or {})
            attribution.meta["fix"] = parse_fix_completion(completion)
        except Exception as e:
            attribution.meta["fix_error"] = error_text(e)

    def prefetch(self, runs: Iterable[Run], workers: int = 8) -> list[tuple[str, str]]:
        """Fill the caches in parallel. Returns (run_id, problem) for runs without a usable verdict.

        Every run is submitted: one whose verdict is cached may still need its fix, and
        cached answers come back from disk without a call."""
        pending = list(runs)
        errors: list[tuple[str, str]] = []
        pool = ThreadPoolExecutor(max_workers=max(1, workers))
        finished = False
        try:
            futures = {pool.submit(self.attribute, r): r.id for r in pending}
            for done, future in enumerate(as_completed(futures), 1):
                run_id = futures[future]
                try:
                    meta = future.result().meta
                except Exception as e:   # attribute records its own errors; this is a last guard
                    meta = {"error": error_text(e)}
                if meta.get("error"):
                    errors.append((run_id, meta["error"]))
                print(f"[blackbox] {done}/{len(pending)} {run_id}: {progress_status(meta)}", file=sys.stderr)
            finished = True
        finally:
            # On Ctrl-C or any unexpected error, queued calls must not keep spending.
            pool.shutdown(wait=finished, cancel_futures=not finished)
        return errors

    def completion_for(self, run: Run) -> Completion:
        return self.cached_call(SYSTEM_PROMPT, build_user_message(run), self.schema, is_usable)

    def fix_completion_for(self, run: Run, culprit: dict, summary: str) -> Completion:
        return self.cached_call(FIX_PROMPT, build_fix_message(run, culprit, summary), self.fix_schema,
                                is_usable_fix)

    def cached_call(self, system: str, user: str, schema: dict,
                    usable: Callable[[Completion], bool]) -> Completion:
        path = self.key_path(system, user, schema)
        with self._lock:
            if path in self._memo:
                return self._memo[path]
        if path.exists():
            completion = Completion(**json.loads(path.read_text(encoding="utf-8")))
        else:
            completion = self.complete(system, user, schema)
            if usable(completion):
                write_atomically(path, json.dumps(asdict(completion), ensure_ascii=False))
        with self._lock:
            self._memo[path] = completion
        return completion

    def cache_path(self, run: Run) -> Path:
        return self.key_path(SYSTEM_PROMPT, build_user_message(run), self.schema)

    def key_path(self, system: str, user: str, schema: dict) -> Path:
        key = "\n".join([self.config.model, self.config.effort, system, json.dumps(schema, sort_keys=True), user])
        return self.cache / f"{hashlib.sha256(key.encode()).hexdigest()}.json"


def is_usable(completion: Completion) -> bool:
    try:
        parse_response(completion)
        return True
    except BlackboxError:
        return False


def is_usable_fix(completion: Completion) -> bool:
    try:
        parse_fix_completion(completion)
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


def error_text(error: Exception) -> str:
    return str(error) if isinstance(error, BlackboxError) else f"{type(error).__name__}: {error}"


def progress_status(meta: dict) -> str:
    if meta.get("error"):
        return meta["error"]
    if meta.get("fix_error"):
        return f"ok, where-to-fix failed: {meta['fix_error']}"
    return "ok" if meta.get("fix") else "ok, no fix placed"


def parse_fix_completion(completion: Completion) -> dict:
    # Stricter than the verdict's check: a short JSON reply that didn't finish normally is
    # more likely cut off than complete, and costs little to ask again.
    if completion.stop_reason != "end_turn":
        raise BlackboxError(f"where-to-fix reply did not finish normally (stop_reason={completion.stop_reason})")
    try:
        return parse_fix(completion.text)
    except ValueError as e:   # json.JSONDecodeError is a ValueError too
        raise BlackboxError(f"where-to-fix reply can't be used: {e}") from e


def fix_inputs(attribution: Attribution) -> Optional[tuple[dict, str]]:
    """The verified culprit decision (with why it was blamed) and the summary, or None."""
    verdict = attribution.meta.get("verdict") or {}
    culprit_id = verdict.get("culprit")
    decision = next((d for d in attribution.meta.get("decisions", []) if d["id"] == culprit_id), None)
    if decision is None:
        return None
    why = next((r.get("why", "") for r in verdict.get("ranked", []) if r.get("decision") == culprit_id), "")
    culprit = {k: v for k, v in decision.items() if k != "quote_start"} | {"why_blamed": why}
    return culprit, verdict.get("summary", "")


def added_usage(first: dict, second: dict) -> dict:
    return {k: (first.get(k, 0) or 0) + (second.get(k, 0) or 0) for k in first.keys() | second.keys()}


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


def estimate_cost(runs: Iterable[Run], model: str, with_fix: bool = True) -> dict:
    runs = list(runs)
    chars_per_run = [len(SYSTEM_PROMPT) + len(build_user_message(r)) for r in runs]
    if with_fix:   # the fix call reads the trace again
        chars_per_run = [c + len(FIX_PROMPT) + len(build_user_message(r)) + ESTIMATED_FIX_EXTRA_CHARS
                         for c, r in zip(chars_per_run, runs)]
    input_tokens = sum(chars_per_run) // CHARS_PER_TOKEN
    output_tokens = (ESTIMATED_OUTPUT_TOKENS + (ESTIMATED_FIX_OUTPUT_TOKENS if with_fix else 0)) * len(runs)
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
