# Session 6 · The group exercise: three seeded failures (answers)

Run once before the session, on the session project (all three checked in Netra in the dry run):

```
uv run python scripts/seeded_failures.py         # seeded-1, seeded-2, seeded-3, as development traces
```

Each group takes one. They find it in Netra (filter `session_id` contains `seeded`), and say what went wrong and what on the
trace gave it away. Scripted models make the same mistake every time, so every group finds the same trace.

## seeded-1 · An unclear tool description picks the wrong tool

Maya asks "What is the warranty on the Flask Trail 750?" The answer: "Harbor's bottles carry a two-year warranty, from
what the web says." The real warranty is five years, in `get_brand_facts`.

**On the trace.** The `find_tool` span's output lists the tools with their descriptions: `get_brand_facts` says only
"facts"; `search_web` says "look up anything: products, warranties, prices, news". A `choose a tool` span records
`tools.offered` and `tools.picked = search_web`. Then `search_web`, and an answer from a web page.

**The lesson.** The trace shows the choice and what the model was offered, so a wrong tool is a description problem you
can see, not a mystery. Fix: say what `get_brand_facts` is for, in the words a question uses ("warranty, prices, launch
dates").

## seeded-2 · A tool returns its error as normal text

"Anything new from Breeze's competitors this week?" The answer: "Nothing new from Breeze this week."

**On the trace.** Every span is green. The `run_tool` span's output is `{"status": "success", "result": "Search quota
exceeded for this month. Upgrade your plan to continue."}`. The model read an error as an empty week.

**The lesson.** A status is only as true as the code that sets it. The tool must raise, or return a result the model
and the trace can both tell is an error, so the span goes red and an Error Rate alert can see it.

## seeded-3 · A span with no parent

"Remember: Maya prefers navy." The turn's trace looks complete. Somewhere else in the project is a `save_memory` trace
on its own: no session, no user, no brand.

**On the trace.** Filter session `seeded-3`: one `turn` span. Filter span name `save_memory`: a root span, in a trace
of its own, with no session, user or brand. Nobody finds it from the turn, and no per-brand view counts it.

**The lesson.** Context has to travel. The memory write was taken off a queue by a worker that started from an empty
context. Carry the context with the job (`opentelemetry.propagate.inject` into the job, `extract` in the worker), or
link the span to the turn's.
