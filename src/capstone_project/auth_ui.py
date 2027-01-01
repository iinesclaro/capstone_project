"""Small Streamlit login/register gate for Voyager AI.

Call render_auth_gate(get_store()) near the top of app.py, before creating
Conversations, Repo contexts, or any other user-specific state.
"""
from __future__ import annotations

import streamlit as st

from capstone_project import auth


def render_auth_gate(store) -> str:
    """Render login/register UI and return the authenticated Voyager user ID.

    The authenticated identity is kept in Streamlit's server-side session state.
    The old ?u= query parameter is deliberately not trusted as authentication.
    """
    auth.ensure_email_index(store)

    user_id = st.session_state.get("authenticated_user_id")
    email = st.session_state.get("authenticated_email")

    if user_id:
        with st.sidebar:
            st.caption("🤖 AI system. It plans; it does not book.")
            st.success(f"Signed in as {email}")
            if st.button("Log out", width="stretch"):
                st.session_state.pop("authenticated_user_id", None)
                st.session_state.pop("authenticated_email", None)
                st.session_state.pop("chat", None)
                st.session_state.pop("trip_id", None)
                st.query_params.clear()
                st.rerun()
        return user_id

    st.subheader("Your personal AI travel planner")
    st.write("Log in or create an account to access and save your trips.")

    login_tab, signup_tab = st.tabs(["Log in", "Create account"])

    with login_tab:
        with st.form("voyager_login_form"):
            login_email = st.text_input("Email", key="voyager_login_email")
            login_password = st.text_input(
                "Password", type="password", key="voyager_login_password"
            )
            login_submitted = st.form_submit_button("Log in", type="primary")

        if login_submitted:
            try:
                user_id, canonical_email = auth.authenticate(
                    store, login_email, login_password
                )
                st.session_state["authenticated_user_id"] = user_id
                st.session_state["authenticated_email"] = canonical_email
                st.query_params.clear()
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

    with signup_tab:
        st.caption(
            "Already have a Traveller ID? Enter it below to keep access to "
            "your existing trips. Leave it empty for a new account."
        )
        with st.form("voyager_signup_form"):
            signup_email = st.text_input("Email", key="voyager_signup_email")
            signup_password = st.text_input(
                "Password (at least 8 characters)",
                type="password",
                key="voyager_signup_password",
            )
            confirm_password = st.text_input(
                "Confirm password",
                type="password",
                key="voyager_confirm_password",
            )
            old_user_id = st.text_input(
                "Existing Traveller ID (optional)",
                key="voyager_existing_user_id",
            )
            signup_submitted = st.form_submit_button(
                "Create account", type="primary"
            )

        if signup_submitted:
            if signup_password != confirm_password:
                st.error("The passwords do not match.")
            else:
                try:
                    user_id = auth.register_account(
                        store,
                        signup_email,
                        signup_password,
                        existing_user_id=old_user_id or None,
                    )
                    st.session_state["authenticated_user_id"] = user_id
                    st.session_state["authenticated_email"] = (
                        auth.normalise_email(signup_email)
                    )
                    st.query_params.clear()
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

    st.info(
        "Your existing trips stay linked to your Traveller ID when you attach "
        "that ID during account creation."
    )
    st.stop()
