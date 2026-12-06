
"""The agent loop, with a scripted model and fake and real tools."""

import pytest

from capstone_project import agent, tools
from capstone_project.llm import Call, Reply, ToolResult


# test 1. fake tool runner: doesn't execute actual tools.
def fake_run_tool(name, arguments):
    return {"ran": name}


# test 2. real tool runner: executes the actual tools
def real_run_tool(ctx):
    return lambda name, arguments: tools.run_tool(
        name, arguments, ctx, lambda q: False
    )


# 1. Agent loop tests (fake tools)


def test_a_reply_without_calls_is_the_answer(script):
    model = script(
        Reply("r1", text="Your trip has a budget of 500 euros.")
    )

    turn = agent.ask(
        model, "What is my budget?", None,
        fake_run_tool, max_rounds=8
    )

    assert turn.reply == "Your trip has a budget of 500 euros."
    assert turn.log == []


def test_each_call_runs_in_order_and_its_result_goes_back(script):
    calls = [
        Call("c1", "list_trips", {}),
        Call("c2", "list_bookings", {}),
    ]

    model = script(
        Reply("r1", calls=calls, text="Let me check."),
        Reply("r2", text="Here are your trips and bookings."),
    )

    turn = agent.ask(
        model, "Show me my trips and bookings.",
        None, fake_run_tool, max_rounds=8
    )

    assert model.sent[1] == [
        ToolResult(calls[0], {"ran": "list_trips"}),
        ToolResult(calls[1], {"ran": "list_bookings"}),
    ]

    assert turn.reply == "Here are your trips and bookings."


def test_the_round_cap_stops_a_model_that_keeps_calling(script):
    again = Reply(
        "r1",
        calls=[Call("c1", "list_trips", {})]
    )

    model = script(again, again, again)

    turn = agent.ask(
        model, "Show my trips.", None,
        fake_run_tool, max_rounds=2
    )

    assert turn.outcome == "round_cap"
    assert len(turn.log) == 2
    assert turn.reply is None


@pytest.mark.parametrize(
    ("text", "status"),
    [
        ("I have deleted your last trip", "incomplete"),
        ("", "refusal"),
        ("", "completed"),
    ],
)
def test_a_reply_cut_short_refused_or_empty_is_no_answer(
    script, text, status
):
    model = script(Reply("r1", text=text, status=status))

    turn = agent.ask(
        model, "Delete my last trip.", None,
        fake_run_tool, max_rounds=8
    )

    assert turn.outcome == "no_answer"
    assert turn.reply is None



# 2. Agent integration tests (real tools)

def test_the_loop_runs_the_calls_and_returns_the_answer(script, ctx):
    operations = [
        {
            "op": "add",
            "title": "Lunch",
            "kind": "restaurant",
            "day": "2027-03-11",
            "start": "12:30",
            "end": "13:30",
            "cost_low": 15,
            "cost_high": 25,
            "per_person": True,
        }
    ]

    model = script(
        Reply(
            "r1",
            calls=[
                Call(
                    "c1",
                    "update_itinerary",
                    {"operations": operations},
                ),
                Call("c2", "budget_summary", {}),
            ],
        ),
        Reply("r2", text="Added lunch and calculated your budget."),
    )

    turn = agent.ask(
        model,
        "Add lunch and calculate my budget.",
        None,
        real_run_tool(ctx),
        max_rounds=8,
    )

    assert turn.reply == "Added lunch and calculated your budget."
    assert len(turn.log) == 2
    trip = ctx.repo.trips()[0]
    print("TOOL LOG:", turn.log)
    print("TRIPS:", ctx.repo.trips())
    print("ITEMS:", ctx.repo.items(trip["id"]))

    items = ctx.repo.items(trip["id"])

    assert items[0]["title"] == "Lunch"


def test_real_tools_still_respect_the_round_cap(script, ctx):
    again = Reply(
        "r1",
        calls=[Call("c1", "list_trips", {})]
    )

    turn = agent.ask(
        script(again, again, again),
        "Show my trips.",
        None,
        real_run_tool(ctx),
        max_rounds=2,
    )

    assert turn.outcome == "round_cap"
    assert len(turn.log) == 2
    assert turn.reply is None


def test_real_tools_do_not_change_incomplete_reply_handling(script, ctx):
    model = script(
        Reply(
            "r1",
            text="I have deleted the tr",
            status="incomplete",
        )
    )

    turn = agent.ask(
        model,
        "Delete my trip.",
        None,
        real_run_tool(ctx),
        max_rounds=8,
    )

    assert turn.outcome == "no_answer"
    assert turn.reply is None