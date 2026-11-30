"""The plain all-at-once judge: the Black Box's control."""
import json
from types import SimpleNamespace

import pytest

from failattr.blackbox_command import write_outputs
from failattr.engines import get_engine, llm
from failattr.engines.blackbox import Completion
from failattr.engines.blackbox_prompt import FRAMEWORKS
from failattr.engines.llm import make_prompt, parse
from failattr.loaders import whowhen
from failattr.pipeline import attribute_runs
from failattr.preprocess import NO_TRUNCATION, view

GOOD_REPLY = '{"suspects":[{"agent":"WebSurfer","step":3,"confidence":0.8,"category":"c","evidence":[2],"explanation":"x"}]}'


def hand_run(ww_root):
    return next(r for r in whowhen.load(ww_root) if r.id == "hand/1")


def test_prompt_gives_the_same_context_as_the_black_box(ww_root):
    run = hand_run(ww_root)
    prompt = make_prompt(run)
    assert f"EXPECTED ANSWER:\n{run.ground_truth}" in prompt
    assert FRAMEWORKS[run.source] in prompt
    assert f"role={run.steps[0].role}" in prompt


def test_prefetch_results_are_reused_by_the_pipeline(ww_root, tmp_path):
    calls = []

    def fake(prompt):
        calls.append(prompt)
        return GOOD_REPLY

    runs = [hand_run(ww_root)]
    get_engine("llm_all_at_once", complete=fake, cache_dir=str(tmp_path)).prefetch(
        [view(r, NO_TRUNCATION) for r in runs])
    fresh = get_engine("llm_all_at_once", complete=fake, cache_dir=str(tmp_path))   # must read the disk cache
    atts = list(attribute_runs(runs, fresh, max_chars_per_step=NO_TRUNCATION))
    assert len(calls) == 1 and atts[0].top.step == 3


def test_judge_client_rejects_an_unfinished_reply(monkeypatch):
    truncated = Completion(text='{"suspects": [', stop_reason="max_tokens", model="m")
    monkeypatch.setattr(llm, "make_client", lambda config: lambda system, user, schema: truncated)
    ask = llm.judge_client(SimpleNamespace(has_credentials=True))
    with pytest.raises(RuntimeError, match="max_tokens"):
        ask("prompt")


def test_outputs_are_named_after_the_engine_and_skip_the_report(ww_root, tmp_path):
    run = hand_run(ww_root)
    engine = get_engine("llm_all_at_once", complete=lambda prompt: GOOD_REPLY, cache_dir=str(tmp_path / "c"))
    attributions = list(attribute_runs([run], engine))
    write_outputs([run], attributions, tmp_path / "out", "m", "llm_all_at_once")
    scores = json.loads((tmp_path / "out" / "scores.json").read_text(encoding="utf-8"))
    assert "llm_all_at_once" in scores and "blackbox" not in scores
    assert not (tmp_path / "out" / "report.html").exists()


def test_failed_call_is_a_miss_and_is_paid_for_once(ww_root, tmp_path):
    calls = []

    def failing(prompt):
        calls.append(prompt)
        raise RuntimeError("HTTP 429: quota")

    engine = get_engine("llm_all_at_once", complete=failing, cache_dir=str(tmp_path))
    run = hand_run(ww_root)
    errors = engine.prefetch([run], workers=2)
    attribution = engine.attribute(run)
    assert errors and "429" in errors[0][1]
    assert attribution.suspects == [] and "429" in attribution.meta["error"]
    assert len(calls) == 1
    assert not list(tmp_path.glob("*.json"))   # nothing unusable is cached


def test_parse_drops_bad_steps_and_duplicates_and_tolerates_bad_confidence(ww_root):
    run = hand_run(ww_root)
    text = ('{"suspects":[{"step":2,"confidence":"high","evidence":null},{"step":2},{"step":999},{"step":"x"},'
            '{"step":1,"confidence":0.4}]}')
    suspects = parse(text, run)
    assert [s.step for s in suspects] == [2, 1]
    assert suspects[0].confidence == 0.0 and suspects[1].confidence == 0.4
    assert parse('{"suspects": null}', run) == []
