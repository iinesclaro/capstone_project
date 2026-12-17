
import os
import pytest

from capstone_project.storage import MongoDocStore, Repo

URI = os.getenv("MONGODB_URI", "")
DATABASE = "travel-planner"

pytestmark = pytest.mark.skipif(
    not URI,
    reason="MONGODB_URI is not set"
)


def test_real_application_database():
    store = MongoDocStore(URI, DATABASE)
    repo = Repo(store, "test_user")

    trip, itinerary = repo.create_trip({
        "trip_destination": "Lisbon",
        "start_date": "2027-03-10",
        "end_date": "2027-03-13",
        "travellers": 2
    })

    try:
        # Check trip and itinerary
        assert repo.trip(trip["id"]) == trip
        assert repo.itinerary(trip["id"]) == itinerary

        # Add item
        item = repo.add_item(itinerary["id"], {
            "title": "Lunch",
            "kind": "restaurant",
            "day": "2027-03-11",
            "start": "12:30",
            "end": "13:30"
        })

        assert repo.item(item["id"]) == item

        # Add booking
        booking = repo.add_booking(trip["id"], {
            "type": "accommodation",
            "title": "Hotel Alfama Boutique",
            "start_date": "2027-03-10",
            "cost": 389.0
        })

        assert repo.booking(booking["id"]) == booking

        # Delete trip
        repo.delete_trip(trip["id"])

        assert repo.trip(trip["id"]) is None
        assert repo.item(item["id"]) is None
        assert repo.booking(booking["id"]) is None

    finally:
        # Clean up if an assertion fails
        repo.delete_trip(trip["id"])
