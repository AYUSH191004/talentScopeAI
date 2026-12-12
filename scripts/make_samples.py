"""Produce the two sample runs from real data: python -m scripts.make_samples"""
import json
from pathlib import Path

from cli import ask, run
from scout.graph import build_live_graph
from scout.render import save
from scout.schemas import HiringRequest

SAMPLES = {
    "clear_data_analyst_bangalore": HiringRequest(role="Data Analyst", location="Bangalore"),
    "ambiguous_engineer_texas": HiringRequest(role="Engineer", location="Texas"),
}


def main() -> None:
    graph = build_live_graph()
    for name, request in SAMPLES.items():
        print(f"\n=== {name} ===")
        result, pauses = run(graph, {"request": request, "approve_plan": False}, ask)
        folder = Path("samples") / name
        save(result["brief"], folder)
        (folder / "pauses.json").write_text(json.dumps(pauses, indent=2), encoding="utf-8")
        brief = result["brief"]
        print(f"Saved {folder}: {brief.run_notes.postings_analysed} postings analysed, "
              f"{len(pauses)} pause(s)")
        for problem in brief.run_notes.problems:
            print(f"  problem: {problem}")


if __name__ == "__main__":
    main()
