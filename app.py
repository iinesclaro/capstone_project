""" The web page: the same agent as the terminal. Run: uv run streamlit run app.py """

import hashlib
from html import escape
import uuid

import streamlit as st
import folium
from streamlit_folium import st_folium

from capstone_project import actions, agent, config, documents, llm, tools, tracing, ui
from capstone_project.context import make_context, plan_view, trip_in_focus
from capstone_project.conversations import Conversations
from capstone_project.storage import make_docstore
from capstone_project.verify import CATEGORIES
from capstone_project.auth_ui import render_auth_gate

st.set_page_config(page_title="Voyager AI", page_icon="🧭", layout="wide")
st.markdown(ui.CSS, unsafe_allow_html=True)
st.title("🧭 Voyager AI")
if not config.API_KEY:
    st.error(f"No API key: set {config.KEY_NAME} in .env or in the host's secrets.")
    st.stop()

PROVIDER_NAME = {"anthropic": "Anthropic (Claude)", "google": "Google (Gemini)"}[config.PROVIDER]
KEPT = config.TRACE_RETENTION or "as long as the tracing project's retention setting allows"
PRIVACY = f"""
**You are talking to an AI system, not a person.** It can be wrong: check prices, times and
opening hours before you rely on them. It plans and does not book.

- **Stored:** your ID, trips, itineraries, bookings, documents and conversations, until you delete them. Your email and password hash.
- **Used for:** planning your trips, with your agreement.
- **Sent to:** {PROVIDER_NAME} (messages and the documents it reads, plus web searches it makes),
  the app's host and database, and Langfuse for monitoring. These may process data outside the EU.
  Maps load from a third-party map service.
- **Monitoring:** timing, token counts and errors are recorded. Message and document text is
  {"**also recorded**" if config.TRACE_CONTENT else "not recorded"}. Traces are kept {KEPT}.
- **Your rights:** download or delete your data in the sidebar. Contact: {config.CONTACT}.
  You can complain to the CNPD, Portugal's data protection authority.
- You log in with an email and password; only a hash of the password is stored. Do not upload
  passports, health or payment details.
"""

if not st.session_state.get("consent"):
    st.info(PRIVACY)
    if st.button("Agree and start planning", type="primary"):
        st.session_state.consent = True
        st.rerun()
    st.stop()

tracing.setup()


@st.cache_resource
def get_store():
    """ Creates and returns the configured document store. """
    return make_docstore()


def question_key(prefix, question):
    """ Generates a stable Streamlit widget key from a prefix and question. """
    return f"{prefix}_{hashlib.sha256(question.encode()).hexdigest()[:12]}"


user = render_auth_gate(get_store())

if st.session_state.get("chat", {}).get("user") != user:
    st.session_state.pop("trip_id", None)
    model = llm.make_model(tools.DECLARATIONS)
    conversations = Conversations(get_store(), user)
    new = {"user": user, "model": model, "ctx": make_context(user, get_store()),
           "conversations": conversations, "id": uuid.uuid4().hex, "previous_id": None,
           "messages": [], "questions": {}, "answers": [], "undo": None}
    if (resumed := conversations.resume(model)) is not None:
        new.update({k: resumed[k] for k in ("id", "previous_id", "messages", "answers")})
    st.session_state.chat = new
chat = st.session_state.chat
ctx = chat["ctx"]


def persist():
    """ Saves the current conversation and display a warning if saving fails. """
    try:
        chat["conversations"].save(chat["model"], chat["id"], chat["previous_id"],
                                   chat["messages"], chat["answers"])
    except Exception as error:  # noqa: BLE001 - the answer is already shown: only warn
        st.warning(f"The conversation could not be saved: {error}")


def note(line):
    """ Appends an assistant message to the conversation and persist it. """
    chat["messages"].append({"role": "assistant", "content": line, "tools": []})
    chat["answers"].append(line)
    persist()


calls = []  # this run's tool calls: (arguments, result)
def run_tool(name, arguments):
    """ Executes an agent tool, collects its result, and registers pending confirmations. """
    def confirm(question):  # a page cannot wait for a click: keep the question
        """ Stores a pending tool confirmation for the user to answer in the interface. """
        chat["questions"][question] = (name, arguments)

    result = tools.run_tool(name, arguments, ctx, confirm)
    calls.append((arguments, result))
    return result


def answer(question, yes):
    """ Processes the user's confirmation and records the resulting tool action. """
    if (call := chat["questions"].pop(question, None)) is None:
        return
    if yes:
        chat["undo"] = None  # a confirmed deletion is final
    note(actions.confirm_click(ctx, *call, question, yes, chat["id"]))


def undo():
    """ Restores the user's data to the previous snapshot and clear the undo state. """
    actions.restore(get_store(), user, chat["undo"])
    chat["undo"] = None
    note(actions.UNDONE)


def erase():
    """ Deletes the current user's stored data and clears their authentication session. """
    actions.erase(get_store(), user)
    st.session_state.pop("chat", None)
    st.session_state.sure = False
    st.session_state.pop("authenticated_user_id", None)
    st.session_state.pop("authenticated_email", None)


with st.sidebar:
    if st.button("New conversation", width="stretch"):
        chat.update(id=uuid.uuid4().hex, previous_id=None, messages=[], questions={}, answers=[])
        persist()
    st.button("↩️ Undo last change", on_click=undo, disabled=not chat["undo"], width="stretch")
    st.subheader("Travel documents")
    uploads = st.file_uploader(
    "Add flight or hotel confirmations (max. 5 MB per file)",
    accept_multiple_files=True,
    type=["txt", "md", "csv", "json", "pdf"],
    key=f"uploader-{user}",
    max_upload_size=5)
    processed = st.session_state.setdefault("processed_uploads", set())
    for upload in uploads or []:
        if upload.file_id in processed:  # stored once: a deleted document must not come back
            continue
        try:
            text = documents.read_text(upload.name, upload.getvalue())
            if not text.strip():
                st.warning(f"{upload.name} has no readable text, so it was not stored.")
                continue
            ctx.docs.add(upload.name, text)
            processed.add(upload.file_id)
            st.success(f"{upload.name} uploaded.")
        except Exception as error:  # noqa: BLE001 - shown to the user
            st.error(f"{upload.name}: {error}")
    for name in ctx.docs.names():
        st.text(f"📄 {name}")
    with st.expander("Privacy and your data"):
        st.markdown(PRIVACY)
        st.download_button("Download my data", actions.export(get_store(), user),
                           "my-voyager-data.json", "application/json")
        sure = st.checkbox("Permanently delete everything", key="sure")
        st.button("Delete my data", disabled=not sure, on_click=erase)

prompt = st.chat_input("Where to next?", submit_mode="disable")
left, right = st.columns([2, 3], gap="large")

with left:
    if not chat["messages"] and not prompt:
        st.subheader("Where to next?")
        for idea in ("Plan a long weekend in Porto", "A week in Japan with food and temples",
                     "What is in my uploaded documents?"):
            if st.button(idea, width="stretch"):
                prompt = idea
    for message in chat["messages"]:
        with st.chat_message(message["role"]):
            if message["tools"]:
                with st.expander(f"What I did ({len(message['tools'])} steps)"):
                    for line in message["tools"]:
                        st.text(line)
            st.markdown(message["content"])
    if prompt:
        chat["questions"].clear()
        chat["messages"].append({"role": "user", "content": prompt, "tools": []})
        with st.chat_message("user"):
            st.markdown(prompt)
        before = actions.snapshot(get_store(), user)
        turn = agent.Turn()
        with st.chat_message("assistant"):
            with st.status("Planning...") as status:
                try:
                    agent.ask(chat["model"], actions.compose(chat["answers"], prompt),
                              chat["previous_id"], run_tool, config.MAX_ROUNDS, turn,
                              on_log=status.text, conversation_id=chat["id"])
                    chat["previous_id"] = turn.last_id
                    chat["answers"].clear()
                except Exception as error:  # noqa: BLE001 - explain() re-raises bugs
                    turn.note = llm.explain(error)
                    if getattr(error, "status_code", None) == 404 and chat["previous_id"]:
                        chat["previous_id"], chat["id"] = None, uuid.uuid4().hex
                        turn.note = "That conversation is gone. Send your message again."
                status.update(label="Done", state="complete", expanded=False)
            response = turn.reply or turn.note or ""
            st.markdown(response)
        if actions.snapshot(get_store(), user) != before:
            chat["undo"] = before
        if trip_id := trip_in_focus(ctx, calls, prompt):
            st.session_state.trip_id = trip_id
        chat["messages"].append({"role": "assistant", "content": response, "tools": turn.log})
        persist()
        st.rerun()  # redraws the undo button
    for question in list(chat["questions"]):
        st.warning(question)
        yes, no = st.columns(2)
        yes.button("Yes, delete", key=question_key("yes", question), on_click=answer, args=(question, True))
        no.button("Keep it", key=question_key("no", question), on_click=answer, args=(question, False))

with right:
    if st.session_state.get("trip_id") not in {t["id"] for t in ctx.repo.trips()}:
        st.session_state.pop("trip_id", None)
    view = plan_view(ctx, st.session_state.get("trip_id"))
    if view["trip"] is None:
        st.info("Your itinerary will appear here. Say where and when you want to go.")
    else:
        labels = {t["id"]: f"{t['trip_destination']}, {t['start_date']}" for t in view["trips"]}
        st.session_state.setdefault("trip_id", view["trip"]["id"])
        st.selectbox("My trips", list(labels), format_func=labels.get, key="trip_id")
        view = plan_view(ctx, st.session_state.trip_id)
        trip, budget, cur = view["trip"], view["budget"], view["budget"]["currency"]
        st.markdown(ui.hero(trip), unsafe_allow_html=True)
        for issue in view["issues"]:
            st.warning(issue["message"])
        plan, bookings, money, places = st.tabs(["Itinerary", "Bookings", "Budget", "Map"])
        with plan:
            for day in sorted({i["day"] for i in view["items"]}):
                st.subheader(day)
                st.markdown("".join(ui.stop(i) for i in view["items"] if i["day"] == day),
                            unsafe_allow_html=True)
            if not view["items"]:
                st.caption("Nothing planned yet. Ask for ideas for your first day.")
        with bookings:
            st.markdown("".join(ui.ticket(b, cur) for b in view["bookings"]), unsafe_allow_html=True)
            if not view["bookings"]:
                st.caption("No bookings yet. Upload a confirmation and ask me to add it.")
        with money:
            a, b, c = st.columns(3)
            a.metric("Committed", f"{budget['committed']:.0f} {cur}")
            b.metric("Estimated", f"{budget['estimated']:.0f} {cur}")
            c.metric("Left", "No budget" if budget["remaining"] is None else f"{budget['remaining']:.0f} {cur}")
            if budget["budget"]:
                st.progress(min(budget["total"] / budget["budget"], 1.0),
                            text=f"{budget['total']:.2f} of {budget['budget']:.2f} {cur}")
            st.bar_chart([{"category": k, **budget["by_category"][k]} for k in CATEGORIES],
                         x="category", y=["committed", "estimated"], stack=True)
        with places:
            numbers = {i["id"]: n for n, i in enumerate(view["items"], start=1)}
            points = [
                i for i in view["items"]
                if i.get("lat") is not None and i.get("lon") is not None
            ]

            if points:
                first = points[0]

                map_view = folium.Map(
                    location=[first["lat"], first["lon"]],
                    zoom_start=13
                )

                # Group coordinates by day
                daily_coordinates = {}

                for item in points:
                    number = numbers[item["id"]]
                    lat = item["lat"]
                    lon = item["lon"]

                    day = item["day"]
                    name = item.get("location", "Unknown place")

                    daily_coordinates.setdefault(day, []).append([lat, lon])

                    folium.Marker(
                        location=[lat, lon],
                        tooltip=f"{number}. {escape(name)}",
                        popup=folium.Popup(
                            f"<b>{number}. {escape(name)}</b><br>{day}",
                            max_width=250
                        ),
                        icon=folium.DivIcon(
                            html=f"""
                            <div style="
                                background-color: #2563eb;
                                color: white;
                                border-radius: 50%;
                                width: 30px;
                                height: 30px;
                                text-align: center;
                                line-height: 30px;
                                font-weight: bold;
                                border: 2px solid white;
                            ">
                                {number}
                            </div>
                            """
                        )
                    ).add_to(map_view)

                # Draw a separate route for each day
                for day, coordinates in daily_coordinates.items():
                    if len(coordinates) > 1:
                        folium.PolyLine(
                            coordinates,
                            color="#2563eb",
                            weight=3,
                            opacity=0.7,
                            tooltip=day
                        ).add_to(map_view)

                st_folium(
                    map_view,
                    width=None,
                    height=500,
                    use_container_width=True
                )

                st.subheader("Locations")

                for number, item in enumerate(view["items"], start=1):
                    name = item.get("location", "Unknown place")

                    if item.get("lat") is not None and item.get("lon") is not None:
                        st.markdown(f"**{number}. {name}** ({item['day']})")
                    else:
                        st.markdown(
                            f"**{number}. {name}** ({item['day']}) "
                            "— Not shown on map (coordinates unavailable)"
                        )

            else:
                st.caption("Places with a known location will show here.")
