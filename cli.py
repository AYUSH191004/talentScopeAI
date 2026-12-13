"""Command line runner, including both pauses.

python cli.py "Data Analyst" "Bangalore"
python cli.py "Engineer" "Texas" --out runs/engineer
python cli.py "Data Analyst" --work-mode remote --country in
"""
import argparse
import json
import re
import uuid
from pathlib import Path

from langgraph.types import Command

from scout.graph import STEPS, build_live_graph
from scout.llm import LLMError
from scout.render import save, to_markdown
from scout.schemas import HiringRequest


def ask(payload: dict):
    """Turn one interrupt into the value to resume with."""
    if payload["type"] == "clarify":
        print("\nI need a bit more information:")
        return [input(f"  {q}\n  > ").strip() for q in payload["questions"]]
    plan = payload["plan"]
    print(f"\nSearch plan:\n{json.dumps(plan, indent=2)}")
    titles = input("Press Enter to approve, or type new titles separated by commas:\n> ").strip()
    return {"titles": titles.split(",")} if titles else {"approved": True}


def run(graph, inputs: dict, answer=ask):
    """Drive the graph to completion, resuming the same thread after each pause."""
    config = {"configurable": {"thread_id": str(uuid.uuid4())}, "max_concurrency": 3,
              "recursion_limit": 50}
    pauses, step = [], inputs
    while True:
        for event in graph.stream(step, config, stream_mode="tasks"):
            if "input" in event and event["name"] in STEPS:  # a node is starting
                print(f"  ... {STEPS[event['name']]}", flush=True)
        state = graph.get_state(config)
        interrupts = state.interrupts
        if not interrupts:
            return state.values, pauses
        payload = interrupts[0].value
        reply = answer(payload)
        pauses.append({"asked": payload, "reply": reply})
        step = Command(resume=reply)


def main() -> None:
    parser = argparse.ArgumentParser(description="Talent Market Scout Agent")
    parser.add_argument("role")
    parser.add_argument("location", nargs="?", default="",
                        help="city or region; optional with --work-mode remote")
    parser.add_argument("--country", default="", help="two-letter code, e.g. in, us, gb")
    parser.add_argument("--seniority")
    parser.add_argument("--work-mode", choices=["remote", "hybrid", "on-site"])
    parser.add_argument("--currency", help="e.g. USD")
    parser.add_argument("--details")
    parser.add_argument("--approve-plan", action="store_true", help="pause to review the plan")
    parser.add_argument("--out", help="folder for brief.json and brief.md")
    args = parser.parse_args()
    if not args.location and args.work_mode != "remote":
        parser.error("location is required unless --work-mode remote")

    request = HiringRequest(
        role=args.role, location=args.location, country_code=args.country.lower(),
        seniority=args.seniority, work_mode=args.work_mode, currency=args.currency,
        details=args.details)
    try:
        result, pauses = run(build_live_graph(),
                             {"request": request, "approve_plan": args.approve_plan})
    except LLMError as exc:
        raise SystemExit(f"The language model could not be reached: {exc}")

    brief = result["brief"]
    print("\n" + to_markdown(brief))
    slug = re.sub(r"\W+", "-", f"{args.role}-{args.location or 'remote'}".lower()).strip("-")
    folder = Path(args.out or f"runs/{slug}")
    save(brief, folder)
    (folder / "pauses.json").write_text(json.dumps(pauses, indent=2), encoding="utf-8")
    print(f"Saved to {folder}")


if __name__ == "__main__":
    main()
