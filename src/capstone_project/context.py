"""Builds what the tools work on for one user: their data and their documents."""

from capstone_project import tools, verify
from capstone_project.documents import DocumentIndex
from capstone_project.storage import DocStore, Repo, make_docstore
from capstone_project.tools import TRIP_REF_FIELDS, Context
from capstone_project.schemas import TripRef

def make_context(user_id, store: DocStore | None = None):
    """`store` is made once per process by the interface."""
    store = store or make_docstore()
    return Context(repo=Repo(store, user_id), docs=DocumentIndex(store, user_id))


def plan_view(ctx, trip_id: int | None = None):
    """A trip's plan and its checks as the interfaces draw them: computed in code, never by the
    model. The trip is trip_id, or the most recent one."""
    trips = ctx.repo.trips()
    trip = ctx.repo.trip(trip_id) if trip_id else (trips[-1] if trips else None)
    if trip is None:
        return {"trips": trips, "trip": None}
    
    itinerary = ctx.repo.itinerary(trip["id"])
    items = ctx.repo.items(itinerary["id"]) if itinerary else []
    bookings = ctx.repo.bookings(trip["id"])

    return {
        "trips": trips,
        "trip": trip,
        "itinerary": itinerary,
        "items": items,
        "bookings": bookings,
        "budget": verify.budget_summary(trip, items, bookings),
        "issues": verify.verify(trip, items, bookings),
    }

def trip_in_focus(ctx, calls, message: str) -> int | None:
    """The trip the last message was about, or None to keep the one shown.
    calls: the turn's (arguments, result) pairs, in order."""
    for arguments, result in reversed(calls):
        if "error" in result:
            continue
        booking = result.get("booking") or ctx.repo.booking(arguments.get("booking_id") or 0)
        if booking:
            return booking["trip_id"]
        if trip_id := result.get("trip_id") or (result.get("trip") or {}).get("id"):
            return trip_id
        if TRIP_REF_FIELDS & arguments.keys():  # e.g. budget tools: the result names no trip
            trip, _ = tools.resolve(ctx, TripRef.model_validate(arguments))
            if trip:
                return trip["id"]
    # no tool pointed at a trip: use the destination typed, if only one trip matches
    named = [t["id"] for t in ctx.repo.trips()
             if t["trip_destination"].casefold() in message.casefold()]
    return named[0] if len(named) == 1 else None
