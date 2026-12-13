"""Web UI over the same graph: streamlit run app.py

This file holds the flow (form, pauses, progress); scout/views.py holds the layout.
"""
import hmac
import os
import uuid

import streamlit as st
from dotenv import load_dotenv
from langgraph.types import Command

from scout import views
from scout.config import Settings
from scout.graph import STEPS, build_live_graph
from scout.llm import LLMError
from scout.schemas import HiringRequest

st.set_page_config(page_title="Talent Market Scout", page_icon=":material/travel_explore:",
                   layout="centered")
load_dotenv()
views.header()

# Optional gate so a public deployment cannot spend your API quota.
if password := os.getenv("APP_PASSWORD"):
    typed = st.text_input("Password", type="password")
    if not hmac.compare_digest(typed.encode(), password.encode()):
        st.caption("Enter the password to use the app.")
        st.stop()

views.sidebar()


@st.cache_resource(show_spinner=False)
def graph():
    """Built once, so the in-memory checkpointer survives Streamlit reruns."""
    missing = Settings.from_env().missing_keys()
    if missing:
        raise RuntimeError(f"Missing settings: {', '.join(missing)}. See .env.example.")
    return build_live_graph()


def advance(step) -> None:
    """Run the graph until it finishes or pauses, showing each step as it starts."""
    config = {"configurable": {"thread_id": st.session_state.thread}, "max_concurrency": 3,
              "recursion_limit": 50}
    st.session_state.pop("result", None)
    try:
        with st.status("Working on your brief. This takes a minute or two.",
                       expanded=True) as status:
            agent, seen = graph(), set()
            for event in agent.stream(step, config, stream_mode="tasks"):
                label = STEPS.get(event.get("name"))
                if "input" in event and label and label not in seen:
                    seen.add(label)
                    st.write(label)
            state = agent.get_state(config)
            status.update(label="Done", state="complete", expanded=False)
    except (LLMError, RuntimeError) as exc:
        st.error(str(exc), icon=":material/error:")
        st.stop()
    result = dict(state.values)
    if state.interrupts:
        result["__interrupt__"] = list(state.interrupts)
    st.session_state.result = result
    st.rerun()


def use_example(role: str, location: str) -> None:
    st.session_state.role, st.session_state.location = role, location


result = st.session_state.get("result")

with st.expander("New search", expanded=True, icon=":material/search:") if not (
        result and "brief" in result) else st.expander("Start a new search",
                                                      icon=":material/search:"):
    with st.container(horizontal=True, vertical_alignment="center"):
        st.caption("Try an example:")
        for example in views.EXAMPLES:
            st.button(f"{example[0]}, {example[1]}", key=f"example-{example[0]}",
                      on_click=use_example, args=example)
    with st.form("request", border=False):
        left, right = st.columns(2)
        role = left.text_input("Role", key="role", placeholder="Data Analyst")
        location = right.text_input("Location", key="location", placeholder="Bangalore")
        a, b, c = st.columns(3)
        seniority = a.text_input("Seniority (optional)", placeholder="Senior")
        work_mode = b.selectbox("Work mode (optional)", ["remote", "hybrid", "on-site"],
                                index=None, placeholder="Any")
        currency = c.text_input("Currency (optional)", placeholder="INR", max_chars=3)
        approve = st.checkbox("Let me review the search plan before fetching")
        submitted = st.form_submit_button("Create brief", type="primary",
                                          icon=":material/auto_awesome:")

if submitted:
    if not role.strip() or not location.strip():
        st.warning("Enter both a role and a location.", icon=":material/edit:")
    else:
        st.session_state.thread = str(uuid.uuid4())  # a new request is a new thread
        advance({"request": HiringRequest(
                     role=role.strip(), location=location.strip(),
                     seniority=seniority.strip() or None,
                     currency=currency.strip().upper() or None, work_mode=work_mode),
                 "approve_plan": approve})

if result and (pending := result.get("__interrupt__")):
    payload = pending[0].value
    if payload["type"] == "clarify":
        with st.form("clarify"):
            st.subheader("A few questions")
            st.caption("Your answers change what gets searched.")
            answers = [st.text_input(views.plain(q), key=f"{pending[0].id}-{i}")
                       for i, q in enumerate(payload["questions"])]
            if st.form_submit_button("Continue", type="primary"):
                advance(Command(resume=answers))
    else:
        plan = payload["plan"]
        with st.form("approve"):
            st.subheader("Search plan")
            st.caption("Edit anything, then approve.")
            titles = st.text_input("Titles (comma separated)", ", ".join(plan["titles"]))
            place = st.text_input("Search location", plan["location"])
            days = st.number_input("Posted within (days)", 1, 365, plan["max_days_old"])
            if st.form_submit_button("Approve and search", type="primary"):
                advance(Command(resume={"titles": titles.split(","), "location": place,
                                        "max_days_old": int(days)}))
elif result and "brief" in result:
    views.brief_view(result["brief"], result["metrics"])
else:
    views.landing()
