"""CLI.

  python -m failattr ingest  --whowhen PATH --out data/runs.jsonl
  python -m failattr attribute --runs data/runs.jsonl --engine last_step --out out/last_step.jsonl
  python -m failattr eval    --runs data/runs.jsonl --pred out/last_step.jsonl
  python -m failattr bench   --runs data/runs.jsonl            # every offline baseline at once
  python -m failattr blackbox --runs data/runs.jsonl --limit 20 --dry-run   # cost estimate first
  python -m failattr blackbox --runs data/runs.jsonl --limit 20             # analyse, score, report
  python -m failattr report  --runs data/runs.jsonl --pred out/blackbox/attributions.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys

from .blackbox_command import rebuild_report, run_blackbox
from .engines import available, get_engine
from .evaluate import evaluate, format_table
from .loaders import whowhen
from .pipeline import TRIAGE_MODES, attribute_runs
from .schema import read_attributions, read_runs, write_jsonl

OFFLINE = ["random", "first_step", "last_step", "busiest_agent"]


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="failattr")
    sub = p.add_subparsers(dest="cmd", required=True)

    i = sub.add_parser("ingest", help="convert a source into canonical runs.jsonl")
    i.add_argument("--whowhen", required=True, help="path to the Who&When folder")
    i.add_argument("--subset", default="all", choices=["all", "algorithm", "hand"])
    i.add_argument("--out", default="data/runs.jsonl")

    a = sub.add_parser("attribute", help="run an engine over failed runs")
    a.add_argument("--runs", required=True)
    a.add_argument("--engine", required=True, help=f"one of {available()}")
    a.add_argument("--out", required=True)
    a.add_argument("--triage", default="annotate", choices=TRIAGE_MODES)
    a.add_argument("--max-chars", type=int, default=2000)

    e = sub.add_parser("eval", help="score predictions against labels")
    e.add_argument("--runs", required=True)
    e.add_argument("--pred", required=True)
    e.add_argument("--json", action="store_true")

    b = sub.add_parser("bench", help="run and score all offline baselines")
    b.add_argument("--runs", required=True)
    b.add_argument("--triage", default="annotate", choices=TRIAGE_MODES)

    x = sub.add_parser("blackbox", help="analyse failed runs with the Black Box engine and build the report")
    x.add_argument("--runs", required=True)
    x.add_argument("--out", default=None, help="output folder (default: out/<engine>)")
    x.add_argument("--source", default="all", choices=["all", "hand", "algorithm"])
    x.add_argument("--ids", default="", help="comma-separated run ids, e.g. hand/43,algorithm/81")
    x.add_argument("--limit", type=int, default=0, help="analyse an evenly spaced sample of N runs")
    x.add_argument("--workers", type=int, default=8, help="parallel API calls")
    x.add_argument("--triage", default="annotate", choices=TRIAGE_MODES)
    x.add_argument("--dry-run", action="store_true", help="print the cost estimate and stop")
    x.add_argument("--no-fix", action="store_true", help="skip the call that says where the fix belongs")
    x.add_argument("--engine", default="blackbox", choices=["blackbox", "llm_all_at_once"],
                   help="llm_all_at_once = the plain judge on the same model and input, as a control")

    r = sub.add_parser("report", help="rebuild the HTML report from saved attributions (no API calls)")
    r.add_argument("--runs", required=True)
    r.add_argument("--pred", required=True)
    r.add_argument("--out", default="out/blackbox/report.html")
    r.add_argument("--embed", action="store_true", help="omit the doctype, for hosts that wrap the page")

    args = p.parse_args(argv)
    if args.cmd == "blackbox":
        return run_blackbox(args)
    if args.cmd == "report":
        return rebuild_report(args)

    if args.cmd == "ingest":
        n = write_jsonl(args.out, whowhen.load(args.whowhen, args.subset))
        print(f"wrote {n} runs -> {args.out}")
    elif args.cmd == "attribute":
        runs = list(read_runs(args.runs))
        n = write_jsonl(args.out, attribute_runs(runs, get_engine(args.engine),
                                                 triage_mode=args.triage, max_chars_per_step=args.max_chars))
        print(f"wrote {n} attributions -> {args.out}")
    elif args.cmd == "eval":
        res = evaluate(read_runs(args.runs), read_attributions(args.pred))
        print(json.dumps(res, indent=2) if args.json else format_table(res))
    elif args.cmd == "bench":
        runs = list(read_runs(args.runs))
        for name in OFFLINE:
            atts = list(attribute_runs(runs, get_engine(name), triage_mode=args.triage))
            print(f"\n== {name} ==")
            print(format_table(evaluate(runs, atts)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
