"""'All-at-once' LLM judge: the Who&When baseline, and the Black Box's control.

It sees what the Black Box sees (the same model client and thinking level, the framework,
the full trace with roles, the failure signal and the expected answer) and is asked
directly for the decisive step. Only the method differs: no decision extraction and no
evidence check. Comparing the two isolates what those add.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable, Iterable, Optional, Union

from ..config import blackbox_config
from ..schema import Attribution, Run, Suspect
from .base import Engine, register
from .blackbox import Completion, make_client
from .blackbox_prompt import FRAMEWORKS
from .shared import safe_float, write_atomically

# prompt -> completion; a plain string is accepted too (test doubles, simple clients)
Complete = Callable[[str], Union[Completion, str]]

DEFAULT_CACHE_DIR = ".cache/llm"
MAX_SUSPECTS = 5
JUDGE_SYSTEM = "You debug failed multi-agent systems. Reply with JSON only."
SUSPECT_FIELDS = {
    "agent": {"type": "string"},
    "step": {"type": "integer"},
    "confidence": {"type": "number"},
    "category": {"type": "string"},
    "evidence": {"type": "array", "items": {"type": "integer"}},
    "explanation": {"type": "string"},
}
SUSPECTS_SCHEMA = {
    "type": "object",
    "properties": {"suspects": {"type": "array", "items": {
        "type": "object", "properties": SUSPECT_FIELDS,
        "required": list(SUSPECT_FIELDS), "additionalProperties": False}}},
    "required": ["suspects"],
    "additionalProperties": False,
}


def make_prompt(run: Run) -> str:
    lines = [f"[{s.id}] {s.agent} ({s.type}, role={s.role}): {s.content}" for s in run.steps]
    return (
        "A multi-agent system failed the task below. Identify the agent and the step that "
        "made the decisive mistake (the earliest error that caused the failure).\n\n"
        f"FRAMEWORK:\n{FRAMEWORKS.get(run.source, 'unknown')}\n\n"
        f"TASK:\n{run.task}\n\n"
        f"WHY IT FAILED:\n{run.failure_reason or 'the run failed'}\n\n"
        f"EXPECTED ANSWER:\n{run.ground_truth or 'not available'}\n\n"
        "TRAJECTORY:\n" + "\n".join(lines) + "\n\n"
        'Reply with JSON only: {"suspects": [{"agent": str, "step": int, "confidence": float, '
        '"category": str, "evidence": [int], "explanation": str}]}  ranked most likely first, '
        f"max {MAX_SUSPECTS}."
    )


@register("llm_all_at_once")
class LLMAllAtOnce(Engine):
    def __init__(self, complete: Optional[Complete] = None, cache_dir: str = DEFAULT_CACHE_DIR,
                 model: Optional[str] = None):
        config = blackbox_config()
        self.model = model or config.model
        self.effort = config.effort
        self.complete = complete or judge_client(dataclasses.replace(config, model=self.model))
        self.cache = Path(cache_dir)
        self.cache.mkdir(parents=True, exist_ok=True)
        self._failed: dict[str, Exception] = {}   # a failed call is paid for once per command
        self._lock = threading.Lock()

    def attribute(self, run: Run) -> Attribution:
        meta = {"model": self.model}
        try:
            completion = self._cached(make_prompt(run))
        except Exception as error:   # one bad run is a miss, never a crashed batch
            return Attribution(run.id, self.name, [], meta={**meta, "error": f"{type(error).__name__}: {error}"[:300]})
        suspects = parse(completion.text, run)
        return Attribution(run.id, self.name, suspects, meta={**meta, "parse_ok": bool(suspects),
                                                              "usage": completion.usage})

    def prefetch(self, runs: Iterable[Run], workers: int = 8) -> list[tuple[str, str]]:
        """Fill the cache in parallel. Returns (run_id, problem) for runs that failed."""
        pending = [r for r in runs if not self.cache_path(make_prompt(r)).exists()]
        errors: list[tuple[str, str]] = []
        pool = ThreadPoolExecutor(max_workers=max(1, workers))
        try:
            futures = {pool.submit(self._cached, make_prompt(r)): r.id for r in pending}
            for done, future in enumerate(as_completed(futures), 1):
                error = future.exception()
                problem = f"{type(error).__name__}: {error}"[:300] if error else ""
                if problem:
                    errors.append((futures[future], problem))
                print(f"[{self.name}] {done}/{len(pending)} {futures[future]}: {problem or 'ok'}", file=sys.stderr)
        except KeyboardInterrupt:
            pool.shutdown(wait=False, cancel_futures=True)   # stop queued calls from spending
            raise
        pool.shutdown()
        return errors

    def cache_path(self, prompt: str) -> Path:
        key = hashlib.sha256(f"{self.model}\n{self.effort}\n{JUDGE_SYSTEM}\n{prompt}".encode()).hexdigest()
        return self.cache / f"{key}.json"

    def _cached(self, prompt: str) -> Completion:
        path = self.cache_path(prompt)
        if path.exists():
            return Completion(**json.loads(path.read_text(encoding="utf-8")))
        with self._lock:
            earlier_failure = self._failed.get(path.name)
        if earlier_failure:
            raise earlier_failure
        try:
            completion = as_completion(self.complete(prompt), self.model)
        except Exception as error:
            with self._lock:
                self._failed[path.name] = error
            raise
        write_atomically(path, json.dumps(dataclasses.asdict(completion), ensure_ascii=False))
        return completion


def judge_client(config) -> Complete:
    """The Black Box's own model client (same thinking, retries, limits), with the judge's prompt."""
    if not config.has_credentials:
        raise RuntimeError("llm_all_at_once needs a `complete` function or an API key (see .env.example)")
    complete = make_client(config)

    def ask(prompt: str) -> Completion:
        completion = complete(JUDGE_SYSTEM, prompt, SUSPECTS_SCHEMA)
        if completion.stop_reason != "end_turn":
            raise RuntimeError(f"unusable reply (stop_reason={completion.stop_reason})")
        return completion
    return ask


def as_completion(result: Union[Completion, str], model: str) -> Completion:
    if isinstance(result, Completion):
        return result
    return Completion(text=result, stop_reason="end_turn", model=model)


def parse(text: str, run: Run) -> list[Suspect]:
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        return []
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []
    entries = data.get("suspects") if isinstance(data, dict) else None
    valid_steps = {s.id for s in run.steps}
    suspects: list[Suspect] = []
    seen_steps: set[int] = set()
    for entry in entries if isinstance(entries, list) else []:
        step = step_of(entry)
        if step not in valid_steps or step in seen_steps:
            continue
        seen_steps.add(step)
        suspects.append(suspect_from(entry, step, run))
    return suspects[:MAX_SUSPECTS]


def suspect_from(entry: dict, step: int, run: Run) -> Suspect:
    evidence = entry.get("evidence")
    return Suspect(agent=str(entry.get("agent") or run.steps[step].agent), step=step,
                   confidence=safe_float(entry.get("confidence")),
                   category=str(entry.get("category", "")),
                   evidence=[int(e) for e in evidence if str(e).isdigit()] if isinstance(evidence, list) else [],
                   explanation=str(entry.get("explanation", "")))


def step_of(entry) -> Optional[int]:
    try:
        return int(entry["step"])
    except (KeyError, TypeError, ValueError):
        return None
