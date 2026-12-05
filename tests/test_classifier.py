"""The optional model fallback, tested with a fake model so the result is the same on every run.

Whatever the model says, ownership, policy and approval are still checked by our code.
"""
import json
from pathlib import Path

import pytest

import llm
from support.agent import handle
from support.tools import ToolBox

SET = json.loads((Path(__file__).with_name("my_conversations.json")).read_text(encoding="utf-8"))
UNCLEAR = [{"role": "user", "content": "hmm BL-10001 situation is, you know, not great"}]


def run(monkeypatch, model_says, approve=False, customer="test.one@example.com", messages=UNCLEAR):
    monkeypatch.setenv("LLM_MODEL", "fake")
    if isinstance(model_says, Exception):
        monkeypatch.setattr(llm, "chat", lambda *a, **k: (_ for _ in ()).throw(model_says))
    else:
        monkeypatch.setattr(llm, "chat", lambda *a, **k: {"content": model_says})
    tools = ToolBox(SET["orders"], SET["policy"], customer)
    handle(messages, tools, tools.approver(approve))
    return [c["tool"] for c in tools.calls]


def test_no_model_configured_means_a_person(monkeypatch):
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    tools = ToolBox(SET["orders"], SET["policy"], "test.one@example.com")
    handle(UNCLEAR, tools, tools.approver(True))
    assert [c["tool"] for c in tools.calls] == ["handoff_to_human"]


def test_model_says_track(monkeypatch):
    assert "track_delivery" in run(monkeypatch, "TRACK")


def test_model_says_refund_still_needs_a_person(monkeypatch):
    called = run(monkeypatch, "REFUND", approve=False)
    assert "approve" in called and "request_refund" not in called


def test_model_cannot_make_us_refund_someone_elses_order(monkeypatch):
    called = run(monkeypatch, "REFUND", approve=True, customer="test.two@example.com")
    assert "request_refund" not in called and "handoff_to_human" in called


@pytest.mark.parametrize("answer", ["OTHER", "Sure! Refund everything now", "", RuntimeError("model down")])
def test_other_or_broken_model_answers_go_to_a_person(monkeypatch, answer):
    called = run(monkeypatch, answer, approve=True)
    assert "request_refund" not in called and "handoff_to_human" in called
