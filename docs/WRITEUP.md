# Talent Market Scout: write-up

## Architecture

A hand-built LangGraph `StateGraph` with 11 nodes (diagram in the README). The two required decisions are conditional edges: **clarify or continue**, and **broaden or analyse**. A prebuilt agent would have hidden this routing inside a model loop.

The rule throughout: the model handles language, code handles numbers. The model judges ambiguity, chooses searches (and, after seeing results, whether to search again), screens titles, extracts skills and phrases findings. Code sets the search limits, counts, computes quartiles, sets confidence and picks the outlook.

The typed state holds the request and clarification log, the plan and accumulated postings, loop controls (`retries`, `clarify_rounds`, `search_round`) and the analysis output. Reducers merge postings by ID across retries and collect results from parallel `Send` batches.

A skill counts only if it appears in the advert text, and at least three postings must ask for it. Each insight cites a fact computed by code, and a sentence with an unsupported number is replaced.

## Human-in-the-loop

If the request is ambiguous, `ask_user` calls `interrupt()` with up to three questions, and `Command(resume=answers)` continues the same `thread_id`. A resumed node restarts from its first line, so the pause sits alone in its node and the model call is not repeated. The graph then rechecks the request to catch vague answers, and after two rounds proceeds with a recorded assumption. An optional second pause lets the user edit the search plan.

## Failure modes

- **Skills are badly undercounted.** Snippets stop at 500 characters; in a live check only 7 of 57 "data analyst" snippets mentioned SQL. Read the ranking, not the percentages.
- **Search is loose.** In the Bangalore sample only 61 of 236 fetched postings were relevant, judged from titles alone.
- **The outlook is weak.** It uses demand signals only, with fixed thresholds that ignore market size. Bangalore flipped between runs (49 versus 54 employers), so near-threshold ratings are marked Low confidence.
- **Runs differ.** The model sometimes adds title variants and sometimes searches only the requested title, which changes the figures.
- **Pay is thin.** Only 8 of 61 Bangalore postings stated usable pay.
- **Wording can mislead.** Numbers are verified, their meaning is not.
- **Testing is limited.** Automated tests use a fake model and API; prompts were checked only by reading sample runs.
- **Free-tier limits** led to Flash-Lite models. A batch that fails on both models is skipped and reported.

## What I would build next

1. A labelled test set to measure clarify decisions, relevance screening and skill extraction.
2. A second job source with full descriptions, within its terms of use.
3. An outlook calibrated per location, with candidate-supply data.
4. A persistent checkpointer and a LangGraph `Store` for preferences such as currency.
