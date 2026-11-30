"""Send Who&When runs to a local Arize Phoenix as OpenInference traces, for a side-by-side test.

Runs in the separate Phoenix environment, not the failattr one:

    PYTHONPATH=. ext/phoenix-venv/Scripts/python tools/phoenix/send_traces.py \
        --runs data/runs.jsonl --ids hand/6,algorithm/81

Each run becomes one trace: a root AGENT span for the task, then one span per step, in
order. The text is the same redacted, untruncated view the Black Box reads, and the root
span carries the same failure signal (the expected answer). The human label is removed
first, exactly as for every engine, so nothing in Phoenix can reveal the answer key.
"""
from __future__ import annotations

import argparse
import json

from opentelemetry import trace
from phoenix.otel import register

from failattr.engines.base import run_for_engine
from failattr.preprocess import NO_TRUNCATION, view
from failattr.schema import read_runs

DEFAULT_ENDPOINT = "http://127.0.0.1:6006/v1/traces"
PROJECT = "whowhen"
STEP_SPACING_NS = 1_000_000_000          # traces carry no timestamps; space steps 1 s apart
TOOL_AGENTS = {"Computer_terminal", "ComputerTerminal"}
START_NS = 1_796_000_000_000_000_000      # a fixed start, so re-sends line up


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", required=True)
    parser.add_argument("--ids", required=True, help="comma-separated run ids")
    parser.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    args = parser.parse_args()

    wanted = [i.strip() for i in args.ids.split(",") if i.strip()]
    runs = {r.id: r for r in read_runs(args.runs) if r.id in wanted}
    provider = register(endpoint=args.endpoint, project_name=PROJECT, batch=False, set_global_tracer_provider=False)
    tracer = provider.get_tracer("whowhen-import")
    for offset, run_id in enumerate(wanted):
        send_run(tracer, run_for_engine(view(runs[run_id], NO_TRUNCATION)), START_NS + offset * 10**12)
        print(f"sent {run_id}")
    provider.force_flush()


def send_run(tracer, run, start_ns: int) -> None:
    end_ns = start_ns + (len(run.steps) + 1) * STEP_SPACING_NS
    root = tracer.start_span(f"run {run.id}", start_time=start_ns, attributes={
        "openinference.span.kind": "AGENT",
        "input.value": run.task,
        "output.value": f"FAILED. {run.failure_reason or 'The run failed'}. Expected answer: {run.ground_truth}",
        "metadata": json.dumps({"run_id": run.id, "source": run.source, "outcome": run.outcome}),
    })
    context = trace.set_span_in_context(root)
    for step in run.steps:
        step_start = start_ns + (step.id + 1) * STEP_SPACING_NS
        span = tracer.start_span(f"step {step.id}: {step.agent}", context=context, start_time=step_start,
                                 attributes=step_attributes(step))
        span.end(end_time=step_start + STEP_SPACING_NS // 2)
    root.end(end_time=end_ns)


def step_attributes(step) -> dict:
    return {
        "openinference.span.kind": "TOOL" if step.agent in TOOL_AGENTS else "AGENT",
        "output.value": step.content,
        "metadata": json.dumps({"step": step.id, "agent": step.agent, "type": step.type, "role": step.role}),
    }


if __name__ == "__main__":
    main()
