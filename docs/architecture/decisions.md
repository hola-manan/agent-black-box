# Decision log

## 2026-11-29: Black Box prototype for BUILD 2036

**Decision.** Add a `blackbox` engine that extracts decisions (per `docs/decision-extraction-spec.md`) and names a culprit in one Claude call per run, with code-checked quotes, plus a single-file HTML report.

**Why.** The hackathon needs a working AI prototype in about a day. One call per run keeps cost and latency low, and code-checked quotes keep the output trustworthy enough to demo.

**Details and trade-offs:** `docs/architecture/blackbox.md`, section "Decisions".

## 2026-11-30: Gemini on Vertex AI is the default model provider

**Decision.** The Black Box runs on Gemini through a Vertex AI express-mode API key, defaulting to `gemini-3.5-flash` (switched from `gemini-3-flash-preview` on the owner's request, same day). The Claude path stays, selected with `BLACKBOX_PROVIDER=anthropic`.

**Why.** The project owner's available credential is a Vertex AI express-mode key. A live check on 2026-11-30 showed it reaches `gemini-3.5-flash`, `gemini-3-flash-preview` and `gemini-2.5-flash`, but not the Pro models.

**How.** Plain REST over the standard library (`failattr/engines/gemini_client.py`), so no new dependency. The output schema goes in `responseJsonSchema` and the key in the `x-goog-api-key` header, never in the URL. Rate limits and server errors are retried with backoff.

## 2026-11-30: A plain judge on the same model as the control

**Decision.** Score the plain all-at-once judge (`engines/llm.py`) with the Black Box's own model client (same model, thinking level and retries) and the same context: the framework, the full trace with roles, the failure signal and the expected answer. Only the method differs. Run it with `blackbox --engine llm_all_at_once`.

**Why.** Published Who&When results depend heavily on the model. The same all-at-once method ranges from 12.5% to 50.0% exact-step accuracy on the Algorithm-Generated runs across papers. Beating simple rules shows the engine works; only a same-model control shows whether decision extraction itself helps. Published numbers are in `docs/published-results.md`.

**How.** The judge reuses `blackbox.make_client`, rejects any reply that didn't finish normally, caches the reply with its token usage, and records a failed call as a miss on that run instead of crashing the batch. The `blackbox` command writes to `out/<engine>/` by default, so the control never overwrites the Black Box's results.

## 2026-11-30: Say where the fix belongs: pipeline, prompt or model

**Decision.** After the verdict, the Black Box makes one more small call that classifies the culprit decision by where a developer should fix it: `pipeline`, `prompt`, `model` or `unclear`, with a reason from the trace and one change to try first. It appears in the report's verdict card and in `meta.fix`.

**Why.** Naming the culprit tells a developer what went wrong; the expensive mistake is fixing the wrong layer (rewriting prompts for a broken handoff, buying a bigger model for a missing rule). This turns the verdict into a next action.

**How.** A separate call (`engines/blackbox_fix.py`), so the main prompt, its cache and the published scores don't change. Skipped with `blackbox --no-fix`. Not scored: there are no human labels for it.
