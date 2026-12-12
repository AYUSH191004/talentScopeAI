"""The typed graph state. Each field is documented where it is declared."""
import operator
from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

from .schemas import (
    QA, ApiError, HiringRequest, MarketBrief, Metrics, Posting, PostingExtraction, SearchPlan,
)


def merge_dicts(left: dict, right: dict) -> dict:
    """Reducer: later keys are added, existing postings are kept."""
    return {**right, **left}


class ScoutState(TypedDict, total=False):
    # input
    request: HiringRequest  # normalised request, refined by assess_request
    approve_plan: bool  # pause for plan approval before fetching

    # clarification
    is_clear: bool  # routing flag set by assess_request
    questions: list[str]  # what the next pause will show
    qa_log: Annotated[list[QA], operator.add]  # every question and answer
    clarify_rounds: int  # bounds the clarify loop
    assumptions: Annotated[list[str], operator.add]  # every guess is reported

    # search
    plan: SearchPlan
    messages: Annotated[list[AnyMessage], add_messages]  # tool-call conversation only
    postings: Annotated[dict[str, Posting], merge_dicts]  # accumulates across retries
    api_total: int  # adverts Adzuna matched for the requested title
    search_round: int  # model turns in the current attempt
    searches: Annotated[list[str], operator.add]  # log of queries for run notes
    relevant_ids: list[str]  # the analysis set
    retries: int  # broadening attempts used
    widened: bool  # location was widened; lowers confidence
    errors: Annotated[list[ApiError], operator.add]

    # analysis and output
    extractions: Annotated[list[PostingExtraction], operator.add]  # parallel map output
    metrics: Metrics
    brief: MarketBrief
