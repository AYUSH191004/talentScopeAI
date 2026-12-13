"""The web UI, driven headlessly against the fake model and API."""
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import scout.graph

from .fakes import CLEAR, VAGUE, FakeAdzuna, FakeLLM, advert, graph_for


@pytest.fixture(autouse=True)
def fresh_graph():
    st.cache_resource.clear()  # each test brings its own fake graph


def test_ui_pauses_resumes_and_shows_the_brief(monkeypatch):
    server = FakeAdzuna([advert(i) for i in range(40)])
    graph = graph_for(FakeLLM(assessments=[VAGUE, CLEAR]), server)
    monkeypatch.setattr(scout.graph, "build_live_graph", lambda *a: graph)
    for name in ("GOOGLE_API_KEY", "ADZUNA_APP_ID", "ADZUNA_APP_KEY"):
        monkeypatch.setenv(name, "fake")
    monkeypatch.delenv("APP_PASSWORD", raising=False)

    app = AppTest.from_file("../app.py", default_timeout=30).run()
    app.text_input[0].input("Engineer")
    app.text_input[1].input("Texas")
    [b for b in app.button if b.label == "Create brief"][0].click().run()
    assert "A few questions" in [h.value for h in app.subheader]

    app.text_input(key=next(t.key for t in app.text_input if t.label.startswith("Which kind"))).input("data")
    [b for b in app.button if b.label == "Continue"][0].click().run()
    assert not app.exception and not app.error
    assert [h.value for h in app.header] == ["Data Analyst in Bangalore"]
    assert [t.label for t in app.tabs] == [
        "Recommendations", "Demand and skills", "All insights", "Run notes"]
    assert [m.label for m in app.metric][:2] == ["Relevant postings", "Median pay, INR"]
    # the pay figure says how much evidence is behind it
    assert any("confidence, from 40 adverts" in m.value for m in app.markdown)


def test_ui_handles_an_empty_request_and_no_results(monkeypatch):
    graph = graph_for(FakeLLM(), FakeAdzuna([]))
    monkeypatch.setattr(scout.graph, "build_live_graph", lambda *a: graph)
    for name in ("GOOGLE_API_KEY", "ADZUNA_APP_ID", "ADZUNA_APP_KEY"):
        monkeypatch.setenv(name, "fake")
    monkeypatch.delenv("APP_PASSWORD", raising=False)

    app = AppTest.from_file("../app.py", default_timeout=30).run()
    create = lambda: [b for b in app.button if b.label == "Create brief"][0]
    create().click().run()
    assert app.warning[0].value == "Enter both a role and a location."

    [b for b in app.button if b.label == "Data Analyst, Bangalore"][0].click().run()
    create().click().run()
    assert not app.exception and not app.error
    assert [m.value for m in app.metric][:2] == ["0", "n/a"]
