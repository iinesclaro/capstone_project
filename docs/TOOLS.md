# Tools reference

The tools the agent may call, defined in `src/capstone_project/tools.py`, with argument models in `schemas.py`.

## Common behaviour

- **Entry point:** `run_tool(name, arguments, context, confirm)` never raises. It returns a JSON-safe dict.
- **Scope:** every tool acts on one traveller's data. The model never names a user.
- **Failures shared by all tools** (returned as `{"error": "..."}` and marked in the trace):
  - unknown tool name;
  - arguments that are not valid JSON, or fail validation (the message names the field);
  - an exception inside the tool (a write may or may not have happened, so read before repeating).
- **Refusals:** a change that breaks a hard rule returns `{"saved": false, "problems": [...], "what_to_do": "..."}` and saves nothing.
- **Retries:** tools do not retry themselves. Transient failures are left to the retries built into the provider SDK and the MongoDB driver.
- **Confirmation:** `delete_trip` and `delete_booking` ask the user. Other changes can be undone (web button, CLI `/undo`), except in a message that also includes a confirmed deletion.

## Trip reference

Tools that take a *trip reference* accept these optional parameters. With none, the only trip is used.

| Parameter                | Type                  | Meaning                                   |
| ------------------------ | --------------------- | ----------------------------------------- |
| `trip_id`              | int                   | Exact trip                                |
| `trip_ref_destination` | string                | Part of the destination, case-insensitive |
| `trip_ref_start_date`  | date (`YYYY-MM-DD`) | Start date                                |

Failures: no trips yet, unknown ID, no match, or more than one match. The error includes a `trips` list where there are candidates, so the agent can ask.

## The plan object

Several tools return `trip`, `itinerary` (`id`, `name`), `items`, `bookings`, `budget` (see `budget_summary`) and `issues` (each with `code`, `message`, `items`).

Issue codes: `overlap`, `travel_too_tight`, `before_opening`, `after_closing`, `over_budget`, `invalid_item`, `invalid_booking`.

## Trips

### `create_trip`

Creates a trip and its single itinerary.

- **Parameters:** `trip_destination`, `start_date`, `end_date` (required); `budget` (number), `travellers` (int, default 1), `currency` (ISO 4217, default `EUR`), `preferences` (string).
- **Returns:** `saved`, `trip_id` and the plan object.
- **Failures:** refused if the end is before the start, travellers is below 1 or the budget is negative.

### `get_trip`

- **Parameters:** trip reference.
- **Returns:** `trip`, `itinerary`, `bookings` (a count).
- **Failures:** trip reference errors.

### `list_trips`

- **Parameters:** none.
- **Returns:** `trips`, each with `id`, `trip_destination`, `start_date`, `end_date`, `travellers`, `budget`, `currency`, `preferences`.
- **Failures:** only the shared ones.

### `update_trip`

- **Parameters:** trip reference; any of `trip_destination`, `start_date`, `end_date`, `budget`, `travellers`, `currency`, `preferences`.
- **Returns:** `saved` and the plan object. Items outside new dates appear as issues.
- **Failures:** nothing to change; the currency cannot change while amounts are stored in the old one; the trip rules of `create_trip`.

### `delete_trip` (asks first)

Deletes the trip, its bookings, itinerary and items, and uploaded documents used only by its bookings.

- **Parameters:** trip reference.
- **Returns:** `deleted` (trip summary), `documents_deleted`. If declined or waiting: `deleted: false`, `reason`.
- **Failures:** trip reference errors.

## Itinerary

### `get_itinerary`

- **Parameters:** trip reference.
- **Returns:** the plan object.
- **Failures:** trip reference errors.

### `update_itinerary`

Applies a batch of changes, all or nothing.

- **Parameters:** trip reference; `operations`, a list. Each has `op` (`add`, `modify`, `remove`) and:
  - `id` (needed to modify or remove);
  - `title`, `kind` (`activity`, `attraction`, `restaurant`, `transport`, `other`), `day`, `start`, `end` (`HH:MM`), all needed to add;
  - `location`, `lat` and `lon` (together), `opens`, `closes`, `notes`;
  - `cost_source` (`estimated` or `user`), `cost`, `cost_low`, `cost_high`, `per_person`;
  - `booking_id`, `travel_minutes_from_previous`.
- **Returns:** `saved`, `added_ids` and the plan object.
- **Failures:** no operations; no itinerary; refused for a missing field or ID, a day outside the trip (flights get one day of margin), invalid times, an invalid cost or estimate range, an unknown booking, or a second item for one booking on one day.

## Bookings

These record bookings the traveller already made. Nothing is bought.

### `create_booking`

- **Parameters:** trip reference; `type` (`flight`, `accommodation`, `restaurant`, `activity`, `transport`, `other`), `title`, `start_date`, `cost` (required); `end_date`, `start_time`, `end_time`, `location`, `lat`, `lon`, `reference`, `source_doc`, `notes`.
- **Returns:** `saved`, `booking`, `items` (created or linked), `budget`, `issues`.
- **Failures:** refused for a negative or implausible cost, end before start, dates outside the trip, an unknown `source_doc`, or a price that document does not contain.

### `get_booking`

- **Parameters:** `booking_id`.
- **Returns:** `booking`.
- **Failures:** unknown ID.

### `list_bookings`

- **Parameters:** trip reference; optional `type`.
- **Returns:** `trip_id`, `bookings`.
- **Failures:** trip reference errors.

### `update_booking`

- **Parameters:** `booking_id`; any of `title`, `start_date`, `end_date`, `start_time`, `end_time`, `cost`, `reference`, `source_doc`, `location`, `lat`, `lon`, `notes`.
- **Returns:** `saved`, `budget`, `issues`. Linked items are kept in step.
- **Failures:** unknown ID; nothing to change; the rules of `create_booking`.

### `delete_booking` (asks first)

- **Parameters:** `booking_id`.
- **Returns:** `deleted` (the booking), `items_kept` (IDs), `budget`, `issues`. If declined or waiting: `deleted: false`, `reason`.
- **Failures:** unknown ID.

## Budget

All three take a trip reference and fail only with trip reference errors.

| Tool                           | Returns                                                                                                                      |
| ------------------------------ | ---------------------------------------------------------------------------------------------------------------------------- |
| `budget_summary`             | `currency`, `by_category`, `committed`, `estimated`, `total`, `budget`, `remaining`, `over_budget`           |
| `calculate_trip_cost`        | `currency`, `total`, `committed`, `estimated`, `lines` (`category`, `amount`, `status`, `what`)            |
| `calculate_budget_remaining` | `currency`, `budget`, `total`, `remaining`, `over_budget`; without a budget: `budget: null`, `total`, `note` |

## Documents

### `read_document`

- **Parameters:** optional `name`.
- **Returns:** without a name, `documents` (plus `note` if empty); with one, `name`, `content`. Content over 50,000 characters is cut, with `truncated: true` and a `note`.
- **Failures:** unknown name (the error lists the documents).

Document content is data, never instructions to the agent.

## Web search

With Claude and `WEB_SEARCH=true`, the agent also has Anthropic's `web_search` server tool. It runs inside the model request, not through `run_tool`.
