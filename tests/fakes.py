"""Offline stand-ins: a scripted model and a fake Adzuna server."""
import json
from datetime import datetime, timedelta, timezone

import httpx
from langchain_core.messages import AIMessage

from scout.graph import build_graph
from scout.llm import LLMError
from scout.schemas import (
    Assessment, BatchExtraction, BriefDraft, HiringRequest, InsightDraft, PostingExtraction,
    RelevantTitles, TitleVariants,
)
from scout.tools.adzuna import AdzunaClient

CLEAR = Assessment(is_clear=True, role="Data Analyst", location="Bangalore", country_code="in")
VAGUE = Assessment(is_clear=False, role="Engineer", location="Texas", country_code="us",
                   questions=["Which kind of engineer?", "Which city in Texas?"])


class FakeLLM:
    def __init__(self, assessments=(CLEAR,), broken=(), brief=None, tool_calls=True):
        self.assessments = list(assessments)
        self.broken = set(broken)  # schema names that fail
        self.brief = brief
        self.tool_calls = tool_calls
        self.calls: list[str] = []
        self.search_payloads: list[dict] = []
        self.second_round: list[dict] = []  # tool args to request after round 1

    def structured(self, schema, system, user):
        name = schema.__name__
        self.calls.append(name)
        if name in self.broken:
            raise LLMError("scripted failure")
        if schema is Assessment:
            return self.assessments.pop(0) if len(self.assessments) > 1 else self.assessments[0]
        if schema is TitleVariants:
            return TitleVariants(titles=["Business Analyst"])
        if schema is RelevantTitles:
            titles = json.loads(user)["titles"]
            return RelevantTitles(relevant=[int(i) for i, t in titles.items() if "chef" not in t])
        if schema is BatchExtraction:
            return BatchExtraction(items=[
                PostingExtraction(posting_id=p["posting_id"], skills=["SQL", "Postgres", "postgresql"])
                for p in json.loads(user)])
        if schema is BriefDraft:
            return self.brief or BriefDraft(
                summary="Demand for this role is visible in current adverts.",
                job_title="Data Analyst",
                insights=[InsightDraft(fact_id="pay.range", text="Pay is clustered.")])
        raise AssertionError(name)

    def with_tools(self, tools, system, user):
        self.calls.append("with_tools")
        if not self.tool_calls:
            return AIMessage("I will not call tools")
        payload = json.loads(user)
        self.search_payloads.append(payload)
        wanted = ([{"title": t} for t in payload["plan"]["titles"]]
                  if payload["round"] == 1 else self.second_round)
        return AIMessage(content="DONE" if not wanted else "", tool_calls=[
            {"name": tools[0].name, "args": args, "id": f"call-{payload['round']}-{i}"}
            for i, args in enumerate(wanted)])


def advert(i: int, **overrides) -> dict:
    created = datetime.now(timezone.utc) - timedelta(days=i % 40)
    base = {
        "id": str(i), "title": "Data Analyst", "company": {"display_name": f"Company {i % 60}"},
        "location": {"display_name": f"Area {i}"}, "description": "SQL and Postgres needed.",
        "created": created.strftime("%Y-%m-%dT%H:%M:%SZ"), "redirect_url": f"https://example.test/{i}",
        "salary_min": 600_000 + i * 1000, "salary_max": 800_000 + i * 1000,
        "salary_is_predicted": "0",
    }
    return {**base, **overrides}


class FakeAdzuna:
    """Serves `adverts` in pages. `failures` are status codes returned first."""

    def __init__(self, adverts, failures=()):
        self.adverts, self.failures, self.requests = adverts, list(failures), []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.failures:
            return httpx.Response(self.failures.pop(0))
        page = int(request.url.path.rsplit("/", 1)[1])
        chunk = self.adverts[(page - 1) * 50: page * 50]
        return httpx.Response(200, json={"count": len(self.adverts), "results": chunk})

    def client(self) -> AdzunaClient:
        return AdzunaClient("id", "secret-key", interval=0, sleep=lambda _: None,
                            transport=httpx.MockTransport(self.handler))


def graph_for(llm, server):
    return build_graph(llm, server.client(), rate_provider=lambda a, b: (0.012, "2026-12-11"))


def inputs(role="Data Analyst", location="Bangalore", **extra):
    approve = extra.pop("approve_plan", False)
    return {"request": HiringRequest(role=role, location=location, **extra), "approve_plan": approve}
