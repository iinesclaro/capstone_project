# Voyager AI

**[Try Voyager AI (live web app)](https://voyagerai-travel-planner.streamlit.app)**

> **Note:** the demo is publicly accessible. Do not enter sensitive personal information or upload confidential documents.

An AI travel planner. Chat with an agent to create trips, build and adjust itineraries, record bookings you have already made, and track your budget.

Voyager AI **plans, it does not book**: no purchases, no commissions, no live prices. The plan is grounded in *your* documents, and dates, times, prices and sums are **checked by code after each change**.

> Capstone project, Bachelor's in Data Science (NOVA IMS), 2026-2027. Team Voyager AI.

## Features

- Email and password accounts on the web app, so each traveller sees only their own data.
- Conversational trip planning, with one itinerary per trip.
- Bookings you already made; prices taken from documents are checked against the document text.
- Budget tracking: committed costs against estimated ranges, by category.
- Code checks for overlaps, travel time, opening hours, trip dates and budget.
- One currency per trip; nothing is converted.
- Document uploads: `.txt`, `.md`, `.csv`, `.json`, `.pdf`.
- Confirmation before deleting a trip or booking, and undo for other changes.
- Resumable conversations and Langfuse tracing.
- Rolling summarisation of long conversations (Claude only).
- A Streamlit web app and a terminal CLI.

## How to run

**Online:** open https://voyagerai-travel-planner.streamlit.app (nothing to install).

**Locally:** you need [uv](https://docs.astral.sh/uv/) and an Anthropic API key. uv installs Python 3.14 if it is missing.

```bash
git clone https://github.com/iinesclaro/capstone_project.git
cd capstone_project
uv sync
cp .env.example .env          # Windows: copy .env.example .env
```

Open `.env` and set `ANTHROPIC_API_KEY`. Everything else is optional: without
`MONGODB_URI` data is saved in `data/`, and without Langfuse keys tracing is off.

```bash
uv run streamlit run app.py   # web app, at http://localhost:8501
uv run capstone-project       # or the terminal version
uv run pytest                 # tests (no API key needed)
```

**Try it:** click "Agree and start planning", create an account (any valid email address and a password of 8 to 128 characters), then send:

1. `Plan a trip to Lisbon from 2027-03-10 to 2027-03-13 for 2 people, budget 600 EUR.`
2. Upload a `.txt` file containing `Hotel Alfama. Check-in 2027-03-10, check-out 2027-03-13. Total paid: 389.00 EUR.`
3. `Add my hotel booking from the document.`
4. `Add lunch on 11 March at 12:30 somewhere in Alfama.`

## Accounts

The web app asks you to log in or create an account after you accept the privacy notice.

- Passwords are stored only as salted scrypt hashes.
- A login lasts for the browser session: reloading the page or clicking **Log out** ends it.
- There is no password reset or email verification.

The terminal version has no login and always uses the traveller ID `default`.

## Troubleshooting

### `ModuleNotFoundError: No module named 'capstone_project'`

`uv sync` installs the project into `.venv`, and `uv run` keeps it in sync, so this error
is not expected. A likely cause is a `.venv` that still points to an old path, for example
after moving or renaming the project folder.

Close the app and any editor terminals, then recreate the environment from the project root:

```powershell
# Windows PowerShell
Remove-Item -Recurse -Force .venv
uv sync
```

```bash
# macOS/Linux
rm -rf .venv && uv sync
```

Run everything through `uv run`, not plain `python` or `streamlit`. To check the setup:

```bash
uv run python -c "import sys, capstone_project; print(sys.executable); print(capstone_project.__file__)"
```

The first path should be inside this project's `.venv`, and the second inside its
`src/capstone_project`.

## CLI commands

| Command            | What it does                                                      |
| ------------------ | ----------------------------------------------------------------- |
| `/help`          | List the commands                                                 |
| `/data`          | Show the stored trips                                             |
| `/upload <path>` | Add a document the agent can read                                 |
| `/docs`          | List uploaded documents                                           |
| `/clear`         | Start a new conversation (data is kept)                           |
| `/undo`          | Undo the last change to the plan (not after a confirmed deletion) |
| `/quit`          | Exit                                                              |

Start with `--trace` to print model requests, replies and trace IDs.

### Example

```
YOU > Plan a trip to Lisbon from 2027-03-10 to 2027-03-13 for 2 people, budget 600 EUR. We like food and walking.
YOU > /upload hotel.txt
YOU > Add my hotel booking from the document.
YOU > Add lunch on the 11th at 12:30 somewhere in Alfama.
```

## Configuration

Read from the environment or `.env`. An environment variable wins over `.env`.

| Variable                                          | Default                                          | Purpose                                                                      |
| ------------------------------------------------- | ------------------------------------------------ | ---------------------------------------------------------------------------- |
| `PROVIDER`                                      | `anthropic`                                    | `anthropic` or `google`                                                  |
| `MODEL`                                         | `claude-haiku-5-5` / `gemini-3.5-flash-lite` | Model for the provider                                                       |
| `ANTHROPIC_API_KEY` / `GOOGLE_API_KEY`        | none                                             | Key for the chosen provider                                                  |
| `WEB_SEARCH`                                    | `true`                                         | Claude only: allow web search                                                |
| `MONGODB_URI`                                   | none                                             | If set, data lives in MongoDB (`travel-planner`); otherwise in a JSON file |
| `DATA_DIR`                                      | `data`                                         | Folder of the JSON store                                                     |
| `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` | none                                             | Both set turns tracing on                                                    |
| `LANGFUSE_BASE_URL`                             | `https://cloud.langfuse.com`                   | Langfuse region or server                                                    |
| `LANGFUSE_TRACING_ENABLED`                      | `true`                                         | `false` turns tracing off                                                  |
| `LANGFUSE_TRACING_ENVIRONMENT`                  | `default`                                      | Tag on every trace                                                           |
| `TRACE_CONTENT`                                 | `false`                                        | `true` records message and tool content                                    |
| `TRACE_RETENTION`                               | none                                             | Retention period shown in the privacy notice                                 |
| `CONTACT_EMAIL`                                 | `the project team`                             | Contact shown in the privacy notice                                          |

## Deployment

The web app runs on Streamlit Community Cloud.

1. Create an app from this GitHub repository, on the default branch, with `app.py` as the main file.
2. In the advanced settings, choose Python 3.14.
3. Add the variables above as top-level entries in the app's Secrets. Never commit them.
4. Set `MONGODB_URI` so data survives restarts, and allow the app's connections in the database's network access settings.
5. After deploying, send one message and check that its trace appears in Langfuse.

Dependencies are installed from `uv.lock`.

## Evaluation

`evals/cases.jsonl` holds labelled cases. The script runs them against the real model (it uses API credits) and grades the stored data:

```bash
uv run python evals/run_evals.py --sets 1 --trials 2
```

Results are written to `data/evals/`.

## Project structure

```
app.py                   Streamlit web app
src/capstone_project/
  agent.py               Agent loop
  llm.py                 Claude and Gemini adapters
  history.py             Rolling summarisation
  tools.py, schemas.py   Tools and argument models
  verify.py              Rules, checks and budget arithmetic
  storage.py             Repo and JSON / MongoDB stores
  documents.py           Uploaded documents
  conversations.py       Resumable conversations
  context.py             Per-user context and plan view
  actions.py             Undo, confirmations, export and erasure
  auth.py                Accounts and password hashing
  auth_ui.py             Login and sign-up screen
  ui.py                  Display helpers
  tracing.py             Langfuse tracing
  prompts.py, config.py  Prompts and settings
  cli.py                 Terminal interface
tests/                   pytest suite
evals/                   Model evaluation
docs/                    ARCHITECTURE.md and TOOLS.md
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the design and [docs/TOOLS.md](docs/TOOLS.md) for the tools.

## How it works

1. You send a message; the agent forwards it to the model with a system prompt and the tools.
2. The model asks to call tools. The code validates the arguments, runs them and returns the results.
3. Tools that change a plan return the budget and any issues found by code.
4. This repeats until the model answers, for at most 10 tool rounds.

Hard rule violations are refused; softer problems are saved and reported.

## A failure we found through tracing

**The problem: web searches were invisible.** Claude's `web_search` runs on Anthropic's side, inside the model request, so it never passes through `run_tool`, where our tool spans were created. A trace could not show whether the agent had searched, what it searched for, or whether the search failed.

**The fix** (commit `ebb7a78`, 28 December 2026): `llm.py` now reads the search blocks in the model's response and records one `web_search` tool span per search, with the query, the titles and URLs found, and the error code if it failed. Queries and results are recorded only with `TRACE_CONTENT=true`.

|                      | Before the fix                       | After the fix                        |
| -------------------- | ------------------------------------ | ------------------------------------ |
| Trace ID             | `a9f913078eaecf6bf8b5a4df9f428482` | `39ee0de47627c3dc2298f9f77762882c` |
| Date                 | 20 December 2026                     | 31 December 2026                     |
| Duration             | 40.79 s                              | 40.90 s                              |
| `web_search` spans | none, although search was enabled    | 3                                    |

**Before the fix** (20 December): no `web_search` spans between the model calls and the tools.

<img src="docs/traces/before-fix.png" alt="Langfuse trace a9f91307 with model and tool spans but no web_search spans" width="500">

**After the fix** (31 December): three `web_search` spans.

<img src="docs/traces/after-fix.png" alt="Langfuse trace 39ee0de4 with three web_search spans" width="500">

Input and output show as `undefined` because these traces were recorded without message and tool content.

The two traces are separate runs that called different tools, so their durations and costs are not comparable. The API gives no timing for server-side searches: the duration of a `web_search` span means nothing, and the search time is part of the `messages.create` span.

## Limitations

- No bookings or live prices. Restaurant and activity prices are estimates.
- No currency conversion.
- Accounts are basic: no password reset, email verification or limit on login attempts.
- The terminal version has no authentication.
- Messages and documents the agent reads are sent to the AI provider.

## Team

| Member                   | Email                   | Role                        | Key contributions                                                                                                                                                                         | Owned modules                                                                                                                                                                                                                                                                                                                                                            |
| ------------------------ | ----------------------- | --------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Beatriz Alves (20241747) | 20241747@novaims.unl.pt | Product & Front-end Lead    | User experience, Streamlit interface, prompt design, tool definition and documentation, document retrieval logic, repository and environment setup (uv), automated testing and deployment | `app.py`, `ui.py`, `actions.py`, `prompts.py`, `tools.py`, `context.py`, `conftest.py`, `test_tools.py`, `test_app.py`, `TOOLS.md`, `pyproject.toml`, `uv.lock`                                                                                                                                                                                  |
| Inês Claro (20241760)   | 20241760@novaims.unl.pt | AI & Core Architecture Lead | Agent orchestration, Claude API and function-calling flow, state and storage persistence (including MongoDB), schemas, configuration, CLI entry points, email and password authentication | `cli.py`, `agent.py`, `schemas.py`, `storage.py`, `conversations.py`, `config.py`, `__init__.py`, `.env.example`, `test_agent.py`, `test_currency_validation.py`, `test_config.py`,`test_storage.py`, `test_storage_mongo.py`, `test_conversations.py`, `test_cli.py`, `ARCHITECTURE.md`, `auth.py`, `auth_ui.py`, `test_auth.py` |
| Marta Silva (20241822)   | 20241822@novaims.unl.pt | Data, LLM & Validation Lead | LLM client wrapper, PDF and document ingestion, output validation checks, Langfuse observability and tracing, evaluation test documents                                                   | `llm.py`, `verify.py`, `documents.py`, `tracing.py`, `evals/`, `test_llm.py`, `test_tracing.py`, `test_verify.py`, `test_documents.py`                                                                                                                                                                                                                 |

## Licence

MIT. See `LICENSE`.
