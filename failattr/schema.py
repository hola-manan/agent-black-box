"""Canonical trace schema. Every loader converts into this; every engine reads it.

Run   -> one agent episode (task, outcome, ground truth)
Step  -> one event in the run (thought, tool call, observation, message, handoff)
Edge  -> "dst used the output of src" (the dependency graph engines can exploit)

Attribution / Suspect -> what an engine returns: a ranked list of blamed steps.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable, Iterator, Optional

STEP_TYPES = {"input", "thought", "message", "instruction", "tool_call", "observation", "handoff", "final"}
EDGE_KINDS = {"context", "instruction", "tool_result", "handoff", "reference"}


@dataclass
class Step:
    id: int                      # 0-based position within the run
    agent: str                   # who produced it ("human", "Orchestrator", "Computer_terminal", ...)
    type: str                    # one of STEP_TYPES
    content: str
    role: str = ""               # raw role string from the source, kept for debugging
    ts: Optional[float] = None
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class Edge:
    src: int
    dst: int
    kind: str = "context"        # one of EDGE_KINDS


@dataclass
class Label:
    """Ground-truth attribution (from a benchmark or a human reviewer)."""
    agent: str
    step: int
    reason: str = ""
    source: str = "benchmark"    # "benchmark" | "human" | ...


@dataclass
class Run:
    id: str
    task: str
    steps: list[Step]
    edges: list[Edge] = field(default_factory=list)
    outcome: str = "unknown"     # "success" | "failure" | "unknown"
    failure_reason: str = ""     # why we believe it failed (verifier, wrong answer, ...)
    ground_truth: str = ""
    label: Optional[Label] = None
    source: str = ""             # e.g. "whowhen/hand-crafted"
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def agents(self) -> list[str]:
        seen: dict[str, None] = {}
        for s in self.steps:
            seen.setdefault(s.agent, None)
        return list(seen)

    def parents(self, step_id: int) -> list[Edge]:
        return [e for e in self.edges if e.dst == step_id]

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Run":
        d = dict(d)
        d["steps"] = [Step(**s) for s in d["steps"]]
        d["edges"] = [Edge(**e) for e in d.get("edges", [])]
        d["label"] = Label(**d["label"]) if d.get("label") else None
        return Run(**d)


@dataclass
class Suspect:
    agent: str
    step: int
    confidence: float = 0.0
    category: str = ""
    evidence: list[int] = field(default_factory=list)   # step ids supporting the verdict
    explanation: str = ""


@dataclass
class Attribution:
    run_id: str
    engine: str
    suspects: list[Suspect]                              # ranked, most likely first
    triage: Optional[str] = None                         # set if an infra rule fired
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def top(self) -> Optional[Suspect]:
        return self.suspects[0] if self.suspects else None

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Attribution":
        d = dict(d)
        d["suspects"] = [Suspect(**s) for s in d["suspects"]]
        return Attribution(**d)


# ---- JSONL storage -------------------------------------------------------

def write_jsonl(path: str | Path, items: Iterable[Any]) -> int:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with path.open("w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it.to_dict(), ensure_ascii=False) + "\n")
            n += 1
    return n


def read_runs(path: str | Path) -> Iterator[Run]:
    with Path(path).open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield Run.from_dict(json.loads(line))


def read_attributions(path: str | Path) -> Iterator[Attribution]:
    with Path(path).open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield Attribution.from_dict(json.loads(line))
