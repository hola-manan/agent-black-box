"""Loader for the Who&When benchmark (https://github.com/ag2ai/Agents_Failure_Attribution).

Layout:  <root>/Algorithm-Generated/*.json  and  <root>/Hand-Crafted/*.json
mistake_step is a 0-based index into `history`.

- Algorithm-Generated (AG2/CaptainAgent): agent is history[i]["name"].
- Hand-Crafted (Magentic-One): agent is history[i]["role"] with any "(...)" suffix
  stripped, e.g. "Orchestrator (-> WebSurfer)" -> "Orchestrator".
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterator

from ..schema import Edge, Label, Run, Step

SUBSETS = {"algorithm": "Algorithm-Generated", "hand": "Hand-Crafted"}
_SUFFIX = re.compile(r"\s*\((.*)\)\s*$")
_TOOLS = {"Computer_terminal", "ComputerTerminal"}


def _hc_step(i: int, h: dict) -> Step:
    role = h.get("role", "")
    m = _SUFFIX.search(role)
    agent = _SUFFIX.sub("", role).strip() or "unknown"
    qual = m.group(1) if m else ""
    if agent == "human":
        typ = "input"
    elif qual.startswith("->"):
        typ = "instruction"
    elif qual == "thought":
        typ = "thought"
    elif qual == "termination condition":
        typ = "final"
    elif agent in _TOOLS:
        typ = "observation"
    else:
        typ = "message"
    meta = {"target": qual[2:].strip()} if qual.startswith("->") else {}
    return Step(id=i, agent=agent, type=typ, content=h.get("content", ""), role=role, meta=meta)


def _ag_step(i: int, h: dict) -> Step:
    agent = h.get("name") or h.get("role") or "unknown"
    typ = "observation" if agent in _TOOLS else ("input" if i == 0 and h.get("role") == "user" and not h.get("name") else "message")
    return Step(id=i, agent=agent, type=typ, content=h.get("content", ""), role=h.get("role", ""))


def _edges(steps: list[Step]) -> list[Edge]:
    """Cheap structural edges. Real engines can add semantic ones later."""
    edges: list[Edge] = []
    for s in steps[1:]:
        edges.append(Edge(s.id - 1, s.id, "context"))
        if s.type == "observation":
            edges.append(Edge(s.id - 1, s.id, "tool_result"))
    # instruction -> next step by the targeted agent
    for s in steps:
        tgt = s.meta.get("target")
        if s.type == "instruction" and tgt:
            nxt = next((t for t in steps[s.id + 1:] if t.agent == tgt), None)
            if nxt:
                edges.append(Edge(s.id, nxt.id, "instruction"))
    return edges


def load_file(path: Path, subset: str) -> Run:
    d = json.loads(path.read_text(encoding="utf-8"))
    hand = subset == "hand"
    hist = d.get("history", [])
    steps = [(_hc_step if hand else _ag_step)(i, h) for i, h in enumerate(hist)]
    correct = str(d.get("is_correct", d.get("is_corrected", "False"))).lower() == "true"
    label = None
    if d.get("mistake_agent") is not None and str(d.get("mistake_step", "")).strip().lstrip("-").isdigit():
        label = Label(agent=d["mistake_agent"], step=int(d["mistake_step"]),
                      reason=d.get("mistake_reason", ""), source="benchmark")
    return Run(
        id=f"{subset}/{path.stem}",
        task=d.get("question", ""),
        steps=steps,
        edges=_edges(steps),
        outcome="success" if correct else "failure",
        failure_reason="final answer did not match ground truth" if not correct else "",
        ground_truth=str(d.get("ground_truth", "")),
        label=label,
        source=f"whowhen/{SUBSETS[subset]}",
        meta={k: d[k] for k in ("question_ID", "level", "system_prompt", "mistake_type") if k in d},
    )


def load(root: str | Path, subset: str = "all") -> Iterator[Run]:
    root = Path(root)
    keys = list(SUBSETS) if subset == "all" else [subset]
    for key in keys:
        files = sorted((root / SUBSETS[key]).glob("*.json"), key=lambda p: (len(p.stem), p.stem))
        for f in files:
            yield load_file(f, key)
