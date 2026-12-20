
"""Conversations that survive a restart: saved after each message, resumed by a new model that
has nothing in memory. The Claude API is scripted, as in test_llm.py."""

from types import SimpleNamespace

from anthropic.types import Message, TextBlock, ToolUseBlock, Usage

from capstone_project import llm
from capstone_project.conversations import Conversations

CALL = ToolUseBlock(type="tool_use", id="c1", name="list_trips", input={})
TEXT = TextBlock(type="text", text="Done.")


def message(id, stop, *content):
    """A reply as the SDK returns it."""
    return Message(id=id, content=list(content), model="m", role="assistant", stop_reason=stop,
                   type="message", usage=Usage(input_tokens=1, output_tokens=1))


def claude(name, *replies):
    """A ClaudeModel called `name`, whose API answers with these replies; requests keeps what it sent."""
    answers, requests = list(replies), []

    def create(**request):
        requests.append(request)
        return answers.pop(0)

    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    return llm.ClaudeModel(client, name, []), requests


def first_run(store, *content, stop="end_turn", name="m"):
    """A model that answers once, and its conversation saved as the interface saves it."""
    model, _ = claude(name, message("m1", stop, *content))
    reply = model.send_text("Hello.", None, "Today is x.")
    shown = [{"role": "user", "content": "Hello.", "tools": []}]
    Conversations(store, "u1").save(model, "c1", reply.id, shown, [])
    return model


def test_a_conversation_is_carried_on_by_a_new_model(store):
    first_run(store, TEXT)

    second, requests = claude("m", message("m2", "end_turn", TEXT))  # a new process: no memory
    resumed = Conversations(store, "u1").resume(second)

    assert resumed["id"] == "c1" and resumed["previous_id"] == "m1"
    assert resumed["messages"][0]["content"] == "Hello."
    second.send_text("Next.", resumed["previous_id"], "Today is x.")
    sent = requests[0]["messages"]
    assert [m["role"] for m in sent] == ["user", "assistant", "user"]
    assert sent[1]["content"] == [{"type": "text", "text": "Done."}]  # plain dicts, no None fields
    assert sent[2]["content"][-1] == {"type": "text", "text": "Next."}


def test_a_call_still_without_a_result_is_answered_after_the_restart(store):
    first_run(store, CALL, stop="tool_use")

    second, requests = claude("m", message("m2", "end_turn", TEXT))
    resumed = Conversations(store, "u1").resume(second)
    second.send_text("Next.", resumed["previous_id"], "Today is x.")

    not_run = requests[0]["messages"][-1]["content"][0]
    assert (not_run["tool_use_id"], not_run["is_error"]) == ("c1", True)


def test_a_conversation_of_another_model_is_not_resumed(store):
    first_run(store, TEXT, name="m")

    other, _ = claude("other")

    assert Conversations(store, "u1").resume(other) is None


def test_a_user_never_resumes_another_users_conversation(store):
    first_run(store, TEXT)

    again, _ = claude("m")

    assert Conversations(store, "u2").resume(again) is None


def test_a_new_empty_conversation_is_the_one_resumed(store):
    model = first_run(store, TEXT)
    Conversations(store, "u1").save(model, "c2", None, [], [])  # /clear, or "New conversation"

    resumed = Conversations(store, "u1").resume(claude("m")[0])

    assert resumed["id"] == "c2" and resumed["previous_id"] is None and resumed["messages"] == []


def test_a_model_whose_server_keeps_the_conversation_needs_only_the_id(store, script):
    Conversations(store, "u1").save(script(), "c1", "abc", [], [])  # not a ClaudeModel

    resumed = Conversations(store, "u1").resume(script())

    assert resumed["previous_id"] == "abc"


def test_a_claude_conversation_without_its_saved_state_is_not_resumed(store):
    Conversations(store, "u1").save(script_like(), "c1", "m1", [], [])  # an id, but no state saved

    assert Conversations(store, "u1").resume(claude("m")[0]) is None


def script_like():
    return SimpleNamespace(model="m")  # has no state to export, as a scripted model


def test_only_the_newest_conversations_are_kept(store):
    conversations = Conversations(store, "u1", keep=2)
    model = claude("m")[0]
    for name in ("c1", "c2", "c3"):
        conversations.save(model, name, None, [], [])

    kept = {r["conversation_id"] for r in store.find("conversations")}

    assert kept == {"c2", "c3"}
