"""Step 1-2: judge the request, and pause for the user when needed."""
import json
import re

from langgraph.types import interrupt

from .. import prompts
from ..config import ANYWHERE, COUNTRIES, COUNTRY_NAMES, MAX_CLARIFY_ROUNDS, default_country
from ..schemas import QA, Assessment, HiringRequest
from ..state import ScoutState


# A question about where the job is. "remote" alone is not one: it can be part of a title.
ABOUT_PLACE = re.compile(r"\b(city|cities|town|location|located|where|region|country|state|area)\b",
                         re.IGNORECASE)


def _place_optional(request: HiringRequest) -> tuple[HiringRequest, list[str]]:
    """A remote role needs a country to search in, but no city.

    Also drops location text that names no particular place: "remote", or the country
    itself, which the job search would treat as a town and find nothing.
    """
    place = request.location.strip()
    updates, notes = {}, []
    if place.lower() in ANYWHERE:
        updates = {"location": "", "work_mode": "remote"}
        place = ""
    named = next((code for code, name in COUNTRY_NAMES.items() if place.lower() == name.lower()), "")
    if named:
        updates |= {"location": "", "country_code": request.country_code or named}
        place = ""
    request = request.model_copy(update=updates)
    if (request.work_mode or "").lower() == "remote" and not place and not request.country_code:
        code = default_country()
        request = request.model_copy(update={"country_code": code})
        notes.append(f"Remote role with no location: searched all of {COUNTRY_NAMES[code]}. "
                     "Give a country to search a different market.")
    return request, notes


def make_assess_node(llm):
    def assess_request(state: ScoutState) -> dict:
        rounds = state.get("clarify_rounds", 0)
        request, notes = _place_optional(state["request"])
        anywhere = (request.work_mode or "").lower() == "remote" and not request.location
        payload = {
            "request": request.model_dump(exclude_none=True),
            "earlier_answers": [qa.model_dump() for qa in state.get("qa_log", [])],
            "supported_countries": sorted(COUNTRIES),
            "last_chance": rounds >= MAX_CLARIFY_ROUNDS,
        }
        result = llm.structured(Assessment, prompts.ASSESS, json.dumps(payload))

        updated = HiringRequest(
            role=result.role.strip() or request.role,
            # The model must not invent a city for a remote role that has none.
            location="" if anywhere and not state.get("qa_log") else result.location.strip(),
            country_code=result.country_code.strip().lower() or request.country_code,
            seniority=result.seniority or request.seniority,
            work_mode=result.work_mode or request.work_mode,
            currency=request.currency or result.currency,
            details=request.details,
        )
        updated, extra = _place_optional(updated)
        notes += extra
        questions = [q.strip() for q in result.questions if q.strip()][:3]
        anywhere = (updated.work_mode or "").lower() == "remote" and not updated.location
        if anywhere and updated.country_code:
            # The prompt says not to ask; models sometimes do, so code enforces it.
            questions = [q for q in questions if not ABOUT_PLACE.search(q)]
        if not updated.role:
            questions = questions or ["Which job title are you hiring for?"]
        elif not updated.country_code:
            questions = questions or ["Which city and country is the role in?"]
        is_clear = not questions or (result.is_clear and bool(updated.role and updated.country_code))

        assumptions = notes + list(result.assumptions)
        if not is_clear and rounds >= MAX_CLARIFY_ROUNDS:
            is_clear = True
            assumptions.append(
                f"Still ambiguous after {rounds} rounds; searched for '{updated.role}' "
                f"in '{updated.location or updated.country_code or 'an unknown location'}'.")
        return {"request": updated, "is_clear": is_clear,
                "questions": [] if is_clear else questions, "assumptions": assumptions}

    return assess_request


def ask_user(state: ScoutState) -> dict:
    """Only the pause lives here: this node runs again from the top on resume."""
    questions = state["questions"]
    answer = interrupt({"type": "clarify", "questions": questions})
    if isinstance(answer, list):
        answers = [str(a).strip() for a in answer]
    else:
        answers = [str(answer or "").strip()] * len(questions)
    answers += [""] * (len(questions) - len(answers))
    return {
        "qa_log": [QA(question=q, answer=a or "(no answer)") for q, a in zip(questions, answers)],
        "clarify_rounds": state.get("clarify_rounds", 0) + 1,
    }


def route_after_assess(state: ScoutState) -> str:
    return "plan_search" if state["is_clear"] else "ask_user"
