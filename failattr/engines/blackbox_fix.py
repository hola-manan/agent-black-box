"""Where the fix belongs: one small call after the verdict.

It reads the same trace plus the culprit decision and says whether a developer should
fix the pipeline, the prompt or the model. It is a separate call so the main prompt, its
cache and the scores measured on it stay unchanged (docs/architecture/blackbox.md, decision 11).
"""
from __future__ import annotations

import json

from ..schema import Run
from .blackbox_prompt import trace_text

FIX_PLACES = ("pipeline", "prompt", "model", "unclear")

FIX_PROMPT = """\
You help a developer act on the verdict of an agent "black box recorder". You get the \
trace of a failed multi-agent run and the decision the recorder blamed for the failure. \
Decide which kind of change to the system would most likely have prevented that \
decision. That is where the developer should put the fix.

pipeline: change the tools, the framework or the data flow. Choose it when something no \
agent chose lost, blocked or corrupted what the agent needed: a tool or function \
errored, had no access (no network, no file) or returned cut-off output; the framework \
passed the wrong task, routed to the wrong agent or dropped a message. What an agent \
chooses to write in a handoff is that agent's decision, not the pipeline. A trace that \
simply ends was cut by the recording, not by the pipeline.
prompt: change the instructions the developer wrote: system prompts, role descriptions, \
the task framing. Choose it only when the trace shows such text steering the agent into \
the mistake: the task told it to use mock data or to confirm a given value, or the agent \
quotes or visibly follows its stated role into the error. A plan or instruction that \
one agent writes for another is that agent's decision, not a prompt. Don't choose \
prompt just because a new rule might have helped.
model: change the model, or add a check around it (a verifier step, a test, a stronger \
model, worked examples). Choose it when the agent had what it needed, its instructions \
did not steer it wrong, and it still went wrong: invented a fact or a result, misread \
an observation, miscalculated, dropped a constraint stated in the task, claimed an \
action it never took, or stopped early.
unclear: the trace can't tell these apart.

Check in that order: pipeline, then prompt, then model. Judge the blamed decision, not \
the whole run.

why: one or two sentences on what in the trace decides it; write it before choosing. \
change: one concrete change of the chosen kind to try first: a tool or framework fix \
for pipeline, an edit to the instruction you identified for prompt, a model or check \
change for model."""


def build_fix_message(run: Run, culprit: dict, summary: str) -> str:
    return "\n\n".join([
        trace_text(run),
        "BLAMED DECISION (from the recorder's verdict):\n" + json.dumps(culprit, ensure_ascii=False, indent=1),
        f"RECORDER'S SUMMARY: {summary or '(none)'}",
        "Where should the fix go?",
    ])


def fix_schema() -> dict:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["why", "fix_in", "change"],
        "properties": {   # why first, so the label follows the reasoning
            "why": {"type": "string"},
            "fix_in": {"type": "string", "enum": list(FIX_PLACES)},
            "change": {"type": "string"},
        },
    }


def parse_fix(text: str) -> dict:
    """The fix as {fix_in, why, change}. Raises ValueError when the reply can't be used."""
    data = json.loads(text)
    if not isinstance(data, dict) or data.get("fix_in") not in FIX_PLACES:
        raise ValueError(f"fix_in must be one of {FIX_PLACES}")
    return {"fix_in": data["fix_in"], "why": str(data.get("why", "")), "change": str(data.get("change", ""))}
