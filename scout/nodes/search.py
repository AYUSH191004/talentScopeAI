"""Step 3: plan, let the model call the search tool, screen, and broaden if thin."""
import json
import re

from langchain_core.messages import ToolMessage

from langgraph.types import Send, interrupt

from .. import prompts
from ..config import (
    BATCH_SIZE, BROADENED_DAYS, BROADENED_RADIUS_KM, COUNTRIES, INITIAL_DAYS, MAX_RETRIES,
    MAX_SEARCH_CALLS, MAX_SEARCH_ROUNDS, MIN_DAYS, MIN_RELEVANT, TARGET_POSTINGS,
)
from ..llm import LLMError
from ..schemas import ApiError, Posting, RelevantTitles, SearchPlan, TitleVariants
from ..state import ScoutState
from ..tools.adzuna import PAGE_SIZE, describe_query, make_search_tool

TITLES_PER_SCREEN = 100


def _unique(items: list[str]) -> list[str]:
    seen, out = set(), []
    for item in (i.strip() for i in items):
        if item and item.lower() not in seen:
            seen.add(item.lower())
            out.append(item)
    return out


def _title_variants(llm, payload: dict, fallback: list[str]) -> tuple[list[str], list[ApiError]]:
    try:
        result = llm.structured(TitleVariants, prompts.TITLES, json.dumps(payload))
        return _unique(fallback[:1] + result.titles)[:MAX_SEARCH_CALLS], []
    except LLMError as exc:
        return fallback, [ApiError(stage="plan", message=str(exc))]


def make_plan_node(llm):
    def plan_search(state: ScoutState) -> dict:
        request = state["request"]
        titles, errors = _title_variants(
            llm, {"role": request.role, "seniority": request.seniority}, [request.role])
        remote = (request.work_mode or "").lower() == "remote"
        plan = SearchPlan(
            titles=[f"{t} remote" if remote else t for t in titles],
            country_code=request.country_code, location=request.location,
            max_days_old=INITIAL_DAYS, seniority=request.seniority,
            work_mode=request.work_mode, target=TARGET_POSTINGS,
        )
        return {"plan": plan, "errors": errors, "search_round": 0}

    return plan_search


def approve_plan(state: ScoutState) -> dict:
    """Optional second pause: the user approves or edits the plan."""
    plan = state["plan"]
    reply = interrupt({"type": "approve_plan", "plan": plan.model_dump()})
    if not isinstance(reply, dict):
        return {}
    edits = {}
    titles = reply.get("titles")
    if isinstance(titles, list) and _unique([str(t) for t in titles]):
        edits["titles"] = _unique([str(t) for t in titles])[:MAX_SEARCH_CALLS]
    if isinstance(reply.get("location"), str):
        edits["location"] = reply["location"].strip()
    days = str(reply.get("max_days_old", ""))
    if days.isdigit() and 1 <= int(days) <= 365:
        edits["max_days_old"] = int(days)
    edits = {k: v for k, v in edits.items() if v != getattr(plan, k)}
    if not edits:
        return {}
    return {"plan": plan.model_copy(update=edits),
            "assumptions": [f"User edited the search plan: {edits}."]}


def make_search_agent_node(llm, client):
    """The model chooses the searches. In round 2 it has seen what round 1 returned."""

    def search_agent(state: ScoutState) -> dict:
        plan, round_no = state["plan"], state.get("search_round", 0) + 1
        if plan.country_code not in COUNTRIES:
            return {"search_round": round_no}
        payload = {
            "plan": plan.model_dump(exclude_none=True),
            "requested_title": plan.titles[0],
            "approved_by_user": bool(state.get("approve_plan")),
            "attempt": state.get("retries", 0) + 1,
            "round": round_no,
            "postings_collected": len(state.get("postings", {})),
            "results_so_far": [m.content for m in state.get("messages", [])
                               if isinstance(m, ToolMessage)],
        }
        tool = make_search_tool(client, plan.country_code, plan.target)
        try:
            message = llm.with_tools([tool], prompts.SEARCH, json.dumps(payload))
        except LLMError as exc:
            return {"search_round": round_no,
                    "errors": [ApiError(stage="search_agent", message=str(exc))]}
        return {"messages": [message], "search_round": round_no}

    return search_agent


def _model_calls(state: ScoutState) -> list[dict]:
    messages = state.get("messages", [])
    calls = getattr(messages[-1], "tool_calls", None) if messages else None
    return [c for c in calls or [] if c["name"] == "search_jobs"][:MAX_SEARCH_CALLS]


def route_after_search_agent(state: ScoutState) -> str:
    """Round 1 always searches; later the model may simply stop."""
    return "run_tools" if state["search_round"] == 1 or _model_calls(state) else "screen_relevance"


def route_after_tools(state: ScoutState) -> str:
    hopeless = any(e.fatal for e in state.get("errors", []))
    if state["search_round"] < MAX_SEARCH_ROUNDS and not hopeless:
        return "search_agent"
    return "screen_relevance"


def _fingerprint(p: Posting) -> str:
    return "|".join(re.sub(r"\W+", "", part.lower()) for part in (p.title, p.company, p.location))


def make_run_tools_node(client):
    """Execute the model's tool calls within the limits of the plan."""

    def run_tools(state: ScoutState) -> dict:
        plan = state["plan"]
        if plan.country_code not in COUNTRIES:
            return {"errors": [ApiError(
                stage="search", fatal=True,
                message=f"Adzuna does not cover country code '{plan.country_code or '?'}'.")]}

        def planned(title, i):
            return {"name": "search_jobs", "id": f"planned-{i}", "type": "tool_call",
                    "args": {"title": title}}

        primary = plan.titles[0].lower()
        calls = _model_calls(state)
        if state.get("search_round", 1) == 1:
            if not calls:  # the model made no tool call: follow the plan
                calls = [planned(t, i) for i, t in enumerate(plan.titles)]
            elif not any(str(c["args"].get("title", "")).lower() == primary for c in calls):
                calls = [planned(plan.titles[0], 0)] + calls[:MAX_SEARCH_CALLS - 1]

        approved = {t.lower() for t in plan.titles} if state.get("approve_plan") else None
        existing = state.get("postings", {})
        ids, prints = set(existing), {_fingerprint(p) for p in existing.values()}
        done = list(state.get("searches", []))
        new, tool_messages, searches, errors = {}, [], [], []
        total = state.get("api_total", 0)

        for call in calls:
            title = str(call["args"].get("title", "")).strip()
            if not title or (approved and title.lower() not in approved):
                continue
            # The model may narrow the window; the requested title keeps the plan's.
            days = plan.max_days_old
            asked = str(call["args"].get("max_days_old", ""))
            if title.lower() != primary and asked.isdigit():
                days = min(max(int(asked), MIN_DAYS), plan.max_days_old)
            query = describe_query(title, plan.location or plan.country_code.upper(), days,
                                   plan.distance_km)
            if any(line.startswith(f"{query}:") for line in done + searches):
                continue  # already searched: do not spend quota twice

            # Ask for what is still missing; every search gets at least one page.
            limit = max(plan.target - len(ids), PAGE_SIZE)
            tool = make_search_tool(client, plan.country_code, limit, plan.location,
                                    plan.distance_km)
            message = tool.invoke({**call, "args": {"title": title, "max_days_old": days}})
            tool_messages.append(message)
            result = message.artifact
            searches.append(result["log"])
            if title.lower() == primary:  # variants would inflate the demand figure
                total = max(total, result["total"])
            if result["error"]:
                errors.append(ApiError(stage="search", message=result["error"],
                                       fatal=result["fatal"]))
                if result["fatal"]:
                    break
            for posting in result["postings"]:
                mark = _fingerprint(posting)
                if posting.id not in ids and mark not in prints:
                    ids.add(posting.id)
                    prints.add(mark)
                    new[posting.id] = posting

        return {"postings": new, "api_total": total, "searches": searches, "errors": errors,
                "messages": tool_messages}

    return run_tools


def _norm_title(title: str) -> str:
    return " ".join(title.lower().split())


def _keyword_match(title: str, wanted: list[str]) -> bool:
    words = set(re.findall(r"\w+", title))
    return any(set(re.findall(r"\w+", w.lower())) <= words for w in wanted)


def make_screen_node(llm):
    def screen_relevance(state: ScoutState) -> dict:
        postings = state.get("postings", {})
        request, plan = state["request"], state["plan"]
        titles = sorted({_norm_title(p.title) for p in postings.values()})
        keep, errors = set(), []
        for start in range(0, len(titles), TITLES_PER_SCREEN):
            chunk = titles[start:start + TITLES_PER_SCREEN]
            payload = {"role": request.role, "seniority": plan.seniority,
                       "titles": {i: t for i, t in enumerate(chunk)}}
            try:
                result = llm.structured(RelevantTitles, prompts.RELEVANCE, json.dumps(payload))
                keep.update(chunk[i] for i in result.relevant if 0 <= i < len(chunk))
            except LLMError as exc:
                errors.append(ApiError(stage="screen", message=f"keyword match used instead: {exc}"))
                keep.update(t for t in chunk if _keyword_match(t, plan.titles))
        ids = [i for i, p in postings.items() if _norm_title(p.title) in keep]
        return {"relevant_ids": ids, "errors": errors}

    return screen_relevance


def make_broaden_node(llm):
    """Fixed ladder: 1) longer window and more titles, 2) wider area, no seniority."""

    def broaden(state: ScoutState) -> dict:
        plan, attempt = state["plan"], state.get("retries", 0) + 1
        errors = []
        if attempt == 1:
            titles, errors = _title_variants(
                llm, {"role": state["request"].role, "already_tried": plan.titles,
                      "instruction": "suggest broader or alternative titles"}, plan.titles[:1])
            update = {"titles": _unique(plan.titles + titles)[:MAX_SEARCH_CALLS],
                      "max_days_old": BROADENED_DAYS}
            note = f"Retry 1: widened the date window to {BROADENED_DAYS} days and added title variants."
            widened = False
        else:
            update = {"seniority": None}
            widened = bool(plan.location)
            if plan.location:
                update["distance_km"] = BROADENED_RADIUS_KM
                note = f"Retry 2: searched within {BROADENED_RADIUS_KM} km of {plan.location}."
            else:
                note = "Retry 2: removed the seniority filter."
        return {"plan": plan.model_copy(update=update), "retries": attempt,
                "widened": state.get("widened", False) or widened, "search_round": 0,
                "assumptions": [note], "errors": errors}

    return broaden


def route_after_plan(state: ScoutState) -> str:
    return "approve_plan" if state.get("approve_plan") else "search_agent"


def route_after_screen(state: ScoutState):
    """Too few -> broaden (at most twice). Otherwise analyse in parallel batches."""
    relevant = state.get("relevant_ids", [])
    hopeless = any(e.fatal for e in state.get("errors", []))
    if len(relevant) < MIN_RELEVANT and state.get("retries", 0) < MAX_RETRIES and not hopeless:
        return "broaden"
    if not relevant:
        return "compute_metrics"
    postings = [state["postings"][i] for i in relevant]
    return [Send("extract_batch", {"batch": postings[i:i + BATCH_SIZE]})
            for i in range(0, len(postings), BATCH_SIZE)]
