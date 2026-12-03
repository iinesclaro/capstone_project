"""What the model may call, run only here. Never talks to the user: it asks through confirm().

Every tool acts on one user's data (Context.repo is made for one user; the model never names a
user). Every tool that changes a plan answers with the checks the code ran on the plan as it now
stands (verify.py), so the model cannot miss an issue and the traveller sees the same list."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError

from capstone_project import tracing, verify
from docs import DocumentIndex
from schemas import (
    BookingId,
    CreateBooking,
    CreateItinerary,
    CreateTrip,
    GetItinerary,
    ListBookings,
    NoArguments,
    SearchDocuments,
    TripRef,
    UpdateBooking,
    UpdateItinerary,
    UpdateTrip,
)
from storage import Repo

Result = dict[str, Any]
Confirm = Callable[[str], bool | None]  # None: the user answers later


@dataclass
class Context:
    """What a tool works on: one user's data and documents."""

    repo: Repo
    docs: DocumentIndex


def _brief(trip):
    keys = ("id", "destination", "start", "end", "travellers", "budget", "currency")
    return {k: trip.get(k) for k in keys}


def resolve(context, trip_ref):
    """The trip a call means: by id, by destination, by a date inside it, or the only one. When
    it is not exactly one, an error result that lists the candidates, so the agent asks."""
    trips = context.repo.trips()
    if trip_ref.trip_id is not None:
        trip = context.repo.trip(trip_ref.trip_id)
        if trip:
            return trip, None
        return None, {
            "error": f"No trip has id {trip_ref.trip_id}.",
            "trips": [_brief(t) for t in trips],
        }
    found = trips
    if trip_ref.trip_destination:
        found = [t for t in found if trip_ref.trip_destination.lower() in t["destination"].lower()]
    if trip_ref.trip_date:
        found = [t for t in found if t["start"] <= str(trip_ref.trip_date) <= t["end"]]
    if not trips:
        return None, {"error": "The traveller has no trips yet. Use create_trip."}
    if len(found) == 1:
        return found[0], None
    reason = "No trip matches." if not found else "More than one trip matches."
    return None, {
        "error": f"{reason} Ask the traveller which trip, by destination or dates.",
        "trips": [_brief(t) for t in (found or trips)],
    }


def _refusal(reasons):
    return {  # the last sentence stops the model "fixing" a date or an amount and saving that
        "saved": False,
        "problems": reasons,
        "what_to_do": "Nothing was saved. Tell the traveller why. Do not change their dates, "
        "times or amounts to make it pass; ask, or use a document.",
    }


def _plan(context, trip, itinerary_id: int | None = None):
    """The trip's plan as it stands, with the code's checks and budget."""
    itinerary_id = itinerary_id or trip["itinerary_id"]
    itinerary = context.repo.itinerary(itinerary_id)
    items = context.repo.items(itinerary_id)
    bookings = context.repo.bookings(trip["id"])
    return {
        "trip": trip,
        "itinerary": {"id": itinerary_id, "name": itinerary["name"] if itinerary else None},
        "items": items,
        "bookings": bookings,
        "budget": verify.budget_summary(trip, items, bookings),
        "issues": verify.verify(trip, items, bookings),
    }


def _checks(context, booking):
    """Hard rules on a booking, and the one that needs the documents: a price from a document
    must be written in it."""
    found = verify.booking_problems(booking)
    source = booking.get("source_doc")
    if source:
        if source not in context.docs.names():
            found.append(f"there is no uploaded document called {source}")
        elif booking.get("cost", 0) > 0 and not context.docs.mentions_amount(source, booking["cost"]):
            found.append(f"{source} does not contain the amount {booking['cost']:.2f}")
    return found


# --- trips -------------------------------------------------------------------------------


def create_trip(context, args):
    if args.end < args.start:
        return _refusal(["end is before start"])
    if args.travellers < 1 or (args.budget is not None and args.budget < 0):
        return _refusal(["travellers must be at least 1 and the budget not negative"])
    trip, itinerary = context.repo.create_trip(args.model_dump(mode="json"))
    return {"saved": True, "trip_id": trip["id"], "itinerary_id": itinerary["id"], "trip": trip}


def get_trip(context, args):
    trip, error = resolve(context, args)
    if error or trip is None:
        return error or {}
    return {
        "trip": trip,
        "itineraries": context.repo.itineraries(trip["id"]),
        "bookings": len(context.repo.bookings(trip["id"])),
    }


def list_trips(context, args):
    return {
        "trips": [_brief(t) | {"preferences": t.get("preferences")} for t in context.repo.trips()]
    }


def update_trip(ctx, args):
    trip, error = resolve(ctx, args)
    if error or trip is None:
        return error or {}
    changes = args.model_dump(
        mode="json", exclude_none=True, exclude={"trip_id", "trip_destination", "trip_date"}
    )
    if not changes:
        return {"error": "Nothing to change: give at least one field."}
    merged = {**trip, **changes}
    if merged["end"] < merged["start"]:
        return _refusal(["end is before start"])
    if merged["travellers"] < 1 or (merged.get("budget") is not None and merged["budget"] < 0):
        return _refusal(["travellers must be at least 1 and the budget not negative"])
    saved = ctx.repo.update_trip(trip["id"], changes) or merged
    return {"saved": True, **_plan(ctx, saved)}


def delete_trip(ctx, args, confirm):
    trip, error = resolve(ctx, args)
    if error or trip is None:
        return error or {}
    question = (
        f"Delete the trip to {trip['destination']} ({trip['start']} to {trip['end']}) with its "
        f"{len(ctx.repo.bookings(trip['id']))} booking(s) and {len(ctx.repo.itineraries(trip['id']))} "
        "itinerary(ies)? This cannot be undone."
    )
    approved = confirm(question)
    tracing.confirmation(question, approved)
    if approved is None:
        return {"deleted": False, "reason": "Waiting for the user's answer. Nothing was deleted yet."}
    if not approved:
        return {
            "deleted": False,
            "reason": "The user declined. Nothing was deleted. "
            "Do not ask again unless the user asks you to.",
        }
    ctx.repo.delete_trip(trip["id"])
    return {"deleted": _brief(trip)}


# --- itineraries -------------------------------------------------------------------------


def get_itinerary(ctx, args):
    trip, error = resolve(ctx, args)
    if error or trip is None:
        return error or {}
    if args.itinerary_id is not None and (
        (it := ctx.repo.itinerary(args.itinerary_id)) is None or it["trip_id"] != trip["id"]
    ):
        return {
            "error": f"No itinerary {args.itinerary_id} in this trip.",
            "itineraries": ctx.repo.itineraries(trip["id"]),
        }
    return _plan(ctx, trip, args.itinerary_id)


def create_itinerary(ctx, args):
    trip, error = resolve(ctx, args)
    if error or trip is None:
        return error or {}
    copy = trip["itinerary_id"] if args.copy_from_active else None
    itinerary = ctx.repo.create_itinerary(trip["id"], args.name, copy)
    trip = ctx.repo.trip(trip["id"]) or trip
    return {"saved": True, "itinerary_id": itinerary["id"], **_plan(ctx, trip)}


ITEM_FIELDS = (
    "title",
    "kind",
    "day",
    "start",
    "end",
    "location",
    "lat",
    "lon",
    "opens",
    "closes",
    "cost_source",
    "cost",
    "cost_low",
    "cost_high",
    "per_person",
    "booking_id",
    "notes",
)
REQUIRED_TO_ADD = ("title", "kind", "day", "start", "end")


def update_itinerary(ctx, args):
    """Add, modify and remove items together: every operation is checked first, and if any breaks
    a rule nothing is saved."""
    trip, error = resolve(ctx, args)
    if error or trip is None:
        return error or {}
    bookings = ctx.repo.bookings(trip["id"])
    working = {i["id"]: dict(i) for i in ctx.repo.items(trip["itinerary_id"])}
    plan: list[tuple[str, int | None, dict[str, Any]]] = []
    problems: list[str] = []
    for n, op in enumerate(args.operations, start=1):
        fields = op.model_dump(mode="json", exclude_none=True, include=set(ITEM_FIELDS))
        if op.op == "add":
            if missing := [k for k in REQUIRED_TO_ADD if k not in fields]:
                problems.append(f"operation {n}: to add an item give {', '.join(missing)}")
                continue
            new = {"cost_source": "estimated", "per_person": False, **fields}
            problems += [f"operation {n}: {p}" for p in verify.item_problems(new, trip, bookings)]
            plan.append(("add", None, new))
        elif op.id is None or op.id not in working:
            problems.append(f"operation {n}: no item has id {op.id} in the active itinerary")
        elif op.op == "remove":
            del working[op.id]
            plan.append(("remove", op.id, {}))
        else:
            if not fields:
                problems.append(f"operation {n}: nothing to change on item {op.id}")
                continue
            merged = {**working[op.id], **fields}
            problems += [f"operation {n}: {p}" for p in verify.item_problems(merged, trip, bookings)]
            working[op.id] = merged
            plan.append(("modify", op.id, fields))
    if problems:
        return _refusal(problems)
    ids = []
    for kind, item_id, fields in plan:
        if kind == "add":
            ids.append(ctx.repo.add_item(trip["itinerary_id"], fields)["id"])
        elif kind == "modify" and item_id is not None:
            ctx.repo.update_item(item_id, fields)
        elif item_id is not None:
            ctx.repo.delete_item(item_id)
    return {"saved": True, "added_ids": ids, **_plan(ctx, trip)}


# --- bookings ----------------------------------------------------------------------------


def create_booking(ctx, args):
    trip, error = resolve(ctx, args)
    if error or trip is None:
        return error or {}
    fields = args.model_dump(mode="json", exclude={"trip_id", "trip_destination", "trip_date"})
    if reasons := _checks(ctx, fields):
        return _refusal(reasons)
    created = ctx.repo.add_booking(trip["id"], fields)
    plan = _plan(ctx, trip)
    return {
        "saved": bool(created),
        "booking": created,
        "budget": plan["budget"],
        "issues": plan["issues"],
    }


def get_booking(ctx, args):
    booking = ctx.repo.booking(args.booking_id)
    return {"booking": booking} if booking else {"error": f"No booking has id {args.booking_id}."}


def list_bookings(ctx, args):
    trip, error = resolve(ctx, args)
    if error or trip is None:
        return error or {}
    rows = [b for b in ctx.repo.bookings(trip["id"]) if args.type in (None, b["type"])]
    return {"trip_id": trip["id"], "bookings": rows}


def update_booking(ctx, args):
    booking = ctx.repo.booking(args.booking_id)
    if booking is None:
        return {"error": f"No booking has id {args.booking_id}. Call list_bookings."}
    changes = args.model_dump(mode="json", exclude_none=True, exclude={"booking_id"})
    if not changes:
        return {"error": "Nothing to change: give at least one field besides booking_id."}
    if reasons := _checks(ctx, {**booking, **changes}):
        return _refusal(reasons)
    saved = ctx.repo.update_booking(args.booking_id, changes)
    trip = ctx.repo.trip(booking["trip_id"])
    plan = _plan(ctx, trip) if trip else {}
    return {"saved": bool(saved), "budget": plan.get("budget"), "issues": plan.get("issues")}


def delete_booking(ctx, args, confirm):
    booking = ctx.repo.booking(args.booking_id)
    if booking is None:
        tracing.tool_failed("not_found")
        return {"error": f"No booking has id {args.booking_id}. Nothing was deleted."}
    question = (
        f"Delete booking #{booking['id']}: {booking['title']} ({booking['type']}, "
        f"{booking['start']}, {booking['cost']:.2f})?"
    )
    approved = confirm(question)
    tracing.confirmation(question, approved)
    if approved is None:
        return {"deleted": False, "reason": "Waiting for the user's answer. Nothing was deleted yet."}
    if not approved:
        return {
            "deleted": False,
            "reason": "The user declined. Nothing was deleted. "
            "Do not ask again unless the user asks you to.",
        }
    ctx.repo.delete_booking(args.booking_id)
    return {"deleted": booking}


# --- budget ------------------------------------------------------------------------------


def _budget(ctx, ref):
    trip, error = resolve(ctx, ref)
    if error or trip is None:
        return None, error or {}
    items = ctx.repo.items(trip["itinerary_id"])
    return verify.budget_summary(trip, items, ctx.repo.bookings(trip["id"])), None


def budget_summary(ctx, args):
    summary, error = _budget(ctx, args)
    return error or summary or {}


def calculate_trip_cost(ctx, args):
    trip, error = resolve(ctx, args)
    if error or trip is None:
        return error or {}
    items, bookings = ctx.repo.items(trip["itinerary_id"]), ctx.repo.bookings(trip["id"])
    s = verify.budget_summary(trip, items, bookings)
    return {
        "currency": s["currency"],
        "total": s["total"],
        "committed": s["committed"],
        "estimated": s["estimated"],
        "lines": verify.cost_lines(trip, items, bookings),
    }


def calculate_budget_remaining(ctx, args):
    summary, error = _budget(ctx, args)
    if error or summary is None:
        return error or {}
    if summary["budget"] is None:
        return {"budget": None, "total": summary["total"], "note": "The trip has no budget set."}
    return {k: summary[k] for k in ("currency", "budget", "total", "remaining", "over_budget")}


# --- documents ---------------------------------------------------------------------------


def search_documents(ctx, args):
    names = ctx.docs.names()
    if not names:
        return {"results": [], "note": "The traveller has uploaded no documents."}
    return {"documents": names, "results": ctx.docs.search(args.query)}


TOOLS: dict[str, tuple[type[BaseModel], Callable[..., Any], str]] = {
    "create_trip": (CreateTrip, create_trip, "Create a trip, with its first itinerary."),
    "get_trip": (TripRef, get_trip, "The trip's details and preferences, its itineraries."),
    "list_trips": (NoArguments, list_trips, "All of the traveller's trips."),
    "update_trip": (
        UpdateTrip,
        update_trip,
        "Change a trip's destination, dates, travellers, budget, currency or preferences.",
    ),
    "delete_trip": (
        TripRef,
        delete_trip,
        "Ask the user to delete a trip with its bookings and itineraries. "
        "The user answers outside this conversation.",
    ),
    "get_itinerary": (
        GetItinerary,
        get_itinerary,
        "The itinerary (active by default): items with ids, bookings, budget and the checks the code ran.",
    ),
    "create_itinerary": (
        CreateItinerary,
        create_itinerary,
        "Start another itinerary for a trip (an alternative plan) and make it the active one.",
    ),
    "update_itinerary": (
        UpdateItinerary,
        update_itinerary,
        "Add, modify and remove items of the active itinerary, together or not at all.",
    ),
    "create_booking": (
        CreateBooking,
        create_booking,
        "Record a flight, accommodation, restaurant or activity booking the traveller has made. "
        "This does not book anything.",
    ),
    "get_booking": (BookingId, get_booking, "One booking, by id."),
    "list_bookings": (ListBookings, list_bookings, "A trip's bookings, optionally of one type."),
    "update_booking": (UpdateBooking, update_booking, "Change a recorded booking."),
    "delete_booking": (
        BookingId,
        delete_booking,
        "Ask the user to delete a recorded booking. The user answers outside this conversation.",
    ),
    "budget_summary": (
        TripRef,
        budget_summary,
        "Budget, committed and estimated costs by category, and what remains.",
    ),
    "calculate_trip_cost": (TripRef, calculate_trip_cost, "Total cost of the trip, line by line."),
    "calculate_budget_remaining": (
        TripRef,
        calculate_budget_remaining,
        "Budget minus total cost.",
    ),
    "search_documents": (
        SearchDocuments,
        search_documents,
        "Search the traveller's uploaded documents (bookings, insurance, notes). "
        "Returns passages with their document name.",
    ),
}
ASK_FIRST = {"delete_trip", "delete_booking"}


def _inline(schema):
    """The schema with every $ref replaced by its definition: not every provider follows refs."""
    defs = schema.get("$defs", {})

    def walk(node: Any, visiting: set[str]) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                ref_name = node["$ref"].split("/")[-1]
                siblings = {
                    k: walk(v, visiting)
                    for k, v in node.items()
                    if k not in ("$ref", "$defs")
                }
                if ref_name in visiting or ref_name not in defs:
                    return siblings or {"type": "object"}
                target = walk(defs[ref_name], visiting | {ref_name})
                if isinstance(target, dict) and siblings:
                    return {**target, **siblings}
                return target
            return {k: walk(v, visiting) for k, v in node.items() if k != "$defs"}
        if isinstance(node, list):
            return [walk(v, visiting) for v in node]
        return node

    return walk(schema, set())  # type: ignore[no-any-return]


DECLARATIONS = [
    {
        "type": "function",
        "name": name,
        "description": text,
        "parameters": _inline(model.model_json_schema()),
    }
    for name, (model, _, text) in TOOLS.items()
]

def run_tool(name, arguments, ctx, confirm):
    """Run one call the model asked for. Every failure comes back as a result; nothing raises."""
    if name not in TOOLS:
        tracing.tool_failed("unknown_tool")
        return {"error": f"There is no tool called {name}. The tools are: {', '.join(TOOLS)}."}
    model, function, _ = TOOLS[name]
    payload: Any = arguments
    if isinstance(arguments, str):
        try:
            payload = json.loads(arguments)
        except json.JSONDecodeError as error:
            tracing.tool_failed("invalid_arguments")
            return {"error": f"Invalid JSON arguments: {error.msg}. Fix it and call again."}
    try:
        args = model.model_validate(payload)
    except ValidationError as error:
        tracing.tool_failed("invalid_arguments")
        problem = error.errors()[0]
        field = ".".join(str(part) for part in problem["loc"]) or "arguments"
        return {"error": f"Invalid {field}: {problem['msg']}. Fix it and call again."}
    try:
        result = function(ctx, args, confirm) if name in ASK_FIRST else function(ctx, args)
    except Exception as error:  # noqa: BLE001 - the contract: a tool failure is a result
        tracing.tool_failed(error)
        return {
            "error": f"{name} failed: {str(error).rstrip('.')}. If it writes, it may or may not "
            "have changed the data: read it again before repeating it."
        }
    return json.loads(json.dumps(result, default=str))