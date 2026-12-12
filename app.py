"""Minimal web UI over the same graph: streamlit run app.py"""
import hmac
import os
import uuid

import streamlit as st
from dotenv import load_dotenv
from langgraph.types import Command

from scout.config import Settings
from scout.graph import build_live_graph
from scout.llm import LLMError
from scout.render import to_markdown
from scout.schemas import HiringRequest

st.set_page_config(page_title="Talent Market Scout", layout="centered")
st.title("Talent Market Scout")

load_dotenv()

# Optional gate so a public deployment cannot spend your API quota.
if password := os.getenv("APP_PASSWORD"):
    typed = st.text_input("Password", type="password")
    if not hmac.compare_digest(typed.encode(), password.encode()):
        st.stop()


@st.cache_resource
def graph():
    """Built once, so the in-memory checkpointer survives Streamlit reruns."""
    missing = Settings.from_env().missing_keys()
    if missing:
        raise RuntimeError(f"Missing settings: {', '.join(missing)}. See .env.example.")
    return build_live_graph()


def advance(step):
    config = {"configurable": {"thread_id": st.session_state.thread}, "max_concurrency": 3,
              "recursion_limit": 50}
    try:
        with st.spinner("Working: searching and analysing postings..."):
            st.session_state.result = graph().invoke(step, config)
    except (LLMError, RuntimeError) as exc:
        st.error(str(exc))
        st.stop()
    st.rerun()


with st.form("request"):
    role = st.text_input("Role", placeholder="Data Analyst")
    location = st.text_input("Location", placeholder="Bangalore")
    left, right = st.columns(2)
    seniority = left.text_input("Seniority (optional)")
    currency = right.text_input("Currency (optional)", placeholder="INR")
    work_mode = left.selectbox("Work mode", ["", "remote", "hybrid", "on-site"])
    approve = right.checkbox("Review the search plan first")
    if st.form_submit_button("Create brief"):
        st.session_state.thread = str(uuid.uuid4())  # a new request is a new thread
        advance({"request": HiringRequest(
                     role=role, location=location, seniority=seniority or None,
                     currency=currency or None, work_mode=work_mode or None),
                 "approve_plan": approve})

result = st.session_state.get("result")
if result and (pending := result.get("__interrupt__")):
    payload = pending[0].value
    if payload["type"] == "clarify":
        with st.form("clarify"):
            st.subheader("A few questions")
            answers = [st.text_input(q, key=f"{pending[0].id}-{i}")
                       for i, q in enumerate(payload["questions"])]
            if st.form_submit_button("Continue"):
                advance(Command(resume=answers))
    else:
        plan = payload["plan"]
        with st.form("approve"):
            st.subheader("Search plan")
            titles = st.text_input("Titles (comma separated)", ", ".join(plan["titles"]))
            place = st.text_input("Location", plan["location"])
            days = st.number_input("Posted within (days)", 1, 365, plan["max_days_old"])
            if st.form_submit_button("Approve and search"):
                advance(Command(resume={"titles": titles.split(","), "location": place,
                                        "max_days_old": int(days)}))
elif result and "brief" in result:
    brief = result["brief"]
    markdown = to_markdown(brief)
    st.markdown(markdown)
    left, right = st.columns(2)
    left.download_button("Download Markdown", markdown, "brief.md")
    right.download_button("Download JSON", brief.model_dump_json(indent=2), "brief.json")
