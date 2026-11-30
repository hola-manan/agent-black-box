"""Trivial baselines so the pipeline runs end to end and gives a floor to beat."""
from __future__ import annotations

import random
from collections import Counter

from ..schema import Attribution, Run, Suspect
from .base import Engine, register

_NON_AGENTS = {"human", "Computer_terminal", "ComputerTerminal"}


def _candidates(run: Run) -> list[int]:
    ids = [s.id for s in run.steps if s.agent not in _NON_AGENTS and s.type != "input"]
    return ids or [s.id for s in run.steps]


@register("last_step")
class LastStep(Engine):
    """Blame the last step produced by a real agent, then walk backwards."""

    def attribute(self, run: Run) -> Attribution:
        ids = list(reversed(_candidates(run)))
        n = len(ids)
        sus = [Suspect(run.steps[i].agent, i, confidence=round((n - k) / (n * (n + 1) / 2), 4))
               for k, i in enumerate(ids)]
        return Attribution(run.id, self.name, sus)


@register("first_step")
class FirstStep(Engine):
    """Blame the first agent step, then walk forwards (errors often start early)."""

    def attribute(self, run: Run) -> Attribution:
        ids = _candidates(run)
        sus = [Suspect(run.steps[i].agent, i, confidence=1.0 / (k + 1)) for k, i in enumerate(ids)]
        return Attribution(run.id, self.name, sus)


@register("random")
class RandomStep(Engine):
    def __init__(self, seed: int = 0):
        self.seed = seed

    def attribute(self, run: Run) -> Attribution:
        ids = _candidates(run)
        rng = random.Random(f"{self.seed}:{run.id}")   # deterministic per run
        rng.shuffle(ids)
        sus = [Suspect(run.steps[i].agent, i, confidence=0.0) for i in ids]
        return Attribution(run.id, self.name, sus)


@register("busiest_agent")
class BusiestAgent(Engine):
    """Blame the agent with the most steps; pick its first step."""

    def attribute(self, run: Run) -> Attribution:
        ids = _candidates(run)
        counts = Counter(run.steps[i].agent for i in ids)
        order = sorted(ids, key=lambda i: (-counts[run.steps[i].agent], i))
        sus = [Suspect(run.steps[i].agent, i, confidence=counts[run.steps[i].agent] / len(ids)) for i in order]
        return Attribution(run.id, self.name, sus)
