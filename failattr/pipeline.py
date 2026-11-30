"""Glue: failed runs -> triage -> preprocess -> engine -> Attributions.

triage_mode:
  "annotate"     (default) record the infra hit on the Attribution, still run the engine.
                 On Who&When, provider crashes usually END runs that were already off
                 track, so the decisive mistake is earlier; short-circuiting hurts.
  "shortcircuit" blame the infra step and skip the engine (useful in production to
                 route pure infra failures to ops instead of an expensive engine).
  "off"          no triage.
"""
from __future__ import annotations

import time
from typing import Iterable, Iterator

from .engines import Engine, run_for_engine
from .preprocess import view
from .schema import Attribution, Run
from .triage import triage

TRIAGE_MODES = ("annotate", "shortcircuit", "off")


def attribute_runs(runs: Iterable[Run], engine: Engine, triage_mode: str = "annotate",
                   max_chars_per_step: int = 2000) -> Iterator[Attribution]:
    if triage_mode not in TRIAGE_MODES:
        raise ValueError(f"triage_mode must be one of {TRIAGE_MODES}")
    for run in runs:
        if run.outcome != "failure":
            continue
        t0 = time.perf_counter()
        hit = triage(run) if triage_mode != "off" else None
        if hit and triage_mode == "shortcircuit":
            yield Attribution(run.id, engine.name, [hit], triage=hit.category,
                              meta={"secs": round(time.perf_counter() - t0, 4)})
            continue
        att = engine.attribute(run_for_engine(view(run, max_chars_per_step)))
        if hit:
            att.triage = hit.category
            att.meta["triage_step"] = hit.step
        att.meta["secs"] = round(time.perf_counter() - t0, 4)
        yield att
