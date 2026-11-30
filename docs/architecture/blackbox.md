# Black Box: architecture

Status: v0.1 · 2026-11-29 · hackathon prototype (BUILD 2036, Frontier 01)

## What it does

The Black Box reads the trace of a failed multi-agent run. It lists every decision the agents made, following `docs/decision-extraction-spec.md`, and names the decision that most likely caused the failure. Its output is a report: a page where a person can see the run, its decisions, the culprit, and the exact text each claim rests on.

```
runs.jsonl ──► pipeline (triage, preprocess) ──► blackbox engine ──► attributions.jsonl ──► report.html
                                                   │                        │
                                                   ├─ 2 model calls per run └─ evaluate (vs labels, vs baselines)
                                                   ├─ quote check (code)
                                                   └─ disk cache
```

## Modules

| Module | Responsibility |
|---|---|
| `failattr/config.py` | The only place that reads environment variables. Also reads a local `.env` file if present. |
| `failattr/decisions/` | The `Decision` record, the list of kinds, and the checks from the spec (quote is verbatim, agent matches, dependencies point backwards). No LLM code. |
| `failattr/engines/blackbox.py` | The `blackbox` engine. Builds the request, calls the model, caches the response, parses it, keeps only the decisions that pass the checks, and ranks suspects. |
| `failattr/engines/gemini_client.py` | Gemini on Vertex AI (express-mode key) over plain REST: request, retries, mapping replies to the engine's `Completion`. |
| `failattr/engines/blackbox_prompt.py` | The system prompt and the output JSON schema. |
| `failattr/engines/blackbox_fix.py` | The "where to fix" pass: its prompt, schema and parsing. After the verdict, one small call reads the trace and the culprit and says whether the fix belongs in the pipeline, the prompt or the model. |
| `failattr/engines/llm.py` | The control: a plain all-at-once judge using the Black Box's own model client (same model, thinking level, retries) and the same context (framework, full trace with roles, failure signal, expected answer). It differs only in method: a short instruction to name the decisive step, no decision extraction, no evidence checks. Run with `blackbox --engine llm_all_at_once` (output in `out/llm_all_at_once/` by default). |
| `failattr/engines/shared.py` | Helpers both model engines use: atomic cache writes, tolerant number parsing. |
| `failattr/report/` | Builds the single-file HTML report from runs and attributions. |
| `failattr/blackbox_command.py` | The `blackbox` and `report` commands (selection, cost estimate, scoring against baselines, outputs). `__main__.py` only parses arguments. |

## Contracts

**Engine input:** a failed `Run` without its label, as every engine gets it. The engine also uses `run.ground_truth` as the failure signal ("the expected answer was X"). In production, this is whatever the failure detector reports: a failing test, a verifier's message, a user's correction. This matches the Who&When paper's main setting, which gives judges the correct answer.

**Model output (structured, JSON schema enforced):**
- `decisions`: list of `{id, step, agent, kind, explicit, chosen, alternatives, quote, based_on, notes}`.
- `verdict`: `{culprit, ranked, summary}`. `culprit` is a decision id. `ranked` is a list of `{decision, confidence, why}`, most likely first.

**Fix output (second call, JSON schema enforced):** `{fix_in, why, change}`. `fix_in` is one of `pipeline` (the agent lacked something the system should have given it: a tool failed or lacked access, a handoff dropped information, the framework cut the run short), `prompt` (the agent did what its developer-written instructions asked, and those were wrong or missing a rule), `model` (the agent had what it needed and still decided wrongly), or `unclear`. `why` cites the trace; `change` is one concrete fix to try first.

**Engine output:** a normal `Attribution`. `suspects` are the ranked decisions turned into steps, in order with duplicates removed, so `evaluate` scores it like any other engine. `meta` carries `decisions` (records that passed the checks), `rejected` (records that failed, with reasons), `verdict`, `fix` (or `fix_error`), `usage` (both calls) and `model`.

## Decisions

1. **One model call per run, extracting and blaming together.** Two calls would let blame be judged separately, but would double the cost and the latency for a one-day build. The schema keeps the two outputs separate, so they can be split later.
2. **Code checks every quote.** A decision whose quote isn't in the step is rejected and shown as rejected in the report, never silently kept. This is the spec's main guarantee against made-up evidence.
3. **The culprit must be a decision that passed the checks.** If the model names a rejected or unknown decision, the engine falls back to the highest-ranked valid one and records that it did.
4. **No truncation for this engine.** The `blackbox` command preprocesses with a very large per-step limit, so quotes refer to the full text. Long Hand-Crafted runs fit comfortably in the context window.
5. **Concurrency by prefetching into the cache.** `pipeline.attribute_runs` stays sequential. The command first runs the engine on every run in parallel threads, which fills the cache with both calls (a run whose verdict is cached still gets its fix call), then runs the normal pipeline, which reads from the cache. The progress line is the one place an error is printed during prefetch; the command lists failed runs again at the end.
6. **Failures are per run, never per batch.** Any error (API, network, unusable response) becomes an `Attribution` with no suspects and `meta.error`, which `evaluate` counts as a miss. Only usable responses go to the disk cache, written atomically. Every response, usable or not, is kept in memory for the rest of the command, so a refusal is paid for once per command and retried on the next one. Ctrl-C cancels queued calls.
7. **Model.** The default is **Gemini on Vertex AI**: `gemini-3.5-flash` through an express-mode key, thinking level HIGH. It uses plain REST with the schema in `responseJsonSchema`, and retries up to 8 times on 429 and 5xx (`engines/gemini_client.py`; decision log, 2026-11-30). The alternative is Claude: `claude-opus-5-5`, adaptive thinking, effort `high`, streaming, 8 SDK retries. The server-side refusal fallback is on by default (`BLACKBOX_FALLBACKS=0` turns it off). The installed SDK has no named parameter for it, so it is sent through `extra_body`. If the API rejects the option, the engine logs it and continues without it.
8. **Report is one self-contained HTML file** with the data embedded, so the demo works offline. It shows the redacted text, which is the same text the engine saw and quoted. Highlight positions are computed in the browser, so text with emoji or cuneiform lines up.
9. **Decision checks run in trace order.** A reference to an earlier decision needs that decision to be listed, not kept, so one bad quote doesn't reject everything built on it.
10. **A control on the same model.** Published Who&When numbers vary more with the model than with the method (the same all-at-once judge scores 12.5% to 50.0% on Algorithm-Generated across papers). So the Black Box is also compared with the plain all-at-once judge given the same model client and the same context; only the instructions and the output format differ, which isolates what decision extraction adds. Published numbers are collected in `docs/published-results.md`.
11. **"Where to fix" is a second call, not a field in the first.** Adding it to the main call would change the prompt, invalidate every cached verdict and move the published scores. A separate call after the verdict leaves the decisions, the culprit and the scores exactly as they were, and costs about one more read of the trace per run. It runs only when a culprit passed the checks; if it fails, the attribution keeps its verdict and records `fix_error`. `blackbox --no-fix` skips it.

## Known limits

- On exact-step accuracy the Black Box matches, but doesn't beat, the plain judge on the same model (38.6% against 41.3%, not significant). Its value is the checked decision record, not accuracy. See `docs/published-results.md`.
- "Where to fix" has no human labels, so it isn't scored. On the 184 Who&When failures (2026-11-30, gemini-3.5-flash) it gave 154 model (84%), 28 pipeline (15%), 2 prompt (1%), 0 unclear. Prompt is rare because Who&When traces don't contain the developers' system prompts, so it's chosen only when the task text itself visibly steers the agent wrong; telling prompt problems apart needs traces that record the prompts.
- The one worked example in the system prompt comes from run `hand/43`, so that run's score is not independent.
- Redaction (emails, keys) runs before the engine sees the text, and the report shows that same redacted text. The original text stays only in `data/runs.jsonl`.
- The system prompt is about 1.8k tokens, probably below the model's minimum cacheable length, so prompt caching likely saves nothing.
- The prices in `PRICES` and the output-token estimate are not yet confirmed by a real run.
- Algorithm-Generated traces stop at 10 steps, so some runs end before a final answer.
