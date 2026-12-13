"""User-facing research stages, driven only by what the graph reports."""
STAGES = [
    ("Understanding research requirements", {"assess_request", "plan_search"}),
    ("Collecting relevant job postings", {"search_agent", "run_tools"}),
    ("Evaluating available evidence", {"screen_relevance", "broaden"}),
    ("Identifying hiring patterns", {"extract_batch", "compute_metrics"}),
    ("Preparing the market brief", {"write_brief"}),
]
STAGE_OF = {node: i for i, (_, nodes) in enumerate(STAGES) for node in nodes}


class Tracker:
    """A stage is done only once the graph has moved past it, or finished."""

    def __init__(self, done: int = 0):
        self.current: int | None = None
        self.done = done  # stages 0..done-1 are complete
        self.widened = False

    def start(self, node: str) -> bool:
        """Record that `node` started. Returns True when the display changes."""
        stage = STAGE_OF.get(node)
        widened = self.widened or node == "broaden"
        if stage is None or (stage == self.current and widened == self.widened):
            return False
        # Broadening sends the run back to collecting: later stages reopen.
        self.current, self.done, self.widened = stage, stage, widened
        return True

    def pause(self) -> None:
        """The graph stopped for the user: the stage it was in has finished."""
        if self.current is not None:
            self.done, self.current = self.current + 1, None

    def finish(self) -> None:
        self.done, self.current = len(STAGES), None

    def markdown(self, failed: bool = False) -> str:
        lines = []
        for i, (label, _) in enumerate(STAGES):
            if i == self.current and failed:
                lines.append(f":red[:material/error:] **{label}** · Failed")
            elif i == self.current:
                lines.append(f":primary[:material/pending:] **{label}** · In progress")
            elif i < self.done:
                lines.append(f":green[:material/check_circle:] {label} · Done")
            else:
                lines.append(f":gray[:material/radio_button_unchecked:] {label} · Not started")
        if self.widened:
            lines.append("Too few adverts matched at first, so the search was widened.")
        return "  \n".join(lines)
