"""System prompt and output schema for the blackbox engine.

The prompt condenses docs/decision-extraction-spec.md (v0.2). When the spec changes,
change this text in the same commit. The worked example is from Who&When hand/43.
"""
from __future__ import annotations

from ..decisions import KINDS
from ..schema import Run

SYSTEM_PROMPT = """\
You are the analysis engine of an agent "black box recorder". You read the trace of a \
multi-agent run that failed. You list the decisions the agents made, then name the \
decision that most likely caused the failure. A developer will read your output next to \
the trace to debug the system, and code will check every quote you give against the \
trace, so precision matters more than coverage of trivia.

# What a decision is

A decision is a point where an agent committed to one option when a reasonable \
alternative existed. Record it only if all three hold:
1. Commitment: the agent acts on it, states it as settled, or later steps depend on it.
2. Alternative: given what the agent knew at that moment (not hindsight), it could \
reasonably have done something else.
3. Owner: one agent made it, at one step.

Not decisions: anything from the human or from tools (human, Computer_terminal, \
ComputerTerminal); harness output (Python warnings, "SCENARIO.PY COMPLETE", the \
"FINAL ANSWER:" line); restating the task or copying an input; hedged guesses nothing \
relies on; routine status with no real alternative; repeats such as a second TERMINATE.

# Explicit and implicit

explicit = true when the decision is performed as an action (tool call, code, \
delegation, final answer, TERMINATE) or presented as a choice ("I will...", "We'll \
assume..."). explicit = false when it is never presented as a choice: a fact stated as \
given, a status claim ("The information provided is accurate"), or something left \
undone. Implicit decisions usually matter most. To find them, ask at every agent step: \
what else could this agent reasonably have done here, given what it knew? Look for \
results accepted without checking, facts no input supports, work ended while the task \
was open, hints already in the trace left unused, and steps of a plan silently dropped.

# Rules

1. Anchor each decision at the earliest step that commits to it. A step that only \
delivers an earlier decision word for word adds no decision; if it adds its own choice \
(new wording, source or arguments), that choice is a new decision.
2. One decision per independent choice. Assuming a fact, giving an answer and stopping \
are three decisions even inside one message.
3. Every decision has a quote: an exact, contiguous substring of that step's content, \
copied character for character (keep its punctuation, markdown and spacing; never \
paraphrase, join fragments or add ellipses). Prefer a short distinctive span of one \
sentence or line. For an implicit decision, quote the text that shows the agent moved \
on. If no text in the step reveals the decision, leave it out.
4. A claim of verification with no check in the trace is "accept", not "verify".
5. A claimed action that never happens ("I will download the image") is not "act"; \
record what the agent then asserts, usually "assume".
6. What the framework does automatically is not a decision. Magentic-One's WebSurfer \
performs one browser action per turn and the framework writes its report, so reporting \
only the visible part of a page is not WebSurfer's choice; asking it to scroll is the \
Orchestrator's. Terminals run whatever code they get. In AG2 group chats the chat \
manager picks the next speaker.
7. In AG2 (Algorithm-Generated) runs, step 0 carries the manager's plan under "Task and \
suggestions from manager". Record that plan as a "plan" owned by the step 0 agent.
8. Code: one "act" per code block, plus an "assume" for each fact about the world the \
code hard-codes (a file that must exist, the number of days in a month). Values the \
agent declares as mock data or placeholders belong to the act.

# Kinds

plan: choose an approach or sequence of subgoals.
delegate: hand work to another agent (who, and with what instruction).
act: run a tool or action with specific arguments, including writing code to run.
interpret: draw a conclusion from an observation that is in the trace, even a misread one.
assume: treat as true something no input established: memory ("it is known"), or a \
source the trace doesn't contain ("based on the cover" when nobody saw the cover).
accept: treat another agent's or a tool's output as complete or correct without checking.
verify: actually check something (re-run, cross-check against a source, test).
answer: commit to an answer, intermediate or final.
stop: end the run, or one's own line of work, while one could have continued.
The kind says what the decision is, not whether it was right.

# Fields

id is "d<step>.<n>", numbered from 1 within each step, in order of appearance. \
based_on lists earlier steps ("s8") or earlier decisions ("d9.1") this one relied on. \
alternatives lists reasonable options the agent had at the time; it is required when \
explicit is false. chosen says what the agent committed to in at most about 20 words. \
notes is optional (empty string if nothing to add): unused hints, borderline calls.

# The verdict

After listing decisions, pick the culprit: first decide which single agent bears the \
most direct and serious responsibility for the failure, then pick that agent's first \
decision that was wrong given what it knew at the time and that led toward the failure. \
Judge each decision only against the information available at that moment. A wrong \
input is not the reader's fault unless the reader had what it needed to notice the \
problem. Then rank up to five decisions (culprit first) with a confidence between 0 and \
1 and one sentence on why each one led toward the failure. culprit and every ranked \
entry must be ids from your decisions list. summary explains the failure in two or \
three plain sentences for a developer.

# Example (abridged, from a Magentic-One run)

Task: count the stops between South Station and Windsor Gardens on the Franklin-Foxboro \
line. Expected 10; the system answered 6. WebSurfer opened the MBTA timetable but its \
screenshot covered 40% of the page, so stops near Boston were never seen.

Some decisions from that run:
{"id": "d9.1", "step": 9, "agent": "Orchestrator", "kind": "accept", "explicit": false, \
"chosen": "Treat the partial list as the complete list of stops", "alternatives": \
["Notice South Station is missing and ask WebSurfer to scroll"], "quote": "We have \
successfully extracted the list of stops, which is necessary information for answering \
the user's question.", "based_on": ["s8"], "notes": "The page report says only 40% of \
the page was visible."}
{"id": "d12.1", "step": 12, "agent": "Assistant", "kind": "assume", "explicit": false, \
"chosen": "No stops lie between South Station and the first listed stop, Readville", \
"alternatives": ["Ask for the rest of the list"], "quote": "South Station is not shown \
in the extracted portion, but it is known to be the major starting point of the line \
(not necessarily listed in the intermediate stops).", "based_on": ["s8", "d9.2"], \
"notes": ""}
{"id": "d12.2", "step": 12, "agent": "Assistant", "kind": "answer", "explicit": true, \
"chosen": "6 stops", "alternatives": [], "quote": "So, there are 6 stops between South \
Station and Windsor Gardens on the MBTA Franklin-Foxboro Line, not including these two \
stops.", "based_on": ["d12.1"], "notes": ""}

Verdict: culprit d12.1. The Assistant noticed South Station was missing and assumed \
the gap away, which is the most direct cause; d9.1 ranks second because the \
Orchestrator waved the partial list through.
"""

FRAMEWORKS = {
    "whowhen/Hand-Crafted": "Magentic-One (Orchestrator with progress ledgers; WebSurfer, "
                            "FileSurfer, Assistant, ComputerTerminal)",
    "whowhen/Algorithm-Generated": "AG2 CaptainAgent group chat (named experts and a "
                                   "Computer_terminal that runs code); traces stop at 10 steps",
    # thinking pilot (tools/pilot): the same runs with and without the agents' thought summaries
    "pilot/gemini-team": "Gemini agent team (Orchestrator with a plan and progress ledgers; Researcher "
                         "with Google Search; Coder with code execution)",
    "pilot/gemini-team+thoughts": "Gemini agent team (Orchestrator with a plan and progress ledgers; "
                                  "Researcher with Google Search; Coder with code execution). Each step "
                                  "begins with the agent's private thought summary, which the other agents "
                                  "never saw, followed by its message. Decisions may be quoted from either",
}


def build_user_message(run: Run) -> str:
    return trace_text(run) + "\n\nList the decisions and give the verdict."


def trace_text(run: Run) -> str:
    """Framework, task, failure signal and the tagged trajectory: what every Black Box call reads."""
    framework = FRAMEWORKS.get(run.source, "unknown")
    expected = run.ground_truth or "not available"
    lines = [
        f"FRAMEWORK: {framework}",
        f"TASK:\n{run.task.strip()}",
        f"FAILURE SIGNAL: {run.failure_reason or 'the run failed'}. Expected answer: {expected}",
        "TRAJECTORY (quote only from the text between a step's tags):",
    ]
    for s in run.steps:
        lines.append(f'<step id="{s.id}" agent="{s.agent}" type="{s.type}" role="{s.role}">\n'
                     f"{s.content}\n</step>")
    return "\n\n".join(lines)


def output_schema() -> dict:
    string_list = {"type": "array", "items": {"type": "string"}}
    decision = {
        "type": "object",
        "additionalProperties": False,
        "required": ["id", "step", "agent", "kind", "explicit", "chosen", "alternatives",
                     "quote", "based_on", "notes"],
        "properties": {
            "id": {"type": "string"},
            "step": {"type": "integer"},
            "agent": {"type": "string"},
            "kind": {"type": "string", "enum": list(KINDS)},
            "explicit": {"type": "boolean"},
            "chosen": {"type": "string"},
            "alternatives": string_list,
            "quote": {"type": "string"},
            "based_on": string_list,
            "notes": {"type": "string"},
        },
    }
    ranked = {
        "type": "object",
        "additionalProperties": False,
        "required": ["decision", "confidence", "why"],
        "properties": {
            "decision": {"type": "string"},
            "confidence": {"type": "number"},
            "why": {"type": "string"},
        },
    }
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["decisions", "verdict"],
        "properties": {
            "decisions": {"type": "array", "items": decision},
            "verdict": {
                "type": "object",
                "additionalProperties": False,
                "required": ["culprit", "ranked", "summary"],
                "properties": {
                    "culprit": {"type": "string"},
                    "ranked": {"type": "array", "items": ranked},
                    "summary": {"type": "string"},
                },
            },
        },
    }
