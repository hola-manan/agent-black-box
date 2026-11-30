import json
from pathlib import Path

import pytest


@pytest.fixture
def ww_root(tmp_path: Path) -> Path:
    """A tiny Who&When-shaped folder: one Algorithm-Generated and one Hand-Crafted run."""
    ag = tmp_path / "Algorithm-Generated"
    hc = tmp_path / "Hand-Crafted"
    ag.mkdir()
    hc.mkdir()
    (ag / "1.json").write_text(json.dumps({
        "is_correct": "False", "question": "count even addresses", "question_ID": "x", "level": "2",
        "ground_truth": "8", "mistake_agent": "Excel_Expert", "mistake_step": "1", "mistake_reason": "bad parse",
        "system_prompt": "{}",
        "history": [
            {"content": "task...", "role": "assistant", "name": "Excel_Expert"},
            {"content": "```python\nprint(4)```", "role": "assistant", "name": "Excel_Expert"},
            {"content": "exitcode: 0\nCode output: 4", "role": "user", "name": "Computer_terminal"},
            {"content": "Looks right. TERMINATE", "role": "user", "name": "Verification_Expert"},
        ]}))
    (hc / "1.json").write_text(json.dumps({
        "question": "find a dojo", "ground_truth": "Renzo", "is_corrected": "False", "question_ID": "y",
        "mistake_agent": "WebSurfer", "mistake_step": "3", "mistake_reason": "clicked wrong site",
        "history": [
            {"content": "find a dojo", "role": "human"},
            {"content": "plan: search", "role": "Orchestrator (thought)"},
            {"content": "search for dojos", "role": "Orchestrator (-> WebSurfer)"},
            {"content": "clicked an unrelated page </script>", "role": "WebSurfer"},
            {"content": "Error: content management policy triggered", "role": "Orchestrator (termination condition)"},
        ]}))
    return tmp_path
