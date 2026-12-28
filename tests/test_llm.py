""" ClaudeModel keeps the conversation the Messages API does not: these tests read the requests
it sends. """

from types import SimpleNamespace

import pytest
from anthropic.types import Message, TextBlock, ToolUseBlock, Usage, ServerToolUseBlock, WebSearchToolResultBlock

from capstone_project import llm
from capstone_project.llm import ToolResult

CALL = ToolUseBlock(type="tool_use", id="c1", name="list_trips", input={})
TEXT = TextBlock(type="text", text="Done.")


def message(id, stop, *content):
    """A reply as the SDK returns it."""
    usage = Usage(input_tokens=1, output_tokens=1)
    return Message(
        id=id,
        content=list(content),
        model="m",
        role="assistant",
        stop_reason=stop,
        type="message",
        usage=usage,
    )


def claude(*replies):
    """A ClaudeModel whose API answers with these replies; requests keeps what it sent."""
    answers, requests = list(replies), []

    def create(**request):
        requests.append(request)
        return answers.pop(0)

    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    return llm.ClaudeModel(client, "m", []), requests


def test_a_call_left_without_a_result_is_answered_before_the_next_message():
    # The round cap can end a turn on a call: the API wants a result for it before any text.
    model, requests = claude(message("m1", "tool_use", CALL), message("m2", "end_turn", TEXT))
    model.send_text("List them.", None, "Today is x.")

    model.send_text("Next message.", "m1", "Today is x.")

    not_run, text = requests[1]["messages"][-1]["content"]
    assert (not_run["tool_use_id"], not_run["is_error"]) == ("c1", True)
    assert text == {"type": "text", "text": "Next message."}


def test_after_a_refusal_the_call_that_ran_is_not_answered_again():
    model, requests = claude(
        message("m1", "tool_use", CALL), message("m2", "refusal"), message("m3", "end_turn", TEXT)
    )
    first = model.send_text("List my trips.", None, "Today is x.")
    model.send_results([ToolResult(first.calls[0], ["trips"])], "m1", "Today is x.")

    model.send_text("Next message.", "m2", "Today is x.")

    sent = requests[2]["messages"]
    assert [m["role"] for m in sent] == ["user", "assistant", "user", "user"]  # no refusal
    assert sent[3]["content"] == [{"type": "text", "text": "Next message."}]  # no second result


def test_a_result_with_an_error_key_is_sent_as_an_error():
    model, requests = claude(message("m1", "tool_use", CALL), message("m2", "end_turn", TEXT))
    first = model.send_text("List.", None, "x")
    model.send_results([ToolResult(first.calls[0], {"error": "No trip matches."})], "m1", "x")

    block = requests[1]["messages"][-1]["content"][0]
    assert block["is_error"] is True


def test_explain_reraises_a_bug():
    with pytest.raises(ValueError):
        llm.explain(ValueError("bug"))

def test_a_web_search_gets_its_own_tool_span(spans):
    search = ServerToolUseBlock(type="server_tool_use", id="s1", name="web_search",
                                input={"query": "Belem Tower hours"})
    failed = WebSearchToolResultBlock(
        type="web_search_tool_result", tool_use_id="s1",
        content={"type": "web_search_tool_result_error", "error_code": "unavailable"})
    model, _ = claude(message("m1", "end_turn", search, failed, TEXT))

    model.send_text("When is it open?", None, "x")

    assert [s.name for s in spans()].count("web_search") == 1