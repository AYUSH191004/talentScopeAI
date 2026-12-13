"""The market brief: summary, indicators, recommendations, signals, evidence, method."""
import re

import streamlit as st

from .. import charts
from ..render import to_markdown
from ..schemas import MarketBrief, Metrics, Posting
from . import evidence, signals
from .style import card, plain

OUTLOOK = {  # icon + words, so the rating never depends on colour alone
    "Favourable": ("green", ":material/check_circle:"),
    "Competitive": ("orange", ":material/groups:"),
    "Hard to fill": ("red", ":material/priority_high:"),
    "Not assessed": ("gray", ":material/cloud_off:"),
}
CONFIDENCE_COLOUR = {"High": "green", "Medium": "blue", "Low": "gray"}


def show(result: dict) -> None:
    brief, metrics = result["brief"], result["metrics"]
    found = result.get("postings", {})
    postings = [found[i] for i in result.get("relevant_ids", []) if i in found]
    facts = {f.id: f for f in metrics.facts}

    _title(brief)
    _summary(brief)
    _indicators(metrics, facts)
    _recommendations(brief, metrics, facts)

    st.subheader("Market detail", anchor=False)
    market, proof, adverts = st.tabs(["Hiring signals", "Evidence", "Job postings"])
    with market:
        _signals(metrics, facts, postings)
    with proof:
        evidence.findings(brief, facts)
    with adverts:
        evidence.postings_table(postings)
    evidence.methodology(brief, result.get("plan"))
    st.caption(brief.attribution)


def file_stem(brief: MarketBrief) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", f"{brief.role} {brief.location}".lower()).strip("-")
    return f"talentscopeai_{slug[:60]}_{brief.generated_on}"


def _title(brief: MarketBrief) -> None:
    st.header(plain(f"{brief.role} in {brief.location}"), anchor=False)
    st.caption(f"Market brief · Generated {brief.generated_on} · "
               f"{brief.run_notes.postings_analysed:,} relevant adverts analysed")
    with st.container(horizontal=True):
        st.download_button(
            "Download brief (Markdown)", to_markdown(brief), f"{file_stem(brief)}.md",
            mime="text/markdown", icon=":material/description:", on_click="ignore")
        st.download_button(
            "Download data (JSON)", brief.model_dump_json(indent=2), f"{file_stem(brief)}.json",
            mime="application/json", icon=":material/data_object:", on_click="ignore")


def _summary(brief: MarketBrief) -> None:
    outlook = brief.hiring_outlook
    if outlook.rating == "Not assessed":
        st.error("The job adverts could not be searched. Check the run details below and try "
                 "again in a few minutes.", icon=":material/cloud_off:")
    if brief.scope_note:
        st.warning(plain(brief.scope_note), icon=":material/info:")
    colour, icon = OUTLOOK[outlook.rating]
    with card("summary"):
        st.subheader("Executive summary", anchor=False)
        with st.container(horizontal=True):
            st.badge(f"Hiring outlook: {outlook.rating}", icon=icon, color=colour)
            st.badge(f"{outlook.confidence} confidence",
                     color=CONFIDENCE_COLOUR[outlook.confidence])
        st.markdown(plain(brief.summary))
        st.caption(f"Outlook rule: {plain(outlook.reason)}")
        st.caption("The summary is worded from the computed figures; a sentence with a number "
                   "that does not match them is replaced.")


def _short(value: float) -> str:
    if value >= 1_000_000:
        return f"{value / 1_000_000:.2f}M"
    return f"{value / 1_000:.0f}K" if value >= 10_000 else f"{value:,.0f}"


def _indicators(metrics: Metrics, facts: dict) -> None:
    volume, employers = facts.get("demand.volume"), facts.get("demand.employers")
    disclosure, band = facts.get("pay.disclosure"), metrics.salary_band
    st.subheader("Market overview", anchor=False)
    a, b, c, d = st.columns(4)
    with a, card("kpi-postings", height="stretch"):
        st.metric(
            "Relevant postings", f"{metrics.analysed:,}",
            help="Adverts that match the role after screening titles."
                 + (f" The search matched {volume.values['matched']:,.0f}." if volume else ""))
    with b, card("kpi-employers", height="stretch"):
        st.metric("Employers hiring",
                  f"{employers.values['distinct_employers']:,.0f}" if employers else "n/a",
                  help="Distinct company names among the relevant adverts.")
    with c, card("kpi-pay", height="stretch"):
        st.metric(f"Median pay, {metrics.currency}" if band else "Median pay",
                  _short(band["median"]) if band else "n/a",
                  help=metrics.salary_note or "Annual advertised pay.")
    with d, card("kpi-disclosure", height="stretch"):
        st.metric("Adverts stating pay",
                  f"{disclosure.values['share_pct']:.0f}%" if disclosure else "n/a",
                  help="Share of relevant adverts with a usable salary. Low values mean the "
                       "pay figures rest on few adverts.")


def _chart(html: str) -> None:
    st.markdown(html, unsafe_allow_html=True)  # charts.py escapes all outside text


def _recommendations(brief: MarketBrief, metrics: Metrics, facts: dict) -> None:
    rec = brief.recommendations
    st.subheader("Recommendations", anchor=False)
    left, right = st.columns(2)
    with left, card("advertise", height="stretch"):
        st.caption("Advertise the job as (suggested by the AI model)")
        st.subheader(plain(rec.job_title), anchor=False)
        st.caption("Lead the description with (most requested skills)")
        if rec.lead_skills:
            with st.container(horizontal=True):
                for skill in rec.lead_skills:
                    st.badge(plain(skill), color="blue")
        else:
            st.write("Not enough skill data to recommend any.")
    with right, card("salary", height="stretch"):
        st.caption("Salary band (calculated from stated pay)")
        if metrics.salary_band:
            st.markdown(f"**{plain(rec.salary_band)}**")
            if pay := facts.get("pay.range"):
                st.badge(f"{pay.confidence} confidence, from {pay.n} adverts",
                         color=CONFIDENCE_COLOUR[pay.confidence])
            _chart(charts.salary_band(metrics.salary_band, metrics.currency))
            st.caption("Bar: middle 50% of stated pay. Line: median.")
        else:
            st.info(metrics.salary_note or "Not enough salary data.", icon=":material/info:")


def _signals(metrics: Metrics, facts: dict, postings: list[Posting]) -> None:
    if not postings:
        st.info("No relevant job postings were found, so there is nothing to chart.",
                icon=":material/info:")
        return
    left, right = st.columns(2)
    with left, card("skills", height="stretch"):
        st.markdown("**Most requested skills**")
        skills = [f for f in metrics.facts if f.id.startswith("skill.")]
        if skills:
            _chart(charts.ranked_bars(
                [{"name": name, "value": f.values["share_pct"],
                  "label": f"{f.values['share_pct']:.0f}% ({f.values['postings']:.0f})"}
                 for name, f in zip(metrics.top_skills, skills)]))
            st.caption("Share of adverts (count). Undercounts: the job API returns shortened "
                       "descriptions.")
        else:
            st.caption("No skill appeared often enough to report.")
    with right, card("employers", height="stretch"):
        st.markdown("**Most active employers**")
        employers = facts.get("demand.employers")
        rows = [{"name": name, "value": count, "label": f"{count:.0f}"}
                for name, count in (employers.values.items() if employers else [])
                if name != "distinct_employers"]
        if rows:
            _chart(charts.ranked_bars(rows))
            st.caption("Relevant adverts per company name.")
        else:
            st.caption("The adverts do not name employers.")

    left, right = st.columns(2)
    with left, card("dates", height="stretch"):
        st.markdown("**When current adverts were posted**")
        weeks = signals.weekly(postings)
        if weeks:
            _chart(charts.columns([{"name": n, "value": v} for n, v in weeks]))
        if recency := facts.get("demand.recency"):
            v = recency.values
            st.caption(f"{v['recent_pct']:.0f}% are {v['recent_days']:.0f} days old or newer; "
                       f"{v['stale_pct']:.0f}% are older than {v['stale_days']:.0f} days.")
        st.caption("Not a demand trend: filled and expired adverts drop out of search results.")
    with right, card("locations", height="stretch"):
        st.markdown("**Where the adverts are**")
        places = signals.locations(postings)
        if places:
            _chart(charts.ranked_bars(
                [{"name": n, "value": v, "label": str(v)} for n, v in places]))
            st.caption("Location as written on each advert.")
        else:
            st.caption("Not enough different locations to compare.")
