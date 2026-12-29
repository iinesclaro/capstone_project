"""The tools' contracts: what run_tool() returns, and what it leaves in the data."""

from capstone_project import tools
from capstone_project.documents import DocumentIndex
from capstone_project.storage import Repo


def no(question):
    return False


def run(ctx, name, arguments, confirm=no):
    return tools.run_tool(name, arguments, ctx, confirm)


def add(ctx, **fields):
    item = {"op": "add", "title": "Lunch", "kind": "restaurant", "day": "2027-03-11",
            "start": "12:30", "end": "13:30", "cost_source": "estimated", "cost_low": 15,
            "cost_high": 25, "per_person": True, **fields}
    return run(ctx, "update_itinerary", {"operations": [item]})


HOTEL = {"type": "accommodation", "title": "Hotel Alfama Boutique", "start_date": "2027-03-10",
         "end_date": "2027-03-13", "cost": 389, "source_doc": "hotel.txt"}


def test_an_unknown_tool_and_invalid_arguments_are_error_results(ctx):
    assert run(ctx, "book_flight", {})["error"].startswith("There is no tool called book_flight.")
    assert run(ctx, "create_booking", {**HOTEL, "type": "spa"})["error"].startswith("Invalid type")


def test_the_only_trip_is_found_without_naming_it(ctx):
    assert run(ctx, "get_trip", {})["trip"]["trip_destination"] == "Lisbon"


def test_with_two_trips_the_agent_must_say_which(ctx):
    run(ctx, "create_trip", {"trip_destination": "Rome", "start_date": "2027-08-01", "end_date": "2027-08-07"})
    ambiguous = run(ctx, "get_itinerary", {})
    assert "Ask the traveller which trip" in ambiguous["error"] and len(ambiguous["trips"]) == 2
    assert run(ctx, "get_trip", {"trip_ref_destination": "rome"})["trip"]["trip_destination"] == "Rome"
    assert run(ctx, "get_trip", {"trip_ref_start_date": "2027-03-10"})["trip"]["trip_destination"] == "Lisbon"


def test_items_are_added_and_the_checks_and_budget_come_back_with_them(ctx):
    result = add(ctx)
    assert result["saved"] is True and result["added_ids"] == [1]
    assert result["issues"] == [] and result["budget"]["estimated"] == 40.0  # 20 x 2 travellers


def test_one_bad_operation_saves_none_of_them(ctx):
    good = {"op": "add", "title": "Museum", "kind": "attraction", "day": "2027-03-11",
            "start": "10:00", "end": "11:00", "cost_low": 5, "cost_high": 10}
    bad = {**good, "title": "Castle", "day": "2027-04-01"}
    result = run(ctx, "update_itinerary", {"operations": [good, bad]})
    assert result["saved"] is False
    assert result["problems"]
    trip = ctx.repo.trips()[0]
    assert ctx.repo.items(ctx.repo.itinerary(trip["id"])["id"]) == []


def test_an_overlap_is_saved_but_reported(ctx):
    add(ctx)
    result = add(ctx, title="Museum", kind="attraction", start="13:00", end="15:00")
    assert [i["code"] for i in result["issues"]] == ["overlap"]


def test_modifying_and_removing_items(ctx):
    add(ctx)
    moved = run(ctx, "update_itinerary", {"operations": [{"op": "modify", "id": 1, "start": "13:00",
                                                          "end": "14:00"}]})
    assert moved["items"][0]["start"] == "13:00"
    gone = run(ctx, "update_itinerary", {"operations": [{"op": "remove", "id": 1}]})
    assert gone["items"] == []
    assert run(ctx, "update_itinerary", {"operations": [{"op": "remove", "id": 9}]})["saved"] is False


def test_a_booked_price_is_saved_only_if_the_document_has_it(ctx):
    result = run(ctx, "create_booking", HOTEL)
    assert result.get("saved") is True and result["booking"]["cost"] == 389
    wrong = run(ctx, "create_booking", {**HOTEL, "cost": 250})
    assert wrong["saved"] is False
    assert wrong["problems"] == ["hotel.txt does not contain the amount 250.00"]
    assert len(ctx.repo.bookings(1)) == 1


def test_a_booking_takes_priority_over_an_estimate_for_the_same_item(ctx):
    booking_id = run(ctx, "create_booking", HOTEL)["booking"]["id"]
    add(ctx, title="Hotel stay", kind="other", cost_low=None, cost_high=None, booking_id=booking_id)
    cost = run(ctx, "calculate_trip_cost", {})
    assert cost["total"] == 389.0 and cost["committed"] == 389.0


def test_budget_tools_do_the_arithmetic_in_code(ctx):
    run(ctx, "create_booking", HOTEL)
    remaining = run(ctx, "calculate_budget_remaining", {})
    assert (remaining["budget"], remaining["total"], remaining["remaining"]) == (600.0, 389.0, 211.0)
    assert run(ctx, "budget_summary", {})["by_category"]["accommodation"]["committed"] == 389.0


def test_a_declined_deletion_changes_nothing_and_a_yes_deletes(ctx):
    declined = run(ctx, "delete_trip", {})
    assert declined["deleted"] is False and ctx.repo.trips()
    questions = []

    def yes(question):
        questions.append(question)
        return True

    run(ctx, "delete_trip", {}, yes)
    assert questions[0].startswith("Delete the trip to Lisbon") and ctx.repo.trips() == []


def test_deleting_a_booking_asks_first(ctx):
    run(ctx, "create_booking", HOTEL)
    assert run(ctx, "delete_booking", {"booking_id": 1})["deleted"] is False
    assert run(ctx, "delete_booking", {"booking_id": 1}, lambda q: True)["deleted"]["id"] == 1


def test_the_model_cannot_reach_another_users_trip(ctx, store):
    booking_id = run(ctx, "create_booking", HOTEL)["booking"]["id"]
    other = tools.Context(Repo(store, "u2"), DocumentIndex(store, "u2"))

    result = run(other, "get_trip", {"trip_id": 1})
    assert result["error"] == "No trip has id 1." and "trip" not in result
    assert run(other, "get_booking", {"booking_id": booking_id})["error"].startswith("No booking")
    assert run(other, "delete_trip", {}, lambda q: True).get("deleted") is not True

    assert ctx.repo.trips() and ctx.repo.bookings(1)


def test_read_document_lists_the_documents_or_reads_one_in_full(ctx):
    assert run(ctx, "read_document", {})["documents"] == ["hotel.txt"]
    assert "389.00" in run(ctx, "read_document", {"name": "hotel.txt"})["content"]
    assert run(ctx, "read_document", {"name": "nope.txt"})["error"].startswith("No document")

ROME = {"trip_destination": "Rome", "start_date": "2027-08-01", "end_date": "2027-08-07"}


def test_deleting_a_trip_deletes_only_the_documents_of_its_bookings(ctx):
    run(ctx, "create_booking", HOTEL)  # Lisbon, from hotel.txt
    ctx.docs.add("rome.txt", "Hotel Roma. Total paid: 120.00 EUR.")
    ctx.docs.add("notes.txt", "Packing list, no booking uses this.")
    run(ctx, "create_trip", ROME)
    run(ctx, "create_booking", {"type": "accommodation", "title": "Hotel Roma",
                                "start_date": "2027-08-01", "cost": 120,
                                "source_doc": "rome.txt", "trip_ref_destination": "rome"})
    questions = []

    def yes(question):
        questions.append(question)
        return True

    result = run(ctx, "delete_trip", {"trip_ref_destination": "lisbon"}, yes)

    assert "hotel.txt" in questions[0] and "rome.txt" not in questions[0]
    assert result["documents_deleted"] == ["hotel.txt"]
    assert ctx.docs.names() == ["notes.txt", "rome.txt"]
    assert [t["trip_destination"] for t in ctx.repo.trips()] == ["Rome"]


def test_a_document_another_trip_also_uses_is_kept(ctx):
    run(ctx, "create_booking", HOTEL)
    run(ctx, "create_trip", ROME)
    run(ctx, "create_booking", {**HOTEL, "start_date": "2027-08-01", "end_date": "2027-08-03",
                                "trip_ref_destination": "rome"})  # same hotel.txt

    result = run(ctx, "delete_trip", {"trip_ref_destination": "lisbon"}, lambda q: True)

    assert result["documents_deleted"] == []
    assert ctx.docs.names() == ["hotel.txt"]


def test_a_declined_trip_deletion_keeps_the_documents(ctx):
    run(ctx, "create_booking", HOTEL)

    assert run(ctx, "delete_trip", {})["deleted"] is False
    assert ctx.docs.names() == ["hotel.txt"] and ctx.repo.trips()

def test_the_price_check_reads_common_number_formats(ctx):
    cases = [("a.csv", "hotel,389.00", 389), ("b.txt", "Total EUR 1,249", 1249),
             ("c.txt", "Total 1 249,00", 1249), ("d.txt", "Fare 89.4 EUR", 89.4)]
    for name, text, amount in cases:
        ctx.docs.add(name, text)
        assert ctx.docs.mentions_amount(name, amount), text
    ctx.docs.add("e.txt", "Total 1,249.50")
    assert not ctx.docs.mentions_amount("e.txt", 249.50)

def test_a_long_document_is_cut_and_flagged(ctx):
    ctx.docs.add("long.txt", "a" * 60_000)
    result = run(ctx, "read_document", {"name": "long.txt"})
    assert len(result["content"]) == 50_000 and result["truncated"] is True
