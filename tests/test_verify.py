
import pytest

from capstone_project.verify import (
    minutes,
    item_cost,
    cost_lines,
    budget_summary,
    item_problems,
    booking_problems,
    _trip_problems,
    verify,
)


@pytest.fixture
def trip():
    return {
        "start_date": "2026-07-10",
        "end_date": "2026-07-15",
        "travellers": 2,
        "budget": 1000,
        "currency": "EUR",
    }


@pytest.fixture
def item():
    return {
        "id": 1,
        "title": "Visit museum",
        "kind": "activity",
        "day": "2026-07-11",
        "start": "10:00",
        "end": "12:00",
        "cost_source": "user",
        "cost": 50,
        "per_person": False,
    }


# TIME TESTS

def test_minutes_valid_time():
    assert minutes("10:30") == 630


def test_minutes_midnight():
    assert minutes("00:00") == 0


def test_minutes_invalid_time():
    with pytest.raises(ValueError):
        minutes("25:00")


# COST TESTS

def test_item_cost_user_amount(trip, item):
    assert item_cost(item, trip) == 50


def test_item_cost_per_person(trip, item):
    item["per_person"] = True

    assert item_cost(item, trip) == 100


def test_item_cost_estimated(trip, item):
    item["cost_source"] = "estimated"
    item["cost_low"] = 20
    item["cost_high"] = 40

    assert item_cost(item, trip) == 30


def test_cost_lines(trip, item):
    lines = cost_lines(trip, [item], [])

    assert len(lines) == 1
    assert lines[0]["amount"] == 50
    assert lines[0]["status"] == "committed"
    assert lines[0]["category"] == "activities"


def test_budget_summary(trip, item):
    summary = budget_summary(trip, [item], [])

    assert summary["committed"] == 50
    assert summary["estimated"] == 0
    assert summary["total"] == 50
    assert summary["remaining"] == 950
    assert summary["over_budget"] is False


# HARD VALIDATION TESTS

def test_valid_item(trip, item):
    assert item_problems(item, trip, []) == []


def test_item_outside_trip_dates(trip, item):
    item["day"] = "2026-07-20"

    problems = item_problems(item, trip, [])

    assert len(problems) > 0


def test_item_invalid_time(trip, item):
    item["start"] = "25:00"

    problems = item_problems(item, trip, [])

    assert len(problems) > 0


def test_item_end_before_start(trip, item):
    item["start"] = "14:00"
    item["end"] = "12:00"

    problems = item_problems(item, trip, [])

    assert any("end is not after start" in p for p in problems)


def test_item_negative_cost(trip, item):
    item["cost"] = -50

    problems = item_problems(item, trip, [])

    assert any("negative" in p for p in problems)


def test_item_missing_booking(trip, item):
    item["booking_id"] = 99

    problems = item_problems(item, trip, [])

    assert any("does not exist" in p for p in problems)


def test_valid_booking():
    booking = {
        "id": 1,
        "title": "Hotel",
        "type": "accommodation",
        "cost": 300,
        "start_date": "2026-07-10",
        "end_date": "2026-07-12",
    }

    assert booking_problems(booking) == []


def test_booking_end_before_start():
    booking = {
        "id": 1,
        "title": "Hotel",
        "cost": 300,
        "start_date": "2026-07-12",
        "end_date": "2026-07-10",
    }

    problems = booking_problems(booking)

    assert len(problems) > 0


def test_trip_negative_budget(trip):
    trip["budget"] = -100

    problems = _trip_problems(trip)

    assert any("budget" in p for p in problems)


# SOFT VALIDATION TESTS

def test_verify_detects_overlap(trip, item):
    second_item = {
        **item,
        "id": 2,
        "title": "Visit another museum",
        "start": "11:00",
        "end": "13:00",
    }

    issues = verify(trip, [item, second_item], [])

    assert any(issue["code"] == "overlap" for issue in issues)


def test_verify_detects_travel_too_tight(trip, item):
    second_item = {
        **item,
        "id": 2,
        "title": "Restaurant",
        "kind": "restaurant",
        "start": "12:30",
        "end": "13:30",
        "travel_minutes_from_previous": 45,
    }

    issues = verify(trip, [item, second_item], [])

    assert any(
        issue["code"] == "travel_too_tight"
        for issue in issues
    )


def test_verify_detects_before_opening(trip, item):
    item["start"] = "09:00"
    item["opens"] = "10:00"

    issues = verify(trip, [item], [])

    assert any(
        issue["code"] == "before_opening"
        for issue in issues
    )


def test_verify_detects_after_closing(trip, item):
    item["end"] = "18:00"
    item["closes"] = "17:00"

    issues = verify(trip, [item], [])

    assert any(
        issue["code"] == "after_closing"
        for issue in issues
    )


def test_verify_detects_over_budget(trip, item):
    item["cost"] = 1200

    issues = verify(trip, [item], [])

    assert any(
        issue["code"] == "over_budget"
        for issue in issues
    )

def test_accommodation_item_is_counted_under_accommodation():
    trip = {"travellers": 2, "budget": 2000}
    items = [{
        "id": "1",
        "title": "Hotel check-in",
        "kind": "accommodation",
        "cost_source": "estimated",
        "cost_low": 500,
        "cost_high": 700,
        "per_person": False,
    }]

    result = budget_summary(trip, items, [])

    assert result["by_category"]["accommodation"]["estimated"] == 600
    assert result["by_category"]["other"]["estimated"] == 0