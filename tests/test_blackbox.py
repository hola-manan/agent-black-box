"""Black Box: decision checks, engine behaviour with a fake model, report, CLI selection."""
import hashlib
import json
import os
import re
from dataclasses import replace
from types import SimpleNamespace

import pytest

from failattr.blackbox_command import select_runs
from failattr.config import BlackboxConfig, load_dotenv
from failattr.decisions import Decision, check_decisions
from failattr.engines import get_engine
from failattr.engines.blackbox import Completion, estimate_cost
from failattr.engines.blackbox_fix import FIX_PROMPT
from failattr.engines.blackbox_prompt import build_user_message, trace_text
from failattr.loaders import whowhen
from failattr.pipeline import attribute_runs
from failattr.report import build_report

FAKE_CONFIG = BlackboxConfig(provider="anthropic", model="test-model", effort="high", use_fallbacks=False,
                             cache_dir="unused", has_credentials=False)


def decision(id, step, agent, kind="act", explicit=True, quote="", alternatives=(), based_on=()):
    return {"id": id, "step": step, "agent": agent, "kind": kind, "explicit": explicit, "chosen": f"choice {id}",
            "alternatives": list(alternatives), "quote": quote, "based_on": list(based_on), "notes": ""}


GOOD_RESPONSE = {
    "decisions": [
        decision("d1.1", 1, "Orchestrator", "plan", quote="plan: search", based_on=["s0"]),
        decision("d3.1", 3, "WebSurfer", "act", quote="clicked an unrelated page", based_on=["d1.1"]),
        decision("d3.2", 3, "WebSurfer", "assume", explicit=False, quote="clicked the right page",
                 alternatives=["go back"]),                                   # not verbatim -> rejected
    ],
    "verdict": {"culprit": "d3.1",
                "ranked": [{"decision": "d1.1", "confidence": 0.3, "why": "vague plan"},
                           {"decision": "d3.1", "confidence": 0.8, "why": "wrong page"}],
                "summary": "WebSurfer opened the wrong page."},
}


GOOD_FIX = {"fix_in": "model", "why": "It had the page and still clicked away.", "change": "Add a check."}


class FakeModel:
    """Answers the verdict call with `response` and the where-to-fix call with `fix`."""

    def __init__(self, response, stop_reason="end_turn", fix=GOOD_FIX):
        self.text = response if isinstance(response, str) else json.dumps(response)
        self.fix_text = fix if isinstance(fix, str) else json.dumps(fix)
        self.stop_reason = stop_reason
        self.prompts = []       # verdict calls
        self.fix_prompts = []   # where-to-fix calls

    def __call__(self, system, user, schema):
        if system == FIX_PROMPT:
            self.fix_prompts.append(user)
            return Completion(text=self.fix_text, stop_reason="end_turn", model="test-model",
                              usage={"input_tokens": 500, "output_tokens": 50})
        self.prompts.append(user)
        return Completion(text=self.text, stop_reason=self.stop_reason, model="test-model",
                          usage={"input_tokens": 1000, "output_tokens": 200})


@pytest.fixture
def hand_run(ww_root):
    return next(r for r in whowhen.load(ww_root) if r.id == "hand/1")


def make_engine(tmp_path, model, config=FAKE_CONFIG):
    return get_engine("blackbox", complete=model, config=config, cache_dir=str(tmp_path / "cache"))


# ---- decision checks ----------------------------------------------------------

def test_checks_keep_valid_and_explain_rejections(hand_run):
    decisions = [
        Decision.from_dict(decision("d1.1", 1, "Orchestrator", "plan", quote="plan: search")),
        Decision.from_dict(decision("d3.1", 3, "Orchestrator", quote="clicked")),                  # wrong agent
        Decision.from_dict(decision("d0.1", 0, "human", quote="find a dojo")),                     # human step
        Decision.from_dict(decision("d3.2", 3, "WebSurfer", "accept", explicit=False, quote="clicked")),  # no alternatives
        Decision.from_dict(decision("d2.1", 2, "Orchestrator", "delegate", quote="search", based_on=["d3.1"])),  # forward ref
        Decision.from_dict(decision("d4.1", 3, "WebSurfer", quote="clicked")),                     # id/step mismatch
        Decision.from_dict(decision("d9.1", 9, "WebSurfer", quote="x")),                           # step out of range
    ]
    result = check_decisions(hand_run, decisions)
    assert [d.id for d in result.kept] == ["d1.1"]
    assert result.kept[0].quote_start == 0
    reasons = {d.id: " ".join(p) for d, p in result.rejected}
    assert "belongs to 'WebSurfer'" in reasons["d3.1"]
    assert "human or a tool" in reasons["d0.1"]
    assert "without alternatives" in reasons["d3.2"]
    assert "not an earlier decision" in reasons["d2.1"]
    assert "must be d3.<n>" in reasons["d4.1"]
    assert "not in the run" in reasons["d9.1"]


def test_checks_use_trace_order_and_keep_dependents_of_rejected_decisions(hand_run):
    decisions = [
        Decision.from_dict(decision("d3.1", 3, "WebSurfer", quote="clicked", based_on=["d1.1"])),   # listed first
        Decision.from_dict(decision("d1.1", 1, "Orchestrator", "plan", quote="plan:  search")),     # bad quote
        Decision.from_dict(decision("d3.2", 3, "WebSurfer", quote="unrelated", based_on=["s3"])),   # same-step ref
        Decision.from_dict(decision("d3.1", 3, "WebSurfer", quote="page")),                         # duplicate id
        Decision.from_dict(decision("d2.0", 2, "Orchestrator", "delegate", quote="search")),        # n must be >= 1
    ]
    result = check_decisions(hand_run, decisions)
    assert [d.id for d in result.kept] == ["d3.1"]          # survives although d1.1 was rejected
    reasons = {d.id + (" dup" if "duplicate" in " ".join(p) else ""): " ".join(p) for d, p in result.rejected}
    assert "not verbatim" in reasons["d1.1"]
    assert "not an earlier step" in reasons["d3.2"]
    assert "duplicate id" in reasons["d3.1 dup"]
    assert "n from 1" in reasons["d2.0"]


# ---- engine ------------------------------------------------------------------------

def test_engine_keeps_verified_decisions_and_puts_culprit_first(tmp_path, hand_run):
    model = FakeModel(GOOD_RESPONSE)
    att = make_engine(tmp_path, model).attribute(hand_run)
    assert att.top.step == 3 and att.top.agent == "WebSurfer"
    assert [s.step for s in att.suspects] == [3, 1]
    assert [d["id"] for d in att.meta["decisions"]] == ["d1.1", "d3.1"]
    assert att.meta["rejected"][0]["id"] == "d3.2"
    assert att.meta["verdict"]["culprit"] == "d3.1" and not att.meta["verdict"]["culprit_fallback"]


def test_engine_caches_and_never_sees_the_label(tmp_path, ww_root):
    model = FakeModel(GOOD_RESPONSE)
    engine = make_engine(tmp_path, model)
    runs = [r for r in whowhen.load(ww_root) if r.id == "hand/1"]
    list(attribute_runs(runs, engine))
    list(attribute_runs(runs, engine))
    assert len(model.prompts) == 1                       # second pass served from the cache
    assert "clicked wrong site" not in model.prompts[0]  # label reason never reaches the model
    assert "Expected answer: Renzo" in model.prompts[0]  # the failure signal does


def test_culprit_falls_back_when_model_picks_a_rejected_decision(tmp_path, hand_run):
    response = json.loads(json.dumps(GOOD_RESPONSE))
    response["verdict"]["culprit"] = "d3.2"
    att = make_engine(tmp_path, FakeModel(response)).attribute(hand_run)
    assert att.meta["verdict"]["culprit_fallback"] is True
    assert att.meta["verdict"]["culprit"] == "d1.1"      # highest-ranked kept decision
    assert att.top.step == 1


@pytest.mark.parametrize("text,stop_reason,message", [
    ("{}", "refusal", "declined"),
    ('{"decisions": [', "max_tokens", "token limit"),
    ("not json", "end_turn", "not valid JSON"),
    ('{"decisions": []}', "end_turn", "missing"),
])
def test_unusable_responses_are_paid_once_per_command_and_never_cached(tmp_path, hand_run, text, stop_reason, message):
    model = FakeModel(text, stop_reason)
    engine = make_engine(tmp_path, model)
    att = engine.attribute(hand_run)
    assert att.suspects == [] and message in att.meta["error"]
    assert att.meta["usage"]["output_tokens"] == 200      # failed calls still count toward cost
    engine.attribute(hand_run)
    assert len(model.prompts) == 1                        # same command: not paid for twice
    make_engine(tmp_path, model).attribute(hand_run)
    assert len(model.prompts) == 2                        # next command: retried, nothing was cached


def test_api_errors_are_recorded_per_run_and_the_batch_continues(tmp_path, ww_root):
    def broken(system, user, schema):
        raise ConnectionError("network down")
    engine = make_engine(tmp_path, broken)
    runs = list(whowhen.load(ww_root))
    errors = engine.prefetch(runs, workers=2)
    assert sorted(run_id for run_id, _ in errors) == ["algorithm/1", "hand/1"]
    atts = list(attribute_runs(runs, engine))
    assert len(atts) == 2 and all("ConnectionError" in a.meta["error"] for a in atts)


def test_prefetch_results_are_reused_by_the_pipeline(tmp_path, ww_root):
    from failattr.preprocess import NO_TRUNCATION, view
    model = FakeModel(GOOD_RESPONSE)
    runs = [r for r in whowhen.load(ww_root) if r.id == "hand/1"]
    make_engine(tmp_path, model).prefetch([view(r, NO_TRUNCATION) for r in runs])
    fresh = make_engine(tmp_path, model)                 # new engine: must read the disk cache
    atts = list(attribute_runs(runs, fresh, max_chars_per_step=NO_TRUNCATION))
    assert len(model.prompts) == 1 and atts[0].top.step == 3


# ---- where to fix ---------------------------------------------------------------------

def test_fix_is_added_after_the_verdict_and_cached(tmp_path, hand_run):
    model = FakeModel(GOOD_RESPONSE)
    att = make_engine(tmp_path, model).attribute(hand_run)
    assert att.meta["fix"] == GOOD_FIX
    assert att.meta["usage"] == {"input_tokens": 1500, "output_tokens": 250}   # both calls count
    assert len(model.prompts) == 1 and len(model.fix_prompts) == 1
    assert '"id": "d3.1"' in model.fix_prompts[0] and "wrong page" in model.fix_prompts[0]
    assert model.fix_prompts[0].startswith(trace_text(hand_run))
    make_engine(tmp_path, model).attribute(hand_run)
    assert len(model.prompts) == 1 and len(model.fix_prompts) == 1          # both served from disk


@pytest.mark.parametrize("fix", ["not json", {"fix_in": "hardware", "why": "", "change": ""}])
def test_a_failed_fix_keeps_the_verdict_and_is_not_cached(tmp_path, hand_run, fix):
    model = FakeModel(GOOD_RESPONSE, fix=fix)
    att = make_engine(tmp_path, model).attribute(hand_run)
    assert att.top.step == 3 and "fix" not in att.meta and "where-to-fix" in att.meta["fix_error"]
    make_engine(tmp_path, model).attribute(hand_run)
    assert len(model.fix_prompts) == 2                                      # retried by the next command


def test_no_fix_without_a_verified_culprit_or_when_turned_off(tmp_path, hand_run):
    response = json.loads(json.dumps(GOOD_RESPONSE))
    response["decisions"] = [response["decisions"][2]]                       # only the rejected one
    response["verdict"] = {"culprit": "d3.2", "ranked": [], "summary": ""}
    model = FakeModel(response)
    assert "fix" not in make_engine(tmp_path, model).attribute(hand_run).meta
    model = FakeModel(GOOD_RESPONSE)
    make_engine(tmp_path / "off", model, replace(FAKE_CONFIG, find_fix=False)).attribute(hand_run)
    assert model.fix_prompts == []


# sha256 of build_user_message(hand/1) at commit 4719858, which produced the published scores.
VERDICT_MESSAGE_SHA256 = "4bddb4c7ffa26933e7dd4e959b8792ffbb73676f4a49c23bb2ac82d6a924a749"


def test_verdict_prompt_is_unchanged_so_cached_verdicts_stay_valid(hand_run):
    assert hashlib.sha256(build_user_message(hand_run).encode()).hexdigest() == VERDICT_MESSAGE_SHA256


def test_prefetch_adds_the_fix_to_a_cached_verdict(tmp_path, hand_run, capsys):
    old = FakeModel(GOOD_RESPONSE)
    make_engine(tmp_path, old, replace(FAKE_CONFIG, find_fix=False)).attribute(hand_run)   # verdict only
    model = FakeModel(GOOD_RESPONSE, fix="not json")
    assert make_engine(tmp_path, model).prefetch([hand_run]) == []
    assert model.prompts == [] and len(model.fix_prompts) == 1                # verdict from disk, one fix call
    assert "ok, where-to-fix failed" in capsys.readouterr().err


def test_a_fix_call_that_raises_keeps_the_verdict(tmp_path, hand_run):
    def network_down_for_fixes(system, user, schema):
        if system == FIX_PROMPT:
            raise ConnectionError("network down")
        return FakeModel(GOOD_RESPONSE)(system, user, schema)
    att = make_engine(tmp_path, network_down_for_fixes).attribute(hand_run)
    assert att.top.step == 3 and "ConnectionError" in att.meta["fix_error"]
    assert att.meta["usage"] == {"input_tokens": 1000, "output_tokens": 200}  # only the verdict was paid


def test_cost_estimate_counts_the_fix_call(hand_run):
    with_fix, without = estimate_cost([hand_run], "test-model"), estimate_cost([hand_run], "test-model", with_fix=False)
    assert with_fix["input_tokens"] > without["input_tokens"] and with_fix["output_tokens"] > without["output_tokens"]


def test_engine_without_credentials_explains_how_to_fix(tmp_path):
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        get_engine("blackbox", config=FAKE_CONFIG, cache_dir=str(tmp_path))


def test_user_message_marks_steps_and_framework(hand_run):
    message = build_user_message(hand_run)
    assert "Magentic-One" in message
    assert '<step id="3" agent="WebSurfer" type="message" role="WebSurfer">' in message


# ---- report ----------------------------------------------------------------------------

def test_report_embeds_data_safely(tmp_path, ww_root):
    runs = list(whowhen.load(ww_root))
    engine = make_engine(tmp_path, FakeModel(GOOD_RESPONSE))
    atts = [engine.attribute(r) for r in runs if r.id == "hand/1"]
    path = build_report(runs, atts, tmp_path / "report.html", scores={"blackbox": {"agent_acc": 100.0, "step_acc": 100.0,
                        "step_top3": 100.0, "step_within3": 100.0}}, cost_usd=0.01)
    html = path.read_text(encoding="utf-8")
    assert html.startswith("<!doctype html>")
    assert html.count("</script>") == 2                   # trace text containing </script> is escaped
    raw = re.search(r'<script id="bb-data" type="application/json">(.*?)</script>', html, re.S).group(1)
    data = json.loads(raw)
    run = data["runs"][0]
    assert run["id"] == "hand/1" and run["match"] == {"agent": True, "step": True}
    assert data["summary"]["decisions"] == 2 and data["summary"]["rejected"] == 1
    assert run["fix"]["fix_in"] == "model" and data["summary"]["fix_counts"] == {"model": 1}


def test_report_shows_redacted_text(tmp_path, ww_root):
    runs = list(whowhen.load(ww_root))
    runs[0].steps[1].content += " contact me at someone@example.com"
    atts = [make_engine(tmp_path, FakeModel(GOOD_RESPONSE)).attribute(runs[0])]
    html = build_report(runs, atts, tmp_path / "r.html").read_text(encoding="utf-8")
    assert "someone@example.com" not in html and "[EMAIL]" in html


def test_report_for_embedding_has_no_doctype(tmp_path, ww_root):
    path = build_report(list(whowhen.load(ww_root)), [], tmp_path / "r.html", standalone=False)
    assert path.read_text(encoding="utf-8").startswith("<title>")


# ---- CLI selection and config -------------------------------------------------------------

def test_select_runs_filters_and_samples_evenly():
    runs = [SimpleNamespace(id=f"algorithm/{i}", outcome="failure", source="whowhen/Algorithm-Generated") for i in range(6)]
    runs += [SimpleNamespace(id=f"hand/{i}", outcome="failure", source="whowhen/Hand-Crafted") for i in range(4)]
    runs.append(SimpleNamespace(id="ok/1", outcome="success", source="whowhen/Hand-Crafted"))
    sample = select_runs(runs, "all", "", 5)
    assert len(sample) == 5 and {r.source for r in sample} == {"whowhen/Algorithm-Generated", "whowhen/Hand-Crafted"}
    assert [r.id for r in select_runs(runs, "hand", "", 0)] == ["hand/0", "hand/1", "hand/2", "hand/3"]
    assert [r.id for r in select_runs(runs, "all", "hand/2, algorithm/5", 0)] == ["algorithm/5", "hand/2"]


def test_dotenv_fills_missing_values_only(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text('BB_TEST_NEW="from-file"\n# comment\nBB_TEST_SET=from-file\n', encoding="utf-8-sig")  # with BOM
    monkeypatch.setenv("BB_TEST_SET", "from-environment")
    monkeypatch.delenv("BB_TEST_NEW", raising=False)
    load_dotenv(env)
    assert os.environ["BB_TEST_NEW"] == "from-file"
    assert os.environ["BB_TEST_SET"] == "from-environment"
