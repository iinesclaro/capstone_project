
"""The MongoDB store, against a real database: only with MONGODB_URI set, so CI skips it."""

import os

import pytest

from capstone_project.storage import MongoDocStore, Repo

URI = os.getenv("MONGODB_URI", "")
DATABASE = "voyager_test"  # emptied before and after: never the app's own database
pytestmark = pytest.mark.skipif(not URI, reason="MONGODB_URI is not set")

TRIP = {"trip_destination": "Lisbon", "start_date": "2027-03-10", "end_date": "2027-03-13",
        "travellers": 2}
ITEM = {"title": "Lunch", "kind": "restaurant", "day": "2027-03-11", "start": "12:30",
        "end": "13:30"}
BOOKING = {"type": "accommodation", "title": "Hotel Alfama Boutique", "start_date": "2027-03-10",
           "cost": 389.0}


def clear(store):
    for name in store.db.list_collection_names():  # drops collections, not the database
        store.db.drop_collection(name)


@pytest.fixture
def mongo():
    clear(MongoDocStore(URI, DATABASE))  # what an earlier run left
    store = MongoDocStore(URI, DATABASE)
    yield store
    clear(store)


def test_a_database_used_for_the_first_time_is_empty(mongo):
    assert mongo.find("trips") == [] and mongo.get("trips", 1) is None


def test_a_new_document_never_gets_a_deleted_documents_id(mongo):
    mongo.insert("trips", {"user_id": "u1"})
    mongo.insert("trips", {"user_id": "u1"})
    mongo.delete("trips", 2)

    row = mongo.insert("trips", {"user_id": "u1"})

    assert row["id"] == 3
    assert mongo.get("trips", 3) == row
    assert mongo.get("trips", 2) is None


def test_each_collection_counts_its_own_ids(mongo):
    assert mongo.insert("trips", {})["id"] == 1
    assert mongo.insert("bookings", {})["id"] == 1
    assert mongo.insert("trips", {})["id"] == 2


def test_find_filters_in_id_order_and_update_merges(mongo):
    mongo.insert("trips", {"user_id": "u1", "trip_destination": "Rome"})
    mongo.insert("trips", {"user_id": "u2", "trip_destination": "Paris"})
    mongo.insert("trips", {"user_id": "u1", "trip_destination": "Porto"})

    assert [r["trip_destination"] for r in mongo.find("trips", {"user_id": "u1"})] == ["Rome", "Porto"]

    updated = mongo.update("trips", 1, {"budget": 500.0})
    assert updated["trip_destination"] == "Rome" and updated["budget"] == 500.0
    assert mongo.update("trips", 99, {"budget": 1.0}) is None


def test_deleting_a_trip_deletes_everything_under_it(mongo):
    repo = Repo(mongo, "u1")
    trip, itinerary = repo.create_trip(TRIP)
    repo.add_item(itinerary["id"], ITEM)
    repo.add_booking(trip["id"], BOOKING)

    repo.delete_trip(trip["id"])

    for coll in ("trips", "itineraries", "items", "bookings"):
        assert mongo.find(coll) == []


def test_a_repo_cannot_see_or_change_another_users_data(mongo):
    mine = Repo(mongo, "u1")
    trip, itinerary = mine.create_trip(TRIP)
    booking = mine.add_booking(trip["id"], BOOKING)
    other = Repo(mongo, "u2")

    assert other.trips() == [] and other.trip(trip["id"]) is None
    assert other.booking(booking["id"]) is None
    other.delete_trip(trip["id"])

    assert mine.trip(trip["id"]) == trip
