"""Research criteria: fields, validation and the request they produce."""
import streamlit as st

from ..config import COUNTRY_NAMES, default_country
from ..schemas import HiringRequest
from .style import panel

EXAMPLES = [("Data Analyst", "Bangalore"), ("Engineer", "Texas"), ("Nurse", "Leeds")]
WORK_MODES = ["on-site", "hybrid", "remote"]


FIELDS = ("role", "location", "seniority", "currency", "country", "details", "work_mode",
          "review")


def keep_values() -> None:
    """Carry what was typed across a run.

    Streamlit gives a widget a new identity when it is disabled or enabled, which would
    empty the form. Re-assigning the value before the widgets are drawn keeps it.
    """
    for key in FIELDS:
        if key in st.session_state:
            st.session_state[key] = st.session_state[key]


def clear() -> None:
    """Empty the form. Values must be set, not removed: the browser keeps removed ones."""
    st.session_state.update(role="", location="", seniority="", currency="", details="",
                            work_mode=None, review=False, country=default_country())


def use_example(role: str, location: str) -> None:
    st.session_state.role, st.session_state.location = role, location


def problem_with(role: str, location: str, currency: str, remote: bool) -> str:
    """The first thing wrong with the input, or an empty string."""
    if not role:
        return "Enter a role."
    if not location and not remote:
        return "Enter a location, or choose remote work mode."
    if currency and not (len(currency) == 3 and currency.isalpha()):
        return "Currency is a three-letter code such as INR or USD."
    return ""


def research_form(has_brief: bool, waiting: bool, busy: bool) -> tuple[HiringRequest, bool] | None:
    """Draw the form. Returns (request, review_plan) when valid criteria are submitted."""
    label = "Edit research criteria" if has_brief else "Research criteria"
    with panel("form"), st.expander(label, expanded=not (has_brief or waiting), icon=":material/tune:"):
        st.caption("We search live job adverts and report demand, pay, skills and employers "
                   "as a market brief you can download.")
        with st.container(horizontal=True, vertical_alignment="center"):
            st.caption("Try an example:")
            for example in EXAMPLES:
                st.button(f"{example[0]}, {example[1]}", key=f"example-{example[0]}",
                          on_click=use_example, args=example, disabled=busy)
        # Outside the form so that choosing "remote" updates the fields straight away.
        work_mode = st.segmented_control(
            "Work mode (optional)", WORK_MODES, key="work_mode", disabled=busy,
            format_func=str.capitalize)
        remote = work_mode == "remote"
        with st.form("request", border=False):
            left, right = st.columns(2)
            role = left.text_input("Job role", key="role", placeholder="e.g. Data Analyst",
                                   max_chars=100, disabled=busy)
            location = right.text_input(
                "Location (optional for remote)" if remote else "Location", key="location",
                placeholder="Any city" if remote else "e.g. Bangalore", max_chars=100,
                disabled=busy)
            a, b = st.columns(2)
            seniority = a.text_input(
                "Experience level (optional)", key="seniority", placeholder="e.g. Senior",
                max_chars=40, disabled=busy)
            currency = b.text_input(
                "Salary currency (optional)", key="currency", placeholder="e.g. INR",
                max_chars=3, disabled=busy,
                help="Pay is shown in the local currency unless you ask for another.")
            country = ""
            if remote:
                st.session_state.setdefault("country", default_country())
                country = st.selectbox(
                    "Hiring country", list(COUNTRY_NAMES),
                    format_func=COUNTRY_NAMES.get, key="country", disabled=busy,
                    help="Job adverts are searched one country at a time. "
                         "Used when Location is empty.")
            details = st.text_area(
                "Additional requirements (optional)", key="details", max_chars=300, height=68,
                placeholder="e.g. Fintech background, team lead duties", disabled=busy,
                help="Helps interpret your request. It does not filter the adverts.")
            review = st.checkbox("Review the search plan before collecting adverts",
                                 key="review", disabled=busy)
            submitted = st.form_submit_button(
                "Generate market brief", type="primary", disabled=busy,
                icon=":material/query_stats:")

    if not submitted:
        return None
    role, location = role.strip(), location.strip()
    currency = currency.strip().upper()
    if problem := problem_with(role, location, currency, remote):
        st.warning(problem, icon=":material/edit:")
        return None
    return HiringRequest(
        role=role, location=location, country_code="" if location else country,
        seniority=seniority.strip() or None, currency=currency or None, work_mode=work_mode,
        details=details.strip() or None), review
