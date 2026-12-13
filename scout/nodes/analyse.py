"""Step 4: the model labels postings in parallel batches; code does the counting."""
import json
import re

from .. import prompts
from ..config import COUNTRIES
from ..llm import LLMError
from ..metrics.build import build_metrics
from ..metrics.skills import mentioned
from ..schemas import ApiError, BatchExtraction
from ..state import ScoutState


def make_extract_node(llm):
    def extract_batch(state: dict) -> dict:
        """Receives {'batch': [Posting]} from Send, not the whole state."""
        batch = state["batch"]
        payload = json.dumps([
            {"posting_id": p.id, "title": p.title, "description": p.description[:1500],
             "salary_min": p.salary_min, "salary_max": p.salary_max}
            for p in batch])
        try:
            result = llm.structured(BatchExtraction, prompts.EXTRACT, payload)
        except LLMError as exc:
            return {"errors": [ApiError(
                stage="analysis", message=f"a batch of {len(batch)} postings was skipped: {exc}")]}
        # Keep only ids from this batch, once each, and skills found in that advert.
        texts = {p.id: f"{p.title} {p.description}" for p in batch}
        items = []
        for item in result.items:
            text = texts.pop(item.posting_id, None)
            if text is not None:
                skills = [s for s in item.skills if mentioned(s, text)]
                items.append(item.model_copy(update={"skills": skills}))
        return {"extractions": items}

    return extract_batch


REMOTE = re.compile(r"\b(remote|work(ing)? from home|wfh)\b", re.IGNORECASE)
MOSTLY = 0.8  # below this share, the figures are not really about remote jobs


def _remote_scope(request, postings) -> str:
    """The job API has no remote filter, so count what the adverts themselves say."""
    if (request.work_mode or "").lower() != "remote" or not postings:
        return ""
    found = sum(bool(REMOTE.search(f"{p.title} {p.location} {p.description}")) for p in postings)
    if found >= MOSTLY * len(postings):
        return ""
    return (f"Only {found} of {len(postings)} analysed adverts mention remote work, so these "
            "figures describe the wider market for this role, not remote jobs alone.")


def make_metrics_node(rate_provider):
    def compute_metrics(state: ScoutState) -> dict:
        request = state["request"]
        postings = [state["postings"][i] for i in state.get("relevant_ids", [])]
        scope = _remote_scope(request, postings)
        metrics, assumptions = build_metrics(
            postings, state.get("extractions", []), state.get("api_total", 0),
            COUNTRIES.get(request.country_code, "USD"), request.currency,
            state.get("widened", False) or bool(scope), rate_provider)  # wider = less sure
        metrics.scope_note = scope
        search_failed = any(e.stage == "search" for e in state.get("errors", []))
        if search_failed and not state.get("postings"):
            # "No adverts" and "could not look" must never read the same.
            metrics.outlook = "Not assessed"
            metrics.outlook_reason = ("The job adverts could not be searched, so nothing is "
                                      "known about this market yet.")
            metrics.salary_note = "The job adverts could not be searched."
        return {"metrics": metrics, "assumptions": assumptions}

    return compute_metrics
