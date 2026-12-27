# Voyager AI

**[Try Voyager AI – Live Web App](https://voyagerai-travel-planner.streamlit.app)**

> **Note:** The deployed demo is publicly accessible. Do not enter sensitive personal information or upload confidential documents.

An AI travel planner. Chat with an agent to create trips, build and adjust itineraries, record the bookings you have already made, and keep track of your budget.

Voyager AI **plans, it does not book**: no purchases, no commissions, no live prices. What sets it apart is that the plan is grounded in *your* documents (flight and hotel confirmations, notes) and every date, time, price and sum is **re-checked by code after each change**, never by the model.

> Capstone project, Data Science (NOVA IMS). Team Voyager AI.

## Features

- **Conversational trip planning**: create a trip (destination, dates, travellers, optional budget) and edit it in natural language.
- **One itinerary per trip**, made of timed items (activities, attractions, restaurants, transport).
- **Bookings you already made**, recorded with their price. Prices from documents are verified against the document text.
- **Budget tracking**: committed costs (bookings, amounts you gave) vs. estimated costs (the AI's ranges, labelled as estimates), by category.
- **Code-side checks** after every change: overlaps, tight travel times, opening hours, trip dates, over-budget.
- **One currency per trip**: every cost and total is in it; nothing is converted.
- **Document uploads**: `.txt`, `.md`, `.csv`, `.json`, `.pdf`.
- **Safe deletions**: deleting a trip or booking always asks you first. Deleting a booking keeps its itinerary items.
- **Resumable conversations** and **Langfuse tracing**.
- Two interfaces: a terminal CLI and a Streamlit web app.

## Quick start

Requires Python 3.14+ and [uv](https://docs.astral.sh/uv/).

```bash
git clone <repo-url>
cd capstone-project
uv sync
```

Create a `.env` file in the project root (see [Configuration](#configuration)):

```env
ANTHROPIC_API_KEY=your-key-here
```

Run the terminal version:

```bash
uv run capstone-project
```

Run the web app:

```bash
uv run --no-sync streamlit run app.py
```

`--no-sync` tells `uv` not to check or modify the environment's dependencies before launching Streamlit. Just make sure you've already run `uv sync` after cloning or changing dependencies.

Run the tests (none reach the network):

```bash
uv run pytest
```

### CLI commands

| Command            | What it does                                                                                                  |
| ------------------ | ------------------------------------------------------------------------------------------------------------- |
| `/help`          | List the commands                                                                                             |
| `/data`          | Show the stored trips                                                                                         |
| `/upload <path>` | Add a document the agent can read                                                                             |
| `/docs`          | List uploaded documents                                                                                       |
| `/clear`         | Start a new conversation (data is kept)                                                                       |
| `/undo`          | Undo the agent's last action (unavailable for turns containing both an item removal and a confirmed deletion) |
| `/quit`          | Exit                                                                                                          |

Start with `--trace` to print every model request and reply, plus each message's trace id.

### Example

```
YOU > Plan 3 days in Lisbon from 2027-03-10 to 2027-03-13 for 2 people, budget 600 EUR. We like food and walking.
YOU > /upload hotel.txt
YOU > Add my hotel booking from the document.
YOU > Add lunch on the 11th at 12:30 somewhere in Alfama.
```

## Configuration

Settings are read from the environment (or `.env`) in `src/capstone_project/config.py`. A variable already set in the environment wins over `.env`.

| Variable                                          | Default                                          | Purpose                                                                                         |
| ------------------------------------------------- | ------------------------------------------------ | ----------------------------------------------------------------------------------------------- |
| `PROVIDER`                                      | `anthropic`                                    | `anthropic` or `google`                                                                     |
| `MODEL`                                         | `claude-haiku-5-5` / `gemini-3.5-flash-lite` | Model name for the provider                                                                     |
| `ANTHROPIC_API_KEY` / `GOOGLE_API_KEY`        | none                                             | Key for the chosen provider                                                                     |
| `WEB_SEARCH`                                    | `true`                                         | Claude only: allow its web search tool                                                          |
| `MONGODB_URI`                                   | none                                             | If set, data lives in MongoDB (database `travel-planner`); otherwise in `data/voyager.json` |
| `DATA_DIR`                                      | `data`                                         | Folder of the JSON store                                                                        |
| `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` | none                                             | Both set = tracing on                                                                           |
| `LANGFUSE_BASE_URL`                             | `https://cloud.langfuse.com`                   | Langfuse region or server                                                                       |
| `LANGFUSE_TRACING_ENABLED`                      | `true`                                         | `false` disables tracing even with keys                                                       |
| `LANGFUSE_TRACING_ENVIRONMENT`                  | `default`                                      | Tag on every trace                                                                              |
| `TRACE_CONTENT`                                 | `false`                                        | `true` puts message and tool content in traces                                                |

Set in code: `EFFORT` (`medium`), `MAX_ROUNDS` (10 tool rounds per message), `MAX_ITEM_COST`, `MAX_UPLOAD_BYTES` (5 MB).

## Project structure

```
app.py                      Streamlit web app
src/capstone_project/
  agent.py                  The agent loop
  llm.py                    Claude and Gemini adapters
  tools.py, schemas.py      Tools the model can call, and their argument models
  verify.py                 Rules, checks and budget arithmetic
  storage.py                Repo + JSON / MongoDB document stores
  documents.py              Uploaded documents
  conversations.py          Resumable conversations
  context.py                Per-user context and plan view
  tracing.py                Langfuse tracing
  prompts.py, config.py     System prompt, settings
  cli.py                    Terminal interface
tests/                      pytest suite
docs/
  ARCHITECTURE.md           How it works, in detail
  TOOLS.md                  Tool reference (TODO)
```

For the design, the agent loop, the rules and the data model, read [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## How it works, in short

1. You send a message. The agent forwards it to the LLM with a system prompt and the available tools.
2. The LLM asks to call tools (create a trip, add itinerary items, read a document...). The code validates the arguments, runs the tool and returns the result.
3. Tools that change a plan return the updated budget and the issues found by the code. The model reports them to you.
4. The loop repeats until the model answers (at most 10 tool rounds per message).

Hard rule violations are refused and nothing is saved; softer problems (an overlap, a closed attraction) are saved and reported.

## Limitations

- It does not make bookings or show live prices.
- Prices of restaurants and activities are the AI's estimates (ranges, counted at their midpoint); hotel and flight prices come from your bookings.
- No currency conversion: give prices in the trip's currency.
- The web app has no authentication: the user name is only a key for your data. Do not use it for private data on a shared server.
- Document text and conversations are sent to the AI provider.

## Status and TODO

- [X] Agent loop, tools, verification rules, budget arithmetic
- [X] JSON and MongoDB storage, per-user isolation
- [X] CLI with document upload and resumable conversations
- [X] Claude and Gemini adapters, Langfuse tracing
- [X] Test suite for the core (agent, tools, verify, storage, llm, config, CLI)
- [X] **Fix and finish the Streamlit app** (field names, imports, conversation resume)
- [X] Write `docs/TOOLS.md`, `tests/test_tracing.py` and `tests/test_app.py`
- [X] Remove the placeholder in `src/capstone_project/__init__.py`
- [ ] Deployment instructions
- [ ] Evaluation: scenarios and success criteria
- [ ] Team

## Team

TODO: add team members and roles.

## Licence

MIT. See `LICENSE`.
