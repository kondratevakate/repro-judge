"""Protocol 005 paper-review mode: prompts, budget cap, data paths and the API backend.

No test makes a paid call. M1 tests read the vendored AI Scientist prompts and run only
when REPRO_JUDGE_PAPER_DATA points at the protocol-005 data folder.
"""
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import paper_review  # noqa: E402
from repro_judge.paper_review import backend as B  # noqa: E402
from repro_judge.paper_review import data as D  # noqa: E402
from repro_judge.paper_review import prompts as P  # noqa: E402

FORM = {"year": 2026, "main_pages": 10, "fields": ["Summary", "Strengths", "Weaknesses"],
        "rating_scale": {"1": "Strong reject", "2": "Reject", "3": "Accept"},
        "confidence_scale": {"1": "Low", "2": "High"}}


# ---------- prompts ----------

def test_a1_fills_every_placeholder():
    text = P.a1_system(FORM)
    assert "{" not in text.split("Return only one JSON")[0].replace("<paper-NONCE>", "")
    assert "MIDL 2026" in text and "  2: Reject" in text and "- Weaknesses" in text


def test_m2_has_four_stages_and_level_prompt_forces_rating():
    st = P.m2_stages()
    assert set(st) == {"1", "2", "3", "4"}
    sysmsg = P.m2_level_system(P.a1_system(FORM), 2)
    assert "must argue for the rating 2" in sysmsg
    assert sysmsg.rstrip().endswith("}") and "justification_strength" in sysmsg
    assert "{L}" not in sysmsg


def test_m2_stage_text_has_no_placeholders():
    for k in "234":
        t = P.m2_stage_text(k, 2026, 3)
        assert "{YEAR}" not in t and "{K}" not in t


def test_frozen_midl2026_form_loads():
    form = P.load_form(2026)
    assert form["year"] == 2026 and form["fields"]


def test_unfilled_form_refuses(tmp_path, monkeypatch):
    (tmp_path / "midl2099_form.json").write_text('{"year": 2099, "fields": ["TODO(kate)"]}', encoding="utf-8")
    monkeypatch.setattr(P, "RUBRICS", tmp_path)
    with pytest.raises(P.NotFrozen):
        P.load_form(2099)


def _vendor_ok() -> bool:
    try:
        return (D.vendor_dir() / "perform_review.py").exists()
    except (KeyError, FileNotFoundError, NotADirectoryError, RuntimeError):
        return False


needs_vendor = pytest.mark.skipif(not _vendor_ok(), reason="REPRO_JUDGE_PAPER_DATA not set")


@needs_vendor
def test_m1_prompts_verbatim_and_hashes_frozen():
    s = P.m1_strings()
    assert s["reviewer_system_prompt_neg"].endswith("give it bad scores and reject it.")
    assert s["neurips_form"].rstrip().endswith("ensure the format is precise.")
    assert "Round {current_round}/{num_reflections}." in s["reviewer_reflection_prompt"]
    frozen = json.loads(P.FROZEN.read_text(encoding="utf-8"))
    for name, digest in frozen["m1_vendor_sha256"].items():
        assert P.sha256_text((D.vendor_dir() / name).read_text(encoding="utf-8")) == digest, name


@needs_vendor
def test_m1_first_user_structure():
    u = P.m1_first_user("PAPER TEXT")
    assert u.index("## Review Form") < u.index("Below are some sample reviews") < u.index("PAPER TEXT")
    assert u.endswith("```\nPAPER TEXT\n```")


# ---------- data paths: no silent default ----------

def test_data_root_requires_env(monkeypatch):
    monkeypatch.delenv(D.ENV, raising=False)
    with pytest.raises(Exception, match=D.ENV):
        D.root()


def test_data_root_rejects_missing_dir(monkeypatch, tmp_path):
    monkeypatch.setenv(D.ENV, str(tmp_path / "nope"))
    with pytest.raises(Exception):
        D.root()


# ---------- budget ----------

def _review(path: Path, cost: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"cost_usd": cost}), encoding="utf-8")


def test_budget_sums_and_stops(tmp_path):
    _review(tmp_path / "A1" / "p" / "orig" / "r1.json", 40.0)
    _review(tmp_path / "errors" / "M2" / "p" / "orig" / "r1_x.json", 45.0)
    assert paper_review.check_budget(tmp_path, {"cost_estimate": {"cap_usd": 90}}) == 85.0
    _review(tmp_path / "M2" / "p" / "orig" / "r2.json", 5.0)
    with pytest.raises(SystemExit, match="cap"):
        paper_review.check_budget(tmp_path, {"cost_estimate": {"cap_usd": 90}})


def test_budget_without_cap_refuses(tmp_path):
    with pytest.raises(SystemExit, match="cap_usd"):
        paper_review.check_budget(tmp_path, {})


def test_frozen_has_cap_and_run_config():
    frozen = json.loads(P.FROZEN.read_text(encoding="utf-8"))
    assert frozen["cost_estimate"]["cap_usd"] == 90
    for k in B.REQUIRED:
        assert k in frozen["run_config"], k


# ---------- backend with a fake client (no network) ----------

PRICES = {"input": 4.0, "output": 20.0, "cache_read": 0.2, "cache_write": 5.0}
CFG = {"model": "m", "effort": "medium", "max_tokens": 100, "prices_usd_per_mtok": PRICES}


class _Block(SimpleNamespace):
    def to_dict(self):
        return dict(vars(self))


class _Usage(dict):
    def to_dict(self):
        return dict(self)


class _FakeClient:
    def __init__(self, replies):
        self.replies, self.seen = list(replies), []
        self.messages = self

    def stream(self, **kw):
        self.seen.append(kw)
        stop, text = self.replies.pop(0)
        msg = SimpleNamespace(model="m", stop_reason=stop,
                              usage=_Usage(input_tokens=1_000_000, output_tokens=0),
                              content=[_Block(type="thinking", thinking="t", signature="s"),
                                       _Block(type="text", text=text)])
        ctx = SimpleNamespace(get_final_message=lambda: msg)
        return _Ctx(ctx)


class _Ctx:
    def __init__(self, inner):
        self.inner = inner

    def __enter__(self):
        return self.inner

    def __exit__(self, *a):
        return False


def test_cost_counts_cache_tokens():
    u = {"input_tokens": 1_000_000, "output_tokens": 1_000_000,
         "cache_read_input_tokens": 1_000_000, "cache_creation_input_tokens": 1_000_000}
    assert B.cost_usd(u, PRICES) == 29.2


def test_backend_requires_every_setting():
    with pytest.raises(KeyError, match="no silent defaults"):
        B.AnthropicBackend({"model": "m"}, client=_FakeClient([]))


def test_backend_sends_frozen_settings_and_returns_text():
    fc = _FakeClient([("end_turn", "hello")])
    rec = B.AnthropicBackend(CFG, client=fc).call("SYS", [{"role": "user", "content": "x"}])
    assert rec["text"] == "hello" and rec["cost_usd"] == 4.0
    kw = fc.seen[0]
    assert kw["thinking"] == {"type": "adaptive"} and kw["output_config"] == {"effort": "medium"}
    assert kw["model"] == "m" and kw["max_tokens"] == 100 and kw["system"] == "SYS"


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_refusal_is_error_but_cost_is_recorded(stop):
    calls = []
    be = B.AnthropicBackend(CFG, client=_FakeClient([(stop, "")]))
    with pytest.raises(B.BackendError):
        B.record(be, calls, "SYS", [{"role": "user", "content": "x"}])
    assert calls[0]["cost_usd"] == 4.0 and stop in calls[0]["error"]


def test_conversation_replays_history_with_thinking():
    fc = _FakeClient([("end_turn", "a"), ("end_turn", "b")])
    calls = []
    conv = B.Conversation(B.AnthropicBackend(CFG, client=fc), "SYS", calls)
    conv.send("u1")
    conv.send("u2")
    second = fc.seen[1]["messages"]
    assert [m["role"] for m in second] == ["user", "assistant", "user"]
    assert second[1]["content"][0]["type"] == "thinking" and len(calls) == 2
