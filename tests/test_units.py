"""Small pure functions and the API client."""
from pathlib import Path

import pytest
from dotenv import dotenv_values

from scout.config import Settings
from scout.llm import GeminiLLM
from scout.metrics.build import _set_outlook
from scout.metrics.salary import annualise, salary_points
from scout.metrics.skills import canonical, count_skills, mentioned
from scout.nodes.brief import numbers_in
from scout.schemas import Metrics, Posting, PostingExtraction
from scout.tools.adzuna import AdzunaError, parse_posting

from .fakes import FakeAdzuna, advert


@pytest.mark.parametrize("value, hint, currency, expected", [
    (90_000, "unknown", "USD", 90_000),
    (45, "hour", "USD", 93_600),
    (45, "unknown", "USD", 93_600),
    (5_000, "month", "USD", 60_000),
    (50_000, "month", "INR", 600_000),
    (600_000, "hour", "INR", 600_000),  # already annual despite the hint
    (3, "unknown", "USD", None),
    (10_000, "hour", "GBP", None),
])
def test_annualise(value, hint, currency, expected):
    assert annualise(value, hint, currency) == expected


def test_predicted_and_missing_salaries_are_excluded():
    postings = [
        Posting(id="1", title="a", salary_min=80_000, salary_max=100_000),
        Posting(id="2", title="a", salary_min=80_000, salary_predicted=True),
        Posting(id="3", title="a"),
    ]
    points, skipped = salary_points(postings, {}, "USD")
    assert points == [("1", 90_000)]
    assert skipped == {"no_salary": 1, "predicted": 1, "ambiguous": 0}


def test_skill_variants_merge_and_count_once_per_posting():
    extractions = [PostingExtraction(posting_id="1", skills=["Postgres", "PostgreSQL", "dbt"]),
                   PostingExtraction(posting_id="2", skills=["postgre sql", "DBT"])]
    assert canonical("postgres") == "PostgreSQL" and canonical("C/C++") == "C++"
    assert count_skills(extractions) == [("dbt", ["1", "2"]), ("PostgreSQL", ["1", "2"])]


def test_skills_must_appear_in_the_advert():
    text = "Postgres, Node.js and C++ needed. Good communication."
    assert mentioned("PostgreSQL", text) and mentioned("nodejs", text) and mentioned("C++", text)
    assert not mentioned("C", text) and not mentioned("Go", text) and not mentioned("Python", text)


def test_numbers_in_ignores_product_names():
    assert numbers_in("S3 and Web3 pay 85k, or 1,200.") == [85_000, 1_200]


def test_parse_posting_tolerates_messy_records():
    assert parse_posting({"title": "no id"}) is None
    posting = parse_posting(advert(1, title="<b>Data</b> Analyst", company=None,
                                   salary_min="abc", salary_max=0))
    assert posting.title == "Data Analyst" and posting.company == "Unknown"
    assert posting.salary_min is None and posting.salary_max is None


def test_advert_links_do_not_carry_the_app_id():
    link = "https://example.test/ad/1?utm_medium=api&utm_source=myappid&se=abc"
    assert parse_posting(advert(1, redirect_url=link)).url == "https://example.test/ad/1?se=abc"


def test_rate_limit_is_retried():
    server = FakeAdzuna([advert(1)], failures=[429, 503])
    postings, total, warning = server.client().search("in", "analyst", "", 60, 50)
    assert len(postings) == 1 and total == 1 and warning is None and len(server.requests) == 3


def test_later_page_failure_keeps_earlier_pages():
    server = FakeAdzuna([advert(i) for i in range(120)])
    client = server.client()
    real = server.handler

    def flaky(request):
        if request.url.path.endswith("/2"):
            server.failures = [400]
        return real(request)

    client._http._transport.handler = flaky
    postings, _, warning = client.search("in", "analyst", "", 60, 120)
    assert len(postings) == 50 and "page 2" in warning


def test_client_gives_up_with_a_clean_error():
    with pytest.raises(AdzunaError) as error:
        FakeAdzuna([], failures=[500] * 10).client().search("in", "analyst", "", 60, 50)
    assert "secret-key" not in str(error.value)


def test_real_model_wrapper_builds_its_chains():
    """Catches API mismatches with langchain-google-genai without any network call."""
    llm = GeminiLLM(Settings("fake", "a", "b", "gemini-3.8-flash", "gemini-3.5-flash-lite", 10, 0))
    for model in llm._models:
        model.with_structured_output(PostingExtraction, method="json_schema")


@pytest.mark.parametrize("employers, rating, confidence", [
    (49, "Favourable", "Low"), (50, "Competitive", "Low"), (20, "Favourable", "Medium")])
def test_outlook_flags_near_threshold_ratings(employers, rating, confidence):
    metrics = Metrics(analysed=60)
    _set_outlook(metrics, api_total=200, stale_share=0.2, employers=employers, widened=False)
    assert (metrics.outlook, metrics.outlook_confidence) == (rating, confidence)


def test_env_template_holds_no_secrets():
    template = dotenv_values(Path(__file__).parent.parent / ".env.example")
    for name in ("GOOGLE_API_KEY", "ADZUNA_APP_ID", "ADZUNA_APP_KEY", "APP_PASSWORD"):
        assert not template[name], f"{name} must be blank in .env.example"
