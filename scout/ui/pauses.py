"""The two points where the agent stops for the user."""
import streamlit as st

from .style import card, plain


def pause_form(interrupt):
    """Draw the question or plan. Returns the reply once it is submitted, else None."""
    payload = interrupt.value
    if payload["type"] == "clarify":
        with card("clarify"), st.form("clarify", border=False):
            st.subheader("A few questions", anchor=False)
            st.caption("Your answers change which adverts are searched.")
            answers = [st.text_input(plain(q), key=f"{interrupt.id}-{i}", max_chars=300)
                       for i, q in enumerate(payload["questions"])]
            if st.form_submit_button("Continue research", type="primary"):
                return answers
        return None

    plan = payload["plan"]
    with card("plan"), st.form("approve", border=False):
        st.subheader("Search plan", anchor=False)
        st.caption("This is what will be searched. Edit anything, then approve.")
        titles = st.text_input("Job titles (comma separated)", ", ".join(plan["titles"]))
        place = st.text_input("Search location", plan["location"])
        days = st.number_input("Posted within (days)", 1, 365, plan["max_days_old"])
        if st.form_submit_button("Approve and search", type="primary"):
            return {"titles": titles.split(","), "location": place, "max_days_old": int(days)}
    return None
