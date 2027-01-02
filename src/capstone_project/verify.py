""" The code checks and the budget arithmetic: dates, times, travel and costs, re-run after every change to a trip. """

import datetime
from typing import Any

from capstone_project import config

Item = dict[str, Any]
Trip = dict[str, Any]
Booking = dict[str, Any]
Issue = dict[str, Any]

CATEGORIES = ("flights", "accommodation", "food", "transportation", "activities", "other")

ITEM_CATEGORY = {
    "accommodation": "accommodation",
    "restaurant": "food",
    "transport": "transportation",
    "activity": "activities",
    "attraction": "activities",
    "other": "other",
}

BOOKING_CATEGORY = {
    "flight": "flights",
    "accommodation": "accommodation",
    "restaurant": "food",
    "activity": "activities",
    "transport": "transportation",
    "other": "other",
}

# since we do not want the model to invent unreasonable estimated prices, we implement these limits (this only applies to estimates, not user-supplied amounts)

ESTIMATES_MAX_PER_PERSON = {
    "restaurant": 250.0,
    "transport": 200.0,
    "activity": 400.0,
    "attraction": 150.0,
    "other": 300.0,
}

# DATE, TIME AND DISTANCE FUNCTIONS


def minutes(clock: str) -> int:
    """
    'HH:MM' as minutes since midnight. Raises ValueError on anything else.

    Parameters:
    clock: a time written as HH:MM, 24 hours.
    """
    if not isinstance(clock, str):
        raise ValueError(f"not a time: {clock!r}")
    parsed = datetime.datetime.strptime(clock, "%H:%M")
    return parsed.hour * 60 + parsed.minute


# COSTS


def item_cost(item: Item, trip: Trip) -> float:
    """ What an item without a booking is counted at: the user's figure, or the middle of the
    estimate's range; times the travellers when the figure is per person. """
    if item.get("cost_source") == "user":
        value = item.get("cost") or 0.0
    else:
        value = ((item.get("cost_low") or 0.0) + (item.get("cost_high") or 0.0)) / 2
    people = trip.get("travellers") or 1
    return round(value * (people if item.get("per_person") else 1), 2)


def cost_lines(trip: Trip, items: list[Item], bookings: list[Booking]) -> list[dict[str, Any]]:
    """ Every cost in the plan as a line: its category, amount and whether it is committed
    (a booking) or estimated (an item with no booking). """
    lines: list[dict[str, Any]] = []
    booked_ids = {b["id"] for b in bookings}
    for b in bookings:
        lines.append({"category": BOOKING_CATEGORY.get(b["type"], "other"),
                      "amount": round(b.get("cost") or 0.0, 2), "status": "committed",
                      "what": f"booking #{b['id']} {b['title']}"})
    for i in items:
        if i.get("booking_id") in booked_ids:
            continue  # counted through its booking: never twice
        amount = item_cost(i, trip)
        if amount:
            status = "committed" if i.get("cost_source") == "user" else "estimated"
            lines.append({"category": ITEM_CATEGORY.get(i["kind"], "other"), "amount": amount,
                          "status": status, "what": f"item #{i['id']} {i['title']}"})
    return lines


def budget_summary(trip: Trip, items: list[Item], bookings: list[Booking]) -> dict[str, Any]:
    """ Committed and estimated costs by category, the total, and what remains of the budget. """
    lines = cost_lines(trip, items, bookings)
    by_category = {c: {"committed": 0.0, "estimated": 0.0} for c in CATEGORIES}
    for line in lines:
        by_category[line["category"]][line["status"]] += line["amount"]
    committed = round(sum(v["committed"] for v in by_category.values()), 2)
    estimated = round(sum(v["estimated"] for v in by_category.values()), 2)
    budget = trip.get("budget")
    total = round(committed + estimated, 2)
    return {
        "currency": trip.get("currency", config.DEFAULT_CURRENCY),
        "by_category": {c: {k: round(x, 2) for k, x in v.items()} for c, v in by_category.items()},
        "committed": committed,
        "estimated": estimated,
        "total": total,
        "budget": budget,
        "remaining": None if budget is None else round(budget - total, 2),
        "over_budget": budget is not None and total > budget,
    }


# HARD RULES (a change that breaks one is refused)

def _has_limits(trip: Trip) -> bool:
    """ The upper limits are amounts in the default currency, so they apply only to trips in it. """
    return (trip.get("currency") or config.DEFAULT_CURRENCY) == config.DEFAULT_CURRENCY


def _cost_problems(item: Item, trip: Trip) -> list[str]:
    """ The rules on the cost of an item that has no booking. """
    found: list[str] = []
    limited = _has_limits(trip)
    if item.get("cost_source", "estimated") == "user":
        if item.get("cost") is None:
            found.append("a cost from the user needs the amount in cost")
        elif item["cost"] < 0 or (limited and item["cost"] > config.MAX_ITEM_COST):
            found.append("cost is negative or implausibly large")
        return found
    low, high = item.get("cost_low"), item.get("cost_high")
    if low is None or high is None:
        found.append("an estimate is a range: give cost_low and cost_high")
    elif not 0 <= low <= high:
        found.append("cost_low must be between 0 and cost_high")
    elif limited and not item.get("estimate_from_booking"):
        cap = ESTIMATES_MAX_PER_PERSON.get(item.get("kind", "other"), 300.0)
        max_cost = cap * (1 if item.get("per_person") else (trip.get("travellers") or 1))
        if high > max_cost:
            found.append(f"an estimate for a {item.get('kind')} may not exceed {cap:.0f} per person")
    return found


def item_problems(item: Item, trip: Trip, bookings: list[Booking]) -> list[str]:
    """ Hard rules on one itinerary item: the reasons it must not be saved. Empty: it may be.
    A missing time (None) is not an error here: a booking item may have no known time.
    Items added with update_itinerary must still have start and end; tools.py checks that
    (REQUIRED_TO_ADD). """
    found: list[str] = []
    booking_id = item.get("booking_id")
    linked = next((b for b in bookings if b["id"] == booking_id), None)
    flight = item.get("flight_item") or (linked is not None and linked.get("type") == "flight")
    margin = datetime.timedelta(days=1 if flight else 0)
    try:
        day = datetime.date.fromisoformat(str(item["day"]))
        first = datetime.date.fromisoformat(str(trip["start_date"])) - margin
        last = datetime.date.fromisoformat(str(trip["end_date"])) + margin
        if not first <= day <= last:
            found.append(f"day {day} is outside the trip ({trip['start_date']} to {trip['end_date']})")
    except (KeyError, ValueError):
        found.append("day is not a date")
    try:
        start = None if item.get("start") is None else minutes(item["start"])
        end = None if item.get("end") is None else minutes(item["end"])
        if start is not None and end is not None and end <= start:
            found.append("end is not after start")
    except ValueError:
        found.append("start and end must be times as HH:MM")
    for key in ("opens", "closes"):
        if item.get(key):
            try:
                minutes(item[key])
            except ValueError:
                found.append(f"{key} must be a time as HH:MM")
    if booking_id is None:
        found += _cost_problems(item, trip)
    elif linked is None:
        found.append(f"booking {booking_id} does not exist in this trip")
    return found


def booking_problems(booking: Booking, trip: Trip | None = None) -> list[str]:
    """ Hard rules on one booking: the reasons it must not be saved. Empty: it may be.
    With a trip, the dates must be inside it; a flight may be one day before or after. """
    found: list[str] = []
    cost = booking.get("cost") or 0
    if cost < 0 or (_has_limits(trip or {}) and cost > config.MAX_ITEM_COST * 4):
        found.append("cost is negative or implausibly large")
    try:
        start = datetime.date.fromisoformat(str(booking["start_date"]))
        end = datetime.date.fromisoformat(str(booking.get("end_date") or booking["start_date"]))
        if end < start:
            found.append("end is before start")
        times = booking.get("start_time"), booking.get("end_time")
        # flights may land at an earlier local time; a stay ends on another day
        if (end == start and all(times) and booking.get("type") not in ("flight", "accommodation")
                and times[1] <= times[0]):
            found.append("end time is not after start time")
        if trip:
            margin = datetime.timedelta(days=1 if booking.get("type") == "flight" else 0)
            first = datetime.date.fromisoformat(str(trip["start_date"])) - margin
            last = datetime.date.fromisoformat(str(trip["end_date"])) + margin
            if start < first or end > last:
                found.append(f"booking dates are outside the trip ({trip['start_date']} to {trip['end_date']})")
    except (KeyError, ValueError):
        found.append("start and end must be dates")
    return found

def _trip_problems(trip: Trip) -> list[str]:
    """ Hard rules on a trip (named with an underscore because tools.py imports it that way). """
    found = []
    if str(trip["end_date"]) < str(trip["start_date"]):
        found.append("end is before start")
    if trip.get("travellers") is not None and trip["travellers"] < 1:
        found.append("travellers must be at least 1")
    if trip.get("budget") is not None and trip["budget"] < 0:
        found.append("the budget must not be negative")
    return found


# SOFT CHECKS (the change is saved, the issue is reported)


def verify(trip: Trip, items: list[Item], bookings: list[Booking]) -> list[Issue]:
    """
    Every issue in the plan as it stands. Run after each change and shown to the traveller.

    Parameters:
    trip: the trip.
    items: the items of its itinerary.
    bookings: the trip's bookings.
    """
    issues: list[Issue] = []

    def issue(code: str, message: str, *ids: int) -> None:
        issues.append({"code": code, "message": message, "items": list(ids)})

    for item in items:
        for text in item_problems(item, trip, bookings):
            issue("invalid_item", f"#{item['id']} {item['title']}: {text}", item["id"])
        try:
            if item.get("opens") and item.get("start") and minutes(item["start"]) < minutes(item["opens"]):
                issue("before_opening", f"#{item['id']} {item['title']} starts {item['start']}, "
                      f"opens {item['opens']}", item["id"])
            if item.get("closes") and item.get("end") and minutes(item["end"]) > minutes(item["closes"]):
                issue("after_closing", f"#{item['id']} {item['title']} ends {item['end']}, "
                      f"closes {item['closes']}", item["id"])
        except ValueError:
            pass
    for b in bookings:
        for text in booking_problems(b, trip):
            issue("invalid_booking", f"booking #{b['id']} {b['title']}: {text}")
    days: dict[str, list[Item]] = {}
    for item in items:
        if item.get("start") and item.get("end"):  # unknown times cannot be compared
            days.setdefault(str(item["day"]), []).append(item)
    for day, rows in sorted(days.items()):
        try:
            rows = sorted(rows, key=lambda r: (minutes(r["start"]), minutes(r["end"])))
        except (KeyError, ValueError):
            continue
        a = rows[0]  # the item that ends latest so far
        for b in rows[1:]:
            gap = minutes(b["start"]) - minutes(a["end"])
            need = b.get("travel_minutes_from_previous")
            if gap < 0:
                issue("overlap", f"{day}: #{a['id']} {a['title']} overlaps #{b['id']} {b['title']}",
                      a["id"], b["id"])
            elif need is not None and gap < need:
                issue("travel_too_tight",
                      f"{day}: {gap} min between {a['title']} and {b['title']}, about {need} min of "
                      "travel needed", a["id"], b["id"])
            if minutes(b["end"]) >= minutes(a["end"]):
                a = b
    summary = budget_summary(trip, items, bookings)
    if summary["over_budget"]:
        issue("over_budget", f"total {summary['total']:.2f} {summary['currency']} is over the "
              f"budget {summary['budget']:.2f}")
    return issues