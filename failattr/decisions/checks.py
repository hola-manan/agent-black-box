"""Machine checks from the spec. Every decision must pass all of them to be kept.

Decisions are checked in trace order, whatever order the model listed them in. A
decision that fails is returned with its reasons, so callers can show it as rejected
instead of dropping it silently. A reference to an earlier decision only needs that
decision to exist: one rejected quote must not take down everything built on it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..schema import Run
from .record import KINDS, NON_AGENTS, Decision

_DECISION_ID = re.compile(r"d(\d+)\.(\d+)")
_STEP_REF = re.compile(r"s(\d+)")
_UNORDERED = (10**9, 10**9)   # malformed ids are checked last


@dataclass
class CheckResult:
    kept: list[Decision] = field(default_factory=list)
    rejected: list[tuple[Decision, list[str]]] = field(default_factory=list)


def check_decisions(run: Run, decisions: list[Decision]) -> CheckResult:
    result = CheckResult()
    listed_ids: set[str] = set()   # ids of every decision checked so far, kept or not
    for decision in sorted(decisions, key=lambda d: order_key(d.id) or _UNORDERED):
        problems = problems_with(run, decision, listed_ids)
        if decision.id in listed_ids:
            problems.append(f"duplicate id {decision.id!r}")
        listed_ids.add(decision.id)
        if problems:
            result.rejected.append((decision, problems))
            continue
        decision.quote_start = run.steps[decision.step].content.find(decision.quote)
        result.kept.append(decision)
    return result


def problems_with(run: Run, decision: Decision, listed_ids: set[str]) -> list[str]:
    if not 0 <= decision.step < len(run.steps):
        return [f"step {decision.step} is not in the run"]
    step = run.steps[decision.step]
    problems = []
    if not decision.quote.strip():
        problems.append("empty quote")
    elif decision.quote not in step.content:
        problems.append("quote is not verbatim in the step")
    if decision.agent != step.agent:
        problems.append(f"agent is {decision.agent!r} but the step belongs to {step.agent!r}")
    if step.agent in NON_AGENTS:
        problems.append("the step belongs to a human or a tool")
    if decision.kind not in KINDS:
        problems.append(f"unknown kind {decision.kind!r}")
    if not decision.explicit and not decision.alternatives:
        problems.append("implicit decision without alternatives")
    own_order = order_key(decision.id)
    if own_order is None or own_order[0] != decision.step or own_order[1] < 1:
        problems.append(f"id {decision.id!r} must be d{decision.step}.<n> with n from 1")
        own_order = None
    problems += reference_problems(decision, own_order, listed_ids)
    return problems


def reference_problems(decision: Decision, own_order: tuple[int, int] | None,
                       listed_ids: set[str]) -> list[str]:
    problems = []
    for ref in decision.based_on:
        ref_order = order_key(ref)
        if ref_order is None:
            problems.append(f"based_on {ref!r} is not a step or decision id")
        elif ref.startswith("s"):
            if ref_order[0] >= decision.step:
                problems.append(f"based_on {ref!r} is not an earlier step")
        elif own_order is not None and ref_order >= own_order:
            problems.append(f"based_on {ref!r} is not an earlier decision")
        elif ref not in listed_ids:
            problems.append(f"based_on {ref!r} is not a listed decision")
    return problems


def order_key(ref: str) -> tuple[int, int] | None:
    """'s8' -> (8, -1); 'd9.2' -> (9, 2). A step sorts before the decisions in it."""
    if m := _STEP_REF.fullmatch(ref):
        return int(m.group(1)), -1
    if m := _DECISION_ID.fullmatch(ref):
        return int(m.group(1)), int(m.group(2))
    return None
