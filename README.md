# TalentScopeAI: Talent Market Scout Agent

A human-in-the-loop agent built with LangGraph and LangChain. Give it a role and a location; it asks questions only if the request is ambiguous, fetches real job adverts from Adzuna, and returns a market brief as JSON and Markdown: demand, advertised pay, requested skills and a hiring outlook.

**Design rule:** the model reads and writes language; code does the counting and deciding. Every figure in the brief is computed in Python and linked to posting IDs.

## Setup

Requires Python 3.11 or newer.

```bash
git clone https://github.com/AYUSH191004/talentScopeAI.git
cd talentScopeAI
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env          # macOS/Linux: cp .env.example .env
```

Fill in `.env`:

| Variable | Where to get it |
|---|---|
| `GOOGLE_API_KEY` | [Google AI Studio](https://aistudio.google.com/) |
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | [developer.adzuna.com](https://developer.adzuna.com/) |

## Run

```bash
python cli.py "Data Analyst" "Bangalore"       # goes straight through
python cli.py "Engineer" "Texas"               # pauses with questions
python cli.py "Nurse" "Leeds" --approve-plan   # also review the search plan
python cli.py "Data Analyst" --work-mode remote # no location needed for remote
streamlit run app.py                           # web UI
python -m scripts.make_samples                 # writes samples/
```

Other options: `--seniority`, `--work-mode remote|hybrid|on-site`, `--currency USD`, `--country in`. The CLI saves `brief.json`, `brief.md` and `pauses.json` under `runs/`.

A remote role needs no location. The job API searches one country at a time, so without `--country` (or the form's Hiring country) it searches `SCOUT_DEFAULT_COUNTRY`, India unless changed. The API also has no remote filter: when few of the adverts mention remote work, the brief says so and lowers its confidence.

The app tries IPv4 before IPv6, because a broken IPv6 route otherwise adds about a minute to every new connection.

Tests need no API keys or network:

```bash
pip install -r requirements-dev.txt
pytest
```

A run makes roughly 8 to 13 model calls. The defaults are Gemini Flash-Lite models because free-tier daily quotas on larger models can be as low as 20 requests. Change `SCOUT_MODEL` in `.env` if you have a paid key.

## The graph

```mermaid
flowchart TD
  S([start]) --> assess_request
  assess_request -. unclear .-> ask_user
  ask_user --> assess_request
  assess_request -. clear .-> plan_search
  plan_search -. approval requested .-> approve_plan
  plan_search -.-> search_agent
  approve_plan --> search_agent
  search_agent --> run_tools
  search_agent -. no more searches .-> screen_relevance
  run_tools -. results back to model .-> search_agent
  run_tools -.-> screen_relevance
  screen_relevance -. too few, retries left .-> broaden
  broaden --> search_agent
  screen_relevance -. Send, batches of 50 .-> extract_batch
  screen_relevance -. nothing to analyse .-> compute_metrics
  extract_batch --> compute_metrics
  compute_metrics --> write_brief
  write_brief --> E([end])
```

| Node | Uses the model? | Job |
|---|---|---|
| `assess_request` | yes | Normalise the request; decide whether it is clear |
| `ask_user` | no | `interrupt()` and record answers |
| `plan_search` | yes | Title variants, location, date window, target |
| `approve_plan` | no | Optional `interrupt()` to edit the plan |
| `search_agent` | yes, with `search_jobs` bound | Choose titles and date window; after seeing results, search again or stop |
| `run_tools` | no | Execute the calls within the plan's limits, deduplicate |
| `screen_relevance` | yes | Keep titles that match the role |
| `broaden` | yes (first retry) | Widen dates and titles, then area |
| `extract_batch` | yes, in parallel | Skills and pay period per posting |
| `compute_metrics` | no | Counts, quartiles, confidence, outlook |
| `write_brief` | yes | Phrase findings; code checks the numbers |

Code map: [`scout/graph.py`](scout/graph.py) (wiring, start here), [`scout/state.py`](scout/state.py), [`scout/nodes/`](scout/nodes), [`scout/metrics/`](scout/metrics), [`scout/tools/adzuna.py`](scout/tools/adzuna.py). Reasoning behind each choice: [`docs/DESIGN.md`](docs/DESIGN.md).

## Confidence tags and hiring outlook

| Tag | Counts and shares | Pay |
|---|---|---|
| High | 100+ postings in the sample | 50+ salaries, 30%+ disclosure, middle-50% width at most half the median |
| Medium | 30 to 99 | 15+ salaries |
| Low | under 30 | anything less |

Skills asked for in fewer than 3 postings are left out. Skill shares are capped at Medium (adverts are truncated), and a skill seen in fewer than 5 postings is Low. Widening the location drops tags by one level.

The outlook counts three demand signals: 500+ matching adverts, 35%+ of adverts older than 30 days, and 50+ distinct employers. None is **Favourable**, one is **Competitive**, two or more is **Hard to fill**. A signal within 10% of its threshold drops the confidence to Low.

## Known limitations

- Adzuna returns only a snippet (up to 500 characters) of each description, so skill shares are large undercounts.
- The outlook has no candidate-supply data and its thresholds are uncalibrated; they do not adjust for market size.
- Pay is what adverts state, not what people earn. Estimated salaries are excluded, which can leave too few to publish a band.
- Number checks on model-written text confirm that each figure exists in the cited fact, not that the sentence describes it correctly.
- Relevance is judged from job titles only.
- Deduplication by title, company and location can merge separate openings.
- Adzuna covers a limited set of countries; others are reported as unsupported.
- Pauses are held in memory, so a paused run is lost if the process stops.

## Data source and terms

Job and salary data: **The Adzuna API** ([adzuna.com](https://www.adzuna.com/)). This is a prototype for evaluation and research. Adzuna's [terms](https://developer.adzuna.com/docs/terms_of_service) require written agreement or a licence for commercial analysis and aggregation, so it must not be used for client work without one.
