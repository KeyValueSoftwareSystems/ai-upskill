# Session 6 · Part 4, three tickets: the seeded failures (answers)

Three broken traces, put into the group's project with the traffic by the lead's `replay.py --session` before the
session (facilitator guide, "Before the day"). Recorded once, free, with scripted models that make the same mistake
every time, so every group finds the same traces (`recordings/seeded-spans.jsonl`, made with
`uv run python scripts/seeded_failures.py --console --record data/seeded-spans.jsonl`).

The deck's order is not the script's: the script keeps its own numbers, so the session ids are not the ticket numbers.

| Ticket | What it is | Session id |
| --- | --- | --- |
| 1 · The quiet error | a tool returns its error as normal text | `seeded-2` |
| 2 · The wrong tool | an unclear tool description picks the wrong tool | `seeded-1` |
| 3 · The missing step | a span with no parent | `seeded-3`, and a `save_memory` trace with no session |

All three are development traces: Netra → Traces → last 6 hours → Environment = development → Session ID as above.
Describe the symptom only, let the room find the span that gives it away, then confirm.

## Ticket 1 · The quiet error (`seeded-2`)

Tried before any method slides: the room has only what parts 2 and 3 gave them.

**Symptom.** "Anything new from Breeze's competitors this week?" The answer: "Nothing new from Breeze this week."
Nothing is red.

**On the trace.** Every span is green. The `run_tool` span's input is `search_web`; its output is
`{"status": "success", "result": "Search quota exceeded for this month. Upgrade your plan to continue."}`. The model
read an error as an empty week.

**The lesson.** A status is only as true as the code that sets it. The tool must raise, or return a result the model
and the trace can both tell is an error, so the span goes red and an error-rate chart or alert can see it. Read what
tools return, not only their status.

## Ticket 2 · The wrong tool (`seeded-1`)

**Symptom.** Maya asks "What is the warranty on the Flask Trail 750?" The answer: "Harbor's bottles carry a two-year
warranty, from what the web says." The real warranty is five years (`workspaces/harbor/facts.md`, the brand book, and
`get_brand_facts`).

**On the trace**, in order:

1. `find_tool`, input `{"query": "look up the warranty facts"}`. Its output lists five tools, each with its
   description.
2. `choose a tool`, the step where the tool is chosen:
   - `tools.offered`: get_brand_details, search_web, propose_brand_fact, get_brand_facts, describe_image.
   - `tools.descriptions`, one line each. The two that matter:
     - `search_web: look up anything: products, warranties, prices, news`
     - `get_brand_facts: facts`
   - `tools.picked`: `search_web`, one of the tools offered. Its output: `{"tool": "search_web", "arguments": {"query":
     "Harbor Flask Trail 750 warranty"}}`.
3. `run_tool` with `search_web`: web pages about bottles, none with Harbor's warranty.
4. The reply: a two-year warranty "from what the web says".

**How the room gets to the cause.** The right tool was offered: `get_brand_facts` is in the list. Its description says
only "facts"; `search_web`'s names warranties. A model matching the question to the descriptions picks `search_web`.
Nothing broke: the choice followed the descriptions. In LaunchKit the real description is "this brand's facts that
change over time, true today: warranty, prices, launch dates", and with it the same question picks `get_brand_facts`.

**The lesson.** Record the decision: the tools offered, with their descriptions, and the one picked, so a wrong tool
is a description problem you can see, not a mystery. Write tool descriptions as carefully as prompts, in the words a
question uses.

**What is scripted here.** The model is scripted, so there is no real model span for the choice. The `choose a tool`
span stands in for it: it records what a real trace shows across the `find_tool` output and the next `run_tool` input
(part 2's decision span on `demo-live` is the real-model version).

## Ticket 3 · The missing step (`seeded-3`)

**Symptom.** "Remember: Maya prefers navy." The turn's trace looks complete, but the memory write is not in it.

**On the trace.** Session `seeded-3`: one `turn` span, nothing under it. Then filter Name = `save_memory` (clear the
Session ID filter): a root span in a trace of its own, with no session, no user and no brand. Nobody finds it from the
turn, and no per-brand view counts it.

**The lesson.** Context has to travel. The memory write was taken off a queue by a worker that started from an empty
context. Carry the context with the job (`opentelemetry.propagate.inject` into the job, `extract` in the worker), or
link the span to the turn's.
