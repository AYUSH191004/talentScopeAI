"""Step 5: the model phrases the findings; code checks every number it writes."""
import json
import re
from datetime import date

from .. import prompts
from ..config import COUNTRY_NAMES
from ..llm import LLMError
from ..schemas import (
    ApiError, BriefDraft, Fact, HiringOutlook, Insight, MarketBrief, Recommendations, RunNotes,
)
from ..state import ScoutState

# A number not glued to a letter, so "S3" or "Web3" are ignored.
NUMBER = re.compile(r"(?<![A-Za-z\d.])(\d[\d,]*(?:\.\d+)?)\s?([kK]\b)?")


def numbers_in(text: str) -> list[float]:
    return [float(n.replace(",", "")) * (1000 if k else 1) for n, k in NUMBER.findall(text)]


def allowed_numbers(facts: list[Fact]) -> list[float]:
    allowed = []
    for fact in facts:
        allowed.append(float(fact.n))
        allowed.extend(float(v) for v in fact.values.values() if isinstance(v, (int, float)))
        allowed.extend(numbers_in(fact.statement))
    return allowed


def is_grounded(text: str, facts: list[Fact]) -> bool:
    """Every number must match a fact value (0.5% slack for rounding like 85k)."""
    allowed = allowed_numbers(facts)
    return all(any(abs(n - a) <= max(0.005 * a, 0.01) for a in allowed) for n in numbers_in(text))


def make_brief_node(llm):
    def write_brief(state: ScoutState) -> dict:
        request, metrics = state["request"], state["metrics"]
        facts = {f.id: f for f in metrics.facts}
        country = COUNTRY_NAMES.get(request.country_code, request.country_code.upper())
        where = request.location or country or "the requested location"
        if (request.work_mode or "").lower() == "remote" and not request.location and country:
            where = f"{country} (remote)"
        errors, draft = [], None
        if facts:
            payload = {"role": request.role, "location": where,
                       "facts": [f.model_dump(exclude={"posting_ids"}) for f in facts.values()],
                       "hiring_outlook": metrics.outlook}
            try:
                draft = llm.structured(BriefDraft, prompts.BRIEF, json.dumps(payload))
            except LLMError as exc:
                errors.append(ApiError(stage="brief", message=f"template text used: {exc}"))

        insights, rejected = {}, 0
        for item in draft.insights if draft else []:
            fact = facts.get(item.fact_id)
            if fact and is_grounded(item.text, [fact]):
                insights[fact.id] = _insight(fact, item.text)
            else:
                rejected += 1
        # Core findings are always present, in the code's own words if need be.
        core = ["demand.volume", "demand.recency", "demand.employers", "pay.range",
                "pay.disclosure"] + [i for i in facts if i.startswith("skill.")][:3]
        for fact_id in core:
            if fact_id in facts and fact_id not in insights:
                insights[fact_id] = _insight(facts[fact_id], facts[fact_id].statement)

        summary = draft.summary.strip() if draft else ""
        if not summary or not is_grounded(summary, list(facts.values())):
            rejected += bool(summary)
            summary = _template_summary(request.role, where, facts)
        if metrics.outlook == "Not assessed":
            summary = (f"The job search for {request.role} in {where} did not complete, so no "
                       "market figures can be given. Try again later; the run notes say why.")
        if rejected:
            errors.append(ApiError(
                stage="brief",
                message=f"{rejected} sentence(s) with unsupported claims were replaced or dropped."))

        salary = "Not enough data"
        if metrics.salary_band:
            b = metrics.salary_band
            salary = f"{metrics.currency} {b['p25']:,.0f} - {b['p75']:,.0f} a year (median {b['median']:,.0f})"
        title = (draft.job_title.strip() if draft else "") or request.role

        postings = state.get("postings", {})
        cited = {i for ins in insights.values() for i in ins.posting_ids}
        all_errors = state.get("errors", []) + errors
        brief = MarketBrief(
            role=request.role, location=where, generated_on=date.today().isoformat(),
            scope_note=metrics.scope_note,
            summary=summary, insights=list(insights.values()),
            recommendations=Recommendations(job_title=title, salary_band=salary,
                                            lead_skills=metrics.top_skills[:5]),
            hiring_outlook=HiringOutlook(rating=metrics.outlook, reason=metrics.outlook_reason,
                                         confidence=metrics.outlook_confidence),
            run_notes=RunNotes(
                questions_and_answers=state.get("qa_log", []),
                postings_fetched=len(postings), postings_analysed=metrics.analysed,
                searches=state.get("searches", []),
                assumptions=list(dict.fromkeys(
                    state.get("assumptions", []) + _standing_notes(state, metrics))),
                problems=[f"{e.stage}: {e.message}" for e in all_errors]),
            sources={i: postings[i].url for i in sorted(cited) if i in postings},
        )
        return {"brief": brief, "errors": errors}

    return write_brief


def _insight(fact: Fact, text: str) -> Insight:
    return Insight(text=text.strip(), confidence=fact.confidence, postings=fact.n,
                   fact_id=fact.id, posting_ids=fact.posting_ids)


def _template_summary(role: str, where: str, facts: dict[str, Fact]) -> str:
    if not facts:
        return (f"No usable job postings were found for {role} in {where}. "
                "No market figures can be given; see the run notes.")
    parts = [f"Market snapshot for {role} in {where}.", facts["demand.volume"].statement]
    if "pay.range" in facts:
        parts.append(facts["pay.range"].statement)
    return " ".join(parts)


def _standing_notes(state: ScoutState, metrics) -> list[str]:
    notes = ["Job adverts from the search API are truncated, so skill shares are undercounts."]
    if state.get("retries", 0) and metrics.analysed < 30:
        notes.append(f"Still only {metrics.analysed} relevant postings after "
                     f"{state['retries']} broadening attempts; treat findings as directional.")
    return notes
