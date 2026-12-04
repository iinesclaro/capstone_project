"""What the tests share. No test reaches the network: the model is scripted, the embedder is
offline, and the traces stay in memory."""

import os

import pytest
from langfuse import Langfuse
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from capstone_project import config
from capstone_project.documents import DocumentIndex, HashEmbedder
from capstone_project.storage import JsonDocStore, Repo
from capstone_project.tools import Context

os.environ.pop("LANGFUSE_TRACING_ENABLED", None)
MEMORY = InMemorySpanExporter()
LANGFUSE = Langfuse(public_key="pk-lf-test", secret_key="sk-lf-test", span_exporter=MEMORY)
config.LANGFUSE_PUBLIC_KEY = "pk-lf-test"

BOOKING_DOC = """Hotel Alfama Boutique - booking confirmation
Check-in 2027-03-10, check-out 2027-03-13. Total paid: 389.00 EUR.

Flight TP1234 Porto - Lisbon, 2027-03-10 07:15. Fare 74,50 EUR."""


class ScriptedModel:
    """Stands in for GeminiModel or ClaudeModel: answers with the prepared replies, in order."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.sent = []

    def send_text(self, text, previous_id, instruction):
        self.sent.append(text)
        return self.replies.pop(0)

    def send_results(self, results, previous_id, instruction):
        self.sent.append(results)
        return self.replies.pop(0)


@pytest.fixture
def script():
    return ScriptedModel


@pytest.fixture
def store(tmp_path):
    return JsonDocStore(tmp_path / "voyager.json")


@pytest.fixture
def ctx(store):
    """User u1 with a Lisbon trip (10-13 March 2027, 2 travellers, 600 EUR) and one document."""
    context = Context(repo=Repo(store, "u1"), docs=DocumentIndex(store, "u1", HashEmbedder()))
    context.repo.create_trip({"destination": "Lisbon", "start": "2027-03-10", "end": "2027-03-13",
                              "travellers": 2, "budget": 600.0, "currency": "EUR",
                              "preferences": "food, walking"})
    context.docs.add("hotel.txt", BOOKING_DOC)
    return context


@pytest.fixture
def spans():
    LANGFUSE.flush()
    MEMORY.clear()

    def recorded():
        LANGFUSE.flush()
        return MEMORY.get_finished_spans()

    return recorded
