"""Engine interface + registry. The real engine plugs in here later.

An engine takes a (preprocessed) failed Run and returns an Attribution with a
ranked list of Suspects. It must NOT read run.label (that's the answer key);
`run_for_engine` strips it to make that impossible by accident.
"""
from __future__ import annotations

import copy
from abc import ABC, abstractmethod
from typing import Callable

from ..schema import Attribution, Run

_REGISTRY: dict[str, Callable[..., "Engine"]] = {}


class Engine(ABC):
    name: str = "base"

    @abstractmethod
    def attribute(self, run: Run) -> Attribution: ...


def register(name: str):
    def deco(cls):
        cls.name = name
        _REGISTRY[name] = cls
        return cls
    return deco


def get_engine(name: str, **kwargs) -> Engine:
    if name not in _REGISTRY:
        raise KeyError(f"unknown engine '{name}'. available: {sorted(_REGISTRY)}")
    return _REGISTRY[name](**kwargs)


def available() -> list[str]:
    return sorted(_REGISTRY)


def run_for_engine(run: Run) -> Run:
    r = copy.copy(run)
    r.label = None
    return r
