"""Builds what the tools work on for one user: their data and their documents."""

from capstone_project import verify
from capstone_project.documents import DocumentIndex
from capstone_project.storage import DocStore, Repo, make_docstore
from capstone_project.tools import Context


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
