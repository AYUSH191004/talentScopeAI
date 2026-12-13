"""Heavier checks: every input combination, hostile data, failures and the web form."""
import itertools

import pytest
import streamlit as st
from langgraph.types import Command
from streamlit.testing.v1 import AppTest

import scout.graph
from scout import charts
from scout.llm import LLMError
from scout.render import to_markdown
from scout.schemas import Assessment, Posting
from scout.ui import signals
from scout.ui.progress import Tracker

from .fakes import CLEAR, VAGUE, FakeAdzuna, FakeLLM, advert, graph_for, inputs

NO_PLACE = Assessment(is_clear=True, role="Data Analyst", location="", country_code="",
                      questions=[], assumptions=[])
ADVERTS = [advert(i) for i in range(60)]


def run(llm, server, request, thread="t"):
    graph = graph_for(llm, server)
    config = {"configurable": {"thread_id": thread}, "max_concurrency": 3, "recursion_limit": 50}
    return graph, config, graph.invoke(request, config)


def wheres(server):
    return {r.url.params.get("where") for r in server.requests}


def countries(server):
    return {r.url.path.split("/")[-3] for r in server.requests}


# ---------- remote work needs no location ----------

def test_remote_without_location_searches_the_default_country(monkeypatch):
    monkeypatch.delenv("SCOUT_DEFAULT_COUNTRY", raising=False)
    server = FakeAdzuna(ADVERTS)
    _, _, result = run(FakeLLM(assessments=[NO_PLACE]), server,
                       inputs(location="", work_mode="remote"))
    assert "__interrupt__" not in result
    assert countries(server) == {"in"} and wheres(server) == {None}
    brief = result["brief"]
    assert brief.location == "India (remote)"
    assert any("Remote role with no location" in a for a in brief.run_notes.assumptions)


def test_remote_uses_the_chosen_country():
    server = FakeAdzuna(ADVERTS)
    _, _, result = run(FakeLLM(assessments=[NO_PLACE]), server,
                       inputs(location="", work_mode="remote", country_code="gb"))
    assert countries(server) == {"gb"} and wheres(server) == {None}
    assert result["brief"].location == "United Kingdom (remote)"
    assert not any("Remote role with no location" in a
                   for a in result["brief"].run_notes.assumptions)


def test_the_model_cannot_invent_a_city_for_a_remote_role():
    server = FakeAdzuna(ADVERTS)
    run(FakeLLM(assessments=[CLEAR]), server,  # CLEAR says "Bangalore"
        inputs(location="", work_mode="remote", country_code="in"))
    assert wheres(server) == {None}


def test_remote_is_never_asked_for_a_city_even_if_the_model_tries():
    nosy = Assessment(is_clear=False, role="Data Analyst", location="", country_code="in",
                      questions=["Do you have a preferred city in India?"], assumptions=[])
    _, _, result = run(FakeLLM(assessments=[nosy]), FakeAdzuna(ADVERTS),
                       inputs(location="", work_mode="remote"))
    assert "__interrupt__" not in result and "brief" in result


def test_remote_is_still_asked_about_a_vague_role():
    vague = Assessment(is_clear=False, role="Manager", location="", country_code="in",
                       questions=["Which city?", "What kind of manager?"], assumptions=[])
    _, _, result = run(FakeLLM(assessments=[vague]), FakeAdzuna(ADVERTS),
                       inputs("Manager", "", work_mode="remote"))
    assert result["__interrupt__"][0].value["questions"] == ["What kind of manager?"]


@pytest.mark.parametrize("typed", ["remote", "Anywhere", "WFH", "work from home"])
def test_a_location_meaning_nowhere_counts_as_remote(typed):
    server = FakeAdzuna(ADVERTS)
    _, _, result = run(FakeLLM(assessments=[NO_PLACE]), server, inputs(location=typed))
    assert wheres(server) == {None}
    assert result["brief"].location.endswith(" (remote)")


def test_a_country_typed_as_location_is_not_sent_as_a_town():
    server = FakeAdzuna(ADVERTS)
    run(FakeLLM(assessments=[NO_PLACE]), server, inputs(location="United Kingdom"))
    assert countries(server) == {"gb"} and wheres(server) == {None}


def test_a_bad_default_country_setting_is_ignored(monkeypatch):
    monkeypatch.setenv("SCOUT_DEFAULT_COUNTRY", "narnia")
    server = FakeAdzuna(ADVERTS)
    run(FakeLLM(assessments=[NO_PLACE]), server, inputs(location="", work_mode="remote"))
    assert countries(server) == {"in"}


@pytest.mark.parametrize("description,flagged", [("SQL. Fully remote role.", False),
                                                 ("SQL. Work from home.", False),
                                                 ("SQL, in our Pune office.", True)])
def test_a_remote_brief_says_when_the_adverts_are_not_remote(description, flagged):
    server = FakeAdzuna([advert(i, description=description) for i in range(120)])
    _, _, result = run(FakeLLM(assessments=[NO_PLACE]), server,
                       inputs(location="", work_mode="remote"))
    brief = result["brief"]
    assert bool(brief.scope_note) is flagged
    pay = next(i for i in brief.insights if i.fact_id == "pay.range")
    assert pay.confidence == ("Medium" if flagged else "High")  # wider data, less certain
    if flagged:
        assert "Only 0 of 120" in brief.scope_note and brief.scope_note in to_markdown(brief)


def test_non_remote_briefs_carry_no_scope_note():
    _, _, result = run(FakeLLM(), FakeAdzuna(ADVERTS), inputs())
    assert result["brief"].scope_note == ""


# ---------- every combination of the optional fields ----------

COMBINATIONS = list(itertools.product(
    [None, "remote", "hybrid", "on-site"], ["Bangalore", ""], [None, "Senior"],
    [None, "USD"], [False, True]))


@pytest.mark.parametrize("work_mode,location,seniority,currency,approve", COMBINATIONS)
def test_every_combination_ends_in_a_brief_or_a_question(
        work_mode, location, seniority, currency, approve):
    llm = FakeLLM(assessments=[CLEAR if location else NO_PLACE])
    graph, config, result = run(llm, FakeAdzuna(ADVERTS), inputs(
        location=location, work_mode=work_mode, seniority=seniority, currency=currency,
        approve_plan=approve))
    for _ in range(3):
        if "__interrupt__" not in result:
            break
        kind = result["__interrupt__"][0].value["type"]
        reply = {"approved": True} if kind == "approve_plan" else ["Pune, India"]
        result = graph.invoke(Command(resume=reply), config)
    assert "brief" in result
    if work_mode != "remote" and not location:
        assert result["qa_log"], "an on-site role without a place must be asked about"


# ---------- failures ----------

@pytest.mark.parametrize("status", [400, 401, 403, 404, 429, 500, 503])
def test_a_failed_search_is_not_reported_as_hard_to_fill(status):
    server = FakeAdzuna(ADVERTS, failures=[status] * 200)
    _, _, result = run(FakeLLM(), server, inputs())
    brief = result["brief"]
    assert brief.hiring_outlook.rating == "Not assessed"
    assert "could not be searched" in brief.hiring_outlook.reason
    assert brief.run_notes.problems
    assert "secret-key" not in brief.model_dump_json()


def test_a_search_that_works_but_finds_nothing_is_still_rated():
    _, _, result = run(FakeLLM(), FakeAdzuna([]), inputs())
    assert result["brief"].hiring_outlook.rating == "Hard to fill"


@pytest.mark.parametrize("broken", ["TitleVariants", "RelevantTitles", "BatchExtraction",
                                    "BriefDraft"])
def test_each_model_step_can_fail_without_crashing(broken):
    _, _, result = run(FakeLLM(broken=[broken]), FakeAdzuna(ADVERTS), inputs())
    assert result["brief"].run_notes.postings_analysed == 60


def test_the_first_model_step_failing_is_one_clean_error():
    with pytest.raises(LLMError):
        run(FakeLLM(broken=["Assessment"]), FakeAdzuna(ADVERTS), inputs())


@pytest.mark.parametrize("answer", [[], [""], "", "x" * 5000, ["<b>hi</b> $$ 'quoted'"]])
def test_odd_answers_to_a_question_are_accepted(answer):
    graph, config, result = run(FakeLLM(assessments=[VAGUE, CLEAR]), FakeAdzuna(ADVERTS),
                                inputs("Engineer", "Texas"))
    assert "__interrupt__" in result
    assert "brief" in graph.invoke(Command(resume=answer), config)


@pytest.mark.parametrize("reply", [
    {"titles": [], "location": "Pune"}, {"titles": ["", "  "]}, {"max_days_old": -5},
    {"max_days_old": "soon"}, {"max_days_old": 99999}, "yes", {"approved": True}, {"titles": ["a"] * 50}])
def test_odd_plan_edits_are_safe(reply):
    graph, config, _ = run(FakeLLM(), FakeAdzuna(ADVERTS), inputs(approve_plan=True))
    result = graph.invoke(Command(resume=reply), config)
    assert "brief" in result
    assert 1 <= result["plan"].max_days_old <= 365 and 1 <= len(result["plan"].titles) <= 4


def test_hostile_and_broken_adverts_do_not_break_the_run():
    nasty = '<script>alert(1)</script> $x$ [link](javascript:alert(1)) |'
    adverts = [advert(i, company={"display_name": nasty}, description=nasty,
                      redirect_url="javascript:alert(1)", salary_min="lots",
                      salary_max=-1, created="yesterday") for i in range(40)]
    adverts += [{}, {"id": None}, {"id": "x", "title": None}]
    _, _, result = run(FakeLLM(), FakeAdzuna(adverts), inputs())
    assert result["brief"].run_notes.postings_analysed == 40


def test_chart_text_from_adverts_is_escaped():
    html = charts.ranked_bars([{"name": '<img src=x onerror="a()"> $1 & co', "value": 3,
                                "label": "3"}])
    assert "<img" not in html and "$" not in html and "&amp; co" in html


def test_charts_cope_with_flat_and_extreme_numbers():
    pieces = [charts.salary_band({"p25": 5, "median": 5, "p75": 5}, "INR"),
              charts.salary_band({"p25": 0, "median": 0, "p75": 0}, "INR"),
              charts.ranked_bars([{"name": "a", "value": 0, "label": "0"}]),
              charts.columns([{"name": "1 Dec", "value": 0}, {"name": "8 Dec", "value": 0}])]
    assert not any("\n" in html for html in pieces)  # a blank or indented line shows as code


# ---------- counting what the adverts say ----------

def posting(i, **over):
    fields = {"id": str(i), "title": "Data Analyst", "location": "Pune",
              "created": "2026-12-07T10:00:00Z"} | over
    return Posting(**fields)


def test_weekly_counts_keep_empty_weeks_and_need_enough_data():
    adverts = [posting(i) for i in range(4)] + [posting(9, created="2026-11-23T00:00:00Z")]
    assert signals.weekly(adverts) == [("23 Nov", 1), ("30 Nov", 0), ("7 Dec", 4)]
    assert signals.weekly([posting(i) for i in range(10)]) == []  # a single week
    assert signals.weekly([posting(1, created="soon")] * 10) == []


def test_locations_are_only_compared_when_there_are_two():
    assert signals.locations([posting(1), posting(2)]) == []
    assert signals.locations([posting(1), posting(2), posting(3, location="Delhi")]) == [
        ("Pune", 2), ("Delhi", 1)]


def test_the_table_shows_no_estimated_pay_or_unsafe_links():
    rows = signals.table_rows([
        posting(1, salary_min=10, salary_max=20, salary_predicted=True, url="javascript:x()"),
        posting(2, salary_min=10, salary_max=20, url="https://example.test/2", created="")])
    by_link = {r["Advert"]: r for r in rows}
    assert by_link[None]["Salary from"] is None
    assert by_link["https://example.test/2"]["Salary to"] == 20
    assert by_link["https://example.test/2"]["Posted"] is None


def test_progress_marks_a_stage_done_only_after_the_graph_moves_on():
    tracker = Tracker()
    tracker.start("assess_request")
    assert "In progress" in tracker.markdown() and "Done" not in tracker.markdown()
    tracker.start("run_tools")
    tracker.start("screen_relevance")
    tracker.start("broaden")
    tracker.start("search_agent")  # back to collecting: evidence is no longer done
    lines = tracker.markdown().split("  \n")
    assert "In progress" in lines[1] and "Not started" in lines[2] and "widened" in lines[-1]
    assert "Failed" in tracker.markdown(failed=True)
    tracker.finish()
    assert tracker.markdown().count("· Done") == 5


# ---------- the web form ----------

@pytest.fixture
def web(monkeypatch):
    def start(llm=None, server=None):
        server = server or FakeAdzuna(ADVERTS)
        graph = graph_for(llm or FakeLLM(), server)
        st.cache_resource.clear()
        monkeypatch.setattr(scout.graph, "build_live_graph", lambda *a: graph)
        for name in ("GOOGLE_API_KEY", "ADZUNA_APP_ID", "ADZUNA_APP_KEY"):
            monkeypatch.setenv(name, "fake")
        monkeypatch.setenv("APP_PASSWORD", "")
        return AppTest.from_file("../app.py", default_timeout=30).run(), server

    return start


def fill(app, role="", location=None, currency=""):
    app.text_input(key="role").input(role)
    if location is not None:
        app.text_input(key="location").input(location)
    [t for t in app.text_input if t.label.startswith("Salary currency")][0].input(currency)
    [b for b in app.button if b.label == "Generate market brief"][0].click().run()
    return app


def test_form_does_not_require_a_location_for_remote(web):
    app, server = web(FakeLLM(assessments=[NO_PLACE]))
    assert not app.selectbox  # no country picker until remote is chosen
    app.button_group(key="work_mode").set_value("remote").run()
    assert app.text_input(key="location").label == "Location (optional for remote)"
    app.selectbox(key="country").select("us")
    fill(app, role="Data Analyst", location="")
    assert not app.exception and not app.error
    assert not any(w.value.startswith("Enter") for w in app.warning)  # nothing demanded
    assert app.header[0].value == "Data Analyst in United States (remote)"
    assert countries(server) == {"us"}


def test_form_lets_a_typed_location_win_over_the_country(web):
    app, server = web()
    app.button_group(key="work_mode").set_value("remote").run()
    fill(app, role="Data Analyst", location="Bangalore")
    assert wheres(server) == {"Bangalore"}


@pytest.mark.parametrize("role,location,currency,message", [
    ("", "Pune", "", "Enter a role."),
    ("   ", "Pune", "", "Enter a role."),
    ("Data Analyst", "", "", "Enter a location, or choose remote work mode."),
    ("Data Analyst", "   ", "", "Enter a location, or choose remote work mode."),
    ("Data Analyst", "Pune", "12$", "Currency is a three-letter code such as INR or USD."),
    ("Data Analyst", "Pune", "rs", "Currency is a three-letter code such as INR or USD."),
])
def test_form_rejects_bad_input_without_searching(web, role, location, currency, message):
    app, server = web()
    fill(app, role, location, currency)
    assert app.warning[0].value == message
    assert not server.requests and not app.exception


def test_form_shows_a_failed_search_clearly(web):
    app, _ = web(server=FakeAdzuna(ADVERTS, failures=[401] * 50))
    fill(app, "Data Analyst", "Bangalore")
    assert not app.exception
    assert any("could not be searched" in e.value for e in app.error)


def test_form_hides_unexpected_errors_from_visitors(web):
    class Boom(FakeLLM):
        def structured(self, schema, system, user):
            raise ValueError("internal detail: secret-key")

    app, _ = web(Boom())
    fill(app, "Data Analyst", "Bangalore")
    assert not app.exception
    assert "Something went wrong" in app.error[0].value
    assert "secret-key" not in app.error[0].value


def test_form_survives_two_rounds_of_questions(web):
    app, _ = web(FakeLLM(assessments=[VAGUE]))
    fill(app, "Engineer", "Texas")
    for _ in range(2):
        assert "A few questions" in [h.value for h in app.subheader]
        box = [t for t in app.text_input if t.label.startswith("Which kind")][0]
        assert box.value == ""  # the previous round's answer is not carried over
        box.input("not sure")
        [b for b in app.button if b.label == "Continue research"][0].click().run()
    assert not app.exception and app.header


def test_form_plan_review_then_brief_then_a_new_search(web):
    app, _ = web()
    app.checkbox[0].check()
    fill(app, "Data Analyst", "Bangalore")
    assert "Search plan" in [h.value for h in app.subheader]
    [b for b in app.button if b.label == "Approve and search"][0].click().run()
    assert app.header[0].value == "Data Analyst in Bangalore"
    app.checkbox[0].uncheck()
    fill(app, "Data Analyst", "Pune")
    assert not app.exception and app.header[0].value == "Data Analyst in Bangalore"


def test_form_new_research_clears_the_brief_and_fields(web):
    app, _ = web()
    fill(app, "Data Analyst", "Bangalore")
    assert app.header
    [b for b in app.button if b.label == "New research"][0].click().run()
    assert not app.header and not app.exception
    assert app.text_input(key="role").value == ""
    assert any("No market research is available yet" in i.value for i in app.info)


def test_form_reenables_after_a_failure_so_the_user_can_retry(web):
    app, _ = web(FakeLLM(broken=["Assessment"]))
    fill(app, "Data Analyst", "Bangalore")
    assert "could not be reached" in app.error[0].value
    submit = [b for b in app.button if b.label == "Generate market brief"][0]
    assert not submit.disabled and app.text_input(key="role").value == "Data Analyst"
