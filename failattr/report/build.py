"""Build the single-file Black Box report from runs and attributions.

The data is embedded as JSON in template.html, so the page works offline.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, Optional

from ..engines.blackbox_fix import FIX_PLACES
from ..preprocess import NO_TRUNCATION, view
from ..schema import Attribution, Run

TEMPLATE = Path(__file__).with_name("template.html")
DATA_PLACEHOLDER = "/*__BLACKBOX_DATA__*/null"
# A file opened straight from disk needs these; a host that wraps the page (artifact) adds its own.
STANDALONE_HEAD = ('<!doctype html>\n<html lang="en">\n<meta charset="utf-8">\n'
                   '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n')


def build_report(runs: Iterable[Run], attributions: Iterable[Attribution], out_path: str | Path,
                 scores: Optional[dict[str, dict]] = None, cost_usd: Optional[float] = None,
                 standalone: bool = True) -> Path:
    by_id = {a.run_id: a for a in attributions}
    payload_runs = [run_payload(r, by_id[r.id]) for r in runs if r.id in by_id]
    data = {"runs": payload_runs, "summary": summary(payload_runs, scores or {}, cost_usd)}
    html = TEMPLATE.read_text(encoding="utf-8").replace(DATA_PLACEHOLDER, embed_json(data))
    if standalone:
        html = STANDALONE_HEAD + html
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out


def run_payload(run: Run, att: Attribution) -> dict:
    """The page shows the redacted text: the same text the engine saw and quoted from."""
    meta = att.meta
    shown = view(run, NO_TRUNCATION)
    top = att.top
    label = run.label
    return {
        "id": run.id,
        "anchor": run.id.replace("/", "-"),
        "source": run.source,
        "task": run.task,
        "expected": run.ground_truth,
        "label": {"agent": label.agent, "step": label.step, "reason": label.reason} if label else None,
        "steps": [{"id": s.id, "agent": s.agent, "type": s.type, "role": s.role, "content": s.content}
                  for s in shown.steps],
        "decisions": meta.get("decisions", []),
        "rejected": meta.get("rejected", []),
        "verdict": meta.get("verdict"),
        "fix": meta.get("fix"),
        "error": meta.get("error"),
        "triage": att.triage,
        "match": {"agent": bool(top and label and top.agent == label.agent),
                  "step": bool(top and label and top.step == label.step)} if label else None,
    }


def summary(runs: list[dict], scores: dict[str, dict], cost_usd: Optional[float]) -> dict:
    decisions = [d for r in runs for d in r["decisions"]]
    rejected = sum(len(r["rejected"]) for r in runs)
    fixes = [r["fix"]["fix_in"] for r in runs if r.get("fix")]
    # same denominator as evaluate(): a run that couldn't be analysed counts as a miss
    labelled = [r for r in runs if r["match"] is not None]
    return {
        "runs": len(runs),
        "errors": sum(1 for r in runs if r["error"]),
        "decisions": len(decisions),
        "implicit": sum(1 for d in decisions if not d["explicit"]),
        "rejected": rejected,
        "step_hits": sum(1 for r in labelled if r["match"]["step"]),
        "agent_hits": sum(1 for r in labelled if r["match"]["agent"]),
        "labelled": len(labelled),
        "scores": scores,
        "cost_usd": cost_usd,
        "fix_counts": {place: fixes.count(place) for place in FIX_PLACES if place in fixes},
    }


def embed_json(data: dict) -> str:
    """JSON safe to place inside a <script> element (trace text may contain '</script>')."""
    text = json.dumps(data, ensure_ascii=False)
    return text.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
