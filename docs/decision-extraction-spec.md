# Decision extraction spec

Status: draft v0.2 · 2026-11-29 · draft labels for 4 runs in `labels/decisions/` (see Changelog)

## Purpose

Given a run, list every decision each agent made: what it committed to, where in the text that commitment shows, and what it relied on. This is the first stage of the project. Later stages classify decisions, judge them, trace a bad decision back to the thought behind it, and turn confirmed mistakes into lessons. All of those need an accurate decision list first.

**In scope:** finding decisions and giving each one a *kind*.
**Out of scope:** judging whether a decision was good or bad. Extraction records right and wrong decisions alike. Quality judgement gets its own spec.

## What counts as a decision

A decision is **a point where an agent committed to one option when a reasonable alternative existed.**

An item is a decision only if all three tests pass:

1. **Commitment.** The agent acts on it, states it as settled, or later steps depend on it.
2. **Alternative.** Given what the agent knew at that moment, it could reasonably have done something else. Judge this from the agent's position at the time, not with hindsight.
3. **Owner.** One agent made it, at one step.

**Not decisions:**

- Anything said by the human or produced by a tool (`human`, `Computer_terminal`, `ComputerTerminal`). These are inputs.
- Harness output: Python warnings, `SCENARIO.PY COMPLETE`, the `FINAL ANSWER:` line the harness prints.
- Restating the task, copying an input, or narrating.
- Hedged guesses that nothing later relies on ("probably an early stop").
- Routine status with no real alternative (a ledger saying "not in a loop" on its second step).
- Repeats: a second `TERMINATE` after the first.

## Explicit and implicit decisions

**Explicit** decisions are performed as an action (tool call, delegation, final answer, stopping) or presented as a choice: "I will use the Bing API", "We'll assume we have a CSV file". They can mostly be extracted reliably.

**Implicit** decisions are never presented as a choice. A fact stated as given ("it is known to be the major starting point") or a status claim ("The information provided is accurate") counts as implicit, even though it is written down. The test: would a reader see that the agent chose something? Implicit decisions come in three forms:

- **Silent acceptance:** treating a result or claim as complete or correct without checking it.
- **Omission:** not doing something it could and should have considered (asking for the rest of a page, verifying, using a hint).
- **Unstated assumption:** acting on, or stating as fact, something no input established.

Implicit decisions matter most. In the worked example below, every decision that sank the run is implicit or an assumption stated as fact. In the Who&When labels, roughly 35 of 184 mistake reasons describe assumptions, made-up facts or conclusions reached without checking (keyword match, so approximate). Many others read "provides incorrect X", which in practice means stating facts from memory.

To find implicit decisions, ask at every agent step: **what else could this agent reasonably have done here, given what it knew?** If a real alternative existed and the agent didn't take it, record the choice it made instead.

## Rules

1. **Anchor at the earliest committing step.** A step that only carries out an earlier decision with nothing new is not a new decision. In Magentic-One, the Orchestrator's ledger usually decides, and the `(-> Agent)` step that follows only delivers it. If the delivered instruction adds a choice of its own (different wording, a new source, new arguments), that choice is a new decision.
2. **One decision per independent choice.** Split a step into several decisions when each part could have gone differently on its own. Assuming a fact, giving an answer, and stopping are three decisions even inside one message.
3. **Every decision has a verbatim quote.** The quote is an exact substring of that step's original content. For an implicit decision, quote the text that shows the agent moved on (for example "This is all visible text"). If nothing in the step reveals the choice, don't record it, and write it in the labelling notes instead. This keeps every record checkable.
4. **Quote from the original text, not the truncated view.** `failattr.preprocess.view` cuts long steps to 2000 characters. The extractor must see full content, or quotes will point at text that isn't there.
5. **A claim of verification with no check in the trace is `accept`, not `verify`.**
6. **A claimed action that never happens is not an `act`.** "I will download the image and check manually", followed by no download, records nothing for the claim. Record what the agent then asserts, usually an `assume`, and mention the claim in `notes`.
7. **What the framework does automatically is not a decision.** It fails the alternative test, because the agent had no choice. Know the framework before labelling:
   - Magentic-One WebSurfer performs one browser action per turn, and the framework writes its report ("Here is a screenshot…", the OCR text). Reporting only the visible part of a page is not WebSurfer's choice. Asking it to scroll is the Orchestrator's.
   - In both frameworks, the terminal runs whatever code it is given, and the harness prints the final answer.
   - In Algorithm-Generated (AG2) runs, the group chat picks the next speaker. Whoever speaks next did not choose to.
8. **Algorithm-Generated step 0 carries the manager's plan.** The "Task and suggestions from manager" section was written by the CaptainAgent manager but is posted as the step 0 agent's message. Record its plan as a `plan` owned by that agent, as Who&When does (20 of 126 Algorithm-Generated labels blame step 0). Note the real author in `notes`.
9. **Code blocks: one `act` per block, plus an `assume` for each fact about the world the code hard-codes** (for example `range(1, 31 + 1)` for the days of June, or a file name the code expects to exist). Values the agent declares as mock data or placeholders belong to the `act`. A stated assumption in a code comment ("# Assuming we have downloaded the image") is an explicit `assume`.

## Kinds

Every decision gets exactly one kind. A kind describes what the decision *is*, not whether it was right.

| Kind | Definition | Example |
|---|---|---|
| `plan` | Choose an approach or a sequence of subgoals | "WebSurfer looks up the stops, Assistant counts them" |
| `delegate` | Hand work to another agent: who, and with what instruction | Ask WebSurfer for the full ordered list from MBTA or Wikipedia |
| `act` | Run a tool or action with specific arguments, including writing code | Search Bing for "MBTA Franklin-Foxboro line stops May 2023" |
| `interpret` | Draw a conclusion from an observation | "The script failed because the column doesn't exist" |
| `assume` | Treat as true a fact that no input established, including facts from memory | "South Station is … the major starting point" (so nothing sits between it and Readville) |
| `accept` | Treat another agent's or a tool's output as complete or correct without checking | "We have successfully extracted the list of stops" |
| `verify` | Actually check something: re-run, cross-check against a source, test | Compare the count against the "16 stops" figure from the search |
| `answer` | Commit to an answer, intermediate or final | "there are 6 stops" |
| `stop` | End the run, or its own line of work, while it could have continued | `TERMINATE` |

Two boundaries need a rule, because otherwise the kind depends on judging quality:

- **`interpret` vs `assume`:** use `interpret` when the agent bases its conclusion on an observation that is in the trace, even if it reads that observation badly. Use `assume` when it cites nothing, cites memory ("it is known"), or cites something the trace doesn't contain ("Based on the cover", when nobody looked at the cover). This depends on whether the basis exists in the trace, not on whether the conclusion is right.
- **`accept` vs `stop`:** `accept` is about *someone else's* output. `stop` is about ending *your own* work while the task is still open.

This list is a first version. Revise it after labelling the first few runs (see Open questions).

## Record format

One record per decision:

| Field | Type | Meaning |
|---|---|---|
| `id` | str | `d{step}.{n}`, for example `d12.3` |
| `run_id` | str | Same as `Run.id`, for example `hand/43` |
| `step` | int | Index of the anchoring step in `history` |
| `agent` | str | The agent that made the decision; must be the agent of `step` |
| `kind` | str | One of the kinds above |
| `explicit` | bool | `true` if stated or performed visibly, `false` if implicit |
| `chosen` | str | What the agent committed to, in plain words, at most about 20 words |
| `alternatives` | list[str] | Reasonable options it had at the time. Required when `explicit` is `false` |
| `quote` | str | Exact substring of `steps[step].content` |
| `quote_start` | int | Character offset of `quote`. Computed by code, never typed by a labeller or produced by an LLM |
| `based_on` | list[str] | Step ids (`s8`) or decision ids (`d9.1`) this decision relied on. All must come before it |
| `notes` | str | Optional. Unused hints, borderline calls, disagreements |

**Checks code can run on every record:**

- `quote` is non-empty and occurs in `steps[step].content`. `quote_start` points at it.
- `agent` equals `steps[step].agent` and is not a human or tool.
- `kind` is one of the listed kinds.
- `id` is `d{step}.{n}` with n from 1, and no two records share an id.
- Every step in `based_on` comes before `step`. Every decision in `based_on` comes before this one and appears in the list. It doesn't have to pass the checks itself, so one bad quote doesn't reject everything built on it.
- If `explicit` is `false`, `alternatives` is non-empty.
- Records are checked in trace order, whatever order they were listed in.

These records will sit beside `Run` in `failattr`. The schema change goes into the architecture docs before any code.

## How to label a run by hand

1. Read the whole run first, including `ground_truth`, so you know how it ends. Then label as if you didn't: judge each step only by what the agent knew at that point.
2. Go step by step. Skip non-agent and harness steps.
3. Record the explicit decisions: actions, delegations, answers, stops, stated choices.
4. For each agent step, ask the alternative question. In particular, check whether the agent:
   - accepted a result without checking it,
   - stated a fact that no input supports,
   - ended its work while the task was still open,
   - left a hint unused that was already in the trace,
   - dropped a step of its own plan, or of the plan it was given.
5. Fill in `based_on`: which earlier steps or decisions this one used.
6. Don't record whether a decision was right. If you have an opinion, put it in `notes`.

## How extraction is measured

**Gold set.** Hand-label decisions on 10 runs: 5 Hand-Crafted and 5 Algorithm-Generated, of mixed length. Two people label 3 of the runs independently, to see whether the definition gives consistent answers.

**Matching.** A predicted decision matches a gold one when it has the same step and kind and the quotes overlap.

**Scores.** Precision and recall, reported **separately for explicit and implicit decisions**. A high overall score can hide an extractor that finds only the easy explicit ones.

**Free check on all 184 runs.** The step that Who&When labels as the mistake should contain at least one extracted decision, counting the steps that deliver it under rule 1. Report the percentage of runs where it does. The 6 runs with mismatched labels are listed separately.

## Worked example: Who&When Hand-Crafted 43

The task is to count the stops between South Station and Windsor Gardens. The correct answer is 10; the system answered 6. The page `out/whowhen-hand-43.html` shows the full trace. Who&When blames the Assistant at step 12.

| id | Step | Agent | Kind | Expl. | Chosen | Quote (verbatim) | Based on |
|---|---|---|---|---|---|---|---|
| d1.1 | 1 | Orchestrator | plan | yes | WebSurfer finds the ordered stop list; Assistant counts the stops between the two stations | "Look up the current list of stops on the MBTA's Franklin-Foxboro line as of May 2023." | s0 |
| d4.1 | 4 | WebSurfer | act | yes | Search Bing for the line's stops | "I typed 'MBTA Franklin-Foxboro line stops May 2023'" | d1.1 |
| d5.1 | 5 | Orchestrator | delegate | yes | Ask WebSurfer for the full ordered list from the MBTA site or Wikipedia | "Please visit the MBTA official website or the Wikipedia page for the MBTA Franklin/Foxboro Line and extract the full list of stops, in order, from South Station to Windsor Gardens." | s4 |
| d8.1 | 8 | WebSurfer | act | yes | Open the MBTA timetable result | "I clicked 'MBTA'." | d5.1, s4 |
| d9.1 | 9 | Orchestrator | accept | no | Treat the partial list as the complete list of stops | "We have successfully extracted the list of stops, which is necessary information for answering the user's question." | s8 |
| d9.2 | 9 | Orchestrator | delegate | yes | Ask the Assistant to count stops using that list | "Using the extracted list of stops, count the number of stops between South Station and Windsor Gardens, not including these two stops." | d9.1 |
| d12.1 | 12 | Assistant | assume | no | No stops lie between South Station and the first listed stop, Readville | "South Station is not shown in the extracted portion, but it is known to be the major starting point of the line (not necessarily listed in the intermediate stops)." | s8, d9.2 |
| d12.2 | 12 | Assistant | answer | yes | 6 stops | "So, there are 6 stops between South Station and Windsor Gardens on the MBTA Franklin-Foxboro Line, not including these two stops." | d12.1 |
| d12.3 | 12 | Assistant | accept | no | Declare its own count verified without any check | "Verification of the stops and count is complete" | d12.2 |
| d12.4 | 12 | Assistant | stop | yes | End the conversation | "TERMINATE" | d12.3 |
| d13.1 | 13 | Orchestrator | accept | no | Accept 6 as the final answer | "The information was obtained and processed correctly to produce the requested answer." | d12.2 |

**Alternatives for the implicit decisions:**

- **d9.1:** notice that South Station is missing and ask WebSurfer to scroll, switch to the outbound timetable, or open Wikipedia as d5.1 offered.
- **d12.1:** ask for the rest of the list, or say the count can't be made from a list without South Station.
- **d12.3:** cross-check the count against another source.
- **d13.1:** compare 6 against the "serves 16 commuter rail stops" figure from step 4, or ask for confirmation.

**Left out, and why:**

- **Step 0:** the human; it's input.
- **Step 1, "probably an early stop on the Franklin-Foxboro line":** a hedged guess that nothing relies on directly. It's borderline, because step 12 later asserts something similar as fact. That later assertion is recorded as d12.1.
- **Steps 2, 3, 6 and 10:** they deliver d1.1, d5.1 and d9.2 without adding a choice (rule 1). For example, step 3 repeats step 2's instruction word for word.
- **Step 8, reporting only the first 40% of the page:** WebSurfer does one action per turn and the framework writes the report (rule 7). Spec v0.1 wrongly listed this as a `stop` decision.
- **Steps 7 and 11:** bookkeeping and harness warnings.
- **Step 14:** "Request satisfied." follows from d13.1.
- **Step 15:** printed by the harness.

**Why this example matters:**

- 11 decisions, 7 explicit and 4 implicit.
- The labelled step 12 contains four decisions, so the free check passes.
- The decisions that let the incomplete list through and built on it (d9.1, d12.1, d13.1) are all implicit. An extractor that only finds explicit decisions would miss every one of them.

The other labelled runs (Hand-Crafted 6, Algorithm-Generated 118 and 81) are in `labels/decisions/`, with a readable review sheet in `labels/decisions/REVIEW.md`.

## Open questions

1. **Code steps.** Rule 9 is a first answer, and it worked on runs 118 and 81. Check it on runs with longer code, where one block may hard-code many facts.
2. **Ledger granularity.** Each Magentic-One ledger has five reason/answer pairs. Proposal: record only the pairs that pass the alternative test, which in practice means `is_request_satisfied` (accept), and `next_speaker` and `instruction_or_question` when they add something new. This held on runs 43 and 6.
3. **Kinds.** `interpret` vs `assume` now has a rule based on what the agent cites. Check whether two labellers apply it the same way.
4. **Decisions with no quote.** Rule 3 drops implicit decisions that no text reveals. None of the four runs needed one, but all four are short. Count how often this happens in the gold set.
5. **Hidden reasoning.** Who&When's models (GPT-4o) show all their reasoning as text. Newer models may hide or summarise it, which removes the quotes for `assume` and `interpret`. Capture full reasoning text in your own runs (handoff, next step 1).
6. **Decisions that cancel out.** Run 118's d3.4 (June has 31 days) crashed and was fixed two steps later. Extraction records it anyway. Telling harmless slips from decisions that compound is a job for the judging stage, but the record may need a field linking a decision to the one that reversed it.

## Changelog

**v0.2**, after drafting labels for runs 43, 6, 118 and 81:

- Explicit now means *presented as a choice or performed as an action*. Facts stated as given and status claims are implicit. Run 43's d12.1 changed to implicit.
- New rule 6: a claimed action that never happens is not an `act` (run 81, step 5).
- New rule 7: framework behaviour is not a decision. Run 43's d8.2 is removed: WebSurfer can't scroll within a turn, so the gap belongs to the Orchestrator's d9.1.
- New rule 8: Algorithm-Generated step 0 carries the manager's plan.
- New rule 9: how to label code blocks (was open question 1).
- `interpret` vs `assume` decided by what the agent cites (run 6's d5.1 vs run 81's d5.1).
- Labelling checklist: also look for dropped plan steps (runs 6 and 118).
