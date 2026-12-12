"""Step 4: the model labels postings in parallel batches; code does the counting."""
import json

from .. import prompts
from ..config import COUNTRIES
from ..llm import LLMError
from ..metrics.build import build_metrics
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
        # Keep only ids that were really in this batch, once each.
        wanted = {p.id for p in batch}
        items = []
        for item in result.items:
            if item.posting_id in wanted:
                wanted.discard(item.posting_id)
                items.append(item)
        return {"extractions": items}

    return extract_batch


def make_metrics_node(rate_provider):
    def compute_metrics(state: ScoutState) -> dict:
        request = state["request"]
        postings = [state["postings"][i] for i in state.get("relevant_ids", [])]
        metrics, assumptions = build_metrics(
            postings, state.get("extractions", []), state.get("api_total", 0),
            COUNTRIES.get(request.country_code, "USD"), request.currency,
            state.get("widened", False), rate_provider)
        return {"metrics": metrics, "assumptions": assumptions}

    return compute_metrics
