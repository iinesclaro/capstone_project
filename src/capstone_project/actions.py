""" What the web page does besides chatting: undo, delete-button answers, data export and erasure. """

import json

from capstone_project import tools, tracing

PLAN = ("trips", "itineraries", "items", "bookings")
ALL = (*PLAN, "documents", "conversations", "users")
UNDONE = "I undid the last change to the plan."  # told to the model with the next message


def _rows(store, user_id, coll):
    """ Retrieves all documents in a collection belonging to a specific user. """
    return store.find(coll, {"user_id": user_id})


def snapshot(store, user_id):
    """ Creates a snapshot of the user's planning data for undo operations. """
    return {c: [dict(r) for r in _rows(store, user_id, c)] for c in PLAN}


def restore(store, user_id, before):
    """ Puts the plan back as it was: additions removed, changes and removals reverted. """
    for coll in PLAN:
        now = {r["id"]: r for r in _rows(store, user_id, coll)}
        old = {r["id"]: r for r in before[coll]}
        for row_id in now.keys() - old.keys():
            store.delete(coll, row_id)
        for row_id, row in old.items():
            if now.get(row_id) != row:
                if row_id in now:
                    store.delete(coll, row_id)
                store.insert(coll, dict(row))


def export(store, user_id):
    """ Exports the user's stored data as formatted JSON, excluding password hashes. """
    data = {c: _rows(store, user_id, c) for c in ALL}
    data["users"] = [{k: v for k, v in r.items() if k != "password_hash"} for r in data["users"]]
    return json.dumps(data, ensure_ascii=False, indent=2, default=str)


def erase(store, user_id):
    """ Deletes all stored documents belonging to the specified user. """
    for coll in ALL:
        for row in _rows(store, user_id, coll):
            store.delete(coll, row["id"])


def compose(answers, prompt):
    """ The message for the model: what happened by button clicks, then what was typed. """
    return "\n".join([*answers, prompt])


def confirm_click(ctx, name, arguments, question, yes, conversation_id):
    """ Runs a tool again with the user's answer. The model is not asked. """
    said = "Yes" if yes else "No"
    with tracing.agent_turn(said, conversation_id) as root:
        with tracing.tool_call(name, "click", arguments) as span:
            # The question is rebuilt from the data: if it changed, it differs, so no delete.
            result = tools.run_tool(name, arguments, ctx, lambda q: yes and q == question)
            tracing.tool_result(span, result)
        line = f"Answered {said} to: {question} Result: {json.dumps(result)[:300]}"
        tracing.end_turn(root, "answer", 0, line)
    return line
