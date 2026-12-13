"""Web UI over the same graph: streamlit run app.py

This file holds the flow (form, run, pauses); scout/ui/ holds the layout.
"""
import hmac
import logging
import os
import uuid

import streamlit as st
from dotenv import load_dotenv
from langgraph.types import Command

from scout.config import Settings
from scout.graph import build_live_graph
from scout.llm import LLMError
from scout.ui import brief as brief_page
from scout.ui import form, pauses, shell, style
from scout.ui.progress import Tracker

st.set_page_config(page_title="TalentScopeAI | Talent Market Intelligence",
                   page_icon=":material/query_stats:", layout="wide")
load_dotenv()
style.apply()
shell.header()

# Optional gate so a public deployment cannot spend your API quota.
if password := os.getenv("APP_PASSWORD"):
    typed = st.text_input("Password", type="password")
    if not hmac.compare_digest(typed.encode(), password.encode()):
        st.caption("Enter the password to use the app.")
        st.stop()


class ConfigError(RuntimeError):
    """A setup problem whose message is safe to show."""


@st.cache_resource(show_spinner=False)
def graph():
    """Built once, so the in-memory checkpointer survives Streamlit reruns."""
    missing = Settings.from_env().missing_keys()
    if missing:
        raise ConfigError(f"Missing settings: {', '.join(missing)}. See .env.example.")
    return build_live_graph()


def queue(step) -> None:
    """Run `step` on the next rerun, with every control disabled while it works."""
    st.session_state.pending = step
    st.session_state.pop("result", None)
    st.rerun()


def run(step) -> None:
    """Run the graph until it finishes or pauses, showing each stage as it happens."""
    config = {"configurable": {"thread_id": st.session_state.thread}, "max_concurrency": 3,
              "recursion_limit": 50}
    tracker = Tracker(st.session_state.get("stages_done", 0))
    problem = ""
    with st.status("Researching the market. This usually takes a minute or two.",
                   expanded=True) as status:
        board = st.empty()
        board.markdown(tracker.markdown())
        try:
            agent = graph()
            for event in agent.stream(step, config, stream_mode="tasks"):
                if "input" in event and tracker.start(event.get("name")):
                    board.markdown(tracker.markdown())
            state = agent.get_state(config)
        except ConfigError as exc:
            problem = str(exc)
        except LLMError as exc:
            logging.getLogger(__name__).warning("The language model failed: %s", exc)
            problem = ("The research service could not be reached. "
                       "Please try again in a few minutes.")
        except Exception:  # visitors must not see internals; the log keeps the details
            logging.getLogger(__name__).exception("The brief could not be created")
            problem = "Something went wrong while creating the brief. Please try again."
        if problem:
            board.markdown(tracker.markdown(failed=True))
            status.update(label="Research stopped", state="error")
        elif state.interrupts:
            tracker.pause()
            board.markdown(tracker.markdown())
            status.update(label="Waiting for your input", state="complete")
        else:
            tracker.finish()
            board.markdown(tracker.markdown())
            status.update(label="Research complete", state="complete", expanded=False)

    if problem:
        st.session_state.error = problem
    else:
        result = dict(state.values)
        if state.interrupts:
            result["__interrupt__"] = list(state.interrupts)
        st.session_state.result = result
        st.session_state.stages_done = tracker.done
        st.session_state.announce = not state.interrupts
    st.rerun()


def reset() -> None:
    """Start over: forget the result and empty the form."""
    for key in ("result", "thread", "stages_done"):
        st.session_state.pop(key, None)
    form.clear()


form.keep_values()
busy = "pending" in st.session_state
result = st.session_state.get("result")
has_brief = bool(result and "brief" in result and "__interrupt__" not in result)
shell.sidebar(can_reset=bool(result) and not busy, on_reset=reset)

if error := st.session_state.pop("error", ""):
    st.error(style.plain(error), icon=":material/error:")

# Collapse the criteria once there is a brief, or a question waiting below them.
submitted = form.research_form(has_brief, bool(result and "__interrupt__" in result), busy)
if submitted:
    request, review = submitted
    st.session_state.thread = str(uuid.uuid4())  # a new request is a new thread
    st.session_state.stages_done = 0
    queue({"request": request, "approve_plan": review})

if busy:
    run(st.session_state.pop("pending"))
elif result and (waiting := result.get("__interrupt__")):
    if reply := pauses.pause_form(waiting[0]):
        queue(Command(resume=reply))
elif has_brief:
    if st.session_state.pop("announce", False):
        st.toast("Market brief ready", icon=":material/check_circle:")
    brief_page.show(result)
else:
    shell.empty_state()
