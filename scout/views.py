"""What the web page shows. No agent logic lives here."""
import streamlit as st

from . import charts
from .render import to_markdown
from .schemas import MarketBrief, Metrics

OUTLOOK = {  # icon + word, so the rating never depends on colour alone
    "Favourable": ("green", ":material/check_circle:"),
    "Competitive": ("orange", ":material/groups:"),
    "Hard to fill": ("red", ":material/priority_high:"),
    "Not assessed": ("gray", ":material/cloud_off:"),
}
CONFIDENCE_COLOUR = {"High": "green", "Medium": "blue", "Low": "gray"}
EXAMPLES = [("Data Analyst", "Bangalore"), ("Engineer", "Texas"), ("Nurse", "Leeds")]


def plain(text: str) -> str:
    """Show text literally: advert and model text must not turn into markup."""
    for char in "\\`*_[]<>$|#~":
        text = text.replace(char, "\\" + char)
    return text


def theme_mode() -> str:
    return "dark" if getattr(st.context.theme, "type", None) == "dark" else "light"


def header() -> None:
    st.title("Talent Market Scout")
    st.markdown("Turn a hiring request into an evidence-backed market brief: **demand, pay, "
                "skills and hiring difficulty**, built from live job adverts.")


def sidebar() -> None:
    with st.sidebar:
        st.subheader("How it works")
        st.markdown("1. **Tell it the role and place** (no place needed for remote)\n"
                    "2. **Answer a question or two**, only if the request is ambiguous\n"
                    "3. **It searches real adverts** and widens the search if results are thin\n"
                    "4. **You get a brief** to download and share")
        st.subheader("Confidence tags")
        st.badge("High", color="green")
        st.caption("100+ postings. Safe to share.")
        st.badge("Medium", color="blue")
        st.caption("30 to 99 postings. Share with a caveat.")
        st.badge("Low", color="gray")
        st.caption("Thin evidence. Directional only.")
        st.caption("Pay has stricter rules, and skills are capped at Medium.")
        st.divider()
        st.caption("Data: The Adzuna API. Models: Google Gemini. Built with LangGraph. "
                   "Prototype, not for commercial use.")


def landing() -> None:
    st.subheader("What you get")
    cards = [
        (":material/trending_up:", "Demand", "How many relevant adverts, how fresh they are "
                                             "and who is hiring."),
        (":material/payments:", "Pay", "Median and middle 50% of advertised salaries, with how "
                                       "many adverts state pay."),
        (":material/checklist:", "Skills", "What employers ask for, counted once per advert."),
    ]
    for column, (icon, title, text) in zip(st.columns(3), cards):
        with column.container(border=True, height="stretch"):
            st.markdown(f"{icon} **{title}**")
            st.caption(text)


def brief_view(brief: MarketBrief, metrics: Metrics) -> None:
    facts = {f.id: f for f in metrics.facts}
    st.header(plain(f"{brief.role} in {brief.location}"))
    st.caption(f"Generated {brief.generated_on} | {brief.run_notes.postings_analysed} relevant "
               f"postings analysed")

    outlook = brief.hiring_outlook
    if outlook.rating == "Not assessed":
        st.error("The job adverts could not be searched. Please try again in a few minutes.",
                 icon=":material/cloud_off:")
    if brief.scope_note:
        st.warning(plain(brief.scope_note), icon=":material/info:")
    colour, icon = OUTLOOK[outlook.rating]
    with st.container(border=True):
        with st.container(horizontal=True):
            st.badge(f"Hiring outlook: {outlook.rating}", icon=icon, color=colour)
            st.badge(f"{outlook.confidence} confidence",
                     color=CONFIDENCE_COLOUR[outlook.confidence])
        st.markdown(plain(brief.summary))
        st.caption(plain(outlook.reason))

    _headline_numbers(metrics, facts)
    overview, demand, insights, notes = st.tabs(
        ["Recommendations", "Demand and skills", "All insights", "Run notes"])
    with overview:
        _recommendations(brief, metrics, facts)
    with demand:
        _demand_and_skills(metrics, facts)
    with insights:
        _insights(brief)
    with notes:
        _run_notes(brief)

    st.divider()
    markdown = to_markdown(brief)
    with st.container(horizontal=True):
        st.download_button("Download brief (Markdown)", markdown, "brief.md",
                           icon=":material/description:", type="primary")
        st.download_button("Download data (JSON)", brief.model_dump_json(indent=2), "brief.json",
                           icon=":material/data_object:")
    st.caption(brief.attribution)


def _headline_numbers(metrics: Metrics, facts: dict) -> None:
    volume, employers = facts.get("demand.volume"), facts.get("demand.employers")
    disclosure, band = facts.get("pay.disclosure"), metrics.salary_band
    a, b, c, d = st.columns(4)
    a.metric("Relevant postings", f"{metrics.analysed:,}", border=True,
             help=f"Search matched {volume.values['matched']:,.0f} adverts" if volume else None)
    b.metric(f"Median pay, {metrics.currency}" if band else "Median pay",
             _short(band["median"]) if band else "n/a", border=True,
             help=metrics.salary_note or "Annual advertised pay")
    c.metric("Adverts stating pay",
             f"{disclosure.values['share_pct']:.0f}%" if disclosure else "n/a", border=True)
    d.metric("Employers hiring",
             f"{employers.values['distinct_employers']:,.0f}" if employers else "n/a", border=True)


def _chart(html: str) -> None:
    st.markdown(html, unsafe_allow_html=True)  # charts.py escapes all outside text


def _short(value: float) -> str:
    if value >= 1_000_000:
        return f"{value / 1_000_000:.2f}M"
    return f"{value / 1_000:.0f}K" if value >= 10_000 else f"{value:,.0f}"


def _recommendations(brief: MarketBrief, metrics: Metrics, facts: dict) -> None:
    rec = brief.recommendations
    left, right = st.columns(2)
    with left.container(border=True, height="stretch"):
        st.caption("Advertise the job as")
        st.subheader(plain(rec.job_title))
        st.caption("Lead the description with")
        if rec.lead_skills:
            with st.container(horizontal=True):
                for skill in rec.lead_skills:
                    st.badge(plain(skill))
        else:
            st.write("Not enough skill data.")
    with right.container(border=True, height="stretch"):
        st.caption("Salary band")
        if metrics.salary_band:
            st.markdown(f"**{plain(rec.salary_band)}**")
            if pay := facts.get("pay.range"):
                st.badge(f"{pay.confidence} confidence, from {pay.n} adverts",
                         color=CONFIDENCE_COLOUR[pay.confidence])
            _chart(charts.salary_band(metrics.salary_band, metrics.currency, theme_mode()))
            st.caption("Blue: middle 50% of stated pay. Teal line: median.")
        else:
            st.info(metrics.salary_note or "Not enough salary data.", icon=":material/info:")


def _demand_and_skills(metrics: Metrics, facts: dict) -> None:
    if not facts:
        st.info("No postings to chart.", icon=":material/info:")
        return
    mode = theme_mode()
    skills = [f for f in metrics.facts if f.id.startswith("skill.")]
    st.markdown("**Most requested skills**")
    if skills:
        rows = [{"name": name, "value": f.values["share_pct"],
                 "label": f"{f.values['share_pct']:.0f}% ({f.values['postings']:.0f})"}
                for name, f in zip(metrics.top_skills, skills)]
        _chart(charts.ranked_bars(rows, mode))
        st.caption("Shares are undercounts: the job API returns shortened descriptions.")
    else:
        st.write("No skill appeared often enough to report.")

    left, right = st.columns(2)
    with left:
        st.markdown("**Most active employers**")
        employers = facts.get("demand.employers")
        if employers:
            rows = [{"name": name, "value": count, "label": f"{count:.0f}"}
                    for name, count in employers.values.items() if name != "distinct_employers"]
            _chart(charts.ranked_bars(rows, mode))
    with right:
        st.markdown("**Age of adverts**")
        recency = facts.get("demand.recency")
        if recency:
            v = recency.values
            _chart(charts.freshness(v["recent_pct"], v["stale_pct"], int(v["recent_days"]),
                                    int(v["stale_days"]), mode))


def _insights(brief: MarketBrief) -> None:
    if not brief.insights:
        st.info("No insights: no usable postings were found.", icon=":material/info:")
    for insight in brief.insights:
        with st.container(border=True):
            st.markdown(plain(insight.text))
            with st.container(horizontal=True, vertical_alignment="center"):
                st.badge(insight.confidence, color=CONFIDENCE_COLOUR[insight.confidence])
                st.caption(f"{insight.postings} postings")
                urls = [u for u in (brief.sources.get(i, "") for i in insight.posting_ids)
                        if u.startswith(("https://", "http://"))][:3]
                for number, url in enumerate(urls, 1):
                    st.link_button(f"Advert {number}", url, type="tertiary")


def _run_notes(brief: MarketBrief) -> None:
    notes = brief.run_notes
    st.markdown(f"**Postings fetched:** {notes.postings_fetched} | "
                f"**analysed:** {notes.postings_analysed}")
    if notes.questions_and_answers:
        st.markdown("**Questions asked**")
        for qa in notes.questions_and_answers:
            st.markdown(f"- {plain(qa.question)}  \n  *{plain(qa.answer)}*")
    for heading, items in (("Searches run", notes.searches),
                           ("Assumptions", notes.assumptions)):
        if items:
            st.markdown(f"**{heading}**")
            st.markdown("\n".join(f"- {plain(item)}" for item in items))
    if notes.problems:
        st.warning("\n".join(f"- {plain(item)}" for item in notes.problems),
                   icon=":material/warning:")
