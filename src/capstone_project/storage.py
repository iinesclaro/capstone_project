""" The data: the only code that reads or writes where it is kept. Two layers.

DocStore is a small collection store with two implementations, a JSON file and MongoDB.
Repo sits on it and is the entity model of the design: users own trips; a trip has bookings
and only one itinerary; an itinerary contains items. A Repo is made for one user and
cannot see another's data: every document carries its user_id and every query filters on it.

Decisions of the design, as code:
  - a trip has only one itinerary (created with the trip);
  - an itinerary item exists without a booking (booking_id is optional);
  - deleting a trip deletes its bookings, itineraries and items;
  - ids are never reused, so an id the model saw earlier can never hit a newer row. """

import json
from pathlib import Path
from typing import Any, Protocol

Doc = dict[str, Any]

class DocStore(Protocol):
    """ Defines a set of methods that a class must implement to be compatible with an interface. """

    def insert(self, coll: str, fields: Doc) -> Doc: ...
    def get(self, coll: str, doc_id: int) -> Doc | None: ...
    def find(self, coll: str, where: Doc | None = None) -> list[Doc]: ...
    def update(self, coll: str, doc_id: int, fields: Doc) -> Doc | None: ...
    def delete(self, coll: str, doc_id: int) -> None: ...


def _match(doc: Doc, where: Doc | None) -> bool:
    return all(doc.get(k) == v for k, v in (where or {}).items())

class JsonDocStore:
    """ Every collection and the id counters, in one JSON file."""

    def __init__(self, path: Path) -> None:
        """ Receives the location of the JSON file. """

        self.path = path

    def _read(self) -> dict[str, Any]:
        """ Reads the JSON file and converts it into a Python dictionary. """

        if not self.path.exists(): # if it does not exist, return an empty structure with the ID counters
            return {"counters": {}}
        return json.loads(self.path.read_text(encoding = "utf-8")) # reads the file, converts it to a Python dictionary

    def _write(self, data: dict[str, Any]) -> None:
        """ Converts a Python dictionary into a JSON file and saves it. """

        self.path.parent.mkdir(parents = True, exist_ok = True)
        self.path.write_text(json.dumps(data, ensure_ascii = False), encoding = "utf-8")

    def insert(self, coll: str, fields: Doc) -> Doc:
        """ Creates a document. """

        data = self._read()
        next_id = data["counters"].get(coll, 0) + 1
        row = {"id": next_id, **fields}
        data["counters"][coll] = next_id  # the counter outlives the rows: an id is never reused
        data.setdefault(coll, []).append(row)
        self._write(data)
        return row

    def get(self, coll: str, doc_id: int) -> Doc | None:
        """ Finds a document with a specific ID. None if it does not exist. """

        return next((r for r in self._read().get(coll, []) if r["id"] == doc_id), None)

    def find(self, coll: str, where: Doc | None = None) -> list[Doc]:
        """ Finds all documents satisfying specified conditions. """

        return [r for r in self._read().get(coll, []) if _match(r, where)]

    def update(self, coll: str, doc_id: int, fields: Doc) -> Doc | None:
        """ Combines the existing document with the new fields. """

        data = self._read()
        updated = None
        rows = []
        for row in data.get(coll, []):
            if row["id"] == doc_id:
                row = {**row, **fields}
                updated = row
            rows.append(row)
        data[coll] = rows
        self._write(data)
        return updated

    def delete(self, coll: str, doc_id: int) -> None:
        """ Creates a collection without the document whose ID matches the specified ID. """

        data = self._read()
        data[coll] = [r for r in data.get(coll, []) if r["id"] != doc_id]
        self._write(data)


class MongoDocStore:
    """ The same, in MongoDB: one collection each, and the counters in their own collection. """

    def __init__(self, uri: str, database: str = "travel-planner") -> None:
        from pymongo import MongoClient  # imported here: the JSON store needs no pymongo

        self.client: Any = MongoClient(uri, serverSelectionTimeoutMS=5000)
        self.db = self.client[database]

    def insert(self, coll: str, fields: Doc) -> Doc:
        from pymongo import ReturnDocument

        counter = self.db["counters"].find_one_and_update(
            {"_id": coll}, {"$inc": {"n": 1}}, upsert=True, return_document=ReturnDocument.AFTER
        )
        assert counter is not None  # upsert with AFTER always returns the counter
        row = {"id": counter["n"], **fields}
        self.db[coll].insert_one(dict(row))
        return row

    def get(self, coll: str, doc_id: int) -> Doc | None:
        return self.db[coll].find_one({"id": doc_id}, {"_id": 0})

    def find(self, coll: str, where: Doc | None = None) -> list[Doc]:
        return list(self.db[coll].find(where or {}, {"_id": 0}).sort("id"))

    def update(self, coll: str, doc_id: int, fields: Doc) -> Doc | None:
        self.db[coll].update_one({"id": doc_id}, {"$set": fields})
        return self.get(coll, doc_id)

    def delete(self, coll: str, doc_id: int) -> None:
        self.db[coll].delete_one({"id": doc_id})


def make_docstore() -> DocStore:
    """ Decides which storage implementation to use. MongoDB when MONGODB_URI is set, the JSON file otherwise. The tools never know which. """
    from capstone_project import config

    if config.MONGODB_URI:
        return MongoDocStore(config.MONGODB_URI)
    return JsonDocStore(config.DATA_DIR / "voyager.json")

class Repo:
    """ The entities, for one user. """

    def __init__(self, store: DocStore, user_id: str) -> None:
        self.store, self.user_id = store, user_id
        if not store.find("users", {"user_id": user_id}):
            store.insert("users", {"user_id": user_id})  # user ID and account info

    def _mine(self, where: Doc | None = None) -> Doc:
        """ A user only accesses its own information. """

        return {"user_id": self.user_id, **(where or {})}

    # trips
    def trips(self) -> list[Doc]:
        """ Returns all trips belonging to the current user. """
        return self.store.find("trips", self._mine())

    def trip(self, trip_id: int) -> Doc | None:
        """ Retrieves a trip by ID and checks that it belongs to the current user (meaning users cannot get each other's trips even if they know their IDs). """

        row = self.store.get("trips", trip_id)
        return row if row and row["user_id"] == self.user_id else None

    def create_trip(self, fields: Doc) -> tuple[Doc, Doc]:
        """ A trip and its itinerary: a trip never exists without one. """
        
        trip = self.store.insert("trips", {"user_id": self.user_id, **fields})
        itinerary = self.store.insert(
            "itineraries", {"user_id": self.user_id, "trip_id": trip["id"], "name": "Itinerary"}
        )
        return trip, itinerary

    def update_trip(self, trip_id: int, fields: Doc) -> Doc | None:
        return self.store.update("trips", trip_id, fields) if self.trip(trip_id) else None

    def delete_trip(self, trip_id: int) -> None:
        """ Cascade delete: the trip, its bookings, its itinerary and its items."""

        if not self.trip(trip_id): # checks if the trip belongs to the current user
            return

        itinerary = self.itinerary(trip_id)

        if itinerary:
            for item in self.items(itinerary["id"]):
                self.store.delete("items", item["id"])

            self.store.delete("itineraries", itinerary["id"])

        for booking in self.bookings(trip_id):
            self.store.delete("bookings", booking["id"])

        self.store.delete("trips", trip_id)

    # itineraries and items
    def itinerary(self, trip_id: int) -> Doc | None:
        rows = self.store.find(
        "itineraries",
        self._mine({"trip_id": trip_id})
    )
        return rows[0] if rows else None

    def items(self, itinerary_id: int) -> list[Doc]:
        rows = self.store.find("items", self._mine({"itinerary_id": itinerary_id}))
        return sorted(rows, key=lambda r: (str(r["day"]), r.get("start") or "99:99", r["id"]))

    def item(self, item_id: int) -> Doc | None:
        row = self.store.get("items", item_id)
        return row if row and row["user_id"] == self.user_id else None

    def add_item(self, itinerary_id: int, fields: Doc) -> Doc:
        return self.store.insert(
            "items", {"user_id": self.user_id, "itinerary_id": itinerary_id, **fields}
        )

    def update_item(self, item_id: int, fields: Doc) -> Doc | None:
        return self.store.update("items", item_id, fields) if self.item(item_id) else None

    def delete_item(self, item_id: int) -> None:
        if self.item(item_id):
            self.store.delete("items", item_id)

    # bookings
    def bookings(self, trip_id: int) -> list[Doc]:
        return self.store.find("bookings", self._mine({"trip_id": trip_id}))

    def booking(self, booking_id: int) -> Doc | None:
        row = self.store.get("bookings", booking_id)
        return row if row and row["user_id"] == self.user_id else None

    def add_booking(self, trip_id: int, fields: Doc) -> Doc:
        return self.store.insert("bookings", {"user_id": self.user_id, "trip_id": trip_id, **fields})

    def update_booking(self, booking_id: int, fields: Doc) -> Doc | None:
        return self.store.update("bookings", booking_id, fields) if self.booking(booking_id) else None

    def delete_booking(self, booking_id: int) -> None:
        """ The booking; an item that pointed at it keeps existing, with no booking. """
        if self.booking(booking_id):
            for item in self.store.find("items", self._mine({"booking_id": booking_id})):
                self.store.update("items", item["id"], {"booking_id": None})
            self.store.delete("bookings", booking_id)