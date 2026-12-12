"""Adzuna client with rate limiting and backoff, exposed to the model as a LangChain tool."""
import html
import math
import re
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx
from langchain_core.tools import tool

from ..schemas import Posting

BASE_URL = "https://api.adzuna.com/v1/api/jobs"
PAGE_SIZE = 50
RETRY_STATUS = {429, 500, 502, 503, 504}


class AdzunaError(RuntimeError):
    def __init__(self, message: str, fatal: bool = False):
        super().__init__(message)
        self.fatal = fatal  # fatal = retrying or broadening cannot help


def _clean(text: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text or "")).split())


def _public_url(url: str) -> str:
    """Drop tracking parameters: Adzuna puts the caller's app id in utm_source."""
    parts = urlsplit(url or "")
    query = [(k, v) for k, v in parse_qsl(parts.query) if not k.startswith("utm_")]
    return urlunsplit(parts._replace(query=urlencode(query)))


def parse_posting(raw: dict) -> Posting | None:
    """Tolerate missing or odd fields; drop records without an id or title."""
    title = _clean(raw.get("title", ""))
    if not raw.get("id") or not title:
        return None

    def number(value):
        try:
            return float(value) if float(value) > 0 else None
        except (TypeError, ValueError):
            return None

    return Posting(
        id=str(raw["id"]),
        title=title,
        company=_clean((raw.get("company") or {}).get("display_name", "")) or "Unknown",
        location=_clean((raw.get("location") or {}).get("display_name", "")),
        description=_clean(raw.get("description", "")),
        created=raw.get("created", ""),
        salary_min=number(raw.get("salary_min")),
        salary_max=number(raw.get("salary_max")),
        salary_predicted=str(raw.get("salary_is_predicted", "0")) == "1",
        url=_public_url(raw.get("redirect_url", "")),
    )


class AdzunaClient:
    def __init__(self, app_id: str, app_key: str, interval: float = 2.5,
                 max_attempts: int = 4, transport: httpx.BaseTransport | None = None,
                 sleep=time.sleep):
        self._auth = {"app_id": app_id, "app_key": app_key}
        self._interval, self._max_attempts, self._sleep = interval, max_attempts, sleep
        self._last_call = 0.0
        self._http = httpx.Client(timeout=20, transport=transport)

    def _get(self, url: str, params: dict) -> dict:
        problem = "unknown error"
        for attempt in range(self._max_attempts):
            wait = self._interval - (time.monotonic() - self._last_call)
            if wait > 0:
                self._sleep(wait)
            self._last_call = time.monotonic()
            delay = 2 ** attempt
            try:
                response = self._http.get(url, params={**params, **self._auth})
            except httpx.TransportError as exc:  # timeouts and connection errors
                problem = type(exc).__name__
            else:
                if response.status_code == 200:
                    try:
                        return response.json()
                    except ValueError:
                        problem = "response was not JSON"
                elif response.status_code in (401, 403):
                    raise AdzunaError("Adzuna rejected the API credentials", fatal=True)
                elif response.status_code in RETRY_STATUS:
                    problem = f"HTTP {response.status_code}"
                    retry_after = response.headers.get("Retry-After", "")
                    if retry_after.isdigit():
                        delay = min(int(retry_after), 60)
                else:
                    raise AdzunaError(f"Adzuna returned HTTP {response.status_code}")
            if attempt < self._max_attempts - 1:
                self._sleep(delay)
        # The message never includes the URL, which carries the API key.
        raise AdzunaError(f"Adzuna unavailable after {self._max_attempts} attempts: {problem}")

    def search(self, country: str, what: str, where: str, max_days_old: int,
               limit: int, distance_km: int | None = None) -> tuple[list[Posting], int, str | None]:
        """Return (postings, total matches, warning). A later page failing keeps earlier pages."""
        postings, total = [], 0
        params = {"what": what, "max_days_old": max_days_old, "results_per_page": PAGE_SIZE,
                  "content-type": "application/json"}
        if where:
            params["where"] = where
            if distance_km:
                params["distance"] = distance_km
        for page in range(1, math.ceil(limit / PAGE_SIZE) + 1):
            try:
                data = self._get(f"{BASE_URL}/{country}/search/{page}", params)
            except AdzunaError as exc:
                if not postings or exc.fatal:
                    raise
                return postings[:limit], total, f"stopped at page {page}: {exc}"
            results = data.get("results") or []
            total = int(data.get("count") or total)
            postings.extend(p for p in map(parse_posting, results) if p)
            if len(results) < PAGE_SIZE:
                break
        return postings[:limit], total, None


def describe_query(title: str, place: str, max_days_old: int, distance_km: int | None) -> str:
    radius = f", within {distance_km} km" if distance_km else ""
    return f"'{title}' in {place} (last {max_days_old} days{radius})"


def make_search_tool(client: AdzunaClient, country: str, limit_per_call: int,
                     location: str = "", distance_km: int | None = None):
    """Build the tool. The model picks title and date window; the plan fixes the area."""

    @tool(response_format="content_and_artifact")
    def search_jobs(title: str, max_days_old: int = 60) -> tuple[str, dict]:
        """Search real job postings in the planned location.

        Args:
            title: job title to search for.
            max_days_old: only postings newer than this many days.
        """
        query = describe_query(title, location or country.upper(), max_days_old, distance_km)
        try:
            postings, total, warning = client.search(
                country, title, location, max_days_old, limit_per_call, distance_km
            )
        except AdzunaError as exc:
            message = f"Search failed for {query}: {exc}"
            return message, {"log": message, "postings": [], "total": 0,
                             "error": str(exc), "fatal": exc.fatal}
        log = f"{query}: {total} matches, fetched {len(postings)}"
        examples = list(dict.fromkeys(p.title for p in postings))[:8]
        return f"{log}; example titles: {examples}", {
            "log": log, "postings": postings, "total": total, "error": warning, "fatal": False,
        }

    return search_jobs
