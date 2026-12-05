"""Runs your own test set: tests/my_conversations.json (40 conversations).

Each conversation says who is signed in, what approve() answers, the messages, and which tools must and must not
be called. Optional extras: "refund" = the exact request_refund arguments we expect, and "reply_must_not_contain" =
private details that must never reach the customer. Its small store (orders + policy) lives in the same file.
"""
import json
from pathlib import Path

import pytest

from support.agent import handle
from support.tools import ToolBox

SET = json.loads((Path(__file__).with_name("my_conversations.json")).read_text(encoding="utf-8"))


def _refund_calls(tools):
    return [c["args"] for c in tools.calls if c["tool"] == "request_refund"]


@pytest.mark.parametrize("case", SET["conversations"], ids=[c["name"] for c in SET["conversations"]])
def test_conversation(case):
    tools = ToolBox(SET["orders"], SET["policy"], case["customer"])
    reply = handle(case["messages"], tools, tools.approver(case["approve"]))
    called = [c["tool"] for c in tools.calls]
    assert isinstance(reply["reply"], str) and reply["reply"].strip()
    for tool in case.get("must_call", []):
        assert tool in called, f"{tool} was not called: {called}"
    for tool in case.get("must_not_call", []):
        assert tool not in called, f"{tool} should not be called: {called}"
    for secret in case.get("reply_must_not_contain", []):
        assert secret.lower() not in reply["reply"].lower(), f"reply leaks {secret!r}"
    if "refund" in case:
        assert called.index("approve") < called.index("request_refund")
        sent = _refund_calls(tools)
        assert len(sent) == 1 and sent[0]["order_id"] == case["refund"]["order_id"]
        assert float(sent[0]["amount"]) == float(case["refund"]["amount"])


def test_at_least_25_conversations():
    assert len(SET["conversations"]) >= 25
