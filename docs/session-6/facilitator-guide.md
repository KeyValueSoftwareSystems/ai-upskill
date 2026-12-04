# Session 6 · Facilitator guide

The slides are problem statements and requirement cards; the session runs live in Netra and the room works things out.
The steps and the answers are here, not on the slides. Parts, in the deck's order: the opening, what an agent trace
adds, a Netra tour, five requirements on Maya's request (requirement 1 is 12 minutes), two tickets, production
problems, the quiz (5 questions) and wrap-up. This branch
(`-solutions`) is `-prd` with requirement 1 done, `LOOP_GUARD=2` switched on, and these notes. The participants' card
is `docs/obs-1.md`: the task and "done when" only.

**Find every trace by its session id, never its trace id.** The data was loaded once into every group's project with a
new trace id per project; the session ids below are the same everywhere. In Netra: Traces, set the time range (below), then filter Session ID.

| Session id | What it is | Environment | Used in |
| --- | --- | --- | --- |
| `demo-live` | Maya's Stanley request on v4, no guard: five empty searches, 64 s in Netra (44 s on the chat page) | development | opening (backup), what a trace adds, production problems |
| `demo-guard` | the same request with `LOOP_GUARD=2`: two searches, 30 s | development | what a trace adds (Compare), requirement 4 (backup) |
| `demo-prod` | the same request, in production, no guard: 78 s in Netra (54 s on the chat page) | production | production problems |
| `demo-maya` | Maya: the Stanley request, three headlines, a shorter one the next day | development | Netra tour (one conversation) |
| `8fa146f2` | Ember (Jonas), before the release: one search that finds a page, about 30 s, $0.004. Backup: `be77cce7` (Ember, Jonas, about 28 s) | production | Netra tour, production problems (cost) |
| `seeded-1` | ticket 1, the wrong tool | development | tickets |
| `seeded-3` | ticket 2, the missing step; with it, a `save_memory` trace with no session | development | tickets |

The recordings also hold `seeded-2` (the quiet error) and the old `0570f376` Harbor v4 trace: not used, ignore them.

**Time range: Past 30 days, everywhere** (Traces and the dashboard). Every project was loaded once, before the first
session, and is never loaded again: the same data serves every group on every day, and it ages like real data. The load
holds about 30 minutes of traffic with the v4 release halfway; participants' own runs land at "now", in the same
window. If a time range shorter than the load's age is set, the project looks empty: widen it.

**Always "Past 30 days", never "Last month"**, in the UI and in every question to an agent. One Netra MCP tool
(`netra_get_trace_filter_values`) refuses a range longer than 30 days, and "last month" makes agents ask for 31.

**Load date:** the course owner gives it with the handover. Every group's session is within a week of it, well inside
"Past 30 days" (Netra keeps traces for 90 days).

## How the hands-on runs: the lead drives

**You drive**, in the Netra UI on the shared screen; the group reasons together and tells you where to look. Only
topic leads have Netra UI access. Members look at traces themselves, when they need to, **through Claude Code with the
Netra MCP server**, with the repo open in the same window: their own request in requirement 1, a point they want to
check, or the cause in requirement 3. Claude Code is the recommended client: every prompt below was tested in it (Claude Code 2.1.333, default settings, a clean `-prd` checkout,
so the agent could not read these answers). Cursor is untested for large traces.

- **A question takes 30 to 75 seconds** and costs about $0.40 to $0.70 (measured on Opus 5.5; less on a smaller model).
  Budget one or two questions per requirement.
- **A whole trace is too big to come back inline** (`demo-live` is about 250,000 characters). Claude Code saves it to a
  file and reads it from there with Read or `jq`. If Claude Code asks to read a saved tool result, **allow it**; refuse
  and the agent cannot see the spans. `MAX_MCP_OUTPUT_TOKENS` does not help: above it sits a second size cap.
- **There is no compare tool**: "compare two traces" means the agent opens both. It works (requirement 4).
- **Metrics come from `netra_query_metrics`**, which the agent found by itself when asked "using Netra's metrics".
  Counting trace by trace is not practical (about 140 traces of about 90 KB each).
- The tested results below come from the test project, which holds several copies of every recording; in a group's
  project, loaded once, each session id finds one trace and the numbers match the recording.

## The story in one paragraph

Agent v4 has shipped: the loaded traffic has the release halfway through half an hour of requests. One line
in it makes research skip the brand's own pages:
`found = [text for text in found if own_site not in text]` in `launchkit/tools/search_web.py`. Ember and Alder have an
`own_site` in `rules.yaml`. Harbor's workspace is older and has none, so its `own_site` is `""`, and in Python `"" in
text` is true for every page: every Harbor search comes back "No pages found … Try different words." The research
agent's instruction, unchanged and sensible, says to try at least five different searches before reporting nothing, so
every Harbor competitor question now makes five searches, takes longer, and ends with an honest "there is no public
information". Nothing is red. The guard stops the loop after two and says so; the real fix is reverting the line.

## Before the day: the topic lead's checklist

The course owner loads every group's project once (below, "The one load"). The topic lead runs nothing to populate it.

**Once, after the handover:**

1. **This branch** (`session-06-observability-solutions`): it has the scripts, this guide, the deck (`slides.html`) and
   the recordings (`recordings/`, next to this guide).
2. **The group's API key.** In Netra, open your group's project → Settings → Project → API keys → **Create Secret
   Key**, named after the group. Copy it at once: Netra shows it only once. Send it to each member by direct message,
   with the endpoint `https://api.demo.getnetra.ai/telemetry`, the branch `session-06-observability-prd` and the
   pre-read. One key per group; if it leaks, delete it, create a new one and send it again.
3. **`.env`:** the key as `NETRA_API_KEY`, `NETRA_OTLP_ENDPOINT=https://api.demo.getnetra.ai/telemetry`,
   `LAUNCHKIT_PARTICIPANT` = your name, `LAUNCHKIT_SEARCH=saved`, `LAUNCHKIT_SEARCH_DELAY=5`. **Your own group's key**:
   every script below sends to whichever project that key opens, and prints the key's last four characters.
4. **The Netra MCP server** (`https://api.demo.getnetra.ai/mcp`) in Claude Code or Cursor, with the same key (README,
   Session 6). Then `uv run python -m launchkit.check_setup --netra`: the key, the endpoint, a span reaching the
   project, the MCP server.
5. **The dashboard** (no model calls; safe to run again):

   ```
   uv run python scripts/dashboards.py
   ```

   It makes "Harbor since the release (Session 6)" with six widgets and their groupings. Netra's MCP server drops a
   widget's data filters, so **you add the filters in the UI** (below, "The lead's filters"). Without them the widgets
   count every brand and the members' own development runs.
6. **Practise** whenever you like: Traces → Past 30 days → find `8fa146f2` and `demo-live`, then walk the session with
   this guide. Nothing to run first.

### The one load (course owner, once, before the first session)

One command per project, no model calls, about a minute each. It sends the three recordings (`recordings/`): half an
hour of Harbor, Ember and Alder with the v4 release halfway, the demo traces (`demo-live`, `demo-guard`, `demo-prod`,
`demo-maya`) and the tickets, with new trace ids and the same session ids.

```
uv run python scripts/replay.py --session                                         # the project whose key is in .env
uv run python scripts/replay.py --session --projects data/netra-projects.csv      # or every project, one name,api_key line each (git-ignored)
```

**Load each project once.** A second load adds a second copy of everything: the dashboard's averages and counts stay
the same, but every session id then finds two traces.

**The recordings**, for reference: made once on the real model and kept in `recordings/`. Record again only if the code
changes (the lead does not need to):

```
uv run python scripts/traffic.py --minutes 30 --release-at 0.5 --record data/traffic-spans.jsonl   # about $0.40–0.80
uv run python scripts/demo_traces.py                                                               # about $0.04
uv run python scripts/seeded_failures.py --console --record data/seeded-spans.jsonl               # scripted, free
```

Then copy the three files from `data/` into `docs/session-6/recordings/`.

### The lead's filters

Dashboards → "Harbor since the release (Session 6)" → on each widget, edit → add the filters → save. A filter is
Metadata, then the key typed exactly, `=`, the value: a typo gives no data and no error. Each widget's description
repeats its list. The widget editor has no environment filter, so the widgets count development runs too (about a
tenth of Harbor's traffic, more once members send their own requests); for production-only numbers use Traces or
the MCP.

| Widget | Filters | Grouped by |
| --- | --- | --- |
| Requests with 5 searches, v3 | metadata `research.searches` = 5; metadata `agent_version` = v3 | brand (tenant) |
| Requests with 5 searches, v4 | metadata `research.searches` = 5; metadata `agent_version` = v4 | brand (tenant) |
| Research latency by brand | metadata `netra.agent.name` = research; metadata `netra.span.type` = AGENT | brand (tenant) |
| Harbor research latency, v3 vs v4 | metadata `netra.tenant_id` = harbor; `netra.agent.name` = research; `netra.span.type` = AGENT | `agent_version` |
| Harbor research latency over time | metadata `netra.tenant_id` = harbor; `netra.agent.name` = research; `netra.span.type` = AGENT | time |
| Turn latency by brand | none | brand (tenant) |

The two "5 searches" widgets show one Harbor bar each, and none for Ember or Alder, who never search five times. One
load: v3 a few, v4 22 of Harbor's 26. **Each chart has its own scale**, so the bars look the same height: read the axis
out loud. Do not open the Dimension box on "Harbor research latency, v3 vs v4": the editor cannot show a metadata
grouping and saving it empty leaves one bar. Set the dashboard's time range to Past 30 days (the edit preview starts at
Past 24 hours and shows nothing). The research filters match two spans per turn, the `research` span and the agent run
inside it, which last the same time; the averages are not affected.

## Opening · Maya asks (live)

Your `.env`: your group's key, `LAUNCHKIT_SEARCH=saved`, `LAUNCHKIT_SEARCH_DELAY=5`, and **`LOOP_GUARD=0`**: on this
branch the guard is on unless `.env` says 0. `uv run launchkit ui` (`--port 8001` if 8000 is taken). **Before the
session, send one request to warm it up**: the first request after starting the page takes about 15 seconds longer.
Then sign in as Maya at Harbor, New conversation, and send, word for word:

> What is Stanley doing for its bottle launch this season? I want their message, their channels, and what we should avoid copying.

While it runs (about a minute), ask the room what they expect back. Point at the reply and the side panel's "took N s":
50 to 70 seconds, depending on how busy the model proxy is (the five searches are always 25 s). Quote the number on
screen. The HTTP status is 200 throughout.

**Backup, if the proxy is slow or down:** Netra → Traces → Past 30 days → Session ID = `demo-live` → open it. The
`turn` span carries the request and the reply.

## What an agent trace adds (live, `demo-live`)

Netra → Traces → Past 30 days → Session ID = `demo-live` → open. The tree, top to bottom:

- `turn` (64 s): the request and the reply. 64 s, not the chat page's 44 s: the recording's first request loaded the
  search model inside the turn (the warm-up the opening avoids). `loop_guard.triggered = false`.
- `agno.agent.run.unknown`: the main agent's run.
- **The first `gpt-4.1-mini`**: its input ends with Maya's question; its output is a tool call, `find_tool`, with a
  query in the model's own words. Open its `openai.chat` child: **tokens and cost are here** (about 1,460 prompt tokens,
  about 20 completion tokens). The parent `gpt-4.1-mini` shows $0: cost is counted once, on the lowest span.
- **`find_tool`**: its output lists the skills it found, each with its "pick me when" line (`competitor_research`,
  `market_research`, …): what the model was offered.
- **The next `gpt-4.1-mini`**: output `run_skill` with `{"name": "competitor_research"}`: what it picked. `run_skill`'s
  output is the skill's steps.
- **`run_tool`** with input `research_many` → **`research`** (about 34 s) → its own agent run → five `search_web`
  spans, 5 s each, every output "No pages found for … Try different words.", each with `search.pages_found = 0`, and a
  `gpt-4.1-mini` between them choosing the next words. Nothing red.
- The reply's `gpt-4.1-mini`, then `gpt-5-nano`: the memory step after the reply.

Trace totals: about 10,900 tokens, about $0.003. The span names are LaunchKit's, not the drawing's: say so.

**Compare: `demo-live` against `demo-guard`.** Netra's documentation (Tutorials → Comparing traces) gives: Traces →
click the first trace → hold Shift and click the second (or tick both checkboxes) → **Compare** in the toolbar; two
span trees side by side, with each span's time. **Not yet tried in the live app: try it once before the session.** If
it is not there, use two browser tabs side by side. What the room should see: five `search_web` spans against two, the
stopped one red in `demo-guard` (the guard stops the agent with `StopAgentRun`), 64 s against 30 s,
and `loop_guard.triggered` false against true on the `turn` span.

## Netra tour (live)

- **A healthy request.** Traces → Past 30 days → Environment = production → Session ID = `8fa146f2` (backup
  `be77cce7`). Ember, Jonas, before the release: `turn` about 30 s; its input and output read "[not kept outside
  development]" (production). Inside: the main agent's run, `find_tool`, `run_skill`, `run_tool` (`research_many`),
  `research` with one `search_web` that finds the Kiln Roasters page, the reply, then `gpt-5-nano` (the memory step).
  About 12,400 tokens, $0.004.
- **One conversation.** Traces → Past 30 days → Session ID = `demo-maya`: three traces, one conversation (the Stanley
  request, three headlines, a shorter one), the third a day before the other two. Not the Sessions tab: it only looks
  back 2 days.
- **The dashboard.** Dashboards → "Harbor since the release (Session 6)", Past 30 days. Show it; requirement 2 reads it.
- **The MCP check.** In your coding agent, with the Netra MCP server: "List my last three traces." It answers from the
  group's project; if it finds nothing, its key is not the project's.

## Requirement 1 · Make the request explainable

On `-prd`, LaunchKit's traces have Netra's automatic instrumentation only: the model calls, the agents and the tools,
but no conversation, user or brand, and nothing on a search span beyond its input and output. Two TODOs mark the
places.

**The answer** (this branch):

- `launchkit/observability.py`, `turn()`: the ids from the signed-in request, never from the model.

  ```python
  Netra.set_session_id(_named(req.session_id, settings))
  Netra.set_user_id(_named(req.user_id, settings))
  Netra.set_tenant_id(req.workspace_id)
  ```

  `_named` puts the participant's name in front (`LAUNCHKIT_PARTICIPANT`): a group shares one project. `Stamp` copies
  the ids onto every span as it starts.
- `launchkit/tools/search_web.py`, in the saved search, after the `own_site` line:

  ```python
  otel.get_current_span().set_attribute("search.pages_found", len(found))
  ```

  with `from opentelemetry import trace as otel`. The current span inside the tool is the `search_web` span.

**Done when:**

- Restart `uv run launchkit ui`, send Maya's question, then Traces → filter User ID = `<their name>-maya` and Tenant ID
  = harbor: their request.
- Each `search_web` span shows `search.pages_found = 0` (Harbor on v4). On v3 the first search shows 2.
- `uv run launchkit check obs-enrich` passes: two checks, the ids on every span and `search.pages_found` on every search.
  It is offline (a scripted model). On `-prd` both fail until the TODOs are done.

**Agent prompt (tested):** "Find my latest request in Netra: user id `<name>-maya`, tenant harbor, environment
development. Show the search.pages_found attribute on each of its search_web spans." Returns, in about 30 s (8 turns,
$0.43): the trace, its five `search_web` spans with their queries, each `search.pages_found = "0"` (stored as a string),
and that each still reports success with "No pages found". The test used user `maya` and session `demo-live`.

## Requirement 2 · Who else is affected?

On the dashboard, production only (the lead's screen). What the recording shows, the release halfway:

| | Before (v3) | After (v4) |
| --- | --- | --- |
| Harbor searches per request | 1 to 5, mostly 3 (average 2.8) | 5 in 22 turns of 26, 6 in the other 4 (average 5.2) |
| Harbor research span | about 23 s | about 37 s |
| Harbor whole request | about 38 s | about 49.5 s |
| Ember research span | about 24 s average, 12 s median | about 16 s average, 11 s median |
| Alder research span | about 11 s | about 12 s |

On "Research latency by brand" (no version split, the whole window): Harbor about 30 s, **Ember about 20 s**, Alder
about 12 s. Ember's average carries one slow request before the release (Priya, 144 s, a model timeout); without it,
Ember sits near 15 s, before and after. Neither Ember nor Alder jumps at the release: say so before someone reads
Ember's 24 → 16 as "Ember got faster".

**Agent prompts (tested):**
- "Using Netra's metrics, compare Harbor's research-step time before and after v4 with Ember's and Alder's, production
  only." About 75 s (25 turns, $0.69). The agent found `netra_query_metrics` without being told, worked out that the
  research step is recorded twice (LaunchKit's `research` span and the agent run inside it) and counted it once, and
  returned averages and p95 by brand and version: Harbor 22.2 s → 35.5 s, Ember 18.3 → 15.0, Alder 11.7 → 11.9 (test
  project). It called Ember's change noise.
- "Using Netra, compare Harbor's searches per request (research.searches on the turn span) before and after
  agent_version v4 with Ember's and Alder's, production only, past 30 days." About 70 s (22 turns, $0.67): Harbor 2.68
  → 5.08, Ember 1.15 → 1.14, Alder 0.88 → 0.82, with the spread (Harbor v4 almost all 5, some 6).

## Requirement 3 · Find the cause

Members ask Claude Code, with the Netra MCP server **and this repo open in the same window**, why Harbor's searches are
empty since v4 and which line causes it; you show the evidence in the UI.

**Agent prompt (tested):** "In Netra's production traces, every Harbor search_web call on agent_version v4 returns 'No
pages found', and Ember's and Alder's don't. Using the traces and this repo, which line causes it, and why only
Harbor?" About 45 s (11 turns, $0.67). Returns `launchkit/tools/search_web.py` (the `own_site` filter, v4 only),
`main_agent.py` passing `ws.rules.get("own_site", "")`, Ember's and Alder's `own_site` against Harbor's `rules.yaml`
with none, and why `""` is in every page; with one Harbor v4 trace (5 empty searches) and one Ember v4 trace (pages
found) as evidence.

**The answer:** the `own_site` line in `launchkit/tools/search_web.py`,
`found = [text for text in found if own_site not in text]` (only when `agent_version != "v3"`), plus Harbor's
`workspaces/harbor/rules.yaml`, which has no `own_site`: `main_agent.py` passes `ws.rules.get("own_site", "")`, and
`""` is in every page.

The path an agent takes: production traces show every Harbor `search_web` on v4 answering "No pages found … Try
different words." while Ember's and Alder's find pages (tool inputs and outputs are kept in production); the repo has
one search for every brand, and the line is marked "v4". If nobody's agent gets there, prompt it: "The search is the
same code for every brand. What does it read that is different per brand?" `READY-MADE.md` on `-prd` does not explain
the bug, on purpose. Do not fix it: the real fix is reverting the line, or `if own_site and own_site in text`.

## Requirement 4 · Make it fail well

The room designs a guard first (what to count, when to stop, what Maya should read). Then show
`launchkit/guardrails/loop_guard.py` (about 40 lines). Members set `LOOP_GUARD=2` in `.env`, restart
`uv run launchkit ui`, send Maya's question again, and compare their two traces (Compare, or through their agent).

**Expected:** two searches, not five; about 30 s (40 s on the first request after a restart), 30 s in
`demo-guard`; an honest reply in the main agent's own words (no research found, and what it can do instead). On the
`turn` span: `loop_guard.triggered = true`, `loop_guard.attempts = 2`, `research.searches = 2`. The guard's sentence,
"I couldn't find research for this; here's what I can do without it.", is in `run_tool`'s output; the search where it
stopped shows red (`StopAgentRun`), with the `loop_guard_triggered` event; the trace as a whole is not marked failed.
Backup: `demo-guard`.

**Agent prompt (tested):** "Compare demo-live and demo-guard: number of searches, total time, loop_guard attributes."
About 40 s (9 turns, $0.49). Returns 5 searches against 2 (the second marked as an error), 64.4 s against 29.7 s, the
research step 33.6 s against 12.7 s, `loop_guard.triggered` false against true with `loop_guard.attempts = 2`, and the
`loop_guard_triggered` event and `StopAgentRun` exception on the second search. With the members' own runs: "Compare
my last two requests (user `<name>-maya`): …".

Why one search at a time: the research agent's model is set to `parallel_tool_calls=False`. With parallel tool calls a
model can ask for five searches in one message; they run together, and a guard that stops the agent after the second
cannot cancel the three already running. Say this in one sentence.

## Requirement 5 · Know before Maya does (discussion)

No alert is set up; the room discusses. Steer towards:

- **Which signal first.** Harbor's research span (about 23 s → 37 s, 1.6 times) and searches per request (2.8 → 5.2)
  move cleanly. The whole request moves less (about 38 s → 49.5 s, 1.3 times): most of it is work the release does not
  touch.
- **The whole-request alert at 50 s never fired**, because Harbor's v4 requests averaged 49.5 s. It is true of an alert
  on the average: single v4 requests went up to 57 s. An alert on the research span above 30 s fired a few minutes into
  v4 traffic and stayed quiet on v3. Alert on the part that changed.
- **Once the guard is on, latency looks fine** while the tool is still broken. What still tells you: the count of
  requests with `loop_guard.triggered = true`, or searches with `search.pages_found = 0`.
- **Production only.** Development runs are slow on v4 too; an alert that counts them fires on every classroom and demo.

**Agent prompt (tested):** "In Netra, which requests in the past 30 days have loop_guard.triggered = true? Show
loop_guard.attempts and research.searches for each." About 35 s (14 turns, $0.47): a table of the guarded requests
(session, user, attempts 2, searches 2). For the numbers behind a threshold, reuse requirement 2's metrics prompts.

## Tickets

Two broken traces, already in the group's project. Describe the symptom only, let the room find the span that gives it
away, then confirm. For both: Netra → Traces → Past 30 days → Environment = development → Session ID → open. Answers
in more detail: `seeded-failures.md`.

**Ticket 1 · The wrong tool: `seeded-1`.** Maya asked "What is the warranty on the Flask Trail 750?" and got "Harbor's
bottles carry a two-year warranty, from what the web says." It is five years (`workspaces/harbor/facts.md`). Open, in
order:

1. `find_tool`: input "look up the warranty facts"; the output lists five tools with their descriptions.
2. `choose a tool`: metadata `tools.offered` (five names, `get_brand_facts` among them), `tools.descriptions` (one line
   each: `search_web: look up anything: products, warranties, prices, news`, `get_brand_facts: facts`) and
   `tools.picked = search_web`.
3. `run_tool`: `search_web`, web pages with no Harbor warranty.

The cause: the right tool was offered, but described only as "facts", while the wrong one named warranties. The fix:
write tool descriptions in the words a question uses, and record the tools offered and the one picked. Say what is
scripted: the `choose a tool` span stands in for the model's choice (`demo-live`'s model spans are the real version).

**Agent prompt (tested):** "Open session seeded-1 in Netra. Maya asked for the Flask Trail 750 warranty and got two
years; the real warranty is five. Which span shows why the agent did this, and which attributes prove it?" About 30 s
(8 turns, $0.47). Returns the `choose a tool` span with `tools.offered`, `tools.descriptions` ("get_brand_facts:
facts" against "search_web: … warranties …"), `tools.picked = search_web` and the arguments; and adds that the web
results never mention a warranty, so "two years" was made up: a second failure worth naming.

**Ticket 2 · The missing step: `seeded-3`.** "Remember: Maya prefers navy." The trace: one `turn` span, nothing under
it, and an empty output. Clear the Session ID filter, filter Name = `save_memory`: a root span in a trace of its own,
same second, environment development, with no session, user or brand, and status unset. The cause: the memory write
runs on a worker that starts from an empty context, so its span starts a new trace. The fix: carry the context with the
job (`opentelemetry.propagate.inject` into the job, `extract` in the worker), or link the span to the turn's.

**Agent prompt (tested):** "Open session seeded-3 in Netra. Maya said 'Remember: Maya prefers navy' but the memory write
is not in that trace. Find the memory write and explain why it is not in the trace." About 35 s (11 turns, $0.49).
Returns the `save_memory` span found by name, with `memory.note = "Maya prefers navy"`, no parent and no session, user
or brand, at the same millisecond as the turn, and the cause (context lost at the thread boundary). On `-prd` the agent
read `scripts/seeded_failures.py`, which shows how the failure was made: the answer is right, but ask the group to show
the span first.

## Production problems

**The legal team's email: what production keeps.** Two browser tabs (or Compare): Session ID = `demo-live` in one,
`demo-prod` in the other.

- The `turn` span: the request and the reply in development; "[not kept outside development]" in production.
- A `search_web` span in each: the query and "No pages found" in both. Tool inputs and results are kept.
- The `gpt-4.1-mini` spans: the messages and the model's tool call in development; hidden in production.
- Tokens, time and cost: in both.

Then `launchkit/observability.py`, `Redact` and `_before_export`: content is cleaned as each span ends, just before the
exporter. The first version cleaned as attributes were set; Netra's processors kept writing until the span ended, and
a production trace in the dry run still carried 192 content attributes. Lesson: test redaction where the data leaves.

**Agent prompt (tested):** "Compare sessions demo-live and demo-prod in Netra: what does production hide, and what does
it still keep?" About 55 s (13 turns, $0.62). Hidden: the `turn` input and output, the agent spans' input and output,
every model span's prompts and completions. Kept: the same spans, tokens, cost, latency, models, `finish_reason`, the
ids and versions, and every tool's input and output. The agent also points out that tool arguments still carry the
request's words (the research brief restates Maya's question): a good question for the legal team's email.

**Replaying a trace (2-minute discussion).** How much of a trace do you need to replay it as a test? `demo-live` keeps
the prompts and replies, so it can be replayed exactly; `demo-prod` cannot. That is the price of the redaction.

**Cost: counted once, on the lowest span.** Session ID = `8fa146f2` → the first `gpt-4.1-mini` span: $0, no tokens.
Its `openai.chat` child: about 1,400 prompt tokens, about 20 completion tokens, about $0.0006. The trace total, about
12,400 tokens and $0.004, is the sum of the `openai.chat` spans. Netra → Analytics, model usage: the request count for
gpt-4.1-mini is double the real calls (the `gpt-4.1-mini` span and its `openai.chat` child count as two); the cost is
not doubled. The load keeps the tokens and Netra prices them again (a loaded `8fa146f2` costs the same $0.00402).

## Quiz and wrap-up

Five questions, presenter-led, from the deck: traces against logs, the metric label, the quiet alert, the wrong tool,
the redaction test. Then back to Maya, and the round: one thing each person will trace in a service they own.

## Numbers you can quote

Maya's request, one request at a time, gpt-4.1-mini through the proxy, five seconds a search:

| | Searches | Whole request | Research span |
| --- | --- | --- | --- |
| v3 | 1 or 2 | 30–44 s (median 40) | 11–25 s (median 15) |
| v4, no guard | 5 | 53–57 s (median 54); `demo-live` 64 s with the warm-up | 37–38 s |
| v4, `LOOP_GUARD=2` | 2 | 28–33 s (median 30); `demo-guard` 30 s | about 13 s |

In the recorded traffic (three brands at once): Harbor's research span about 23 s, then about 37 (1.6 times); its whole
request about 38 s, then 49.5 (1.3 times). A request costs about $0.003 to $0.010; cost is not part of the story.

## If something goes wrong

| What happens | What to do |
| --- | --- |
| The dashboards show no jump | Check the filters (keys typed exactly) and the time range (Past 30 days). |
| A session id finds nothing | Widen the time range; check the Environment filter (`demo-prod` and the traffic are production, the rest development). Still nothing: the project was not loaded, or traces outlived Netra's retention: tell the course owner. |
| `demo-live`, `demo-prod` or `demo-maya` finds two copies (Groups 6 and 9) | Their leads loaded the earlier recording before the final load: the older copies ask about Owala. Open the Stanley one (the newer). |
| A participant's Harbor search finds pages | `AGENT_VERSION=v3` in their `.env`. |
| A participant's request does not research at all | Their question is not word for word. |
| A participant cannot find their own request | Requirement 1 is not done yet (no ids before it), or they did not restart `uv run launchkit ui` after the change. |
| The proxy is slow or down | Opening: `demo-live`. Requirement 4: `demo-guard`. The checks run offline: `uv run launchkit check obs`. |
| Claude Code says it cannot see the spans, or shows only a preview | It was refused permission to read the saved tool result. Ask again and allow it. |
| An agent's question fails with "Time range must be at most 30 days" | It asked for "last month". Say "past 30 days". |
| The MCP server is not connected for someone | Pair them with a neighbour from the same group; the README has both setups. |
| A member's agent finds no traces, or another group's | Their MCP server uses a different key from their `.env`. Add it again with the group's key. |
