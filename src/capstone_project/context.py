""" Builds what the tools work on for one user: their data and their documents. """

from capstone_project import tools, verify
from capstone_project.documents import DocumentIndex
from capstone_project.storage import DocStore, Repo, make_docstore
from capstone_project.tools import TRIP_REF_FIELDS, Context
from capstone_project.schemas import TripRef

def make_context(user_id, store: DocStore | None = None):
    """
    Create the context required to execute tools for a specific user.
    
    Parameters:
    user_id: Unique identifier of the traveller.
    store: Optional document store shared by the application.

    Returns:
    Context containing the user's repository and document index.

    """
    store = store or make_docstore()
    return Context(repo=Repo(store, user_id), docs=DocumentIndex(store, user_id))


def plan_view(ctx, trip_id: int | None = None):
    """
    Build a complete view of a trip, including its itinerary and validation results.

    Parameters:
    ctx: Context containing the user's repository and documents.
    trip_id: Optional ID of the trip to retrieve. If omitted, the most recent trip is used.

    Returns:
    Dictionary containing the user's trips, selected trip, itinerary items, bookings, budget summary and validation issues. If no trip exists, returns the available trips and None as the selected trip.

    """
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
    """
    Identify the trip referenced by the latest message or tool calls.
    Checks successful tool calls in reverse order to find the associated trip, using booking information, an explicit trip ID, or trip reference arguments. If no tool call identifies a trip, checks whether the message mentions exactly one stored trip destination.
    
    Parameters:
    ctx: Application context containing the repository and trip data.
    calls: Ordered (arguments, result) pairs from the current turn.
    message: The user's latest message.

    Returns:
    int | None: The ID of the identified trip, or None if no unique trip can be determined. None indicates that the currently selected trip should remain unchanged.
    
    """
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
