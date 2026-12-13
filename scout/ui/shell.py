"""Header, sidebar and the empty state."""
import streamlit as st

from .style import card

PRODUCT = "TalentScopeAI"
STAGES_HELP = ("1. Understand the request\n2. Collect job adverts\n3. Check the evidence\n"
               "4. Find the patterns\n5. Write the brief")


def header() -> None:
    with st.container(key="masthead", gap="small"):
        st.title(PRODUCT, anchor=False)
        st.markdown("**Talent Market Intelligence**  \nExplore hiring demand, uncover market "
                    "signals and generate evidence-backed talent insights.")


def sidebar(can_reset: bool, on_reset) -> None:
    with st.sidebar:
        st.subheader(PRODUCT, anchor=False)
        st.button("New research", icon=":material/add:", on_click=on_reset,
                  disabled=not can_reset, width="stretch")
        st.markdown("**How a brief is built**")
        st.markdown(STAGES_HELP)
        st.markdown("**Confidence levels**")
        st.markdown(":green-badge[High] 100 or more adverts. Safe to share.\n\n"
                    ":blue-badge[Medium] 30 to 99 adverts. Share with a caveat.\n\n"
                    ":gray-badge[Low] Thin evidence. Directional only.")
        st.caption("Pay has stricter rules, and skills are never rated above Medium.")
        st.divider()
        st.caption("Data: The Adzuna API. Text: Google Gemini. Prototype, not for "
                   "commercial use.")


def empty_state() -> None:
    st.info("No market research is available yet. Define your research criteria to generate "
            "your first market brief.", icon=":material/query_stats:")
    cards = [
        ("demand", ":material/trending_up:", "Demand",
         "How many relevant adverts are live, when they were posted and who is hiring."),
        ("pay", ":material/payments:", "Pay",
         "Median and middle 50% of advertised salaries, with how many adverts state pay."),
        ("skills", ":material/checklist:", "Skills and evidence",
         "What employers ask for, with the adverts behind each finding."),
    ]
    for column, (key, icon, title, text) in zip(st.columns(3), cards):
        with column, card(f"intro-{key}", height="stretch"):
            st.markdown(f"{icon} **{title}**")
            st.caption(text)
