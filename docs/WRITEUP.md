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

- **Skills are undercounted.** The API returns description snippets, so requirements listed later in an advert are never seen.
- **The outlook is weak.** It uses demand signals only, with fixed thresholds that do not scale with market size. A large city will tend to look harder to hire in than a small one.
- **Matching adverts is overstated or understated.** It is the largest count from any single title search, not a true union.
- **Wording can still mislead.** Numbers are verified but meaning is not: a sentence could attach a correct figure to the wrong claim.
- **Title-only relevance** lets through mislabelled adverts and drops unusual titles.
- **Pay can be thin.** Some markets rarely state salaries, and the period of a stated figure sometimes has to be inferred from its size.
- **Testing is offline.** The tests use a fake model and API, so they verify control flow and arithmetic, not prompt quality.

## What I would build next

1. A small labelled set of requests and postings to measure clarify decisions, relevance screening and skill extraction.
2. A second job source with full descriptions, within its terms of use.
3. An outlook calibrated against a baseline for the same location, plus candidate-supply data.
4. A persistent checkpointer and a LangGraph `Store` for user preferences such as currency.
5. A check that each insight's wording agrees with its fact.
