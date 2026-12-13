"""The agent as an explicit LangGraph. Read this file first."""
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph

from . import schemas
from .config import Settings
from .metrics.salary import fetch_rate
from .nodes import analyse, brief, clarify, search
from .state import ScoutState


# What each node is doing, for progress messages in the CLI and web UI.
STEPS = {
    "assess_request": "Checking the request", "plan_search": "Planning the search",
    "search_agent": "Choosing searches", "run_tools": "Fetching postings from Adzuna",
    "screen_relevance": "Screening titles for relevance", "broaden": "Too few results, broadening",
    "extract_batch": "Analysing a batch of postings", "compute_metrics": "Computing figures",
    "write_brief": "Writing the brief",
}


def _checkpointer() -> InMemorySaver:
    # Name our own types so they can be restored from checkpoints after a pause.
    types = [(schemas.__name__, name) for name in (
        "HiringRequest", "QA", "SearchPlan", "Posting", "ApiError", "Fact", "Metrics",
        "PostingExtraction", "MarketBrief")]
    return InMemorySaver(serde=JsonPlusSerializer(allowed_msgpack_modules=types))


def build_graph(llm, jobs_client, rate_provider=fetch_rate, checkpointer=None):
    g = StateGraph(ScoutState)

    g.add_node("assess_request", clarify.make_assess_node(llm))
    g.add_node("ask_user", clarify.ask_user)
    g.add_node("plan_search", search.make_plan_node(llm))
    g.add_node("approve_plan", search.approve_plan)
    g.add_node("search_agent", search.make_search_agent_node(llm, jobs_client))
    g.add_node("run_tools", search.make_run_tools_node(jobs_client))
    g.add_node("screen_relevance", search.make_screen_node(llm))
    g.add_node("broaden", search.make_broaden_node(llm))
    g.add_node("extract_batch", analyse.make_extract_node(llm))
    g.add_node("compute_metrics", analyse.make_metrics_node(rate_provider))
    g.add_node("write_brief", brief.make_brief_node(llm))

    g.add_edge(START, "assess_request")
    # Decision 1: is the request clear?
    g.add_conditional_edges("assess_request", clarify.route_after_assess,
                            ["ask_user", "plan_search"])
    g.add_edge("ask_user", "assess_request")  # re-check, so vague answers are caught
    g.add_conditional_edges("plan_search", search.route_after_plan,
                            ["approve_plan", "search_agent"])
    g.add_edge("approve_plan", "search_agent")
    # Tool loop: the model may stop, or search again after seeing the results.
    g.add_conditional_edges("search_agent", search.route_after_search_agent,
                            ["run_tools", "screen_relevance"])
    g.add_conditional_edges("run_tools", search.route_after_tools,
                            ["search_agent", "screen_relevance"])
    # Decision 2: enough postings? Broaden, or fan out into batches.
    g.add_conditional_edges("screen_relevance", search.route_after_screen,
                            ["broaden", "extract_batch", "compute_metrics"])
    g.add_edge("broaden", "search_agent")
    g.add_edge("extract_batch", "compute_metrics")
    g.add_edge("compute_metrics", "write_brief")
    g.add_edge("write_brief", END)

    return g.compile(checkpointer=checkpointer or _checkpointer())


def build_live_graph(settings: Settings | None = None):
    """Graph wired to Gemini and Adzuna; fails early with a clear message."""
    from .llm import GeminiLLM
    from .net import prefer_ipv4
    from .tools.adzuna import AdzunaClient

    prefer_ipv4()

    settings = settings or Settings.from_env()
    if missing := settings.missing_keys():
        raise SystemExit(f"Missing settings: {', '.join(missing)}. Copy .env.example to .env.")
    client = AdzunaClient(settings.adzuna_app_id, settings.adzuna_app_key, settings.adzuna_interval)
    return build_graph(GeminiLLM(settings), client)
