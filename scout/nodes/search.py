"""Step 3: plan, let the model call the search tool, screen, and broaden if thin."""
import json
import re

from langgraph.types import Send, interrupt

from .. import prompts
from ..config import (
    BATCH_SIZE, BROADENED_DAYS, BROADENED_RADIUS_KM, COUNTRIES, INITIAL_DAYS, MAX_RETRIES,
    MAX_SEARCH_CALLS, MIN_RELEVANT, TARGET_POSTINGS,
)
from ..llm import LLMError
from ..schemas import ApiError, Posting, RelevantTitles, SearchPlan, TitleVariants
from ..state import ScoutState
from ..tools.adzuna import PAGE_SIZE, make_search_tool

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
        return {"plan": plan, "errors": errors}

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
    def search_agent(state: ScoutState) -> dict:
        plan = state["plan"]
        if plan.country_code not in COUNTRIES:
            return {}
        search_tool = make_search_tool(client, plan.country_code, plan.target)
        payload = {"plan": plan.model_dump(exclude_none=True), "attempt": state.get("retries", 0) + 1}
        try:
            message = llm.with_tools([search_tool], prompts.SEARCH, json.dumps(payload))
        except LLMError as exc:
            return {"errors": [ApiError(stage="search_agent", message=str(exc))]}
        return {"messages": [message]}

    return search_agent


def _fingerprint(p: Posting) -> str:
    return "|".join(re.sub(r"\W+", "", part.lower()) for part in (p.title, p.company, p.location))


def make_run_tools_node(client):
    def run_tools(state: ScoutState) -> dict:
        plan = state["plan"]
        if plan.country_code not in COUNTRIES:
            return {"errors": [ApiError(
                stage="search", fatal=True,
                message=f"Adzuna does not cover country code '{plan.country_code or '?'}'.")]}

        messages = state.get("messages", [])
        last = messages[-1] if messages else None
        calls = [c for c in getattr(last, "tool_calls", None) or [] if c["name"] == "search_jobs"]
        # Only use the newest AI message, and only if it has not been executed yet.
        calls = calls[:MAX_SEARCH_CALLS] or [
            {"name": "search_jobs", "id": f"planned-{i}", "type": "tool_call",
             "args": {"title": title}}
            for i, title in enumerate(plan.titles)]

        existing = state.get("postings", {})
        ids, prints = set(existing), {_fingerprint(p) for p in existing.values()}
        new, tool_messages, searches, errors = {}, [], [], []
        total = state.get("api_total", 0)
        # Demand is measured on the requested title only; broader variants would inflate it.
        primary = plan.titles[0].lower()
        calls.sort(key=lambda c: str(c["args"].get("title", "")).lower() != primary)

        for index, call in enumerate(calls):
            args = dict(call["args"])
            # The plan, not the model, controls location and date window.
            args.update(location=plan.location, max_days_old=plan.max_days_old,
                        distance_km=plan.distance_km)
            # Ask for what is still missing; every variant gets at least one page.
            limit = max(plan.target - len(ids), PAGE_SIZE)
            tool = make_search_tool(client, plan.country_code, limit)
            message = tool.invoke({**call, "args": args})
            tool_messages.append(message)
            result = message.artifact
            searches.append(message.content)
            if index == 0:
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

        update = {"postings": new, "api_total": total, "searches": searches, "errors": errors}
        if messages and getattr(last, "tool_calls", None):
            update["messages"] = tool_messages
        return update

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
                "widened": state.get("widened", False) or widened,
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
