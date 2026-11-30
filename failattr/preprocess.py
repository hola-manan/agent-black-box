"""Preprocessing: redaction and truncated *views* of a run for engines.

The stored Run is never mutated; engines get a copy with long content shortened
and a pointer (sha1 + original length) kept in step.meta so nothing is lost.
"""
from __future__ import annotations

import copy
import hashlib
import re

from .schema import Run

NO_TRUNCATION = 10_000_000   # a per-step limit high enough to never cut a step

_REDACT = [
    (re.compile(r"sk-[A-Za-z0-9_\-]{16,}"), "[REDACTED_KEY]"),
    (re.compile(r"(?i)(api[_-]?key|token|secret|password)\s*[:=]\s*['\"]?[^\s'\"]{6,}"), r"\1=[REDACTED]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[EMAIL]"),
]


def redact(text: str) -> str:
    for pat, rep in _REDACT:
        text = pat.sub(rep, text)
    return text


def truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    head = int(limit * 0.7)
    tail = limit - head
    return f"{text[:head]}\n...[{len(text) - limit} chars truncated]...\n{text[-tail:]}"


def view(run: Run, max_chars_per_step: int = 2000, do_redact: bool = True) -> Run:
    v = copy.deepcopy(run)
    for s in v.steps:
        original = s.content
        text = redact(original) if do_redact else original
        if len(text) > max_chars_per_step:
            s.meta["full_sha1"] = hashlib.sha1(original.encode()).hexdigest()
            s.meta["full_len"] = len(original)
            text = truncate(text, max_chars_per_step)
        s.content = text
    return v


def dedupe_loops(run: Run, window: int = 4) -> list[int]:
    """Return step ids that exactly repeat a step within `window` (candidates to collapse)."""
    dups = []
    for i, s in enumerate(run.steps):
        for j in range(max(0, i - window), i):
            if run.steps[j].agent == s.agent and run.steps[j].content == s.content:
                dups.append(s.id)
                break
    return dups
