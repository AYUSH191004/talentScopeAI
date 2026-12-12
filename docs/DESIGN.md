# Talent Market Scout Agent: Plan and Design

Status: **approved and built.** Researched 2026-12-12. The provider was changed to Gemini after approval (D17).

## 1. What is being graded, and what that means for the design

| Area | Weight | Design response |
|---|---|---|
| Graph and state design | 25% | Hand-built `StateGraph`; every routing decision is a visible edge |
| Human-in-the-loop and robustness | 20% | Pause isolated in its own node; every loop has a counter |
| Output quality | 20% | Code computes every number; each one links to posting IDs |
| Prompting and structured output | 15% | One small Pydantic schema per LLM call |
| Code and README | 10% | Small modules, offline tests, one-command run |
| Extras and write-up | 10% | Only extras that fit the graph naturally |

The live interview runs an unseen role and location, so behaviour on thin or odd data matters more than polish on two rehearsed examples.

**Core principle: the LLM reads and writes language, code counts and decides.** The model interprets the request, picks search terms, labels postings and phrases findings. It never does arithmetic, sets a confidence tag or picks the outlook.

## 2. Plan

| Step | Work | Done when |
|---|---|---|
| 0 | Get Adzuna and LLM keys; probe the real API | Unverified items in section 3 are settled |
| 1 (Day 1) | State, graph skeleton, clarify pause, search tool, CLI | "Engineer, Texas" pauses, resumes and fetches real postings |
| 2 (Day 2) | Relevance screen, retry loop, batch analysis, metrics, brief | Both sample requests produce JSON and Markdown |
| 3 (Day 3) | Edge-case tests, Streamlit UI, samples, README, write-up, demo script | Fresh clone runs from the README |

If time runs short, cut in this order: deployment, preference memory, plan-approval pause, web UI. The must-haves are never cut.

## 3. Research findings

### Confirmed in documentation

| Finding | Effect on design |
|---|---|
| Adzuna returns only a snippet of each job description ([search docs](https://developer.adzuna.com/docs/search)) | Skill counts are undercounts; this is the biggest quality limit |
| Results carry `salary_is_predicted` ([search docs](https://developer.adzuna.com/docs/search)) | Estimated salaries are excluded from pay statistics |
| Commercial analysis and aggregation need Adzuna's written agreement; personal and academic research is permitted ([terms](https://developer.adzuna.com/docs/terms_of_service)) | README states this is a prototype, credits "The Adzuna API", and says production use needs a licence |
| A node restarts from its first line on resume ([interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)) | `interrupt()` lives in a node with no LLM call before it |
| `Send` gives map-reduce over a list sized at runtime ([Send docs](https://docs.langchain.com/oss/python/langgraph/graph-api-send-command)) | Used for batch analysis |
| `RetryPolicy` defaults retry only 5xx for HTTP errors and skip several exception types ([nodes](https://docs.langchain.com/oss/python/langgraph/graph-api-nodes)) | 429s and timeouts are handled inside the API client |
| `ChatGoogleGenerativeAI.with_structured_output` supports native `json_schema`; Gemini 3+ should keep the default temperature ([integration docs](https://docs.langchain.com/oss/python/integrations/chat/google_generative_ai)) | Native structured output; no `temperature=0`, so repeatability comes from computing in code |
| LangGraph and LangChain need Python 3.11+ | Versions are pinned in `requirements.txt` |

### Not verified yet (settle in Step 0)

- Adzuna rate limits. Third-party sources say 25/minute and 250/day; the terms page says limits are shown in your account.
- `max_days_old`, `what_or`, `distance`, and a `results_per_page` maximum of 50. These come from third-party pages or memory, not the official docs I could read.
- Whether `salary_min`/`salary_max` are always annual.
- The Frankfurter exchange-rate service answered at `api.frankfurter.dev/v1` during the build.

## 4. Architecture

```mermaid
flowchart TD
  S([START]) --> A[assess_request<br/>LLM]
  A -- unclear and rounds left --> Q[ask_user<br/>interrupt]
  Q --> A
  A -- clear, or rounds used up --> P[plan_search<br/>LLM]
  P -. optional approval pause .-> R
  P --> R[search_agent<br/>LLM with bound tool]
  R --> T[run_tools<br/>fetch and dedupe]
  R -. no more searches .-> V
  T -. results back, once .-> R
  T --> V[screen_relevance<br/>LLM on titles]
  V -- too few and retries under 2 --> B[broaden]
  B --> R
  V -- enough, or retries used --> F{any postings?}
  F -- no --> M
  F -- yes, Send per 50 --> E[extract_batch<br/>LLM, parallel]
  E --> M[compute_metrics<br/>code]
  M --> W[write_brief<br/>LLM plus code checks]
  W --> Z([END])
```

### State, field by field

| Field | Type | Written by | Why it exists |
|---|---|---|---|
| `request` | `HiringRequest` (role, location, seniority, work mode, currency, details) | input, `assess_request` | The normalised request |
| `questions` | `list[str]` | `assess_request` | What the next pause shows |
| `qa_log` | `list[QA]`, append | `ask_user` | Resume answers and run notes |
| `clarify_rounds` | `int` | `ask_user` | Bounds the clarify loop |
| `assumptions` | `list[str]`, append | any node | Every guess is reported |
| `plan` | `SearchPlan` (titles, country, location, days, target) | `plan_search`, `broaden` | What to search |
| `messages` | `list`, `add_messages` | `search_agent`, `run_tools` | Tool-call conversation only |
| `postings` | `dict[id, Posting]`, merge reducer | `run_tools` | Accumulates across retries without duplicates |
| `api_total` | `int` | `run_tools` | Total matches Adzuna reports, a demand signal |
| `relevant_ids` | `list[str]` | `screen_relevance` | The analysis set |
| `search_round` | `int` | `search_agent` | Bounds the model to two rounds of searches |
| `retries` | `int` | `broaden` | Enforces the limit of two |
| `errors` | `list[ApiError]`, append | `run_tools`, `extract_batch` | Degraded runs are disclosed |
| `extractions` | `list[Extraction]`, append | `extract_batch` | Parallel-safe map output |
| `metrics` | `Metrics` | `compute_metrics` | All numbers, each with posting IDs |
| `brief` | `MarketBrief` | `write_brief` | Final output |

## 5. Decisions and reasons

**D1. Custom `StateGraph`, not `create_agent`.** A prebuilt agent hides routing inside a model loop. The two required decisions must be conditional edges, and each node can be tested alone. The cost is more wiring.

**D2. Assessment and pause are two nodes.** If one node called the LLM and then `interrupt()`, resuming would call the LLM again, costing money and possibly changing the questions. `ask_user` contains only the interrupt and the state update.

**D3. Resume returns to `assess_request`, not to planning.** This differs from the reference flow so that a vague answer ("any", "not sure") is caught. Maximum two rounds; then the agent picks a default and records it as an assumption.

**D4. What counts as ambiguous.** Ask only when the answer would change the search: a broad role family ("Engineer"), a location that is a state or an ambiguous name ("Texas"), or a location with no identifiable country. Do not ask about optional details such as seniority. A clear request must go straight through.

**D5. The model decides the searches, code sets the limits.** `search_jobs` is a `@tool` whose arguments are title and date window. In round 1 the model picks which titles to search. It then sees match counts and example titles, and in round 2 either searches again or stops. Code keeps the guarantees: the plan fixes the location and radius, the requested title is always searched with the full window (it is the demand figure), a narrower window is bounded at 7 days, repeat queries are skipped, at most 4 calls per round and 2 rounds. Postings go to state, not into the model's context. If the model makes no call in round 1, code runs the plan.

**D6. Screen relevance before counting "enough".** Keyword search returns noise, so a raw count overstates coverage. The model labels unique titles only, which is cheap. Starting thresholds: target 250, minimum 30 relevant.

**D7. Broadening follows a fixed ladder.** Retry 1 widens the date window and adds title variants. Retry 2 searches a 100 km radius around the location and drops the seniority filter; for a whole-country search only the filter changes. Fixed steps are explainable, and each change is written to the run notes. Widening further, to a whole region, is not built.

**D8. Batches of 50 with `Send`, on every run.** 200 snippets would fit in one context, but per-posting extraction is more accurate in small batches. One code path also means the over-200 case is not a rarely exercised branch. A batch that fails on both the main and the fallback model is skipped and reported; percentages use the postings actually analysed.

**D9. The LLM extracts, code aggregates.** Each batch returns `{posting_id, skills[], pay_period_hint}` per posting. Code validates IDs, merges spelling variants with an alias table (`postgres` to `PostgreSQL`), counts each skill once per posting, leaves out skills seen in fewer than 3 postings (a single advert is not a finding), and computes quartiles.

**D10. Claims are bound to facts.** `compute_metrics` creates facts such as `skill.sql {share, n, posting_ids}`. The writer model returns insights that cite a `fact_id`. Code attaches `n` and the confidence tag, rejects unknown IDs, and rejects any number in the text that is not in the cited fact. On a second failure, a template sentence is used.

**D11. Salary pipeline.**
1. Drop predicted salaries and postings with no salary.
2. Annualise: hourly x 2080, monthly x 12, using the text hint and per-currency plausibility ranges. Ambiguous values are excluded and counted.
3. Take the midpoint of min and max per posting.
4. Trim implausible outliers, then report median, 25th and 75th percentile and disclosure share.
5. Default to the country's currency. If another is requested, convert with a dated exchange rate; if that fails, keep the native currency and say so.
6. With fewer than 5 disclosed salaries, publish no salary band and say why.

**D12. Confidence thresholds (set in code).**

| Tag | Counts and shares | Pay |
|---|---|---|
| High | 100 or more postings in the sample | 50 or more salaries, 30%+ disclosure, middle-50% width at most half the median |
| Medium | 30 to 99 | 15 or more salaries |
| Low | under 30 | anything less |

At 100 postings the 95% margin on a share is about +/-10 points; at 30 it is about +/-18. These assume random sampling, which job search results are not, so read them as a floor for caution. Skill insights are capped at Medium because descriptions are truncated. All tags drop one level if the location had to be widened.

**D13. Hiring outlook is a rule, not a model opinion.** Three demand signals: total matches at least 500; 35% or more of postings older than 30 days; 50 or more distinct employers. None means Favourable, one means Competitive, two or more means Hard to fill. A signal within 10% of its threshold drops the outlook to Low confidence and the reason says so. The thresholds are provisional and will be checked against sample runs. There is **no candidate-supply data**, so the brief says the outlook is a demand-side proxy, and marks it low-confidence when the sample is thin.

**D14. Failures degrade, they do not crash.** The API client uses a timeout, exponential backoff and `Retry-After` for 429, 5xx and network errors, and fails fast on bad credentials. Partial results continue with a note. Zero results produce a "no data" brief with no invented numbers. LLM calls get a retry and then a fallback model for malformed, truncated or refused output.

**D15. Persistence.** `InMemorySaver` with one `thread_id` per run is enough for pause and resume. For preference memory (currency across runs), a SQLite-backed store would be needed; it was left out of scope.

**D16. Interface.** CLI first, then a Streamlit page over the same graph, since it can render the pause as a form. A public deployment spends your API credit, so it needs a password.

**D17. Model.** Gemini, chosen by the project owner. `gemini-3.5-flash-lite` is the default with `gemini-3.1-flash-lite` as fallback; both are set in `.env`. The larger Flash models were tried first: `gemini-3.8-flash` returned 503/504 under load, and `gemini-3.6-flash` allows only 20 requests a day on the free tier, about two runs. Calls pass `method="json_schema"`, temperature is left at the provider default, and a client-side limiter (`SCOUT_LLM_RPM`) protects the per-minute quota. A run makes roughly 8 to 13 model calls.

### Extras

Included: web UI, parallel `Send` batches, LLM retry and fallback, optional plan approval (off by default so clear requests run straight through). Left out: preference memory and a hosted deployment.

## 6. Code layout and tests

```
scout/
  state.py  schemas.py  graph.py  config.py
  nodes/    clarify.py  search.py  analyse.py  brief.py
  tools/    adzuna.py
  metrics/  salary.py  skills.py  confidence.py  outlook.py
  render.py
cli.py  app.py  tests/  samples/  docs/  .env.example  README.md
```

Offline tests with a fake model and a fake API server cover: pause and resume, vague answer twice, two retries then continue, 429 then success, zero results, more than 200 postings, hourly versus annual salary, no salaries, and an insight citing a fake fact.

## 7. Known limitations to state up front

- Snippets undercount skills, especially ones listed late in a description.
- One job source, so coverage varies by country; pay disclosure may be very low in some markets.
- Search results are not a complete view of any market, and reposted ads can inflate demand.
- Outlook has no supply-side data.
- Dedupe by title, company and location can merge genuinely separate openings.
