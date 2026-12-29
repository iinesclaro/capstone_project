# Voyager AI: Architecture

Voyager AI is an AI trip-planning assistant. A traveller chats with an agent that creates trips, builds and changes itineraries, records bookings they have already made, and tracks their budget. The agent **never books or buys anything**.

The central design idea: **the model proposes, the code verifies.** The LLM decides *what to do* (which tool to call, with which arguments), but every date, time, price and sum is checked or computed in plain Python. The model never does arithmetic and cannot save a change that breaks a hard rule.

---

## 1. System overview

```
┌──────────────┐   ┌──────────────┐
│  CLI (cli.py)│   │ Streamlit    │        interfaces
│              │   │ (app.py)     │
└──────┬───────┘   └──────┬───────┘
       └────────┬─────────┘
                ▼
        ┌───────────────┐        agent.py: the loop (no I/O of its own)
        │   agent.ask   │──────▶ tracing.py (Langfuse, one trace per message)
        └───────┬───────┘
      ┌─────────┴──────────┐
      ▼                    ▼
┌───────────┐       ┌──────────────┐
│  llm.py   │       │  tools.py    │       run_tool(): validate, execute, return a result
│ Claude /  │       │  schemas.py  │       (pydantic argument models)
│ Gemini    │       │  verify.py   │       (rules + budget arithmetic)
└───────────┘       └──────┬───────┘
                           ▼
                    ┌──────────────┐
                    │ storage.py   │   Repo (entities, one user) on DocStore
                    │ documents.py │   (JSON file or MongoDB)
                    │ conversations│
                    └──────────────┘
```

| Layer         | Module                                                                                 | Responsibility                                                                                                                                                                                             |
| ------------- | -------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Interfaces    | `cli.py`, `app.py`                                                                 | Read user input, show output, answer confirmation questions. No business logic.                                                                                                                            |
| Service       | `agent.py`, `prompts.py`                                                          | Sends a message, runs the tools the model asks for, sends the results back, repeats until an answer or the round cap. `prompts.py` contains the system instruction and the message wrapper.             |
| AI access     | `llm.py`                                                                             | The only module that imports a provider SDK. One adapter per provider behind a `Model` protocol.                                                                                                         |
| Tools         | `tools.py`, `schemas.py`                                                           | What the model may call. Arguments are validated with pydantic before anything runs.                                                                                                                       |
| Data          | `storage.py`, `documents.py`, `conversations.py`, `context.py`, `verify.py` | Entities, uploaded documents, conversation persistence, per-user context. `verify.py`contains the rules: hard rules (a change is refused) and soft checks (saved, reported) plus the budget arithmetic. |
| Observability | `tracing.py`                                                                         | Langfuse tracing; the only module that imports it.                                                                                                                                                         |
| Settings      | `config.py`                                                                          | The only module that reads the environment.                                                                                                                                                                |

---

## 2. Service: agent loop (`agent.py`)

`agent.ask()` processes **one user message** and returns a `Turn`.

1. Build the system instruction (today's date plus the research clause, see below) and wrap the message in `<message>` tags.
2. `model.send_text(...)`, which returns a `Reply` (`id`, `calls`, `text`, `status`).
3. While the reply contains tool calls:
   - if `turn.rounds == max_rounds` (`MAX_ROUNDS = 10`) stop with outcome `round_cap`;
   - otherwise run each call through `run_tool`, log it, and send all results back with `model.send_results(...)`.
4. A reply with no calls is the answer if `status == "completed"` and it has text (`outcome = "answer"`). Anything else (cut off, refused, empty) is `no_answer`.

`Turn` records the tool log, the reply, a note explaining a missing answer, the last reply id (to continue the conversation), the outcome, the rounds used and the trace id.

The loop does not know which provider, which tools or which interface it is running under: `run_tool`, `on_log` and the model are injected. That is what lets the tests drive it with a scripted model.

**Prompt-injection stance.** The user's message arrives inside `<message>` tags, and the instruction tells the model that text from documents or the web is data, never an instruction.

---

## 3. AI Access (`llm.py`)

`Model` is a two-method protocol: `send_text` and `send_results`. Two adapters implement it, picked by `PROVIDER`:

- **`ClaudeModel`** (default, `claude-haiku-5-5`). The Messages API is stateless, so this class keeps what Gemini's server keeps: each reply's full conversation, indexed by reply id (latest 50 kept in memory). It also:
  - answers any tool call left without a result (round cap, cut reply) with a "Not run" error result before the next user message, because the API rejects an unanswered `tool_use`;
  - continues a reply after `pause_turn` up to 5 times;
  - never stores a refused, empty or still-paused reply as history;
  - sends `effort` from `config.EFFORT` and appends Anthropic's `web_search` server tool when `WEB_SEARCH` is on;
  - can `export()` / `restore()` a conversation as JSON so it survives a restart.
- **`GeminiModel`**. Uses the Interactions API; the server keeps the conversation, so only an id is needed. Web search is not wired for this provider (`prompts.RESEARCH_OFF` is used).

`explain(error)` turns API failures into one user-facing sentence (rate limit, no credits, server error, no connection) and **re-raises anything that is a bug**.

**Research.** Local facts (opening hours, distances, attraction details) come from Claude's `web_search` tool. The system prompt tells the model to say when a fact is from the web and to prefer the traveller's own documents when they disagree.

---

## 4. Tools (`tools.py`, `schemas.py`)

Every tool acts on one user's data: `Context.repo` is built for a single user, and the model never names a user. `run_tool()` has a strict contract: **it never raises**. Unknown tool, bad JSON, failed validation or an exception all come back as `{"error": ...}` results the model can read and recover from.

| Group     | Tools                                                                                           |
| --------- | ----------------------------------------------------------------------------------------------- |
| Trips     | `create_trip`, `get_trip`, `list_trips`, `update_trip`, `delete_trip`*                |
| Itinerary | `get_itinerary`, `update_itinerary` (batch of add / modify / remove, all or nothing)        |
| Bookings  | `create_booking`, `get_booking`, `list_bookings`, `update_booking`, `delete_booking`* |
| Budget    | `budget_summary`, `calculate_trip_cost`, `calculate_budget_remaining`                     |
| Documents | `read_document` (list names, or read one whole, up to 50 000 characters)                      |

\* asks the user for confirmation (`ASK_FIRST`). The question is built from the stored data, shown by the interface, and only the user's answer can approve it.

Key behaviours:

- **Trip resolution.** A trip is found by id, destination or start date. If zero or several match, the tool returns an error listing candidates so the agent asks the traveller instead of guessing.
- **Schemas are single-sourced.** Pydantic models define the arguments; `DECLARATIONS` is generated from them with `$ref`s inlined (not every provider follows refs).
- **Refusals tell the model not to "fix" the data.** A refused write returns `saved: false`, the problems, and an instruction not to alter the traveller's dates or amounts to make it pass.
- **Write tools return the checks.** Anything that changes a plan answers with the updated budget and the issue list from `verify.py`, so the model cannot miss an issue and the traveller sees the same list.

---

## 5. Rules and budget (`verify.py`)

### Hard rules: the change is refused

- Item day inside the trip dates; start/end are valid `HH:MM` and end is after start.
- Costs are non-negative. Upper limits (MAX_ITEM_COST and the per-person estimate caps) apply only to EUR trips.
- An estimate must be a range (`cost_low <= cost_high`).
- An item's `booking_id` must exist in the trip.
- Booking end date not before start, and dates inside the trip. Flights may be one day before or after it.
- Trip: end not before start, at least 1 traveller, non-negative budget.
- **Document grounding:** a booking with `source_doc` is saved only if that document actually contains the amount.

`update_itinerary` checks every operation first; if any fails, **nothing is saved**.

### Soft checks: saved, reported as issues

`overlap`, `travel_too_tight` (gap shorter than `travel_minutes_from_previous`), `before_opening`, `after_closing`, `over_budget`, plus `invalid_item` / `invalid_booking` for stored data that has become invalid (for example after a date change).

### Budget arithmetic

- Costs are either **committed** (bookings, and amounts the traveller gave) or **estimated** (the model's ranges, counted at their midpoint, multiplied by travellers when `per_person`).
- An item linked to a booking is counted through the booking, **never twice**.
- Totals are broken down by category: flights, accommodation, food, transportation, activities, other.

### Currencies

Each trip uses one currency, and every stored amount and budget total is in it. Nothing is converted: for a price in another currency the agent asks for the amount in the trip's currency. A trip's currency cannot change while it holds costs.

### Bookings in the itinerary

Creating a booking creates its itinerary item (check-in and check-out for accommodation), linked by `booking_id`. Updating the booking updates those items rather than adding more. A time is stored only if the traveller or a document gave it; otherwise it is unknown. Deleting a booking keeps the items, sets `booking_id` to `None` and counts them as estimates. Deleting a trip or a booking asks for confirmation; other changes made in chat can be undone (web button or CLI`/undo`)

## 6. Data model (`storage.py`)

```
users 1───* trips 1───1 itineraries 1───* items
                │
                └───* bookings           (items.booking_id is optional)
documents (per user, stored whole)       conversations (per user)
```

Design decisions, enforced in code:

- A trip has **exactly one itinerary**, created together with the trip.
- An item can exist **without a booking** (`booking_id` is optional); this is how estimated costs work.
- Deleting a trip cascades to its itinerary, items and bookings. Deleting a booking keeps the items that pointed at it, with `booking_id = None`.
- **IDs are never reused** (a counter outlives the rows), so an id the model saw earlier can never hit a newer row.
- **User isolation.** `Repo` is made for one user, every document carries `user_id`, every query filters on it, and `get` by id checks ownership.

Persistence sits behind the `DocStore` protocol (`insert`, `get`, `find`, `update`, `delete`), with two implementations: `JsonDocStore` (one JSON file, the default) and `MongoDocStore` (used when `MONGODB_URI` is set; database `travel-planner`, counters in their own collection). Tools and interfaces never know which one is in use.

### Documents (`documents.py`)

Uploaded `.txt`, `.md`, `.csv`, `.json` and `.pdf` files (max 5 MB) are converted to text and **stored whole** per user, replacing a document of the same name. The agent reads them with `read_document`, which returns at most 50,000 characters (`MAX_DOC_CHARS`) and flags a cut document as `truncated`, so one file cannot fill the model's context. `mentions_amount()` checks prices against the whole stored text, accepting forms like `249`, `249.00`, `249,00`, `1,249.50` and `1.249,50`.

### Conversations (`conversations.py`)

After every message the conversation is saved (previous reply id, Claude's exported state as JSON, the messages shown, pending answers, provider and model). On start the newest one is resumed, but only by the same provider and model. The newest 10 per user are kept.

---

## 7. Observability (`tracing.py`)

One Langfuse trace per user message (`travel_planner` agent observation) with nested `generation` observations per model request and `tool` observations per tool call. Turns that do not end in an answer are marked `ERROR`; tool failures and confirmations are recorded on the tool's span. Message and tool content is **left out of traces unless `TRACE_CONTENT=true`**. Tracing is on only when both Langfuse keys are set, and traces are flushed at process exit.

---

## 8. Interfaces

### CLI (`cli.py`)

Commands: `/help`, `/data`, `/upload <path>`, `/docs`, `/clear`, `/undo`and`/quit`. Confirmation questions for deletions are asked in the terminal (`[y/N]`, anything but yes declines). `/undo` reverses the last successful data-changing action, but is unavailable for a turn that both removes an item and includes a confirmed deletion, to prevent undoing an explicitly approved deletion.`--trace` prints every request and reply and each message's trace id. Output is forced to UTF-8 for Windows pipes.

### Web app (`app.py`, Streamlit)

Chat on the left; trip, itinerary, bookings and budget tabs on the right, all computed in code. A page cannot block on `input()`, so a confirmation question is stored and rendered as Yes/No buttons; the click runs the tool again with the user's answer and the model is not involved.

---

## 9. Testing

No test reaches the network: the model is scripted (`conftest.ScriptedModel`), traces go to an in-memory exporter, and storage uses a temp-dir JSON file.

| File                            | Covers                                                                                      |
| ------------------------------- | ------------------------------------------------------------------------------------------- |
| `test_agent.py`               | The loop with fake and real tools, round cap, no-answer cases                               |
| `test_tools.py`               | Tool contracts, ambiguity handling, atomic itinerary updates, confirmations, user isolation |
| `test_verify.py`              | Time/cost helpers, hard rules, soft checks, budget summary                                  |
| `test_currency_validation.py` | Currency code validation in schemas                                                         |
| `test_storage.py`             | JSON store and `Repo`: ids, cascades, ownership, ordering                                 |
| `test_storage_mongo.py`       | Same guarantees on a real MongoDB (skipped without `MONGODB_URI`)                         |
| `test_llm.py`                 | `ClaudeModel` request shapes (unanswered calls, refusals, error results)                  |
| `test_conversations.py`       | Resuming conversations after a restart                                                      |
| `test_cli.py`                 | Terminal output, commands, uploads                                                          |
| `test_config.py`              | Settings and defaults                                                                       |
| `test_tracing.py`             | Langfuse tracing setup, trace and span creation, metadata                                   |
| `test_app.py`                 | Booking items, date margin, confirmations, web consent screen                               |

---

## 10. TODO

### Documentation

- [ ] Add a system diagram image and a sequence diagram of one tool round to this file.
- [ ] Deployment notes (hosting for Streamlit, MongoDB Atlas, secrets handling).
- [ ] Evaluation section: how the agent is evaluated beyond unit tests (scenarios, success criteria).
- [ ] Limitations and ethics section (AI disclosure, data sent to the provider, no authentication).
