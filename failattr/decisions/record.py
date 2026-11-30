"""The Decision record (spec v0.2, "Record format")."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

KINDS = ("plan", "delegate", "act", "interpret", "assume", "accept", "verify", "answer", "stop")
NON_AGENTS = frozenset({"human", "Computer_terminal", "ComputerTerminal"})


@dataclass
class Decision:
    id: str                  # d{step}.{n}
    step: int
    agent: str
    kind: str
    explicit: bool
    chosen: str
    quote: str
    alternatives: list[str] = field(default_factory=list)
    based_on: list[str] = field(default_factory=list)   # "s8" or "d9.1"
    notes: str = ""
    quote_start: int = -1    # filled by the checks, never by the model

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Decision":
        known = {k: d[k] for k in Decision.__dataclass_fields__ if k in d}
        return Decision(**known)
