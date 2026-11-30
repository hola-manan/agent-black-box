import os

import pytest

from failattr.engines import available, get_engine
from failattr.evaluate import evaluate
from failattr.loaders import whowhen
from failattr.pipeline import attribute_runs
from failattr.preprocess import redact, view
from failattr.schema import Attribution, Run, Suspect, read_runs, write_jsonl
from failattr.triage import triage


def test_loader_maps_agents_steps_and_edges(ww_root):
    runs = {r.id: r for r in whowhen.load(ww_root)}
    ag, hc = runs["algorithm/1"], runs["hand/1"]
    assert ag.outcome == hc.outcome == "failure"
    assert ag.steps[2].type == "observation" and ag.steps[2].agent == "Computer_terminal"
    assert hc.steps[2].agent == "Orchestrator" and hc.steps[2].type == "instruction"
    assert hc.steps[hc.label.step].agent == hc.label.agent == "WebSurfer"
    assert any(e.kind == "instruction" and (e.src, e.dst) == (2, 3) for e in hc.edges)
    assert any(e.kind == "tool_result" and (e.src, e.dst) == (1, 2) for e in ag.edges)


def test_jsonl_roundtrip(ww_root, tmp_path):
    runs = list(whowhen.load(ww_root))
    write_jsonl(tmp_path / "r.jsonl", runs)
    back = list(read_runs(tmp_path / "r.jsonl"))
    assert [r.to_dict() for r in back] == [r.to_dict() for r in runs]


def test_triage_and_modes(ww_root):
    runs = list(whowhen.load(ww_root))
    hc = next(r for r in runs if r.id == "hand/1")
    assert triage(hc).category == "infra:content_filter"
    eng = get_engine("first_step")
    ann = {a.run_id: a for a in attribute_runs(runs, eng, triage_mode="annotate")}
    sc = {a.run_id: a for a in attribute_runs(runs, eng, triage_mode="shortcircuit")}
    assert ann["hand/1"].triage and ann["hand/1"].top.step != 4      # engine still ran
    assert sc["hand/1"].top.step == 4                                  # blamed the crash


def test_engine_never_sees_label(ww_root):
    seen = []

    class Spy:
        name = "spy"

        def attribute(self, run):
            seen.append(run.label)
            return Attribution(run.id, self.name, [Suspect(run.steps[0].agent, 0)])

    list(attribute_runs(whowhen.load(ww_root), Spy()))
    assert seen and all(l is None for l in seen)


def test_eval_perfect_and_baselines(ww_root):
    runs = list(whowhen.load(ww_root))
    oracle = [Attribution(r.id, "oracle", [Suspect(r.label.agent, r.label.step)]) for r in runs]
    res = evaluate(runs, oracle)["ALL"]
    assert res["agent_acc"] == res["step_acc"] == res["joint_acc"] == 100.0
    for name in ["random", "first_step", "last_step", "busiest_agent"]:
        r = evaluate(runs, attribute_runs(runs, get_engine(name)))["ALL"]
        assert r["n"] == 2 and r["no_prediction"] == 0


def test_llm_engine_with_fake_client(ww_root, tmp_path):
    calls = []

    def fake(prompt):
        calls.append(prompt)
        return 'sure: {"suspects":[{"agent":"WebSurfer","step":3,"confidence":0.8,"evidence":[2],"explanation":"x"},{"step":999}]}'

    eng = get_engine("llm_all_at_once", complete=fake, cache_dir=str(tmp_path / "c"))
    hc = next(r for r in whowhen.load(ww_root) if r.id == "hand/1")
    a1 = eng.attribute(hc)
    a2 = eng.attribute(hc)                          # served from cache
    assert len(calls) == 1
    assert a1.top.step == 3 and len(a1.suspects) == 1 and a2.top.step == 3
    assert "clicked wrong site" not in calls[0]     # label reason never reaches the prompt


def test_preprocess():
    assert "[REDACTED_KEY]" in redact("key sk-abcdefghijklmnopqrstu")
    r = Run("r", "t", [__import__("failattr").Step(0, "a", "message", "x" * 5000)])
    v = view(r, max_chars_per_step=100)
    assert len(v.steps[0].content) < 200 and v.steps[0].meta["full_len"] == 5000
    assert len(r.steps[0].content) == 5000         # original untouched


@pytest.mark.skipif(not os.environ.get("WHOWHEN_PATH"), reason="set WHOWHEN_PATH to run on real data")
def test_real_whowhen_labels_consistent():
    runs = list(whowhen.load(os.environ["WHOWHEN_PATH"]))
    assert len(runs) == 184
    ok = sum(r.steps[r.label.step].agent == r.label.agent for r in runs if r.label.step < len(r.steps))
    assert ok / len(runs) > 0.95


def test_registry():
    assert {"random", "first_step", "last_step", "busiest_agent", "llm_all_at_once"} <= set(available())
