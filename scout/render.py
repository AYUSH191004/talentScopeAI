"""MarketBrief -> readable Markdown, and saving both formats."""
from pathlib import Path

from .schemas import MarketBrief


def to_markdown(brief: MarketBrief) -> str:
    rec, outlook, notes = brief.recommendations, brief.hiring_outlook, brief.run_notes
    lines = [
        f"# Talent market brief: {brief.role}, {brief.location}",
        f"_Generated {brief.generated_on}_",
        "", "## Summary", brief.summary,
        "", "## Hiring outlook",
        f"**{outlook.rating}** ({outlook.confidence} confidence). {outlook.reason}",
        "", "## Insights", "", "| Finding | Confidence | Postings |", "|---|---|---|",
    ]
    lines += [f"| {i.text.replace('|', '/')} | {i.confidence} | {i.postings} |" for i in brief.insights]
    lines += [
        "", "## Recommendations",
        f"- **Job title:** {rec.job_title}",
        f"- **Salary band:** {rec.salary_band}",
        f"- **Lead the description with:** {', '.join(rec.lead_skills) or 'no skill data'}",
        "", "## Run notes",
        f"- Postings fetched: {notes.postings_fetched}; analysed: {notes.postings_analysed}",
    ]
    if notes.questions_and_answers:
        lines.append("- Questions asked:")
        lines += [f"  - {qa.question} -> {qa.answer}" for qa in notes.questions_and_answers]
    else:
        lines.append("- Questions asked: none")
    for heading, items in (("Searches", notes.searches), ("Assumptions", notes.assumptions),
                           ("Problems", notes.problems)):
        if items:
            lines.append(f"- {heading}:")
            lines += [f"  - {item}" for item in items]
    lines += ["", f"_{brief.attribution}_", ""]
    return "\n".join(lines)


def save(brief: MarketBrief, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "brief.json").write_text(brief.model_dump_json(indent=2), encoding="utf-8")
    (folder / "brief.md").write_text(to_markdown(brief), encoding="utf-8")
