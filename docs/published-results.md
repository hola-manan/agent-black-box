# Who&When: published results compared

Status: 2026-11-30. Numbers were copied from each paper's main results table (arXiv HTML versions) and have not been reproduced here. Use them for positioning only: the setups differ, as explained below.

All numbers are **exact-step accuracy** (%) unless marked otherwise: the predicted step must be the labelled decisive step. AG = Algorithm-Generated (126 AG2 runs), HC = Hand-Crafted (58 Magentic-One runs). "Total" is weighted by run count (126 + 58 = 184); totals marked * were computed here from the two subsets.

## Our runs (this repo, Gemini 3.5 Flash, expected answer given)

| Method | AG step | HC step | Total step | Step in top 3 | Within ±3 | Total agent |
|---|---|---|---|---|---|---|
| Agent Black Box | 45.2 | 24.1 | 38.6 | 55.4 | 67.4 | 62.0 |
| Plain all-at-once judge, same model client and context (control) | 47.6 | 27.6 | 41.3 | 48.4 | 71.7 | 64.1 |
| Best simple rule (busiest agent) | – | – | 13.6 | 37.5 | 50.0 | 46.7 |

**What the control shows (2026-11-30, one run each):**

- **Decision extraction does not raise exact-step accuracy.** The plain judge scores 41.3% to the Black Box's 38.6%. The difference is not significant: the two disagree on only 35 runs (the Black Box alone is right on 15, the judge alone on 20; two-sided sign test p = 0.50). Both are right on 56 runs and both wrong on 93, and they name the same top step in 108 of 184 runs.
- **Almost all of the gain over simple rules comes from the model,** not from our method.
- **The Black Box ranks better: step in top 3 is 55.4% against 48.4%** (29 runs only the Black Box gets, 16 only the judge, p = 0.07). That is weak evidence, and partly because the judge lists fewer suspects (1.3 per run on average, against 2.9).
- **The Black Box costs more.** About 2.1M input and 2.3M output tokens, against 1.7M and 0.8M for the judge: roughly three times the output, because it writes out every decision.
- **What the Black Box adds is not accuracy.** It adds the record: every decision, implicit ones included, a quote that code has checked for each claim (98.0% pass), and the decision-level reason. The plain judge gives a step number and a paragraph that nothing checks.

## Arize Phoenix PXI, side by side (2026-11-30, 12 runs)

Phoenix 22.1.0, self-hosted. Its PXI agent was run headless on `gemini-3.5-flash`, the same model, and given the same failure signal (framework, task, expected answer). Setup: `tools/phoenix/README.md`. The 12 runs were picked to split evenly across the four outcomes of the two engines on the full benchmark (both right, Black Box only, judge only, both wrong), so this sample is **not** representative of overall accuracy. It is a check on behaviour, not a benchmark.

| Run | Label | Black Box | Plain judge | PXI |
|---|---|---|---|---|
| hand/43 | 12 | **12** | **12** | 9 |
| hand/6 | 5 | **5** | **5** | **5** |
| algorithm/118 | 1 | 3 | 3 | 3 |
| algorithm/81 | 5 | **5** | **5** | **5** |
| algorithm/93 | 4 | **4** | 2 | 2 |
| hand/14 | 14 | **14** | 13 | 28 |
| algorithm/80 | 0 | 4 | **0** | **0** |
| hand/29 | 12 | 10 | **12** | 9 |
| algorithm/57 | 0 | 2 | 2 | 2 |
| hand/32 | 6 | 9 | 5 | 5 |
| hand/24 | 1 | **1** | **1** | **1** |
| algorithm/9 | 1 | **1** | **1** | **1** |
| **Right** | | **7 / 12** | **7 / 12** | **5 / 12** |

- **PXI behaves like a plain judge with extra steps.** Its answer matches the plain judge's on 9 of 12 runs.
- **It does worse on the long Magentic-One runs.** It misses all three runs longer than 12 steps (hand/43, hand/14, hand/29). It reads the trace through tool calls, not all at once, so it sees less of it.
- **It is an agent, so it costs more calls.** It made 5 to 24 tool calls per run (median 11), against one model call for each of our engines. On hand/29 it called "list projects" about ten times before finding the trace.
- **Its explanations are readable and link to spans, but nothing checks them.** It states outside "facts" that aren't in the trace: on algorithm/81, that the cover showed Jill Biden (the plain judge said Bella Hadid). It also derives figures back from the expected answer (hand/14). The Black Box's claims must quote the trace, and code checks every quote.
- **Bottom line:** Phoenix gives you the trace store, the UI and an assistant you can talk to. It doesn't give you a checked, decision-level record, and its root-cause answers are no more accurate than a single plain-judge call on the same model.

## Published methods

| Paper | Method | Model | Expected answer given? | Reads logs only? | AG step | HC step | Total step |
|---|---|---|---|---|---|---|---|
| [Who&When](https://arxiv.org/abs/2505.00212) (ICML 2025), Table 1 | All-at-once | GPT-4o | yes | yes | 12.50 | 5.26 | 10.2* |
| | Step-by-step | GPT-4o | yes | yes | 25.51 | 7.02 | 19.7* |
| | Binary search | GPT-4o | yes | yes | 23.98 | 6.90 | 18.6* |
| [AgenTracer](https://arxiv.org/abs/2509.03312) (ICLR 2026), Table 1 | All-at-once | Claude Sonnet 4 | yes | yes | 40.65 | 17.24 | 33.3* |
| | All-at-once | Gemini 2.5 Pro | yes | yes | 29.52 | 9.72 | 23.3* |
| | AgenTracer (trained 8B) | Qwen3-8B + RL | yes | yes, but needs training | 42.86 | 20.68 | 35.9* |
| [FAMAS](https://arxiv.org/abs/2509.13782), Table 2 | FAMAS | Qwen2.5-72B | no | **no: re-runs the agents 20 times** (~105 min per run) | 23.81 | 41.38 | 29.35 |
| [FALAT](https://arxiv.org/abs/2606.00765), Table 2 | FALAT | MiniMax 2.5 | not stated | yes | 46.0 | 25.9 | 39.7* |
| | FALAT | DeepSeek V3.2 | not stated | yes | 38.0 | 29.1 | 35.2* |
| [BLADE](https://arxiv.org/abs/2610.18780) (Oct 2026), Table 1 | BLADE | Jev (model not named) | **no** | yes | 54.0 | 31.0 | 46.8* |
| | All-at-once, re-run by BLADE | Jev | no | yes | 50.0 | 24.1 | 41.8* |
| | FALAT, re-run by BLADE | Jev | no | yes | 37.3 | 20.7 | 32.1* |
| [DeFA](https://arxiv.org/abs/2610.01256) (Oct 2026), Table 1 | DeFA | GLM-5.2 | not stated | yes | – | – | 52.7 (pooled) |
| | DeFA | DeepSeek-V4-Pro | not stated | yes | – | – | 48.9 (pooled) |
| | All-at-once | GLM-5.2 | not stated | yes | – | – | 17.9 (pooled) |

## How to read this

- **The model matters as much as the method.** The same all-at-once judge scores 12.5% on AG with GPT-4o (2025) and 50.0% with BLADE's model (2026). Comparing across papers mostly compares models. Our plain-judge control, run on the same model and input as the Black Box, is the only clean comparison we have.
- **Settings differ.** We give the engine the expected answer, like the Who&When "with ground truth" setting. BLADE reports without it, which is harder, and still scores higher. FALAT and DeFA don't state their setting.
- **Re-implementations disagree with originals.** FALAT reports 46.0 / 25.9 (MiniMax). BLADE's re-run of FALAT gets 37.3 / 20.7.
- **The handoff's "FALAT 46.0% / 29.1%"** takes each subset's best number from a different backbone (MiniMax for AG, DeepSeek for HC), so no single FALAT setup scored both.
- **Where the Black Box stands:** above the original Who&When methods, the plain judges reported in AgenTracer, and AgenTracer itself. Close to FALAT. Below BLADE and DeFA (both October 2026) and below FAMAS on Hand-Crafted, which re-runs the agents. It isn't state of the art on accuracy, and on our own control it matches a plain judge rather than beating it. What it adds is decision-level output with checked evidence.
- **Next experiments that could change this:** run each engine more than once to measure run-to-run spread; combine the two (they are right on different runs: either one is right on 91 of 184); use the extracted decisions as candidates for a second, focused blame step instead of extracting and blaming in one call.
