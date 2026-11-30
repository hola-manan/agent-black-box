"""Rule-based triage: catch infrastructure failures before spending an engine on them.

Each rule returns a category string or None. The first rule that fires wins.
Extend RULES with patterns from your own harness/providers.
"""
from __future__ import annotations

import re
from typing import Callable, Optional

from .schema import Run, Step, Suspect

Rule = Callable[[Run], Optional[tuple[str, int]]]   # -> (category, step_id)

_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("content_filter", re.compile(r"content[_ ]?(management )?(filter|policy)|ResponsibleAIPolicyViolation", re.I)),
    ("rate_limit", re.compile(r"\b429\b|rate[_ ]?limit|RateLimitError|quota exceeded", re.I)),
    ("timeout", re.compile(r"timed? ?out|TimeoutError|deadline exceeded", re.I)),
    ("provider_error", re.compile(r"\b5\d\d\b (server )?error|InternalServerError|APIConnectionError|overloaded", re.I)),
]


def _pattern_rule(run: Run) -> Optional[tuple[str, int]]:
    # Only look at the tail: an early transient error the agent recovered from is not the cause.
    tail = run.steps[-3:]
    for s in reversed(tail):
        for cat, pat in _PATTERNS:
            if pat.search(s.content[-2000:]):
                return cat, s.id
    return None


def _empty_tail_rule(run: Run) -> Optional[tuple[str, int]]:
    if run.steps and not run.steps[-1].content.strip():
        return "empty_final_step", run.steps[-1].id
    return None


RULES: list[Rule] = [_pattern_rule, _empty_tail_rule]


def triage(run: Run) -> Optional[Suspect]:
    for rule in RULES:
        hit = rule(run)
        if hit:
            cat, sid = hit
            step: Step = run.steps[sid]
            return Suspect(agent=step.agent, step=sid, confidence=0.9, category=f"infra:{cat}",
                           evidence=[sid], explanation=f"triage rule matched '{cat}'")
    return None
