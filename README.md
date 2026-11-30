# failattr: failure-attribution pipeline scaffold

Everything around the attribution engine, built so the engine itself can be swapped out:

```
capture → normalize → detect failure → triage → preprocess → [engine] → evaluate
```

Only the standard library is needed. `pytest` is needed for the tests, and `anthropic` only if you use the LLM engine.

## Quick start

```bash
git clone https://github.com/ag2ai/Agents_Failure_Attribution ext/whowhen

python -m failattr ingest --whowhen "ext/whowhen/Who&When" --out data/runs.jsonl
python -m failattr bench  --runs data/runs.jsonl                 # all offline baselines
python -m failattr attribute --runs data/runs.jsonl --engine last_step --out out/last.jsonl
python -m failattr eval   --runs data/runs.jsonl --pred out/last.jsonl

# LLM baseline: uses the configured provider (Gemini by default, see .env.example); cached in .cache/llm.
# `attribute` cuts each step to 2000 characters; for the fair control on full traces use `blackbox --engine llm_all_at_once`.
python -m failattr attribute --runs data/runs.jsonl --engine llm_all_at_once --out out/llm.jsonl

WHOWHEN_PATH="ext/whowhen/Who&When" pytest -q
```

## Agent Black Box (BUILD 2036 prototype)

When an AI agent team fails, the Black Box lists every decision the agents made, names the one that most likely broke the run, says where the fix belongs (the pipeline, the prompt or the model), and shows the exact words each claim rests on. Code checks every quote against the trace, and any decision whose quote isn't there is rejected and shown as rejected.

By default it runs on Gemini (`gemini-3.5-flash`) through a Vertex AI express-mode key, with no extra packages. To use Claude instead, set `ANTHROPIC_API_KEY` and `BLACKBOX_PROVIDER=anthropic`, and `pip install anthropic`.

```bash
cp .env.example .env                      # then set expresskey=... in .env (never in .env.example)

python -m failattr blackbox --runs data/runs.jsonl --limit 20 --dry-run   # cost estimate, no API calls
python -m failattr blackbox --runs data/runs.jsonl --limit 20             # analyse, score, write the report
python -m failattr blackbox --runs data/runs.jsonl --ids hand/43,hand/6   # specific runs
python -m failattr blackbox --runs data/runs.jsonl --no-fix               # verdicts only, skip the where-to-fix call
python -m failattr report --runs data/runs.jsonl --pred out/blackbox/attributions.jsonl  # rebuild report, no API
python -m failattr blackbox --runs data/runs.jsonl --engine llm_all_at_once --out out/judge  # control: plain judge, same model
```

The output goes to `out/blackbox/`: `attributions.jsonl`, `scores.json` (the Black Box and the baselines on the same runs), and `report.html`, a self-contained page that works offline. Responses are cached in `.cache/blackbox`, so re-running costs nothing.

- Design: `docs/architecture/blackbox.md`
- What counts as a decision: `docs/decision-extraction-spec.md`
- Hand-labelled decisions for four runs: `labels/decisions/`
- Published Who&When results, compared: `docs/published-results.md`

## Layout

| file | role |
|---|---|
| `failattr/schema.py` | Canonical `Run` / `Step` / `Edge` / `Label`, plus the engine output `Attribution` / `Suspect`, and JSONL I/O |
| `failattr/loaders/whowhen.py` | Who&When → canonical runs. Builds structural edges: context, tool_result, instruction |
| `failattr/triage.py` | Regex rules for infrastructure failures (content filter, rate limit, timeout, provider error) |
| `failattr/preprocess.py` | Redaction, truncated views (the stored run is never changed), loop detection |
| `failattr/engines/base.py` | `Engine` interface and registry. `run_for_engine` removes the label so engines can't peek at the answer |
| `failattr/engines/baselines.py` | `random`, `first_step`, `last_step`, `busiest_agent` |
| `failattr/engines/llm.py` | All-at-once LLM judge, the Black Box's control: same model and input, no decision extraction |
| `failattr/engines/shared.py` | Helpers both model engines use (atomic cache write, tolerant number parsing) |
| `failattr/engines/blackbox.py` | Black Box engine: decisions + culprit in one model call, quotes checked by code, disk cache, parallel prefetch |
| `failattr/engines/blackbox_prompt.py` | Black Box system prompt (condensed decision spec) and output JSON schema |
| `failattr/decisions/` | `Decision` record and the spec's machine checks |
| `failattr/report/` | Single-file HTML report (template + builder) |
| `failattr/config.py` | Environment and `.env` loading; the only module that reads env vars |
| `failattr/pipeline.py` | Runs failed runs through triage, preprocessing and the engine |
| `failattr/evaluate.py` | Agent, step and joint accuracy; step top-k; step within ±N; results per data source |

## Adding things

- **A new engine:** subclass `Engine`, decorate it with `@register("name")`, and import it in `engines/__init__.py`. Return `Suspect`s ranked most likely first. Use `run.parents(step_id)` to walk the dependency graph.
- **A new data source:** write a loader that yields `Run`s. Fill in `edges` wherever the source shows that one step used another's output.
- **Your own agents:** log each run in the `Run` JSON shape, or write an adapter from your OTel/OpenInference spans.

## Notes from building this

- Who&When has 184 runs (126 algorithm-generated, 58 hand-crafted). `mistake_step` is a 0-based index into `history`. In 6 runs, the agent at `mistake_step` doesn't match `mistake_agent`. That's label noise.
- About 25 of the 58 hand-crafted runs end in a provider content-filter or model error. The decisive mistake labeled in those runs is earlier, so triage defaults to `annotate` (record the hit and still run the engine), not `shortcircuit`.
- Joint accuracy currently equals step accuracy because the baselines take the agent from the blamed step. A real engine could disagree.

## Data and credits

The benchmark is [Who&When](https://github.com/ag2ai/Agents_Failure_Attribution) (ICML 2025), MIT License, copyright (c) 2025 Ming Yin. It is not included here: the Quick start clones it. The results in `out/` are derived from it and include redacted trace text.
