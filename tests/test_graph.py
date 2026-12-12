"""End-to-end behaviour of the graph, offline."""
import httpx

from cli import run
from scout.llm import LLMError
from scout.render import to_markdown
from scout.schemas import BriefDraft, InsightDraft

from .fakes import CLEAR, VAGUE, FakeAdzuna, FakeLLM, advert, graph_for, inputs


def no_pause(payload):
    raise AssertionError(f"unexpected pause: {payload}")


def test_clear_request_goes_straight_through():
    server, llm = FakeAdzuna([advert(i) for i in range(120)]), FakeLLM()
    result, pauses = run(graph_for(llm, server), inputs(), no_pause)
    brief = result["brief"]
    assert pauses == []
    assert brief.run_notes.postings_analysed == 120
    assert brief.recommendations.lead_skills[:2] == ["PostgreSQL", "SQL"]
    skill = next(i for i in brief.insights if i.fact_id == "skill.sql")
    assert skill.postings == 120 and skill.confidence == "Medium"  # capped: truncated adverts
    assert skill.posting_ids and set(brief.sources) >= set(skill.posting_ids)
    assert brief.hiring_outlook.rating == "Competitive"  # only the employer signal fires


def test_ambiguous_request_pauses_and_resumes():
    server = FakeAdzuna([advert(i) for i in range(40)])
    llm = FakeLLM(assessments=[VAGUE, CLEAR])
    result, pauses = run(graph_for(llm, server), inputs("Engineer", "Texas"),
                         lambda payload: ["software", "Austin"])
    assert [p["asked"]["type"] for p in pauses] == ["clarify"]
    assert [qa.answer for qa in result["brief"].run_notes.questions_and_answers] == [
        "software", "Austin"]
    assert llm.calls.count("Assessment") == 2  # resuming did not repeat the first call


def test_vague_answers_stop_after_two_rounds():
    server = FakeAdzuna([advert(i) for i in range(40)])
    result, pauses = run(graph_for(FakeLLM(assessments=[VAGUE]), server),
                         inputs("Engineer", "Texas"), lambda payload: ["any", ""])
    assert len(pauses) == 2
    assert any("Still ambiguous" in a for a in result["brief"].run_notes.assumptions)


def test_plan_approval_edits_are_applied():
    server = FakeAdzuna([advert(i) for i in range(40)])
    result, pauses = run(graph_for(FakeLLM(), server), inputs(approve_plan=True),
                         lambda payload: {"titles": ["Reporting Analyst"]})
    assert pauses[0]["asked"]["type"] == "approve_plan"
    assert result["plan"].titles == ["Reporting Analyst"]
    assert server.requests[0].url.params["what"] == "Reporting Analyst"


def test_plan_approval_without_edits():
    server = FakeAdzuna([advert(i) for i in range(40)])
    result, _ = run(graph_for(FakeLLM(), server), inputs(approve_plan=True),
                    lambda payload: {"approved": True})
    assert result["brief"].run_notes.postings_analysed == 40


def test_thin_results_broaden_twice_then_continue():
    server = FakeAdzuna([advert(i) for i in range(6)])
    result, _ = run(graph_for(FakeLLM(), server), inputs(), no_pause)
    assert result["retries"] == 2
    brief = result["brief"]
    assert brief.run_notes.postings_analysed == 6
    assert any("Retry 2" in a for a in brief.run_notes.assumptions)
    assert all(i.confidence == "Low" for i in brief.insights)
    assert server.requests[-1].url.params["distance"] == "100"


def test_zero_results_give_a_no_data_brief():
    result, _ = run(graph_for(FakeLLM(), FakeAdzuna([])), inputs(), no_pause)
    brief = result["brief"]
    assert brief.insights == [] and brief.recommendations.salary_band == "Not enough data"
    assert "No usable job postings" in brief.summary


def test_irrelevant_titles_are_excluded():
    adverts = [advert(i) for i in range(40)] + [advert(i, title="Chef") for i in range(40, 50)]
    result, _ = run(graph_for(FakeLLM(), FakeAdzuna(adverts)), inputs(), no_pause)
    assert result["brief"].run_notes.postings_fetched == 50
    assert result["brief"].run_notes.postings_analysed == 40


def test_more_than_200_postings_run_in_batches():
    server, llm = FakeAdzuna([advert(i) for i in range(600)]), FakeLLM()
    result, _ = run(graph_for(llm, server), inputs(), no_pause)
    assert result["brief"].run_notes.postings_analysed > 200
    assert llm.calls.count("BatchExtraction") >= 5


def test_bad_credentials_do_not_broaden():
    server = FakeAdzuna([], failures=[401])
    result, _ = run(graph_for(FakeLLM(), server), inputs(), no_pause)
    assert result.get("retries", 0) == 0 and len(server.requests) == 1
    assert any("credentials" in p for p in result["brief"].run_notes.problems)


def test_api_outage_does_not_crash_or_leak_the_key():
    server = FakeAdzuna([], failures=[500] * 100)
    result, _ = run(graph_for(FakeLLM(), server), inputs(), no_pause)
    text = result["brief"].model_dump_json()
    assert "Adzuna unavailable" in text and "secret-key" not in text


def test_unsupported_country():
    assessment = CLEAR.model_copy(update={"country_code": "jp", "location": "Tokyo"})
    result, _ = run(graph_for(FakeLLM(assessments=[assessment]), FakeAdzuna([])),
                    inputs("Data Analyst", "Tokyo"), no_pause)
    assert any("does not cover" in p for p in result["brief"].run_notes.problems)


def test_broader_title_variants_do_not_inflate_demand():
    class CountByTitle(FakeAdzuna):
        def handler(self, request):
            response = super().handler(request)
            count = 100 if request.url.params["what"] == "Data Analyst" else 9000
            return httpx.Response(200, json={**response.json(), "count": count})

    server = CountByTitle([advert(i) for i in range(40)])
    result, _ = run(graph_for(FakeLLM(), server), inputs(), no_pause)
    assert result["api_total"] == 100


def test_model_sees_results_and_can_search_again():
    server, llm = FakeAdzuna([advert(i) for i in range(40)]), FakeLLM()
    llm.second_round = [{"title": "BI Analyst", "max_days_old": 3},
                        {"title": "Data Analyst"}]  # already searched
    result, _ = run(graph_for(llm, server), inputs(), no_pause)
    first, second = llm.search_payloads
    assert first["results_so_far"] == [] and "40 matches" in second["results_so_far"][0]
    searched = [(r.url.params["what"], r.url.params["max_days_old"]) for r in server.requests]
    assert ("BI Analyst", "7") in searched  # window clamped to the minimum
    assert [s[0] for s in searched].count("Data Analyst") == 1  # no repeat search
    assert result["api_total"] == 40


def test_rare_skills_are_left_out():
    server = FakeAdzuna([advert(i) for i in range(40)]
                        + [advert(99, description="Cobol and SQL needed.")])

    class OneOffSkill(FakeLLM):
        def structured(self, schema, system, user):
            out = super().structured(schema, system, user)
            for item in getattr(out, "items", []):
                if item.posting_id == "99":
                    item.skills = ["Cobol", "SQL"]
            return out

    result, _ = run(graph_for(OneOffSkill(), server), inputs(), no_pause)
    assert "Cobol" not in result["metrics"].top_skills
    assert "SQL" in result["metrics"].top_skills


def test_readable_brief_links_to_adverts():
    result, _ = run(graph_for(FakeLLM(), FakeAdzuna([advert(i) for i in range(40)])),
                    inputs(), no_pause)
    assert "[1](https://example.test/" in to_markdown(result["brief"])


def test_model_without_tool_calls_falls_back_to_the_plan():
    server = FakeAdzuna([advert(i) for i in range(40)])
    result, _ = run(graph_for(FakeLLM(tool_calls=False), server), inputs(), no_pause)
    assert result["brief"].run_notes.postings_analysed == 40


def test_model_failures_degrade_instead_of_crashing():
    server = FakeAdzuna([advert(i) for i in range(40)])
    llm = FakeLLM(broken={"TitleVariants", "RelevantTitles", "BatchExtraction", "BriefDraft"})
    result, _ = run(graph_for(llm, server), inputs(), no_pause)
    brief = result["brief"]
    assert brief.insights and brief.run_notes.problems
    assert brief.recommendations.lead_skills == []


def test_invented_numbers_and_facts_are_rejected():
    draft = BriefDraft(summary="There are 9999 openings.", job_title="Data Analyst", insights=[
        InsightDraft(fact_id="pay.range", text="Median pay is 12,345,678."),
        InsightDraft(fact_id="made.up", text="Everyone wants this.")])
    server = FakeAdzuna([advert(i) for i in range(40)])
    result, _ = run(graph_for(FakeLLM(brief=draft), server), inputs(), no_pause)
    brief = result["brief"]
    text = brief.summary + " ".join(i.text for i in brief.insights)
    assert "9999" not in text and "12,345,678" not in text and "made.up" not in text
    assert any("unsupported" in p for p in brief.run_notes.problems)


def test_currency_conversion():
    server = FakeAdzuna([advert(i) for i in range(40)])
    result, _ = run(graph_for(FakeLLM(), server), inputs(currency="USD"), no_pause)
    brief = result["brief"]
    assert brief.recommendations.salary_band.startswith("USD")
    assert any("converted" in a for a in brief.run_notes.assumptions)
