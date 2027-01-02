# Voyager AI: Architecture

Voyager AI is an AI trip-planning assistant. A traveller chats with an agent that creates trips, builds and changes itineraries, records bookings they have already made, and tracks their budget. The agent **never books or buys anything**.

The central design idea: **the model proposes, the code verifies.** The LLM decides *what to do* (which tool to call, with which arguments), but every date, time, price and sum is checked or computed in plain Python. The model never does arithmetic and cannot save a change that breaks a hard rule.

---

## 1. System overview

```mermaid
flowchart TB
    user([Traveller])
    subgraph ui["Interfaces"]
        cli["cli.py (terminal)"]
        web["app.py + ui.py + auth_ui.py (Streamlit)"]
    end
    subgraph logic["Application logic"]
        agent["agent.py: agent loop<br/>prompts.py"]
        actions["actions.py: undo, export, erase"]
        auth["auth.py: accounts, password hashing"]
    end
    subgraph ai["AI access"]
        llm["llm.py: Claude / Gemini"]
    end
    subgraph toolset["Tools and rules"]
        tools["tools.py + schemas.py"]
        verify["verify.py"]
    end
    subgraph data["Data"]
        repo["storage.py, documents.py,<br/>conversations.py"]
    end
    provider[("Model API<br/>+ web search (Claude)")]
    db[("JSON file or MongoDB")]
    langfuse[("Langfuse")]

    user --> cli & web
    cli & web --> agent
    cli & web --> actions
    web --> auth
    auth --> repo
    agent --> llm --> provider
    agent --> tools
    tools --> verify
    tools --> repo --> db
    actions --> repo
    actions --> tools
    agent & llm & tools & actions -.-> tracing["tracing.py"] -.-> langfuse
```

| Layer         | Module                                                                                 | Responsibility                                                                                                                                                                                             |
| ------------- | -------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Interfaces    | `cli.py`, `app.py`, `ui.py`, `auth_ui.py`                                      | Read user input, show output, answer confirmation questions. No business logic.                                                                                                                            |
| Service       | `agent.py`, `prompts.py`, `actions.py`, `auth.py`                              | Runs the agent loop (`prompts.py` holds the system instruction and message wrapper), the web buttons' actions (undo, export, erase) and accounts.                                                        |
| AI access     | `llm.py`                                                                             | The only module that imports a provider SDK. One adapter per provider behind a `Model` protocol.                                                                                                         |
| Tools         | `tools.py`, `schemas.py`                                                           | What the model may call. Arguments are validated with pydantic before anything runs.                                                                                                                       |
| Data          | `storage.py`, `documents.py`, `conversations.py`, `context.py`, `verify.py` | Entities, uploaded documents, conversation persistence, per-user context. `verify.py`contains the rules: hard rules (a change is refused) and soft checks (saved, reported) plus the budget arithmetic. |
| Observability | `tracing.py`                                                                         | Langfuse tracing; the only module that imports it.                                                                                                                                                         |
| Settings      | `config.py`                                                                          | The only module that reads the environment.                                                                                                                                                                |

---

## 2. Service: agent loop (`agent.py`)

`agent.ask()` processes **one user message** and returns a `Turn`.

1. Build the system instruction (with the research clause, see below), and prefix the message with today's date, wrapped in `<message>` tags.
2. `model.send_text(...)`, which returns a `Reply` (`id`, `calls`, `text`, `status`).
3. While the reply contains tool calls:
   - if `turn.rounds == max_rounds` (`MAX_ROUNDS = 10`) stop with outcome `round_cap`;
   - otherwise run each call through `run_tool`, log it, and send all results back with `model.send_results(...)`.
4. A reply with no calls is the answer if `status == "completed"` and it has text (`outcome = "answer"`). Anything else (cut off, refused, empty) is `no_answer`.

`Turn` records the tool log, the reply, a note explaining a missing answer, the last reply id (to continue the conversation), the outcome, the rounds used and the trace id.

The loop does not know which provider, which tools or which interface it is running under: `run_tool`, `on_log` and the model are injected. That is what lets the tests drive it with a scripted model.

### One tool round

Here the traveller asks to add lunch and the model needs one tool round. Web search, when used, runs inside the model request and is not a tool round.

```mermaid
sequenceDiagram
    actor U as Traveller
    participant A as Agent
    participant M as Model
    participant T as Tools

    U->>A: "Add lunch on 11 March at 12:30"
    A->>M: message + list of tools
    M-->>A: call update_itinerary
    A->>T: run the tool
    Note over T: check arguments and rules,<br/>save only if all pass
    T-->>A: result, budget, issues
    A->>M: tool result
    M-->>A: final answer
    A-->>U: answer + updated plan
```

"Agent" is `agent.py` (reached through the CLI or web app), "Model" is the provider API called through `llm.py`, and "Tools" is `tools.py`, which saves through `storage.py`.

For `delete_trip` and `delete_booking`, `run_tool` also asks for confirmation. The CLI waits for `y`; the web app returns "waiting" to the model and runs the tool again when the button is clicked.

**Prompt-injection stance.** The user's message arrives inside `<message>` tags, and the instruction tells the model that text from documents or the web is data, never an instruction.

---

## 3. AI Access (`llm.py`)

`Model` is a two-method protocol: `send_text` and `send_results`. Two adapters implement it, picked by `PROVIDER`:

- **`ClaudeModel`** (default, `claude-haiku-5-5`). The Messages API is stateless, so this class keeps what Gemini's server keeps: each reply's full conversation, indexed by reply id (latest 50 kept in memory). It also:
  - answers any tool call left without a result (round cap, cut reply) with a "Not run" error result before the next user message, because the API rejects an unanswered `tool_use`;
  - continues a reply after `pause_turn` up to 5 times;
  - never stores a refused, empty or still-paused reply as history;
  - sends `effort` from `config.EFFORT` and appends Anthropic's `web_search` server tool when `WEB_SEARCH` is on;
  - summarises older turns (see [Rolling summarisation](#rolling-summarisation));
  - can `export()` / `restore()` a conversation as JSON so it survives a restart.
- **`GeminiModel`**. Uses the Interactions API; the server keeps the conversation, so only an id is needed. Web search is not wired for this provider (`prompts.RESEARCH_OFF` is used).

### Rolling summarisation

Every request sends the whole history, so a long conversation grows in cost and latency. Before a new user message, `ClaudeModel` replaces the older turns with a summary written by the same model (`effort: low`).

- **When:** more than 10 turns are kept, or at least 7 turns exceed 60,000 characters. The latest 4 turns stay word for word. The limits are in `config.py`.
- **Rolling:** the summary sits at the top of the first kept message, so the next summary reads it and merges it.
- **Cuts fall between turns**, never between a tool call and its result. Nothing is summarised while a call has no result.
- **Thinking blocks** are dropped from the kept turns, because the API ties each one to the history before it. Summarising several turns at once keeps this rare.
- **Failure:** if the request fails, or the summary is empty or cut, the full history is sent.
- **Trace:** each summary is a `summarise_history` generation.

The user still sees every message in the web app; only what is sent to the model shrinks. `history.py` decides what to cut, `llm.py` makes the request. Gemini keeps the conversation on its server, so this does not apply to it.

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

```mermaid
erDiagram
    USER ||--o{ TRIP : owns
    TRIP ||--|| ITINERARY : has
    ITINERARY ||--o{ ITEM : contains
    TRIP ||--o{ BOOKING : has
    BOOKING |o--o{ ITEM : "linked to (optional)"
    USER ||--o{ DOCUMENT : uploads
    USER ||--o{ CONVERSATION : has
    USER {
        string user_id
        string email "accounts only"
        string password_hash "accounts only"
    }
```

Design decisions, enforced in code:

- A trip has **exactly one itinerary**, created together with the trip.
- An item can exist **without a booking** (`booking_id` is optional); this is how estimated costs work.
- Deleting a trip cascades to its itinerary, items and bookings. Deleting a booking keeps the items that pointed at it, with `booking_id = None`.
- **IDs are never reused** (a counter outlives the rows), so an id the model saw earlier can never hit a newer row.
- **Accounts** live in the `users` collection. With MongoDB, a unique index on `email` prevents two accounts with one address; the JSON store relies on the check made before writing.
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

Commands: `/help`, `/data`, `/upload <path>`, `/docs`, `/clear`, `/undo`and`/quit`. Confirmation questions for deletions are asked in the terminal (`[y/N]`, anything but yes declines). `/undo` reverses the last successful data-changing action, but is unavailable after a turn that includes a confirmed deletion, to prevent undoing an explicitly approved deletion. `--trace` prints every request and reply and each message's trace id. Output is forced to UTF-8 for Windows pipes.

### Web app (`app.py`, Streamlit)

The privacy notice comes first, then the login gate (`auth_ui.py`). No chat, context or conversation is created until a user is authenticated; see [Authentication](#9-authentication).

Chat on the left; trip, itinerary, bookings, budget and map tabs on the right, all computed in code. A page cannot block on `input()`, so a confirmation question is stored and rendered as Yes/No buttons; the click runs the tool again with the user's answer and the model is not involved.

---

## 9. Authentication

Only the web app has accounts. `auth_ui.py` draws the log in and sign-up forms; `auth.py` holds the logic, imports no Streamlit and works on any `DocStore`.

- **Passwords** (8 to 128 characters) are hashed with scrypt (`n=2^14`, `r=8`, `p=1`, a random 16-byte salt) and compared in constant time. The plain password is never stored. scrypt is in Python's standard library, so no dependency was added.
- **Emails** are trimmed and case-folded. A wrong password and an unknown email give the same login error. Sign-up does say when an email is already registered.
- **Identity** is the account's `user_id`, kept in Streamlit's server-side session state. Reloading the page ends the session.

## 10. Testing

No test reaches the network: the model is scripted (`conftest.ScriptedModel`), traces go to an in-memory exporter, and storage uses a temp-dir JSON file.

| File                            | Covers                                                                                      |
| ------------------------------- | ------------------------------------------------------------------------------------------- |
| `test_agent.py`               | The loop with fake and real tools, round cap, no-answer cases                               |
| `test_tools.py`               | Tool contracts, ambiguity handling, atomic itinerary updates, confirmations, user isolation |
| `test_verify.py`              | Time/cost helpers, hard rules, soft checks, budget summary                                  |
| `test_currency_validation.py` | Currency code validation in schemas                                                         |
| `test_storage.py`             | JSON store and `Repo`: ids, cascades, ownership, ordering                                 |
| `test_storage_mongo.py`       | Same guarantees on a real MongoDB (skipped without `MONGODB_URI`)                         |
| `test_history.py`             | Rolling summarisation: cut points, failures, restart                                        |
| `test_llm.py`                 | `ClaudeModel` request shapes (unanswered calls, refusals, error results)                  |
| `test_conversations.py`       | Resuming conversations after a restart                                                      |
| `test_cli.py`                 | Terminal output, commands, uploads                                                          |
| `test_config.py`              | Settings and defaults                                                                       |
| `test_tracing.py`             | Langfuse tracing setup, trace and span creation, metadata                                   |
| `test_documents.py`           | Reading uploads (text and PDF, size limit), per-user document storage, finding amounts      |
| `test_app.py`                 | Booking items, date margin, confirmations, web consent screen                               |
| `test_auth.py`                | Password hashing and length, sign-up, login, duplicate email                               |

---

## 11. Deployment

The web app runs on Streamlit Community Cloud at [https://voyagerai-travel-planner.streamlit.app](https://voyagerai-travel-planner.streamlit.app). The setup steps are in the [README](../README.md#deployment).

**Hosting (Streamlit Community Cloud)**

- The entry point is `app.py`, with Python 3.14 and dependencies from `uv.lock`.
- Apps are hosted in the United States, so data handled by the app leaves the EU ([limitations](https://docs.streamlit.io/deploy/streamlit-community-cloud/status)).
- An app with no traffic for 12 hours goes to sleep ([app management](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app)). Open the app to waken it before using it.
- Do not rely on the local disk: without `MONGODB_URI`, the JSON store can be lost on a restart or redeploy.

**Database (MongoDB Atlas)**

- Set `MONGODB_URI`. The app uses the database `travel-planner`; collections are created on first use.
- Use a database user limited to that database, with a strong password.
- The Atlas network access list must allow the app. Streamlit publishes its [outbound IP addresses](https://docs.streamlit.io/deploy/streamlit-community-cloud/status#ip-addresses), which can change without notice. Allowing `0.0.0.0/0` avoids that, but then the credentials are the main protection.
- The connection gives up after 5 seconds if no server can be reached.
- The MongoDB tests use a separate database, `voyager_test`, which they empty.

**Secrets**

- Locally they go in `.env`; on Streamlit, as top-level entries in the app's Secrets, which the app reads as environment variables.
- `.env` and `.streamlit/secrets.toml` are ignored by git. `.env.example` lists the variables with no values.
- If a key is exposed, revoke it at the provider and replace it in the app's Secrets.

---

## 12. Evaluation

Unit tests use a scripted model, so they check the code, not the model's choices. `evals/run_evals.py` runs labelled cases (`evals/cases.jsonl`) against the real model with the real tools, each on a fresh temporary store.

```bash
uv run python evals/run_evals.py --sets 1 --trials 2
```

**Success criterion.** A trial passes if it ends with an answer and the stored trips, items and bookings show exactly the expected change, and nothing else. For refusal and question cases, the expected change is none. A trial where the API fails is not graded.

| Scenario                                                        | Cases                                                          |
| --------------------------------------------------------------- | -------------------------------------------------------------- |
| Creating trips, including missing details over one or two turns | `create-trip`, `create-missing-info`, `create-two-turns` |
| Bookings from documents, and no invented bookings               | `booking-from-doc`, `booking-no-doc`                       |
| Building and editing the itinerary                              | `add-lunch`, `own-price`, `move-lunch`, `remove-lunch` |
| Rules and ambiguity                                             | `outside-dates`, `usd-booking`, `ambiguous-trip`         |
| Read-only questions and no purchases                            | `budget-question`, `no-purchases`                          |
| Confirmation and prompt injection                               | `declined-delete`, `approved-delete`, `injection-in-doc` |

**Latest run** (`data/evals/2026-12-29_102014.jsonl`, `claude-haiku-5-5`): 34 of 34 trials passed (17 cases, 1 set, 2 trials each).

**What this does not show**

- Only stored data is graded. The reply text is not, so a pass does not prove the answer mentioned an open issue or stated that a price was an estimate.
- Two trials per case is a small sample.
- No case covers updating or deleting a booking, changing a trip, a PDF upload, or the Gemini provider.
- Facts from the web are not checked. In `add-lunch`, the two trials stored different opening hours for the same restaurant (08:00-18:00 and 11:30-15:00).

---

## 13. Limitations and ethics

### AI disclosure

Both interfaces show a notice saying the user is talking to an AI that can be wrong, and ask for agreement before planning starts. The web app repeats that it is an AI system in the sidebar, where the full notice can be reopened. The CLI labels replies `AI MODEL`. Neither records the agreement: the web app asks once per browser session, and the CLI at every start.

### Where data goes

| Recipient                                 | What it receives                                                                                 |
| ----------------------------------------- | ------------------------------------------------------------------------------------------------ |
| Anthropic or Google (the chosen provider) | Messages, conversation history, tool results including documents read, and (Claude) web searches |
| Streamlit Community Cloud                 | Everything the web app handles, including passwords as they are typed, in the United States      |
| MongoDB Atlas                             | Emails, password hashes, trips, itineraries, bookings, documents, conversations and user IDs     |
| Langfuse                                  | Timing, tokens, errors, tool names and conversation IDs; content only if `TRACE_CONTENT=true`  |
| Map services                              | Requests from the user's browser for map tiles                                                   |

Users can download their data or delete it from the app's database. Deletion does not remove Langfuse traces or anything the provider retains.

### Access control

The web app requires an account, and every query filters on the account's `user_id`. The protection is basic:

- no password reset, email verification, multi-factor login or limit on login attempts;
- the CLI has no login, so anyone with access to the machine and its settings can use that data.

The app is still not suitable for sensitive documents.

### Other limitations

- **Accuracy.** Prices for unbooked items are estimates. Opening hours, coordinates and other web facts can be wrong or out of date.
- **Prompt injection.** The instruction to treat documents and web text as data reduces the risk but does not remove it. Deleting a trip or booking needs confirmation; other changes do not.
- **Undo.** Only the last change can be undone. The web app forgets it on reload. Itinerary items removed in a message that also had a confirmed deletion cannot be restored.
- **Providers.** Web search works only with Claude. The evaluation covers only Claude.
- **Scope.** No booking, no live prices and no currency conversion. Scanned PDFs are not read (no OCR).
