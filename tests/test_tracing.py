"""Tracing: what lands in the spans. The Langfuse client of conftest.py exports to memory, 
so no test reaches the network. `spans` returns the finished spans recorded so far."""

import json
from types import SimpleNamespace

import pytest

from capstone_project import agent, config, tracing
from capstone_project.llm import Call, Reply


def attr(span, name):
    """An attribute of a span by the end of its key, decoded when the SDK stored it as JSON.
    The SDK's key prefixes are its own business: the tests only care about what the value says."""
    for key, value in (span.attributes or {}).items():
        if key.endswith(name):
            try:
                return json.loads(value)
            except (TypeError, ValueError):
                return value
    return None


def named(recorded, name):
    found = [s for s in recorded() if s.name == name]
    assert len(found) == 1, f"expected one span called {name}, found {len(found)}"
    return found[0]


@pytest.fixture
def content_on(monkeypatch):
    monkeypatch.setattr(config, "TRACE_CONTENT", True)


@pytest.fixture
def content_off(monkeypatch):
    monkeypatch.setattr(config, "TRACE_CONTENT", False)


# agent turn
def test_a_turn_is_an_agent_observation_with_the_conversation_as_its_session(spans):
    with tracing.agent_turn("Plan Lisbon.", "conv-1"):
        pass

    root = named(spans, "travel_planner")
    assert attr(root, "observation.type") == "agent"
    assert attr(root, "session.id") == "conv-1"


def test_the_message_is_left_out_of_the_trace_unless_content_is_on(spans, content_off):
    with tracing.agent_turn("My secret plan.", "c"):
        pass

    assert attr(named(spans, "travel_planner"), "observation.input") is None


def test_the_message_is_in_the_trace_with_content_on(spans, content_on):
    with tracing.agent_turn("My secret plan.", "c"):
        pass

    assert attr(named(spans, "travel_planner"), "observation.input") == "My secret plan."


# end turn
@pytest.mark.parametrize("outcome", ["no_answer", "round_cap"])
def test_a_turn_without_an_answer_is_marked_as_an_error(spans, outcome):
    with tracing.agent_turn("Hi.", "c") as turn:
        tracing.end_turn(turn, outcome, 3, None)

    root = named(spans, "travel_planner")
    assert attr(root, "observation.level") == "ERROR"
    assert attr(root, "observation.status_message") == outcome
    assert attr(root, "metadata.outcome") == outcome
    assert attr(root, "metadata.rounds") == 3


def test_an_answer_is_not_an_error(spans):
    with tracing.agent_turn("Hi.", "c") as turn:
        tracing.end_turn(turn, "answer", 1, "Hello!")

    root = named(spans, "travel_planner")
    assert attr(root, "observation.level") != "ERROR"
    assert attr(root, "observation.status_message") is None
    assert attr(root, "metadata.outcome") == "answer"


def test_a_turn_ended_by_an_exception_is_not_labelled_with_an_outcome_error(spans):
    # outcome None: the exception is recorded by the SDK, end_turn adds no error of its own
    with tracing.agent_turn("Hi.", "c") as turn:
        tracing.end_turn(turn, None, 0, None)

    assert attr(named(spans, "travel_planner"), "observation.status_message") is None


def test_the_reply_is_in_the_trace_only_with_content_on(spans, content_off):
    with tracing.agent_turn("Hi.", "c") as turn:
        tracing.end_turn(turn, "answer", 0, "Secret reply.")

    assert attr(named(spans, "travel_planner"), "observation.output") is None


def test_the_reply_is_in_the_trace_with_content_on(spans, content_on):
    with tracing.agent_turn("Hi.", "c") as turn:
        tracing.end_turn(turn, "answer", 0, "A reply.")

    assert attr(named(spans, "travel_planner"), "observation.output") == "A reply."


# model call and model result
def test_a_model_call_records_the_model_and_the_tokens_billed(spans):
    with tracing.model_call("messages.create", "claude-x", "sent") as generation:
        tracing.model_result(generation, "claude-x-2026", "Hello.", [], 120, 30)

    span = named(spans, "messages.create")
    assert attr(span, "observation.type") == "generation"
    assert attr(span, "observation.model.name") == "claude-x-2026" 
    assert attr(span, "observation.usage_details") == {"input": 120, "output": 30}


def test_what_was_sent_and_written_is_left_out_unless_content_is_on(spans, content_off):
    with tracing.model_call("messages.create", "m", "sent text") as generation:
        tracing.model_result(generation, "m", "written text", [], 1, 1)

    span = named(spans, "messages.create")
    assert attr(span, "observation.input") is None
    assert attr(span, "observation.output") is None


def test_the_output_holds_the_calls_when_the_model_made_any(spans, content_on):
    calls = [{"name": "list_trips"}]
    with tracing.model_call("messages.create", "m", "sent") as generation:
        tracing.model_result(generation, "m", "Let me look.", calls, 1, 1)

    assert attr(named(spans, "messages.create"), "observation.output") == {
        "text": "Let me look.",
        "calls": calls,
    }


def test_the_output_is_the_text_alone_when_there_are_no_calls(spans, content_on):
    with tracing.model_call("messages.create", "m", "sent") as generation:
        tracing.model_result(generation, "m", "Just text.", [], 1, 1)

    assert attr(named(spans, "messages.create"), "observation.output") == "Just text."


# tool_call, tool_result, tool_failed, confirmation
def test_a_tool_call_is_a_tool_observation_with_its_call_id(spans):
    with tracing.tool_call("list_trips", "c1", {}) as span:
        tracing.tool_result(span, {"trips": []})

    tool = named(spans, "list_trips")
    assert attr(tool, "observation.type") == "tool"
    assert attr(tool, "metadata.call_id") == "c1"


def test_tool_arguments_and_results_are_left_out_unless_content_is_on(spans, content_off):
    with tracing.tool_call("get_trip", "c1", {"trip_id": 1}) as span:
        tracing.tool_result(span, {"trip": {"budget": 600}})

    tool = named(spans, "get_trip")
    assert attr(tool, "observation.input") is None
    assert attr(tool, "observation.output") is None


def test_tool_arguments_and_results_are_in_the_trace_with_content_on(spans, content_on):
    with tracing.tool_call("get_trip", "c1", {"trip_id": 1}) as span:
        tracing.tool_result(span, {"trip": {"budget": 600}})

    tool = named(spans, "get_trip")
    assert attr(tool, "observation.input") == {"trip_id": 1}
    assert attr(tool, "observation.output") == {"trip": {"budget": 600}}


def test_a_tool_failure_with_a_name_marks_that_tool_as_an_error(spans):
    with tracing.tool_call("get_trip", "c1", {}):
        tracing.tool_failed("unknown_tool")

    tool = named(spans, "get_trip")
    assert attr(tool, "observation.level") == "ERROR"
    assert attr(tool, "observation.status_message") == "unknown_tool"


def test_a_tool_failure_with_an_exception_records_only_its_type(spans):
    with tracing.tool_call("get_trip", "c1", {}):
        tracing.tool_failed(ValueError("a message that may hold user data"))

    assert attr(named(spans, "get_trip"), "observation.status_message") == "ValueError"


@pytest.mark.parametrize(
    ("approved", "recorded_as"),
    [(True, "approved"), (False, "declined"), (None, "waiting")],
)
def test_the_answer_to_a_question_is_recorded_on_the_tool(spans, approved, recorded_as):
    with tracing.tool_call("delete_trip", "c1", {}):
        tracing.confirmation("Delete the trip?", approved)

    assert attr(named(spans, "delete_trip"), "metadata.confirmation") == recorded_as


def test_the_question_is_left_out_unless_content_is_on(spans, content_off):
    with tracing.tool_call("delete_trip", "c1", {}):
        tracing.confirmation("Delete the trip to Lisbon?", True)

    assert attr(named(spans, "delete_trip"), "metadata.question") is None


def test_the_question_is_in_the_trace_with_content_on(spans, content_on):
    with tracing.tool_call("delete_trip", "c1", {}):
        tracing.confirmation("Delete the trip to Lisbon?", True)

    assert attr(named(spans, "delete_trip"), "metadata.question") == "Delete the trip to Lisbon?"


# trace_id
def test_the_trace_id_is_the_hex_id_of_a_recorded_turn(spans):
    with tracing.agent_turn("Hi.", "c") as turn:
        found = tracing.trace_id(turn)

    assert found is not None and len(found) == 32
    int(found, 16)  # hex
    assert found == format(named(spans, "travel_planner").context.trace_id, "032x")


def test_the_trace_id_is_none_when_nothing_is_recorded():
    assert tracing.trace_id(SimpleNamespace(trace_id="0" * 32)) is None


# setup and shutdown
def test_setup_uses_stand_in_keys_when_there_are_none_and_flushes_at_exit_once(monkeypatch):
    made, registered = [], []
    monkeypatch.setattr(tracing, "Langfuse", lambda **kwargs: made.append(kwargs))
    monkeypatch.setattr(tracing.atexit, "register", registered.append)
    monkeypatch.setattr(tracing, "_exit_hook", False)
    monkeypatch.setattr(config, "LANGFUSE_PUBLIC_KEY", "")
    monkeypatch.setattr(config, "LANGFUSE_SECRET_KEY", "")
    monkeypatch.setattr(config, "TRACING", False)

    tracing.setup()
    tracing.setup()

    assert [m["public_key"] for m in made] == ["none", "none"]
    assert [m["secret_key"] for m in made] == ["none", "none"]
    assert all(m["tracing_enabled"] is False for m in made)
    assert registered == [tracing.shutdown]  # once, however often setup() runs


def test_setup_passes_the_settings_on(monkeypatch):
    made = []
    monkeypatch.setattr(tracing, "Langfuse", lambda **kwargs: made.append(kwargs))
    monkeypatch.setattr(tracing.atexit, "register", lambda fn: None)
    monkeypatch.setattr(config, "LANGFUSE_PUBLIC_KEY", "pk-x")
    monkeypatch.setattr(config, "LANGFUSE_SECRET_KEY", "sk-x")
    monkeypatch.setattr(config, "LANGFUSE_BASE_URL", "https://example.test")
    monkeypatch.setattr(config, "LANGFUSE_ENVIRONMENT", "development")
    monkeypatch.setattr(config, "TRACING", True)

    tracing.setup()

    assert made[0] == {
        "public_key": "pk-x",
        "secret_key": "sk-x",
        "base_url": "https://example.test",
        "environment": "development",
        "tracing_enabled": True,
    }


def test_shutdown_flushes_the_client():
    flushed = []
    client = SimpleNamespace(flush=lambda: flushed.append(True))

    original = tracing.get_client
    tracing.get_client = lambda: client
    try:
        tracing.shutdown()
    finally:
        tracing.get_client = original

    assert flushed == [True]


def test_a_failed_flush_never_raises(monkeypatch):
    def broken():
        raise RuntimeError("network down")

    monkeypatch.setattr(tracing, "get_client", broken)

    tracing.shutdown()  # must not hide the program's own exit


# The loop's trace, end to end
def fake_run_tool(name, arguments):
    return {"ran": name}


def test_one_message_makes_one_trace_with_its_tool_nested_in_the_turn(spans, script):
    model = script(
        Reply("r1", calls=[Call("c1", "list_trips", {})]),
        Reply("r2", text="You have no trips."),
    )

    turn = agent.ask(model, "Show my trips.", None, fake_run_tool, 8, conversation_id="conv-9")

    recorded = spans()
    root = named(spans, "travel_planner")
    tool = named(spans, "list_trips")
    assert tool.parent is not None and tool.parent.span_id == root.context.span_id
    assert tool.context.trace_id == root.context.trace_id
    assert attr(root, "metadata.outcome") == "answer"
    assert attr(root, "metadata.rounds") == 1
    assert attr(root, "session.id") == "conv-9"
    assert turn.trace_id == format(root.context.trace_id, "032x")
    assert len(recorded) == 2


def test_a_turn_that_hits_the_round_cap_is_an_error_in_the_trace(spans, script):
    again = Reply("r1", calls=[Call("c1", "list_trips", {})])

    agent.ask(script(again, again, again), "Show my trips.", None, fake_run_tool, 2)

    root = named_root(spans)
    assert attr(root, "observation.level") == "ERROR"
    assert attr(root, "metadata.outcome") == "round_cap"
    assert attr(root, "metadata.rounds") == 2


def named_root(recorded):
    return [s for s in recorded() if s.name == "travel_planner"][0]