
"""
Conversations that survive a restart: what a new process needs to carry on where the last one
stopped. Kept in the same DocStore as the trips (so in MongoDB when the trips are).

One document per conversation, in the "conversations" collection:
  - previous_id: the id of the model's last reply, which the next message continues from;
  - state_json: Claude only (its API keeps nothing, see llm.ClaudeModel): the system prompt,
    the messages and the calls still without a result, as a JSON string. Gemini's server keeps
    the conversation, so for it previous_id is enough;
  - messages, answers: what the web page shows and what it still has to send the model;
  - provider and model: a conversation is only resumed by the model that began it.

  """

import datetime
import json
from typing import Any

from capstone_project import config, llm
from capstone_project.storage import Doc, DocStore

COLLECTION = "conversations"


def _identity(model: Any) -> tuple[str, str]:
    """ Who is talking: a conversation is not carried over to another provider or model. """
    return config.PROVIDER, getattr(model, "model", config.MODEL)


class Conversations:
    """ One user's saved conversations. Only the newest `keep` are kept. """

    def __init__(self, store: DocStore, user_id: str, keep: int = 10) -> None:
        """ Initializes conversation storage for a user with a maximum history limit. """
        self.store, self.user_id, self.keep = store, user_id, keep

    def _rows(self) -> list[Doc]:
        """ Retrieves all stored conversations belonging to the current user. """
        return self.store.find(COLLECTION, {"user_id": self.user_id})

    def save(
        self,
        model: Any,
        conversation_id: str,
        previous_id: str | None,
        messages: list[dict[str, Any]],
        answers: list[str],
    ) -> None:
        """ Creates or updates a conversation: call it after every message."""
        state = llm.export_state(model, previous_id)
        provider, name = _identity(model)
        fields: Doc = {
            "conversation_id": conversation_id,
            "provider": provider,
            "model": name,
            "previous_id": previous_id,
            "state_json": json.dumps(state, ensure_ascii=False) if state else None,
            "messages": messages,
            "answers": answers,
            "updated": datetime.datetime.now(datetime.UTC).isoformat(),
        }
        existing = [r for r in self._rows() if r["conversation_id"] == conversation_id]
        if existing:
            self.store.update(COLLECTION, existing[0]["id"], fields)
        else:
            self.store.insert(COLLECTION, {"user_id": self.user_id, **fields})
        self._prune()

    def _prune(self) -> None:
        """ Deletes conversations exceeding the configured history limit. """
        rows = sorted(self._rows(), key=lambda r: (r["updated"], r["id"]), reverse=True)
        for row in rows[self.keep:]:
            self.store.delete(COLLECTION, row["id"])

    def resume(self, model: Any) -> dict[str, Any] | None:
        """ Loads the user's newest conversation into `model` and return what the interface needs
        ({"id", "previous_id", "messages", "answers"}), or None when there is nothing to resume:
        no conversation, one of another model, or one whose saved state cannot be read. """
        rows = self._rows()
        if not rows:
            return None
        row = max(rows, key=lambda r: (r["updated"], r["id"]))
        if (row["provider"], row["model"]) != _identity(model):
            return None
        try:
            state = json.loads(row["state_json"]) if row.get("state_json") else None
        except ValueError:
            return None
        if not llm.restore_state(model, row["previous_id"], state):
            return None
        return {
            "id": row["conversation_id"],
            "previous_id": row["previous_id"],
            "messages": row.get("messages") or [],
            "answers": row.get("answers") or [],
        }
