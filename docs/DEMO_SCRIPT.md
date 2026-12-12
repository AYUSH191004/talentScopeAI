# Demo walkthrough (about 2 min 30 s)

Before recording: `.env` filled in, one trial run done, editor font enlarged, `.env` closed.

| Time | Show | Say |
|---|---|---|
| 0:00 | README graph | "A request goes in, a market brief comes out. Two decisions are conditional edges: is it clear, and are there enough postings." |
| 0:20 | `scout/graph.py` | "An explicit StateGraph, so every route is visible. The model handles language; code does all the counting." |
| 0:40 | `scout/state.py` | "Typed state. These reducers merge postings across retries and collect parallel batch results." |
| 1:00 | Run `python cli.py "Engineer" "Texas"` | "This is ambiguous, so the graph interrupts. I answer, and it resumes on the same thread." |
| 1:30 | `scout/nodes/clarify.py` | "The interrupt is alone in its node, because a resumed node restarts from the top." |
| 1:45 | `scout/nodes/search.py` | "The model chooses titles and date window, sees the results and may search once more. Code fixes the location and limits." |
| 2:05 | Brief output | "Each insight has a confidence tag and a posting count, linked to example adverts, with every ID in the JSON." |
| 2:20 | README limitations | "Main weakness: adverts are truncated, so skills are undercounted, and the outlook is demand-side only." |

## Questions to be ready for

| Question | Answer |
|---|---|
| Why not `create_agent`? | Routing would be hidden in a model loop and harder to test. |
| What happens on resume? | The node reruns from the start and `interrupt()` returns the resume value. |
| Why a checkpointer? | It stores the state for the `thread_id` while the graph is paused. |
| Where does the model call a tool? | `search_agent` binds `search_jobs`; `run_tools` executes the calls and the results go back to the model for one more round. |
| Why limit the model to two rounds? | Daily API quota and predictable run time. |
| What if the model makes no tool call? | Code runs the planned titles directly. |
| Why `Send`? | The number of batches is only known at runtime. |
| How is a made-up number stopped? | `write_brief` rejects figures not present in the cited fact. |
| Why are skills capped at Medium? | The descriptions are truncated, so shares are lower bounds. |
| Why retry inside the API client, not `RetryPolicy`? | It needs to honour `Retry-After`, retry 429, and keep pages already fetched. |
