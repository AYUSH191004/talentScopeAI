# Talent Market Scout: write-up

## Architecture

A hand-built LangGraph `StateGraph` with 11 nodes (diagram in the README). Both required decisions are conditional edges: **clarify or continue**, and **broaden or analyse**. I did not use a prebuilt agent because it would hide routing inside a model loop.

The organising rule is that the model handles language and code handles numbers. The model judges ambiguity, proposes titles, chooses tool calls, screens titles, extracts skills and phrases findings. Code counts, computes quartiles, sets confidence and picks the outlook.

State is a typed `TypedDict` with four groups: the request and clarification log; the plan and accumulated postings; the control values (`retries`, `clarify_rounds`, `widened`, `errors`); and the analysis output (`extractions`, `metrics`, `brief`). Reducers matter in three places: postings merge by ID across retries, batch extractions append from parallel `Send` branches, and errors append from any node.

Grounding is enforced three ways: a reported skill must appear in that advert's text; an insight must cite a fact ID computed by code; and every number in it must match that fact, otherwise a template sentence replaces it.

## Human-in-the-loop

`assess_request` decides whether the request is clear. If not, `ask_user` calls `interrupt()` with up to three questions, and the caller resumes the same `thread_id` with `Command(resume=answers)`.

A resumed node restarts from its first line, so the pause sits in its own node: the model call that wrote the questions is not repeated. After the answers, the graph returns to `assess_request` so a vague reply is caught. After two rounds it proceeds on its best reading and records that as an assumption. A second, optional pause lets the user edit the search plan.

## Failure modes

- **Skills are badly undercounted.** The API returns snippets of at most 500 characters. In a live check only 7 of 57 "data analyst" snippets mentioned SQL at all. The ranking is indicative; the percentages are not market shares.
- **Search is loose.** For Data Analyst in Bangalore, only 75 of 244 fetched postings were judged relevant in the sample run. The outlook's advert count comes from the search, before that screen.
- **The outlook is weak.** It uses demand signals only, with fixed thresholds that do not scale with market size. A large city will tend to look harder to hire in than a small one.
- **The advert count is rough.** It is Adzuna's match count for the requested title alone, before relevance screening, and ignores title variants.
- **Wording can still mislead.** Numbers are verified but meaning is not: a sentence could attach a correct figure to the wrong claim.
- **Title-only relevance** lets through mislabelled adverts and drops unusual titles.
- **Pay can be thin.** Only 8 of 75 Bangalore postings stated usable pay. In Austin, Adzuna's own salary estimates (which are excluded) far outnumbered stated salaries. The period of a figure sometimes has to be inferred from its size.
- **Automated tests are offline.** They use a fake model and API, so they verify control flow and arithmetic, not prompt quality. Prompt behaviour has only been checked by reading the two sample runs.
- **Free-tier limits shaped the model choice.** A larger model allowed only 20 requests a day and the newest one returned 503 under load, so the agent defaults to Flash-Lite. A batch that fails on both models is skipped and reported.

## What I would build next

1. A small labelled set of requests and postings to measure clarify decisions, relevance screening and skill extraction.
2. A second job source with full descriptions, within its terms of use.
3. An outlook calibrated against a baseline for the same location, plus candidate-supply data.
4. A persistent checkpointer and a LangGraph `Store` for user preferences such as currency.
5. A check that each insight's wording agrees with its fact.
