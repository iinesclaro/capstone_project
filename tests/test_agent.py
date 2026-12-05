""" The loop, with a scripted model and the real tools. """

from capstone_project import agent, tools
from capstone_project.llm import Call, Reply


def real(ctx):
    return lambda name, arguments: tools.run_tool(name, arguments, ctx, lambda q: False)


def test_the_loop_runs_the_calls_and_returns_the_answer(script, ctx):
    ops = [{"op": "add", "title": "Lunch", "kind": "restaurant", "day": "2027-03-11",
            "start": "12:30", "end": "13:30", "cost_low": 15, "cost_high": 25, "per_person": True}]
    model = script(
        Reply("r1", calls=[Call("c1", "update_itinerary", {"operations": ops}),
                           Call("c2", "budget_summary", {})]),
        Reply("r2", text="Added lunch."),
    )
    turn = agent.ask(model, "Add lunch.", None, real(ctx), max_rounds=8)
    assert turn.reply == "Added lunch." and len(turn.log) == 2
    assert ctx.repo.items(ctx.repo.trips()[0]["itinerary_id"])[0]["title"] == "Lunch"


def test_the_round_cap_stops_a_model_that_keeps_calling(script, ctx):
    again = Reply("r1", calls=[Call("c1", "list_trips", {})])
    turn = agent.ask(script(again, again, again), "Plan.", None, real(ctx), max_rounds=2)
    assert turn.outcome == "round_cap" and turn.reply is None


def test_a_reply_cut_short_is_not_an_answer(script, ctx):
    model = script(Reply("r1", text="I have deleted the tr", status="incomplete"))
    turn = agent.ask(model, "Delete it.", None, real(ctx), max_rounds=8)
    assert turn.outcome == "no_answer" and turn.reply is None