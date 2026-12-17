
"""The data: the JSON store, and the Repo on top of it (ownership, cascades, ids never reused)."""

from capstone_project.storage import JsonDocStore, Repo

TRIP = {"trip_destination": "Lisbon", "start_date": "2027-03-10", "end_date": "2027-03-13",
        "travellers": 2}
ITEM = {"title": "Lunch", "kind": "restaurant", "day": "2027-03-11", "start": "12:30",
        "end": "13:30"}
BOOKING = {"type": "accommodation", "title": "Hotel Alfama Boutique", "start_date": "2027-03-10",
           "cost": 389.0}


# DocStore


def test_a_new_document_never_gets_a_deleted_documents_id(store):
    store.insert("trips", {"user_id": "u1"})
    store.insert("trips", {"user_id": "u1"})
    store.delete("trips", 2)

    row = store.insert("trips", {"user_id": "u1"})

    assert row["id"] == 3  # not 2: an id the model saw earlier can never hit a newer row
    assert store.get("trips", 2) is None


def test_each_collection_counts_its_own_ids(store):
    assert store.insert("trips", {})["id"] == 1
    assert store.insert("bookings", {})["id"] == 1
    assert store.insert("trips", {})["id"] == 2


def test_find_filters_and_update_merges(store):
    store.insert("trips", {"user_id": "u1", "trip_destination": "Rome"})
    store.insert("trips", {"user_id": "u2", "trip_destination": "Paris"})

    assert [r["trip_destination"] for r in store.find("trips", {"user_id": "u1"})] == ["Rome"]
    assert len(store.find("trips")) == 2

    updated = store.update("trips", 1, {"budget": 500.0})
    assert updated["trip_destination"] == "Rome" and updated["budget"] == 500.0
    assert store.update("trips", 99, {"budget": 1.0}) is None


def test_the_file_keeps_the_data_and_the_counters_between_runs(tmp_path):
    path = tmp_path / "voyager.json"
    JsonDocStore(path).insert("trips", {"trip_destination": "Rome"})
    JsonDocStore(path).delete("trips", 1)

    again = JsonDocStore(path)

    assert again.get("trips", 1) is None
    assert again.insert("trips", {"trip_destination": "Paris"})["id"] == 2


# Repo


def test_a_trip_is_created_with_its_one_itinerary(store):
    repo = Repo(store, "u1")

    trip, itinerary = repo.create_trip(TRIP)

    assert itinerary["trip_id"] == trip["id"]
    assert repo.itinerary(trip["id"]) == itinerary
    assert len(store.find("itineraries")) == 1


def test_a_repo_registers_its_user_once(store):
    Repo(store, "u1")
    Repo(store, "u1")

    assert len(store.find("users", {"user_id": "u1"})) == 1


def test_deleting_a_trip_deletes_everything_under_it(store):
    repo = Repo(store, "u1")
    trip, itinerary = repo.create_trip(TRIP)
    repo.add_item(itinerary["id"], ITEM)
    repo.add_booking(trip["id"], BOOKING)

    repo.delete_trip(trip["id"])

    for coll in ("trips", "itineraries", "items", "bookings"):
        assert store.find(coll) == []


def test_deleting_a_trip_leaves_another_trip_alone(store):
    repo = Repo(store, "u1")
    first, _ = repo.create_trip(TRIP)
    second, itinerary = repo.create_trip({**TRIP, "trip_destination": "Rome"})
    repo.add_item(itinerary["id"], ITEM)

    repo.delete_trip(first["id"])

    assert [t["trip_destination"] for t in repo.trips()] == ["Rome"]
    assert len(repo.items(itinerary["id"])) == 1


def test_a_new_trip_never_gets_a_deleted_trips_id(store):
    repo = Repo(store, "u1")
    trip, _ = repo.create_trip(TRIP)
    repo.delete_trip(trip["id"])

    new, _ = repo.create_trip(TRIP)

    assert new["id"] == trip["id"] + 1


def test_a_repo_cannot_see_or_change_another_users_data(store):
    mine = Repo(store, "u1")
    trip, itinerary = mine.create_trip(TRIP)
    item = mine.add_item(itinerary["id"], ITEM)
    booking = mine.add_booking(trip["id"], BOOKING)
    other = Repo(store, "u2")

    assert other.trips() == []
    assert other.trip(trip["id"]) is None and other.itinerary(trip["id"]) is None
    assert other.item(item["id"]) is None and other.booking(booking["id"]) is None
    assert other.update_trip(trip["id"], {"budget": 1.0}) is None
    other.delete_trip(trip["id"])
    other.delete_item(item["id"])
    other.delete_booking(booking["id"])

    assert mine.trip(trip["id"]) == trip  # nothing changed, nothing deleted
    assert mine.item(item["id"]) == item and mine.booking(booking["id"]) == booking


def test_items_come_back_in_day_and_time_order(store):
    repo = Repo(store, "u1")
    _, itinerary = repo.create_trip(TRIP)
    repo.add_item(itinerary["id"], {**ITEM, "title": "Dinner", "day": "2027-03-12", "start": "20:00", "end": "21:00"})
    repo.add_item(itinerary["id"], {**ITEM, "title": "Lunch"})
    repo.add_item(itinerary["id"], {**ITEM, "title": "Breakfast", "start": "08:00", "end": "09:00"})

    assert [i["title"] for i in repo.items(itinerary["id"])] == ["Breakfast", "Lunch", "Dinner"]


def test_deleting_a_booking_keeps_the_item_that_pointed_at_it(store):
    repo = Repo(store, "u1")
    trip, itinerary = repo.create_trip(TRIP)
    booking = repo.add_booking(trip["id"], BOOKING)
    item = repo.add_item(itinerary["id"], {**ITEM, "booking_id": booking["id"]})

    repo.delete_booking(booking["id"])

    assert repo.booking(booking["id"]) is None
    assert repo.item(item["id"])["booking_id"] is None
