"""What stands behind the brief: findings, the adverts themselves and the method."""
import streamlit as st

from ..schemas import Fact, MarketBrief, Posting, SearchPlan
from . import signals
from .style import card, panel, plain

LIMITATIONS = [
    "One source (Adzuna); it does not cover every job board or unadvertised roles.",
    "Descriptions are shortened snippets, so skill shares are undercounts.",
    "Pay comes only from adverts that state it, using the midpoint of each range.",
    "The hiring outlook uses demand signals only; candidate supply is not measured.",
    "A snapshot of adverts currently listed, not a trend over time.",
    "Experience requirements are not provided as data, so they are not charted.",
    "The job API has no remote filter; remote figures depend on what adverts say.",
]


def findings(brief: MarketBrief, facts: dict[str, Fact]) -> None:
    if not brief.insights:
        st.info("No findings: there were no usable postings.", icon=":material/info:")
        return
    st.caption("Each finding shows the computed fact it rests on and example adverts.")
    for number, insight in enumerate(brief.insights):
        fact = facts.get(insight.fact_id)
        with card(f"finding-{number}"):
            st.markdown(plain(insight.text))
            if fact and fact.statement.strip() != insight.text:
                st.caption(f"Computed fact: {plain(fact.statement)}")
            with st.container(horizontal=True, vertical_alignment="center"):
                st.badge(f"{insight.confidence} confidence",
                         color={"High": "green", "Medium": "blue"}.get(insight.confidence, "gray"))
                st.caption(f"{insight.postings:,} adverts")
                urls = [u for u in (brief.sources.get(i, "") for i in insight.posting_ids)
                        if signals.is_web_link(u)][:3]
                for n, url in enumerate(urls, 1):
                    st.link_button(f"Advert {n}", url, type="tertiary",
                                   icon=":material/open_in_new:")


def postings_table(postings: list[Posting]) -> None:
    if not postings:
        st.info("No relevant job postings were found for these criteria.",
                icon=":material/info:")
        return
    st.caption(f"{len(postings):,} relevant adverts, newest first. Click a column to sort, or "
               "use the search icon above the table.")
    st.dataframe(
        signals.table_rows(postings), hide_index=True, width="stretch", height=420, placeholder="Not stated",
        column_config={
            "Job title": st.column_config.TextColumn(width=190),
            "Company": st.column_config.TextColumn(width=125),
            "Location": st.column_config.TextColumn(width=140),
            "Posted": st.column_config.DateColumn(format="DD MMM YYYY", width=95),
            "Salary from": st.column_config.NumberColumn(
                format="localized", width=95, help="As listed; the pay period is not always stated."),
            "Salary to": st.column_config.NumberColumn(
                format="localized", width=95, help="Adzuna's own estimates are left blank."),
            "Advert": st.column_config.LinkColumn(display_text="Open", width=60),
        })


def methodology(brief: MarketBrief, plan: SearchPlan | None) -> None:
    notes = brief.run_notes
    with panel("method"), st.expander("Methodology and limitations",
                                     icon=":material/fact_check:"):
        st.markdown(f"**Source:** The Adzuna API  \n**Retrieved:** {brief.generated_on}  \n"
                    f"**Adverts retrieved:** {notes.postings_fetched:,}  \n"
                    f"**Relevant and analysed:** {notes.postings_analysed:,}")
        if plan:
            filters = [f"titles: {', '.join(plan.titles)}",
                       f"location: {plan.location or 'whole country'}",
                       f"country: {plan.country_code.upper() or 'unknown'}",
                       f"posted within {plan.max_days_old} days"]
            if plan.seniority:
                filters.append(f"experience level: {plan.seniority}")
            if plan.distance_km:
                filters.append(f"radius: {plan.distance_km} km")
            st.markdown(f"**Search filters:** {plain('; '.join(filters))}")
        if notes.questions_and_answers:
            st.markdown("**Questions asked**")
            for qa in notes.questions_and_answers:
                st.markdown(f"- {plain(qa.question)}  \n  *{plain(qa.answer)}*")
        for heading, items in (("Searches run", notes.searches),
                               ("Assumptions", notes.assumptions),
                               ("Problems during this run", notes.problems),
                               ("Known limitations", LIMITATIONS)):
            if items:
                st.markdown(f"**{heading}**")
                st.markdown("\n".join(f"- {plain(item)}" for item in items))
