"""What can be counted from the relevant adverts. No estimates."""
from collections import Counter
from datetime import date, timedelta

from ..schemas import Posting

MAX_WEEKS = 13


def posted_on(posting: Posting) -> date | None:
    try:
        return date.fromisoformat(posting.created[:10])
    except ValueError:
        return None


def locations(postings: list[Posting], top: int = 8) -> list[tuple[str, int]]:
    """Most common advert locations; empty unless there is something to compare."""
    counts = Counter(p.location.strip() for p in postings if p.location.strip())
    return counts.most_common(top) if len(counts) >= 2 else []


def weekly(postings: list[Posting]) -> list[tuple[str, int]]:
    """Adverts by the week they were posted, gaps included; empty if too few to plot."""
    days = [d for d in map(posted_on, postings) if d]
    counts = Counter(d - timedelta(days=d.weekday()) for d in days)
    if len(days) < 5 or len(counts) < 2:
        return []
    last = max(counts)
    first = max(min(counts), last - timedelta(weeks=MAX_WEEKS - 1))
    weeks = [first + timedelta(weeks=i) for i in range((last - first).days // 7 + 1)]
    return [(f"{w.day} {w:%b}", counts[w]) for w in weeks]


def is_web_link(url: str) -> bool:
    return url.startswith(("https://", "http://"))


def table_rows(postings: list[Posting]) -> list[dict]:
    """One row per advert, newest first, with only what the advert states."""
    rows = []
    for p in sorted(postings, key=lambda p: p.created, reverse=True):
        stated = not p.salary_predicted  # Adzuna's estimates are not the employer's pay
        rows.append({
            "Job title": p.title, "Company": p.company, "Location": p.location or None,
            "Posted": posted_on(p),
            "Salary from": p.salary_min if stated else None,
            "Salary to": p.salary_max if stated else None,
            "Advert": p.url if is_web_link(p.url) else None,
        })
    return rows
