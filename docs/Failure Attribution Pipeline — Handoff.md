# Failure Attribution Pipeline — Handoff

Nov 29, 2026 · @manan singal

## TL;DR

The project is a pipeline that reads an autonomous agent's execution trace and goes one level below Who&When: once the failing agent and step are found, it pinpoints the thought where that agent reasoned wrong, with its inputs fine, which led to a poor decision that compounded. Its longer-term aim is to turn those findings into lessons so later runs improve ("session learning").

- **Verdict on the idea:** a real problem with an active research field. Pure trace-reading LLM judges hit a low accuracy ceiling, so the engine should model step dependencies and, where possible, check its guesses by replaying runs.
- **Built:** `failattr`, a working Python scaffold with every stage except the attribution engine. It loads all 184 Who&When runs, scores four baselines, and passes 9 tests. Delivered as `failattr.zip`.
- **Bar to beat:** the best baseline gets the right agent 49% of the time and the right step 14% of the time.
- **Single next step:** write a loader for your own agents' logs, then plug in a first real engine.

## Scope: the wrong thought inside the agent

Who&When stops at *which agent, which step*. This project goes one level down, into that agent's reasoning: the specific thought where it reasoned wrong while its inputs, tools and memory were fine. That thought produces a poor decision, and the error compounds from there. The target is the earliest wrong thought whose correction would have changed the decision.

**Closest prior work**

- [ProcessBench](https://arxiv.org/abs/2412.06559) (ACL 2025): find the earliest erroneous step in a reasoning chain, or say all steps are correct. This is the same task in math (3,400 human-labeled cases), not agents. Its error types (logical, conceptual, unwarranted assumption) and its F1 metric carry over.
- [AgentDebug](https://arxiv.org/abs/2509.25370): has planning and reflection error categories inside agents, and shows that feedback at the root cause helps agents recover.
- [TrajDebug](https://arxiv.org/abs/2608.06346): separates critical errors from harmless local ones by tracking how each error resolves or spreads; that is the compounding question.
- Who&When and the agent-level methods become stage 1: they find the agent and step to look inside.

**What changes in the pipeline**

- **Layered attribution:** agent, then step, then the thought inside that step's reasoning.
- **Check that everything else was fine.** "Inputs were fine" is a claim to verify, not assume: check the tool outputs, retrieved context and instructions the agent had. If one was wrong, the fault isn't in the reasoning.
- **Split reasoning into units.** Break each step's thinking into individual claims and inferences, and link each to what it relied on (earlier thoughts, observations). The current step graph extends naturally to a thought graph.
- **Judge each thought only against what the agent knew at that moment,** not against hindsight. A thought is wrong if it doesn't follow from the information available then.
- **Confirm the compounding.** Correct the suspect thought, resume the run from there, and see whether the decision and outcome change. This separates the decisive error from harmless slips.
- **Schema and evaluation:** add a `Thought` unit (id, step, text, depends\_on); `Suspect.thought` and `Label.thought`; earliest-wrong-thought accuracy and ProcessBench-style F1, including a "no reasoning error" answer for runs where the fault was elsewhere.
- **Main risks:** the visible reasoning may not be what actually drove the decision, and some providers hide or summarize model thinking, so you can only blame reasoning you can see. No agent benchmark labels faults at the thought level, so you'll need to build your own labeled set. And ruling out every non-reasoning cause is itself hard.

## Conversation summary

The idea is sound, but "just from the trails" is the weak version. This is the published task *failure attribution*: name the agent and the decisive step behind a failed run.

**Why it's worth doing**

- Agent runs are long, and the error can sit many steps before its visible symptom. Debugging by hand doesn't scale.
- Most frameworks already log traces, so the agent doesn't need changing.
- The output feeds debugging, credit assignment in training, self-correction, and fixing individual agents in a team.

**Key risks**

- **Low accuracy.** Strong reasoning models scored badly on Who&When. The best recent methods get the exact step right roughly 29–46% of the time.
- **Long traces degrade LLM judges.** Results also shift with position and evidence order.
- **The "root cause" is often ambiguous.** Errors build on each other, and benchmarks are small (Who&When has 184 runs).
- **Traces miss things.** Missing instructions, flaky tools and environment faults may never appear in the log. Counterfactual replay helps here.

**Recommended framing:** model step dependencies, verify guesses by replay where possible, and output a ranked list of suspects for a human to confirm.

## Reading list

The original six referrals are sound. Four were added; the two marked optional can be skipped. Full URLs are in the updated `session_learning.txt`.

| Paper | Status | Approach | Why read it |
| --- | --- | --- | --- |
| [Who&When](https://arxiv.org/abs/2505.00212) | Added | Benchmark (ICML 2025) | Defined the task; nearly every paper reports on it. Read first |
| [BLADE](https://arxiv.org/abs/2610.18780v1) | Referred | Audits how each agent uses information it receives | Newest (Oct 2026), training-free; labels steps as introduction, propagation or repair |
| [FAMAS](https://arxiv.org/abs/2509.13782) | Referred | Spectrum analysis over repeated replays | Replay-based; beats 12 baselines on Who&When |
| [AgenTracer](https://proceedings.iclr.cc/paper_files/paper/2026/hash/134ed7a477770f227f12450ef0cbb8f4-Abstract-Conference.html) | Referred | Counterfactual replay; trains an 8B attributor | ICLR 2026; shows a small trained model can compete |
| [AgentRx](https://arxiv.org/abs/2602.02475v2) | Referred | Checks the trace against explicit constraints, then an LLM judge | Rule-checking angle |
| [TrajDebug](https://arxiv.org/abs/2608.06346) | Referred | Tracks each error's lifecycle in long single-agent runs | Separates critical errors from harmless ones; realistic benchmark (Tau2Bench, SWE-Bench Pro) |
| [FrontierMemory](https://www.frontiermemory.com/blog/v1/) | Referred | Benchmark for learning from past trajectories | Not attribution; covers the "session learning" goal |
| [AgentDebug](https://arxiv.org/abs/2509.25370) | Added | Error taxonomy, plus feedback that helps agents recover | Has planning and reflection error categories; shows root-cause feedback helps agents recover |
| [FALAT](https://arxiv.org/abs/2606.00765) | Added | Dependency-guided search | 46.0% / 29.1% step accuracy on the two Who&When subsets |
| [DeFA](https://arxiv.org/abs/2610.01256) | Added | Event dependency graph | Alternative to FALAT; pick one |
| [MAST](https://arxiv.org/abs/2503.13657) | Optional | Multi-agent failure taxonomy | Names for types of failure |
| [Flow of Success](https://arxiv.org/abs/2607.12747) | Optional | Trains only on successful runs | No labeled failures needed |

## Pipeline design

The engine is a black box with a fixed input and output, so everything around it can be built and measured first.

1. **Capture.** Record model calls, tool calls and results, handoffs, timestamps, the task, the outcome and any ground truth. Use OpenTelemetry GenAI / OpenInference where available, adapters otherwise. Save seeds and cached tool responses now if replay is wanted later.
2. **Normalize.** Convert into one schema: *Run* (task, outcome, ground truth), *Step* (agent, type, content), *Edge* ("B used A's output"). Edges matter most: the strongest methods work on this dependency graph.
3. **Detect failure.** Use failed tests, verifier rejections, user corrections, timeouts or wrong answers. Store the reason, because the engine uses it.
4. **Triage.** Run regex rules for content filters, rate limits, timeouts and provider errors, before any expensive reasoning.
5. **Preprocess.** Redact secrets, shorten huge outputs while keeping a pointer to the full text, collapse repeated loops.
6. **Engine.** Input: a failed run and its failure reason. Output: ranked suspects, each with agent, step, category, confidence, evidence step ids and an explanation.
7. **Evaluate.** Score agent, step and joint accuracy, step top-k and step within ±N, per data source, on every engine change.
8. **Review.** A trace viewer highlights the blamed step; confirm or correct buttons turn reviews into new labels.
9. **Learn.** Distill confirmed attributions into instruction-style lessons. Expose each lesson only when its trigger condition appears (Sentry's finding: always-loaded lessons misfire). Measure whether later runs improve.

**Storage:** raw traces as blobs or Parquet; index and engine outputs in Postgres or DuckDB. Version traces, schema, engine and labels.

## What was built

`failattr` covers stages 2–7: normalize, detect failure, triage, preprocess, the engine slot, and evaluation. It uses only the Python standard library; `pytest` runs the tests, and `anthropic` is needed only for the LLM engine. Data comes from the [official Who&When repo](https://github.com/ag2ai/Agents_Failure_Attribution).

| File | Role |
| --- | --- |
| `schema.py` | `Run`, `Step`, `Edge`, `Label`, `Attribution`, `Suspect`; JSONL read and write |
| `loaders/whowhen.py` | Who&When to canonical runs, with context, tool\_result and instruction edges |
| `triage.py` | Infra-failure regex rules, checked against the last 3 steps only |
| `preprocess.py` | Redaction, truncated views (the original is never changed), loop detection |
| `engines/base.py` | `Engine` interface and registry; `run_for_engine` strips the label |
| `engines/baselines.py` | `random`, `first_step`, `last_step`, `busiest_agent` |
| `engines/llm.py` | All-at-once LLM judge: swappable client, disk cache, safe JSON parsing |
| `pipeline.py` | Runs failed runs through triage (modes: annotate / shortcircuit / off), preprocessing and the engine |
| `evaluate.py` | Metrics and a per-source results table |
| `tests/test_pipeline.py` | 9 tests: synthetic fixture, fake LLM client, optional real-data check |

**Commands**

```
python -m failattr ingest --whowhen "ext/whowhen/Who&When" --out data/runs.jsonl
python -m failattr bench --runs data/runs.jsonl
python -m failattr attribute --runs data/runs.jsonl --engine last_step --out out/last.jsonl
python -m failattr eval --runs data/runs.jsonl --pred out/last.jsonl
WHOWHEN_PATH="ext/whowhen/Who&When" pytest -q
```

**To add an engine:** subclass `Engine`, decorate it with `@register("name")`, import it in `engines/__init__.py`, and return suspects ranked most likely first. `run.parents(step_id)` walks the dependency graph.

## Results and findings

No baseline gets the exact step right more than 14% of the time. That is the floor a real engine must clearly beat. Scores cover all 184 Who&When runs (126 Algorithm-Generated, 58 Hand-Crafted), with triage in the default annotate mode.

| Baseline | Right agent (%) | Right step (%) | Right step in top 3 (%) | Within ±3 steps (%) |
| --- | --- | --- | --- | --- |
| busiest\_agent | 46.7 | 13.6 | 37.5 | 50.0 |
| first\_step | 43.5 | 11.4 | 44.0 | 48.9 |
| random | 41.3 | 10.9 | 37.0 | 51.1 |
| last\_step | 49.5 | 7.1 | 26.6 | 29.9 |

**Findings that shaped the design**

- **Crashes aren't causes.** 25 of the 58 Hand-Crafted runs end in a content-filter or model error, but the labeled mistake is earlier (for example step 12 of 29). So triage defaults to *annotate*: record the hit and still run the engine. *Shortcircuit* is kept for production, where pure infra failures should go to ops.
- **Label noise.** In 6 runs (3 per subset), the agent at the labeled step doesn't match the labeled agent.
- **Indexing.** `mistake_step` is a 0-based index into `history`. Hand-Crafted agent names come from the role, with suffixes like "(-> WebSurfer)" stripped.
- **Joint equals step accuracy for now,** because the baselines take the agent from the blamed step. A real engine could disagree.

## Open decisions and next steps

**Open questions**

- Which agent framework produces your own logs? This decides the first adapter.
- Is the goal strict attribution, or attribution so that agents learn ("session learning")? This decides how much weight FrontierMemory and AgentDebug carry.
- FALAT or DeFA as the dependency-graph reference design?
- Will the system run its own agents, so counterfactual replay is possible, or only read logs from elsewhere?

**Next steps, in order**

- [ ] Capture each agent's full reasoning text at every decision (not summaries), plus the exact context it saw, then write the loader for those logs
- [ ] Run the `llm_all_at_once` baseline with an API key to set the LLM floor
- [ ] Add semantic edges (which step's output each step actually used) to the loaders
- [ ] Implement a first real engine using dependency-guided search over `run.parents()`
- [ ] Add a Thought layer to the schema and earliest-wrong-thought metrics to evaluation; start a thought-level labeled set (none exists for agents); then add AgentDebug and TrajErrBench loaders
- [ ] Build the trace viewer with confirm/correct, to grow your own labeled set
- [ ] Capture seeds and tool responses so runs can be replayed
- [ ] Build the learning loop: conditional, instruction-style lessons, measured on later runs

## Sources

- [Who&When repo and data](https://github.com/ag2ai/Agents_Failure_Attribution)
- [Sentry: Learning to Recover from LLM Agent Failures at Test Time](https://arxiv.org/abs/2610.02994)
- [Dependable Long-Horizon LLM Agents: where errors enter](https://arxiv.org/abs/2611.13254), the source of the content-filter finding
- Paper links for everything else are in the Reading list table
