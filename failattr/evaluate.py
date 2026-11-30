"""Evaluation harness. Denominator = all labeled failed runs (matches the Who&When script)."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Iterable

from .schema import Attribution, Run

TOP_K = (1, 3, 5)
TOLERANCE = (1, 3)


@dataclass
class Scores:
    n: int = 0
    agent: int = 0
    step: int = 0
    joint: int = 0
    topk: dict[int, int] = field(default_factory=lambda: {k: 0 for k in TOP_K})
    within: dict[int, int] = field(default_factory=lambda: {t: 0 for t in TOLERANCE})
    no_prediction: int = 0
    triaged: int = 0

    def add(self, run: Run, att: Attribution | None) -> None:
        lab = run.label
        self.n += 1
        if att is None or not att.suspects:
            self.no_prediction += 1
            return
        if att.triage:
            self.triaged += 1
        top = att.suspects[0]
        a_ok = top.agent == lab.agent
        s_ok = top.step == lab.step
        self.agent += a_ok
        self.step += s_ok
        self.joint += a_ok and s_ok
        steps = [s.step for s in att.suspects]
        for k in TOP_K:
            self.topk[k] += lab.step in steps[:k]
        for t in TOLERANCE:
            self.within[t] += abs(top.step - lab.step) <= t

    def as_dict(self) -> dict:
        pct = lambda x: round(100 * x / self.n, 2) if self.n else 0.0
        d = {"n": self.n, "agent_acc": pct(self.agent), "step_acc": pct(self.step), "joint_acc": pct(self.joint)}
        d.update({f"step_top{k}": pct(v) for k, v in self.topk.items()})
        d.update({f"step_within{t}": pct(v) for t, v in self.within.items()})
        d.update({"no_prediction": self.no_prediction, "triaged": self.triaged})
        return d


def evaluate(runs: Iterable[Run], attributions: Iterable[Attribution]) -> dict[str, dict]:
    by_id = {a.run_id: a for a in attributions}
    groups: dict[str, Scores] = defaultdict(Scores)
    for run in runs:
        if run.label is None or run.outcome != "failure":
            continue
        att = by_id.get(run.id)
        groups["ALL"].add(run, att)
        groups[run.source or "unknown"].add(run, att)
    return {k: v.as_dict() for k, v in sorted(groups.items(), key=lambda kv: kv[0] != "ALL")}


def format_table(results: dict[str, dict]) -> str:
    cols = ["n", "agent_acc", "step_acc", "joint_acc", "step_top3", "step_within1", "step_within3", "triaged"]
    w = max(len(k) for k in results) + 2
    out = ["".ljust(w) + "".join(c.rjust(13) for c in cols)]
    for name, r in results.items():
        out.append(name.ljust(w) + "".join(str(r[c]).rjust(13) for c in cols))
    return "\n".join(out)
