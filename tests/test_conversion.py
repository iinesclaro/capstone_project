
"""A price in another currency: converted by the model, checked and marked by the code."""

import pytest

from capstone_project import tools, verify

FLIGHT = {"type": "flight", "title": "TP1234 Porto - Lisbon", "start_date": "2027-03-10",
          "cost": 89.4, "original_amount": 74.5, "original_currency": "gbp",
          "exchange_rate": 1.2, "source_doc": "fare.txt"}


def run(ctx, name, arguments):
    return tools.run_tool(name, arguments, ctx, lambda question: False)


@pytest.fixture
def fare(ctx):
    ctx.docs.add("fare.txt", "Flight TP1234. Fare: 74.50 GBP")  # the document writes the original price
    return ctx


def test_a_converted_booking_is_saved_with_its_original_price(fare):
    result = run(fare, "create_booking", FLIGHT)

    assert result["saved"] is True
    booking = result["booking"]
    assert (booking["cost"], booking["original_amount"]) == (89.4, 74.5)
    assert (booking["original_currency"], booking["exchange_rate"]) == ("GBP", 1.2)
    assert result["budget"]["committed"] == 89.4  # the budget counts the converted amount


def test_the_document_is_checked_for_the_original_amount_not_the_converted_one(fare):
    result = run(fare, "create_booking", {**FLIGHT, "original_amount": 80.0, "cost": 96.0})

    assert result["saved"] is False
    assert result["problems"] == ["fare.txt does not contain the amount 80.00"]


def test_the_cost_must_be_the_original_amount_times_the_rate(fare):
    result = run(fare, "create_booking", {**FLIGHT, "cost": 80.0})

    assert result["saved"] is False
    assert result["problems"] == ["cost must be original_amount x exchange_rate = 89.40"]


def test_a_converted_price_needs_all_three_fields(fare):
    partial = {k: v for k, v in FLIGHT.items() if k != "exchange_rate"}

    result = run(fare, "create_booking", partial)

    assert result["saved"] is False
    assert "together" in result["problems"][0]


def test_an_unknown_original_currency_is_an_invalid_argument(fare):
    result = run(fare, "create_booking", {**FLIGHT, "original_currency": "ZZZ"})

    assert result["error"].startswith("Invalid original_currency")


def test_a_booking_in_the_trips_currency_has_no_conversion_fields(ctx):
    hotel = {"type": "accommodation", "title": "Hotel Alfama Boutique", "start_date": "2027-03-10",
             "end_date": "2027-03-13", "cost": 389, "source_doc": "hotel.txt"}

    booking = run(ctx, "create_booking", hotel)["booking"]

    assert booking["original_amount"] is None and booking["original_currency"] is None


def test_the_exact_amount_from_the_bank_replaces_the_estimate(fare):
    run(fare, "create_booking", FLIGHT)

    updated = run(fare, "update_booking", {"booking_id": 1, "cost": 88.0, "exchange_rate": 1.1812})

    assert updated["saved"] is True
    assert updated["budget"]["committed"] == 88.0
    assert run(fare, "get_booking", {"booking_id": 1})["booking"]["original_amount"] == 74.5  # kept


def test_the_cost_lines_mark_a_converted_booking_as_approximate():
    booking = {"id": 1, "type": "flight", "title": "TP1234", "cost": 89.4,
               "original_amount": 74.5, "original_currency": "GBP", "exchange_rate": 1.2}

    [line] = verify.cost_lines({"travellers": 1}, [], [booking])

    assert line["amount"] == 89.4
    assert "converted from 74.50 GBP" in line["what"] and "approximate" in line["what"]

