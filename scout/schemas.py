"""Pydantic models: what goes into state, and what each LLM call must return."""
from typing import Literal

from pydantic import BaseModel, Field

Confidence = Literal["High", "Medium", "Low"]
Outlook = Literal["Favourable", "Competitive", "Hard to fill", "Not assessed"]
PayPeriod = Literal["year", "month", "week", "day", "hour", "unknown"]


# ---------- domain objects held in graph state ----------
class HiringRequest(BaseModel):
    role: str = ""
    location: str = ""
    country_code: str = ""
    seniority: str | None = None
    work_mode: str | None = None
    currency: str | None = None
    details: str | None = None


class QA(BaseModel):
    question: str
    answer: str


class SearchPlan(BaseModel):
    titles: list[str]
    country_code: str
    location: str
    max_days_old: int
    distance_km: int | None = None
    seniority: str | None = None
    work_mode: str | None = None
    target: int


class Posting(BaseModel):
    id: str
    title: str
    company: str = "Unknown"
    location: str = ""
    description: str = ""
    created: str = ""
    salary_min: float | None = None
    salary_max: float | None = None
    salary_predicted: bool = False
    url: str = ""


class ApiError(BaseModel):
    stage: str
    message: str
    fatal: bool = False


class Fact(BaseModel):
    """One computed finding. Insights may only restate facts."""
    id: str
    statement: str  # plain-English version written by code
    values: dict[str, float | str]
    n: int  # postings behind the finding
    posting_ids: list[str]
    confidence: Confidence


class Metrics(BaseModel):
    analysed: int = 0
    currency: str = ""
    salary_band: dict[str, float] | None = None
    salary_note: str = ""
    scope_note: str = ""  # set when the adverts are wider than what was asked for
    top_skills: list[str] = Field(default_factory=list)
    outlook: Outlook = "Competitive"
    outlook_reason: str = ""
    outlook_confidence: Confidence = "Low"
    facts: list[Fact] = Field(default_factory=list)


# ---------- structured LLM outputs ----------
class Assessment(BaseModel):
    """Judgement on whether a hiring request is specific enough to search."""
    is_clear: bool
    questions: list[str] = Field(default_factory=list, description="1-3 questions, only if unclear")
    role: str = Field(description="Best current understanding of the job title")
    location: str = Field(description="City or region; empty string for a whole country")
    country_code: str = Field(description="Two-letter lowercase country code, empty if unknown")
    seniority: str | None = None
    work_mode: str | None = Field(default=None, description="remote, hybrid or on-site")
    currency: str | None = Field(default=None, description="ISO code only if the user asked for one")
    assumptions: list[str] = Field(default_factory=list)


class TitleVariants(BaseModel):
    """Job-title variants to search for."""
    titles: list[str] = Field(description="2-4 titles employers really use, most common first")


class RelevantTitles(BaseModel):
    """Which numbered job titles match the hiring request."""
    relevant: list[int]


class PostingExtraction(BaseModel):
    posting_id: str
    skills: list[str] = Field(default_factory=list, description="Skills stated in the text only")
    pay_period: PayPeriod = "unknown"


class BatchExtraction(BaseModel):
    items: list[PostingExtraction]


class InsightDraft(BaseModel):
    fact_id: str
    text: str = Field(description="One sentence for a client, using only numbers from that fact")


class BriefDraft(BaseModel):
    summary: str = Field(description="2-3 sentences on the market for this role and location")
    insights: list[InsightDraft]
    job_title: str = Field(description="Job title to advertise")


# ---------- final output ----------
class Insight(BaseModel):
    text: str
    confidence: Confidence
    postings: int
    fact_id: str
    posting_ids: list[str]


class Recommendations(BaseModel):
    job_title: str
    salary_band: str
    lead_skills: list[str]


class HiringOutlook(BaseModel):
    rating: Outlook
    reason: str
    confidence: Confidence


class RunNotes(BaseModel):
    questions_and_answers: list[QA]
    postings_fetched: int
    postings_analysed: int
    searches: list[str]
    assumptions: list[str]
    problems: list[str]


class MarketBrief(BaseModel):
    role: str
    location: str
    generated_on: str
    summary: str
    insights: list[Insight]
    recommendations: Recommendations
    hiring_outlook: HiringOutlook
    run_notes: RunNotes
    sources: dict[str, str] = Field(description="posting id -> advert URL")
    scope_note: str = ""
    attribution: str = "Job and salary data: The Adzuna API (adzuna.com). Prototype, not for commercial use."
