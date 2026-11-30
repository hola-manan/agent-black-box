"""The `blackbox` and `report` CLI commands: analyse failed runs, score them, build the report."""
from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path

from .config import blackbox_config
from .engines import get_engine
from .engines.blackbox import actual_cost, estimate_cost
from .evaluate import evaluate, format_table
from .pipeline import attribute_runs
from .preprocess import NO_TRUNCATION, view
from .report import build_report
from .schema import Attribution, Run, read_attributions, read_runs, write_jsonl

BASELINES = ["random", "first_step", "last_step", "busiest_agent"]
SOURCES = {"hand": "whowhen/Hand-Crafted", "algorithm": "whowhen/Algorithm-Generated"}


def run_blackbox(args) -> int:
    runs = select_runs(list(read_runs(args.runs)), args.source, args.ids, args.limit)
    if not runs:
        print("no failed runs match the selection", file=sys.stderr)
        return 1
    engine_config = replace(blackbox_config(), find_fix=not args.no_fix)
    if args.engine == "blackbox":   # the estimate models the Black Box's prompt and output size
        estimate = estimate_cost(runs, engine_config.model, with_fix=engine_config.find_fix)
        print(f"{estimate['runs']} runs, about {estimate['input_tokens']:,} input and "
              f"{estimate['output_tokens']:,} output tokens"
              + (f", roughly ${estimate['usd']:.2f} with {engine_config.model}" if estimate["usd"] is not None else ""))
    else:
        print(f"{len(runs)} runs with {args.engine} on {engine_config.model} (no cost estimate for this engine)")
    if args.dry_run:
        return 0

    if args.engine == "blackbox":
        engine = get_engine(args.engine, config=engine_config)
    else:
        engine = get_engine(args.engine)
    errors = engine.prefetch([view(r, NO_TRUNCATION) for r in runs], workers=args.workers)
    for run_id, error in errors:
        print(f"[{args.engine}] {run_id} failed: {error}", file=sys.stderr)
    attributions = list(attribute_runs(runs, engine, triage_mode=args.triage, max_chars_per_step=NO_TRUNCATION))
    out_dir = Path(args.out or f"out/{args.engine}")   # per engine, so a control never overwrites the Black Box
    return write_outputs(runs, attributions, out_dir, engine_config.model, args.engine)


def rebuild_report(args) -> int:
    attributions = list(read_attributions(args.pred))
    wanted = {a.run_id for a in attributions}
    runs = [r for r in read_runs(args.runs) if r.id in wanted]
    scores = scores_for(runs, attributions)
    path = build_report(runs, attributions, Path(args.out), scores=scores,
                        cost_usd=actual_cost(attributions, blackbox_config().model), standalone=not args.embed)
    print(f"report -> {path}")
    return 0


def write_outputs(runs: list[Run], attributions: list[Attribution], out_dir: Path, model: str,
                  engine_name: str = "blackbox") -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    write_jsonl(out_dir / "attributions.jsonl", attributions)
    scores = scores_for(runs, attributions, engine_name)
    (out_dir / "scores.json").write_text(json.dumps(scores, indent=2), encoding="utf-8")
    print(format_table({name: s for name, s in scores.items()}))
    print(f"attributions -> {out_dir / 'attributions.jsonl'}")
    if engine_name != "blackbox":
        return 0   # the report shows decisions, which only the Black Box produces
    cost = actual_cost(attributions, model)
    if cost is not None:
        print(f"actual cost: ${cost:.2f} (uses token counts reported by the API; cached runs count again)")
    report = build_report(runs, attributions, out_dir / "report.html", scores=scores, cost_usd=cost)
    print(f"report -> {report}")
    return 0


def scores_for(runs: list[Run], attributions: list[Attribution], engine_name: str = "blackbox") -> dict[str, dict]:
    """The engine and every offline baseline, scored on exactly the same runs."""
    scores = {engine_name: evaluate(runs, attributions)["ALL"]}
    for name in BASELINES:
        scores[name] = evaluate(runs, attribute_runs(runs, get_engine(name)))["ALL"]
    return scores


def select_runs(runs: list[Run], source: str, ids: str, limit: int) -> list[Run]:
    failed = [r for r in runs if r.outcome == "failure"]
    if source != "all":
        failed = [r for r in failed if r.source == SOURCES[source]]
    if ids:
        wanted = {i.strip() for i in ids.split(",") if i.strip()}
        failed = [r for r in failed if r.id in wanted]
    if limit and limit < len(failed):
        # evenly spaced, so a small sample still mixes both frameworks
        failed = [failed[round(i * len(failed) / limit)] for i in range(limit)]
    return failed
