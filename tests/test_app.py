"""Booking and itinerary integration, limits, confirmations, and the web page's first screen."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

from capstone_project import config, tools, verify

HOTEL = {"type": "accommodation", "title": "Hotel Alfama", "start_date": "2027-03-10",
         "end_date": "2027-03-13", "cost": 389}
FLIGHT = {"type": "flight", "title": "TP1234", "start_date": "2027-03-09", "cost": 74}


def run(ctx, name, arguments):
    return tools.run_tool(name, arguments, ctx, lambda question: False)


def items(ctx):
    return ctx.repo.items(ctx.repo.itinerary(1)["id"])


def test_a_booking_creates_linked_items_without_times(ctx):
    result = run(ctx, "create_booking", HOTEL)

    assert [i["booking_id"] for i in items(ctx)] == [1, 1]
    assert [(i["start"], i["end"]) for i in items(ctx)] == [(None, None)] * 2
    assert result["budget"]["total"] == 389 and result["issues"] == []


def test_synchronising_does_not_duplicate_items(ctx):
    run(ctx, "create_booking", HOTEL)

    run(ctx, "update_booking", {"booking_id": 1, "end_date": "2027-03-12", "start_time": "16:00"})

    assert [(i["day"], i["start"]) for i in items(ctx)] == [("2027-03-10", "16:00"), ("2027-03-12", None)]


def test_deleting_a_booking_keeps_its_items_with_an_estimate(ctx):
    run(ctx, "create_booking", HOTEL)

    tools.run_tool("delete_booking", {"booking_id": 1}, ctx, lambda question: True)

    assert [i["booking_id"] for i in items(ctx)] == [None, None]
    summary = run(ctx, "budget_summary", {})
    assert (summary["committed"], summary["estimated"]) == (0, 389)
    assert run(ctx, "get_itinerary", {})["issues"] == []


def test_only_flights_get_a_one_day_margin(ctx):
    assert run(ctx, "create_booking", FLIGHT)["issues"] == []
    assert run(ctx, "create_booking", {**FLIGHT, "start_date": "2027-03-14"})["saved"] is True
    assert run(ctx, "create_booking", {**FLIGHT, "start_date": "2027-03-08"})["saved"] is False
    assert run(ctx, "create_booking", {**HOTEL, "start_date": "2027-03-09"})["saved"] is False


def test_only_deletions_of_trips_and_bookings_ask(ctx):
    run(ctx, "create_booking", HOTEL)

    assert run(ctx, "update_trip", {"budget": 700})["saved"] is True
    assert run(ctx, "update_itinerary", {"operations": [{"op": "remove", "id": 1}]})["saved"] is True
    assert run(ctx, "delete_booking", {"booking_id": 1})["deleted"] is False
    assert run(ctx, "delete_trip", {})["deleted"] is False


def test_the_currency_cannot_change_once_there_are_costs(ctx):
    run(ctx, "create_booking", HOTEL)

    result = run(ctx, "update_trip", {"currency": "USD", "budget": 700})

    assert result["saved"] is False and ctx.repo.trips()[0]["currency"] == "EUR"


def test_euro_limits_are_not_applied_to_other_currencies():
    trip = {"start_date": "2027-03-10", "end_date": "2027-03-13", "travellers": 1, "currency": "JPY"}
    meal = {"kind": "restaurant", "day": "2027-03-11", "start": "12:00", "end": "13:00",
            "cost_low": 2000, "cost_high": 3000}

    assert verify.item_problems(meal, trip, []) == []
    assert verify.item_problems(meal, {**trip, "currency": "EUR"}, [])


def test_the_web_app_asks_for_consent_first(monkeypatch):
    monkeypatch.setattr(config, "API_KEY", "not-used")

    page = AppTest.from_file(str(Path(__file__).parent.parent / "app.py"), default_timeout=30).run()

    assert not page.exception
    assert [b.label for b in page.button] == ["Agree and start planning"]
