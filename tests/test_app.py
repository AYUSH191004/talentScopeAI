"""The web UI, driven headlessly against the fake model and API."""
from streamlit.testing.v1 import AppTest

import scout.graph

from .fakes import CLEAR, VAGUE, FakeAdzuna, FakeLLM, advert, graph_for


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
    app.button[0].click().run()
    assert app.subheader[0].value == "A few questions"

    app.text_input(key=next(t.key for t in app.text_input if t.label.startswith("Which kind"))).input("data")
    [b for b in app.button if b.label == "Continue"][0].click().run()
    assert not app.exception and not app.error
    assert any("Talent market brief" in m.value for m in app.markdown)
