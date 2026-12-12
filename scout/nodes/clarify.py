"""Step 1-2: judge the request, and pause for the user when needed."""
import json

from langgraph.types import interrupt

from .. import prompts
from ..config import COUNTRIES, MAX_CLARIFY_ROUNDS
from ..schemas import QA, Assessment, HiringRequest
from ..state import ScoutState


def make_assess_node(llm):
    def assess_request(state: ScoutState) -> dict:
        request, rounds = state["request"], state.get("clarify_rounds", 0)
        payload = {
            "request": request.model_dump(exclude_none=True),
            "earlier_answers": [qa.model_dump() for qa in state.get("qa_log", [])],
            "supported_countries": sorted(COUNTRIES),
            "last_chance": rounds >= MAX_CLARIFY_ROUNDS,
        }
        result = llm.structured(Assessment, prompts.ASSESS, json.dumps(payload))

        updated = HiringRequest(
            role=result.role.strip() or request.role,
            location=result.location.strip(),
            country_code=result.country_code.strip().lower() or request.country_code,
            seniority=result.seniority or request.seniority,
            work_mode=result.work_mode or request.work_mode,
            currency=request.currency or result.currency,
            details=request.details,
        )
        questions = [q.strip() for q in result.questions if q.strip()][:3]
        if not updated.role:
            questions = questions or ["Which job title are you hiring for?"]
        elif not updated.country_code:
            questions = questions or ["Which city and country is the role in?"]
        is_clear = not questions or (result.is_clear and bool(updated.role and updated.country_code))

        assumptions = list(result.assumptions)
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
