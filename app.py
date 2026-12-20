"""The web page: the same agent as the terminal. Chat, uploads, trip overview, itinerary,
bookings and a budget dashboard, for one user at a time.
Run: uv run streamlit run app.py"""

import hashlib
import json
import uuid
from typing import Any

import streamlit as st

from capstone_project import agent, config, documents, llm, tools, tracing
from capstone_project.context import make_context, plan_view
from capstone_project.conversations import Conversations
from capstone_project.storage import DocStore, make_docstore
from capstone_project.verify import CATEGORIES

st.set_page_config(page_title="Voyager AI", page_icon="🧭", layout="wide")
st.title("Voyager AI")
if not config.API_KEY:
    st.error(f"No API key: set {config.KEY_NAME} in .env, or in the host's secrets when deployed.")
    st.stop()
st.caption("You are talking to an AI system, not a person. It plans; it does not book anything. "
           "The tool lines are what was done, and the checks are run by code.")
tracing.setup()


@st.cache_resource
def get_store() -> DocStore:
    return make_docstore()  # one connection to the data per process, not one per run


def question_key(prefix: str, question: str) -> str:
    digest = hashlib.sha256(question.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{digest}"


with st.sidebar:
    st.subheader("You")
    user = st.text_input("Your name or ID", value="demo", help="Your trips are kept under it. "
                         "There is no password: do not use this for private data on a shared server.")
    user = user.strip() or "demo"

# One dict per user, read once per run: switching user starts their own conversation, or resumes
# the one saved in the database (after a restart or a browser refresh).
if st.session_state.get("chat", {}).get("user") != user:
    st.session_state.pop("trip_id", None)
    new_model = llm.make_model(tools.DECLARATIONS)
    new_conversations = Conversations(get_store(), user)
    new_chat: dict[str, Any] = {
        "user": user,
        "model": new_model,
        "ctx": make_context(user, get_store()),
        "conversations": new_conversations,
        "id": uuid.uuid4().hex,
        "previous_id": None,
        "messages": [],
        "questions": {},  # question: (tool, arguments), for each question waiting for a click
        "answers": [],  # the clicks' result lines, sent in front of the next message
    }
    if (resumed := new_conversations.resume(new_model)) is not None:
        new_chat.update(id=resumed["id"], previous_id=resumed["previous_id"],
                        messages=resumed["messages"], answers=resumed["answers"])
    st.session_state.chat = new_chat
chat = st.session_state.chat
ctx = chat["ctx"]


def persist() -> None:
    """Save the conversation, so that a restart can carry on from here."""
    try:
        chat["conversations"].save(chat["model"], chat["id"], chat["previous_id"],
                                   chat["messages"], chat["answers"])
    except Exception as error:  # noqa: BLE001 - the answer is already shown: only warn
        st.warning(f"The conversation could not be saved: {error}")


with st.sidebar:
    if st.button("New conversation", help="Your trips and documents are kept."):
        chat.update(id=uuid.uuid4().hex, previous_id=None, messages=[], questions={}, answers=[])
        persist()  # saved empty: a restart must not bring the old one back


def run_tool(name: str, arguments: dict[str, Any]) -> tools.Result:
    def confirm(question: str) -> None:  # a page cannot wait for a click: keep the question
        chat["questions"][question] = (name, arguments)

    return tools.run_tool(name, arguments, ctx, confirm)


def answer(question: str, yes: bool) -> None:
    """A click: the code runs the tool again with the user's answer. The model is not asked."""
    if (call := chat["questions"].pop(question, None)) is None:
        return
    name, arguments = call
    said = "Yes" if yes else "No"
    with tracing.agent_turn(said, chat["id"]) as root:
        with tracing.tool_call(name, "click", arguments) as span:
            # The question is rebuilt from the data: if it changed, it differs, so no delete.
            result = tools.run_tool(name, arguments, ctx, lambda q: yes and q == question)
            tracing.tool_result(span, result)
        line = f"Answered {said} to: {question} Result: {json.dumps(result)[:300]}"
        tracing.end_turn(root, "answer", 0, line)
    chat["messages"].append({"role": "assistant", "content": line, "tools": []})
    chat["answers"].append(line)
    persist()


with st.sidebar:
    st.subheader("Your documents")
    st.caption("Flight confirmations, hotel reservations, insurance, other booking papers: "
               ".txt, .md, .csv, .json or .pdf.")
    uploads = st.file_uploader("Add documents", accept_multiple_files=True,
                               type=["txt", "md", "csv", "json", "pdf"], key=f"uploader-{user}")
    for upload in uploads or []:
        if upload.name in ctx.docs.names():
            st.caption(f"{upload.name}: already uploaded.")
            continue
        try:
            with st.spinner(f"Reading {upload.name}"):
                text = documents.read_text(upload.name, upload.getvalue())
            if not text.strip():  # e.g. a scanned PDF: there is no text layer to read
                st.warning(f"{upload.name} has no readable text (a scanned PDF needs OCR): "
                           "nothing was stored.")
                continue
            ctx.docs.add(upload.name, text)
            st.success(f"{upload.name}: uploaded ({len(text)} characters).")
        except Exception as error:  # noqa: BLE001 - shown to the user, nothing else to do
            st.error(f"{upload.name}: {error}")
    for name in ctx.docs.names():
        st.text(f"• {name}")
    st.caption("Documents are stored with your trips, and the AI provider reads their text "
               "when it needs them.")

# Created at the top level, not inside a column: only then does Streamlit pin it to the bottom
# of the screen.
prompt = st.chat_input("Plan a trip, or change one", submit_mode="disable")

left, right = st.columns([1, 1])

with left:
    for message in chat["messages"]:
        with st.chat_message(message["role"]):
            if message["tools"]:
                with st.expander(f"Tool calls: {len(message['tools'])}"):
                    for line in message["tools"]:
                        st.text(line)
            st.markdown(message["content"])
    if prompt:
        chat["questions"].clear()  # a new message drops the open questions: no old button acts
        chat["messages"].append({"role": "user", "content": prompt, "tools": []})
        with st.chat_message("user"):
            st.markdown(prompt)
        trips_before = {t["id"] for t in ctx.repo.trips()}
        turn = agent.Turn()
        with st.chat_message("assistant"):
            with st.status("Working...") as status:
                try:
                    agent.ask(chat["model"], "\n".join([*chat["answers"], prompt]),
                              chat["previous_id"], run_tool, config.MAX_ROUNDS, turn,
                              on_log=status.text, conversation_id=chat["id"])
                    chat["previous_id"] = turn.last_id
                    chat["answers"].clear()
                except Exception as error:  # noqa: BLE001 - explain() re-raises anything that is a bug
                    turn.note = llm.explain(error)
                    if getattr(error, "status_code", None) == 404 and chat["previous_id"]:
                        chat["previous_id"], chat["id"] = None, uuid.uuid4().hex
                        turn.note = "The stored conversation is gone: the next message starts a new one."
                status.update(label=f"Tool calls: {len(turn.log)}", state="complete", expanded=False)
            response = turn.reply or turn.note or ""
            st.markdown(response)
        # A trip created during this turn becomes the selected one. This runs before the
        # selectbox below is created, so writing its key here is allowed.
        new_trips = [t for t in ctx.repo.trips() if t["id"] not in trips_before]
        if new_trips:
            st.session_state["trip_id"] = new_trips[-1]["id"]
        chat["messages"].append({"role": "assistant", "content": response, "tools": turn.log})
        persist()
    for question in list(chat["questions"]):
        st.warning(question)
        yes, no = st.columns(2)
        yes.button("Yes", key=question_key("yes", question), on_click=answer, args=(question, True))
        no.button("No", key=question_key("no", question), on_click=answer, args=(question, False))

# The plan, last: after this message's tools ran. Everything here is computed in code.
with right:
    # A trip deleted since the last run must not stay selected: plan_view would find nothing.
    if st.session_state.get("trip_id") not in {t["id"] for t in ctx.repo.trips()}:
        st.session_state.pop("trip_id", None)

    view = plan_view(ctx, st.session_state.get("trip_id"))
    if view["trip"] is None:
        st.info("No trips yet. Tell me where and when you want to go.")
    else:
        labels = {t["id"]: f"{t['trip_destination']} ({t['start_date']} to {t['end_date']})"
                  for t in view["trips"]}
        trip_ids = list(labels)
        default_idx = trip_ids.index(view["trip"]["id"]) if view["trip"]["id"] in labels else 0
        trip_id = st.selectbox("Trip", trip_ids, index=default_idx,
                               format_func=labels.get, key="trip_id")
        if trip_id != view["trip"]["id"]:
            view = plan_view(ctx, trip_id)
        trip, budget = view["trip"], view["budget"]
        tab_trip, tab_plan, tab_book, tab_budget = st.tabs(
            ["Trip", "Itinerary", "Bookings", "Budget"])
        with tab_trip:
            st.write(f"**{trip['trip_destination']}**, {trip['start_date']} to {trip['end_date']}")
            st.write(f"{trip['travellers']} traveller(s), budget "
                     f"{trip['budget'] if trip['budget'] is not None else 'not set'} {trip['currency']}")
            if trip.get("preferences"):
                st.write(f"Preferences: {trip['preferences']}")
            for issue in view["issues"]:
                st.warning(f"{issue['code']}: {issue['message']}")
            if view["items"] and not view["issues"]:
                st.success("The code found no issue in dates, hours, travel or budget.")
        with tab_plan:
            for day in sorted({i["day"] for i in view["items"]}):
                st.markdown(f"**{day}**")
                st.dataframe([{"#": i["id"], "from": i["start"], "to": i["end"], "kind": i["kind"],
                               "what": i["title"], "where": i.get("location") or "",
                               "booking": i.get("booking_id") or ""}
                              for i in view["items"] if i["day"] == day],
                             hide_index=True, width="stretch")
            if not view["items"]:
                st.caption("Nothing planned yet.")
        with tab_book:
            if view["bookings"]:
                st.dataframe([{"#": b["id"], "type": b["type"], "what": b["title"],
                               "from": b["start_date"], "to": b.get("end_date") or "",
                               "price": b["cost"], "ref": b.get("reference") or "",
                               "document": b.get("source_doc") or ""} for b in view["bookings"]],
                             hide_index=True, width="stretch")
            else:
                st.caption("No bookings yet.")
        with tab_budget:
            cur = budget["currency"]
            cols = st.columns(4)
            cols[0].metric("Committed", f"{budget['committed']:.2f} {cur}")
            cols[1].metric("Estimated", f"{budget['estimated']:.2f} {cur}")
            cols[2].metric("Total", f"{budget['total']:.2f} {cur}")
            cols[3].metric("Remaining", "no budget" if budget["remaining"] is None
                           else f"{budget['remaining']:.2f} {cur}")
            st.bar_chart([{"category": c, **budget["by_category"][c]} for c in CATEGORIES],
                         x="category", y=["committed", "estimated"], stack=True)
            st.caption("Committed: bookings and amounts you gave. Estimated: the AI's ranges, "
                       "counted at their middle.")
