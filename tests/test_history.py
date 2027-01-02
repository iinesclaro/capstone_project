""" Rolling summarisation. The Claude API is scripted, as in test_llm.py. """

import json
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from anthropic.types import Message, TextBlock, ThinkingBlock, ToolUseBlock, Usage

from capstone_project import config, history, llm

TEXT = TextBlock(type="text", text="Done.")
THOUGHT = ThinkingBlock(type="thinking", thinking="hm", signature="sig")
CALL = ToolUseBlock(type="tool_use", id="c1", name="list_trips", input={})


def message(id, *content, stop="end_turn"):
    return Message(id=id, content=list(content), model="m", role="assistant", stop_reason=stop,
                   type="message", usage=Usage(input_tokens=1, output_tokens=1))


def summary(text="Lisbon, trip 1.", stop="end_turn"):
    return message("s", TextBlock(type="text", text=text), stop=stop)


def claude(*replies):
    answers, requests = list(replies), []

    def create(**request):
        requests.append(request)
        reply = answers.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    return llm.ClaudeModel(client, "m", []), requests


@pytest.fixture(autouse=True)
def small_limits(monkeypatch):
    monkeypatch.setattr(config, "SUMMARY_AFTER_TURNS", 2)
    monkeypatch.setattr(config, "SUMMARY_KEEP_TURNS", 1)


def talk(model, previous_id, *texts):
    for text in texts:
        previous_id = model.send_text(text, previous_id, "sys").id
    return previous_id


def answers(*ids):
    return [message(i, THOUGHT, TEXT) for i in ids]


def said(request):
    return json.dumps(request["messages"], default=llm._plain)


def test_a_short_conversation_is_sent_whole(spans):
    model, requests = claude(*answers("1", "2", "3"))
    talk(model, None, "one", "two", "three")

    assert len(requests) == 3
    assert [s for s in spans() if s.name == "summarise_history"] == []


def test_older_turns_become_a_summary_and_the_latest_stays(spans):
    model, requests = claude(*answers("1", "2", "3"), summary(), *answers("4"))
    talk(model, None, "one", "two", "three", "four")

    assert "one" in requests[3]["messages"][0]["content"]  # the summariser read the older turns
    assert "three" not in requests[3]["messages"][0]["content"]
    sent = requests[4]["messages"]
    assert [m["role"] for m in sent] == ["user", "assistant", "user"]
    assert "Lisbon, trip 1." in sent[0]["content"][0]["text"]
    assert sent[0]["content"][1]["text"] == "three"
    assert '"one"' not in said(requests[4]) and "thinking" not in said(requests[4])
    assert [s.name for s in spans()].count("summarise_history") == 1


def test_the_next_summary_includes_the_previous_one():
    model, requests = claude(*answers("1", "2", "3"), summary("FIRST"), *answers("4", "5"),
                             summary("SECOND"), *answers("6"))
    talk(model, None, "one", "two", "three", "four", "five", "six")

    assert "FIRST" in requests[6]["messages"][0]["content"]
    assert "SECOND" in said(requests[7]) and "FIRST" not in said(requests[7])


def test_a_tool_round_is_never_split():
    model, requests = claude(message("1", CALL, stop="tool_use"), *answers("2", "3", "4"),
                             summary(), *answers("5"))
    first = model.send_text("one", None, "sys")
    model.send_results([llm.ToolResult(first.calls[0], {"trips": []})], "1", "sys")
    talk(model, "2", "two", "three", "four")

    sent = requests[-1]["messages"]
    assert "tool_result" not in said(requests[-1]) and "tool_use" not in said(requests[-1])
    assert sent[0]["content"][-1]["text"] == "three"


def test_nothing_is_summarised_while_a_call_has_no_result():
    model, requests = claude(*answers("1", "2"), message("3", CALL, stop="tool_use"),
                             *answers("4"))
    talk(model, None, "one", "two", "three", "four")

    assert len(requests) == 4 and "one" in said(requests[3])


@pytest.mark.parametrize("bad", [
    summary(stop="max_tokens"),
    summary(text=""),
    anthropic.APIConnectionError(request=httpx2.Request("POST", "https://example.test")),
])
def test_the_full_history_stays_when_the_summary_fails(bad):
    model, requests = claude(*answers("1", "2", "3"), bad, *answers("4"))
    talk(model, None, "one", "two", "three", "four")

    assert "one" in said(requests[4]) and "conversation_summary" not in said(requests[4])


def test_long_turns_are_summarised_sooner(monkeypatch):
    monkeypatch.setattr(config, "SUMMARY_AFTER_TURNS", 100)
    monkeypatch.setattr(config, "SUMMARY_AFTER_CHARS", 500)
    monkeypatch.setattr(config, "SUMMARY_MIN_TURNS", 1)
    turn = [{"role": "user", "content": [{"type": "text", "text": "x" * 400}]},
            {"role": "assistant", "content": [{"type": "text", "text": "ok"}]}]

    assert history.cut_point(turn) is None  # the latest turn is never summarised
    assert history.cut_point(turn * 2) == 2


def test_a_summarised_conversation_survives_a_restart():
    model, _ = claude(*answers("1", "2", "3"), summary(), *answers("4"))
    last = talk(model, None, "one", "two", "three", "four")

    again, requests = claude(*answers("5"))
    again.restore(last, json.loads(json.dumps(model.export(last))))
    talk(again, last, "five")

    assert "Lisbon, trip 1." in said(requests[0])


def test_a_finished_tool_round_in_the_kept_turns_stays_paired_without_thinking():
    model, requests = claude(*answers("1", "2"), message("3", THOUGHT, CALL, stop="tool_use"),
                             *answers("4"), summary(), *answers("5"))
    talk(model, None, "one", "two")
    third = model.send_text("three", "2", "sys")
    model.send_results([llm.ToolResult(third.calls[0], {"trips": []})], "3", "sys")
    talk(model, "4", "four")

    _, assistant, result, _, _ = requests[-1]["messages"]
    assert [history._as_dict(b)["type"] for b in assistant["content"]] == ["tool_use"]
    assert result["content"][0]["tool_use_id"] == "c1"
    assert "thinking" not in said(requests[-1])


def test_a_tool_round_after_a_summary_sends_its_thinking_back_unchanged():
    model, requests = claude(*answers("1", "2", "3"), summary(),
                             message("4", THOUGHT, CALL, stop="tool_use"), *answers("5"))
    last = talk(model, None, "one", "two", "three")
    fourth = model.send_text("four", last, "sys")
    model.send_results([llm.ToolResult(fourth.calls[0], {"trips": []})], "4", "sys")

    before, after = requests[-2]["messages"], requests[-1]["messages"]
    assert after[:len(before)] == before  # only added to, never rewritten
    assert after[len(before)]["content"] == [THOUGHT, CALL]
