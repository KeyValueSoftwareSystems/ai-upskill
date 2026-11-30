# Session 6 · Facilitator guide

About 110 minutes, in the deck's six parts (`slides.html`, next to this guide): the problem (10 minutes), read a trace
(20), the hands-on (25), three tickets (15), a week after go-live (20: Monday, Wednesday, Friday), the quiz (10) and
wrap-up (10). Participants write no code. This branch (`-solutions`) is `-prd` with `LOOP_GUARD=2` switched on and
these notes.

**Find every trace by its session id, never its trace id.** Replay gives every trace a new id in every project; the
session ids below are the same everywhere. In Netra: Traces, set the time range (below), then filter Session ID.

| Session id | What it is | Environment | Used in |
| --- | --- | --- | --- |
| `demo-live` | Maya's Owala request on v4: five empty searches, 54 s | development | part 1 (backup), part 2 (the decision span), part 5 (Monday) |
| `demo-prod` | the same request, in production: 49 s | production | part 5 (Monday) |
| `demo-maya` | Maya: the Owala request, three headlines, a shorter one the next day | development | part 2 (sessions) |
| `8fa146f2` | Ember (Li), before the release: one search that finds a page, about 30 s, $0.004. Backup: `be77cce7` | production | part 2, part 5 (Wednesday) |
| `0570f376` | Harbor (Maya), Owala on v4: five empty searches, about 50 s. Backup: `122e4e01` | production | hands-on step 2, part 4 |
| `seeded-2`, `seeded-1`, `seeded-3` | part 4's tickets 1, 2 and 3, in that order (`seeded-failures.md`) | development | part 4 |

**Time range.** The replay ends at the moment it is sent, 30 to 60 minutes before the session, and holds about 30
minutes of traffic. Set Traces to the last 6 hours. For `demo-maya` in the Sessions view, the last 2 days: its third
message is a day before the other two.

## The story in one paragraph

Agent v4 shipped this morning: the replayed traffic puts the release about half an hour before the session. One line
in it makes research skip the brand's own pages:
`found = [text for text in found if own_site not in text]` in `launchkit/tools/search_web.py`. Ember and Alder have an
`own_site` in `rules.yaml`. Harbor's workspace is older and has none, so its `own_site` is `""`, and in Python `"" in
text` is true for every page: every Harbor search comes back "No pages found … Try different words." The research
agent's instruction, unchanged and sensible, says to try at least five different searches before reporting nothing, so
every Harbor competitor question now makes five searches, takes longer, and ends with an honest "there is no public
information". Nothing is red. The guard stops the loop after two and says so; the real fix is reverting the line.

## Before the day: the topic lead's checklist

Each topic lead prepares their own group's project. Nothing is run centrally; nothing needs a keys file.

**Once, after the handover:**

1. **This branch** (`session-06-observability-solutions`): it has the scripts, this guide, the deck (`slides.html`) and
   the recordings (`recordings/`, next to this guide).
2. **The group's API key.** In Netra, open your group's project → Settings → Project → API keys → **Create Secret
   Key**, named after the group. Copy it at once: Netra shows it only once. Send it to each member by direct message,
   with the endpoint `https://api.demo.getnetra.ai/telemetry`, the branch `session-06-observability-prd` and the
   pre-read. One key per group; if it leaks, delete it, create a new one and send it again.
3. **`.env`:** the key as `NETRA_API_KEY`, `NETRA_OTLP_ENDPOINT=https://api.demo.getnetra.ai/telemetry`,
   `LAUNCHKIT_PARTICIPANT` = your name, `LAUNCHKIT_SEARCH=saved`, `LAUNCHKIT_SEARCH_DELAY=5`. **Your own group's key**: every script below sends to
   whichever project that key opens, and prints the key's last four characters so you can check.
4. **The Netra MCP server** (`https://api.demo.getnetra.ai/mcp`) in Claude Code or Cursor, with the same key (README,
   Session 6). Then
   `uv run python -m launchkit.check_setup --netra`: the key, the endpoint, a span reaching the project, the MCP server.
5. **The dashboard** (no model calls; safe to run again):

   ```
   uv run python scripts/dashboards.py
   ```

   It makes "Harbor since the release (Session 6)" with six widgets and their groupings. Netra's MCP server drops a
   widget's data filters, so **you add the filters in the UI** (below, "The lead's filters"). Without them the widgets
   count every brand and the members' own development runs.
6. **The alert form:** Alerts → create a rule. Check your role can open it (part 5 shows it, nothing saved). Close
   without saving.
7. **Practise:** run the replay below, then walk the session with this guide. Replay as often as you like while
   practising, except in the 2 days before a session (see "Old copies").

**30 to 60 minutes before each session** (the mock and the real one), one command, no model calls, about a minute:

```
uv run python scripts/replay.py --session
```

It sends the three recordings to your project as if LaunchKit had just made them: half an hour of Harbor, Ember and
Alder with the v4 release halfway, the demo traces (`demo-live`, `demo-prod`, `demo-maya`) and part 4's three tickets.
New trace ids, the same session ids, times moved to end now. Then open Traces, last 6 hours, and find `8fa146f2` and
`demo-live`. Optional: ask your coding agent "list the five most recent traces in production", to check the MCP sees
them too.

**Old copies.** A replay adds; it never removes. Earlier copies slide back in time: the 6-hour views never see them.
The Sessions view looks back 2 days, so a replay made in the 2 days before a session shows `demo-maya` twice (six
traces, not three). Replay once, on the morning, and nothing on the two days before.

**The recordings**, for reference: made once on the real model and kept in `recordings/`. Record again only if the code
changes (the lead does not need to):

```
uv run python scripts/traffic.py --minutes 30 --release-at 0.5 --record data/traffic-spans.jsonl   # about $0.40–0.80
uv run python scripts/demo_traces.py                                                               # about $0.03
uv run python scripts/seeded_failures.py --console --record data/seeded-spans.jsonl               # scripted, free
```

Then copy the three files from `data/` into `docs/session-6/recordings/`.

### The lead's filters

Dashboards → "Harbor since the release (Session 6)" → on each widget, edit → add the filters → save. Every widget:
**Environment = production** first. Each widget's description repeats its list.

| Widget | Filters, after Environment = production | Grouped by |
| --- | --- | --- |
| Harbor: searches per request, v3 | metadata `netra.tenant_id` = harbor; metadata `agent_version` = v3 | `research.searches` |
| Harbor: searches per request, v4 | metadata `netra.tenant_id` = harbor; metadata `agent_version` = v4 | `research.searches` |
| Research latency by brand | metadata `netra.agent.name` = research; metadata `netra.span.type` = AGENT | brand (tenant) |
| Harbor research latency, v3 vs v4 | metadata `netra.tenant_id` = harbor; `netra.agent.name` = research; `netra.span.type` = AGENT | `agent_version` |
| Harbor research latency over time | metadata `netra.tenant_id` = harbor; `netra.agent.name` = research; `netra.span.type` = AGENT | time |
| Turn latency by brand | none besides the environment | brand (tenant) |

Saving a widget in the UI can drop its grouping: if a bar chart shows one bar, set Group by again (the table's last
column) and save. Set the dashboard's time range to the last 6 hours on the day. The research filters match two spans
per turn, the `research` span and the agent run inside it, which last the same time; the averages are not affected.

What the dashboard shows from the recording (the release is halfway):

| | Before (v3) | After (v4) |
| --- | --- | --- |
| Harbor searches per request | 1 to 5, mostly 3 | 5 every time (a few 6) |
| Harbor research span | about 23 s | about 37 s |
| Harbor whole turn | about 37 s | about 50 s |
| Research span, all of the window | Harbor about 30 s, Ember about 20 s, Alder about 12 s | |

Ember's average carries one slow request before the release (Priya, 144 s, a model timeout); without it, Ember sits near
15 s. Neither Ember nor Alder jumps at the release.

## Part 1 · The problem (10 minutes)

**P1a, live: Maya asks.** Your `.env`: your group's key, `LAUNCHKIT_SEARCH=saved`, `LAUNCHKIT_SEARCH_DELAY=5`, and
**`LOOP_GUARD=0`**: on this branch the guard is on unless `.env` says 0, and a guarded run stops after two searches.
`uv run launchkit ui` (`--port 8001` if 8000 is taken). **Before the session, send one request to warm it up**: the
first request after starting the page loads the search model and takes about 15 seconds longer. Then sign in as Maya
at Harbor, New conversation, and send, word for word:

> What is Owala doing for its bottle launch this season? I want their message, channels and what to avoid copying.

While it runs (about a minute), ask the room what they expect back.

**P1b: the 200.** Point at the reply and the side panel's "took N s": 50 to 70 seconds, depending on how busy the model
proxy is (the five searches are always 25 s; each model call takes 1 to 5 s). Quote the number on screen, not the
deck's 54. For the 200: open DevTools → Network before sending; the row `events?after=…` (type eventsource) shows
status 200 and a time a few seconds longer than the turn.
The `POST /run` row also says 200, at once: it only starts the turn. Leave the question open; the hands-on answers it.

**Backup, if the proxy is slow or down:** Netra → Traces → last 6 hours → Session ID = `demo-live` → open it. The
`turn` span carries the request and the reply; its latency is the 54 seconds.

## Part 2 · Read a trace (20 minutes)

**P2a, live: a healthy request.** Netra → Traces → last 6 hours → Environment = production → Session ID = `8fa146f2`
(backup `be77cce7`). Walk the tree top to bottom:

- `turn` (about 30 s): the request; its input and output read "[not kept outside development]": production.
- `agno.agent.run.unknown`: the main agent's run.
- `gpt-4.1-mini` with `openai.chat` inside: the model call that plans. Open `openai.chat`: tokens and cost are here.
  Its parent `gpt-4.1-mini` shows $0: the cost is counted once, on the lowest span (part 5 comes back to this).
- `find_tool`, `run_skill`, `run_tool`: the three doors. `run_tool`'s input is `research_many`.
- `research` (about 10 s), and inside it its own agent run, one `search_web` (5 s, output: the Kiln Roasters page),
  `save_brief`.
- the reply's model call, then `gpt-5-nano`: the memory step after the reply.

Trace totals: about 12,400 tokens, $0.004. The span names are LaunchKit's (find_tool, run_skill, research, search_web),
not the drawing's: say so.

**P2c, live: sessions.** Netra → Traces → Sessions → last 2 days → `demo-maya`: one session, three traces, the third a
day before the other two (the replay moves it). Then back to Traces: filter by brand (tenant) = harbor, then by user =
maya.

**P2e: `launchkit/observability.py` (about 5 minutes, on screen).** Top to bottom; stop on three lines:

- `instruments={AGNO, OPENAI, THREADING}`: OPENAI because the code calls the OpenAI library; the LiteLLM proxy is only
  the address, and instrumenting LiteLLM would see nothing. THREADING carries the turn into the research agents'
  threads. An explicit list replaces Netra's defaults.
- `turn()`: one span per turn; the session, user and brand come from the signed-in request (`Netra.set_session_id`,
  `set_user_id`, `set_tenant_id`), never from the model; the prompt and agent versions travel as baggage and `Stamp`
  puts them on every span.
- `Redact` and `_before_export`: content is cleaned as each span ends, just before the exporter. The first version
  cleaned as attributes were set; Netra's processors kept writing until the span ended, and a production trace in the
  dry run still carried 192 content attributes. Its own check passed because it tested the processor alone; the check
  now runs a production turn through Netra's real pipeline. Lesson: test redaction where the data leaves.
- `record_turn`: `research.searches`, `loop_guard.triggered` and `loop_guard.attempts` on the turn's span: the numbers
  the hands-on reads.

**P2f, live: record the decision.** Netra → Traces → last 6 hours → Session ID = `demo-live` → open → the first
`gpt-4.1-mini` span under the agent run, then its `openai.chat` child:

- `gen_ai.request.tools`: the tools offered, `find_tool`, `run_skill` and `run_tool`, each with its description and
  parameters.
- `gen_ai.completion.0.content`: the choice, `{"name": "find_tool", "arguments": "{\"query\": \"Owala bottle launch…\"}"}`,
  with `gen_ai.completion.1.finish_reason = tool_calls`. The parent `gpt-4.1-mini` span's output shows the same as a
  `tool_calls` list.
- Reasoning: none. gpt-4.1-mini returns no reasoning (`llm.usage.reasoning_tokens = 0`), so the why is read from the
  options and the choice.

In production (`demo-prod`, the same span): the tools offered, `finish_reason`, tokens and cost are still there; the
choice reads "[not kept outside development]". The next span, `find_tool`, still shows the tool's name and its input.

## Part 3 · The hands-on (25 minutes)

The topic lead has the group project's dashboards and shares their screen. Members have the project's key only: they
send from the chat page and read traces through their coding agent with the Netra MCP server. Each step's question is
on the card (`docs/obs-1.md`).

| Min | Step | Topic lead (screen shared) | Members (their agent) | What they should see |
| --- | --- | --- | --- | --- |
| 0–5 | 1 · Dashboards | Dashboards → "Harbor since the release (Session 6)", last 6 hours. Searches per request (v3, then v4), then research latency by brand, then Harbor's research v3 against v4. | Optional: ask for Harbor's searches on v3 against v4. | Harbor: 1–5 searches, then 5 every time; research about 23 s, then 37. Ember and Alder do not jump. |
| 5–10 | 2 · One trace + MCP | Traces → Session ID = `0570f376` (backup `122e4e01`) → open. Five `search_web` spans, each output "No pages found … Try different words", then `save_brief` and an honest reply. Nothing red. | "Why is Harbor slow since the v4 release?", then where the empty searches come from in the repo. | The `own_site` line in `launchkit/tools/search_web.py`. |
| 10–14 | 3 · Their trace | Help anyone whose agent cannot find their trace. | Send Maya's request; ask for their latest trace by name. | Development: prompts visible. Five searches, 50 to 70 s. |
| 14–20 | 4 · The guard | Show `launchkit/guardrails/loop_guard.py` (about 40 lines). Mention the real fix, and why one search at a time (below). | Set `LOOP_GUARD=2`, restart, resend; ask the agent to compare their two traces. | Two searches, about 30 s (40 s on the first request after a restart). The reply is the main agent's own words: no research found, and what it can do instead. The guard's sentence, "I couldn't find research for this; here's what I can do without it.", is in `run_tool`'s output. The search where it stopped shows red: the guard stops the agent with an error (`StopAgentRun`); the trace as a whole is not marked as failed. |
| 20–25 | 5 · Alert on what? | Traces → last 6 hours → Environment = development → filter metadata `loop_guard.triggered` = `true`: the members' guarded turns. Then run the discussion; no alert is set up. | Ask for their traces with `loop_guard.triggered = true`. | `loop_guard.attempts = 2` on the turn span; the `loop_guard_triggered` event on the `search_web` span where it stopped. |

**Before the session, check every member's agent can see the project.** A member without the MCP server sees nothing
of their own from step 2 on: pair them with a neighbour from the same group. `check_setup --netra` fails until Claude
Code or Cursor has the server on the project's address.

### Step 2: from the trace to the line

`READY-MADE.md` on `-prd` does not explain the bug, on purpose: in the dry run, a participant's agent quoted the first
version of it as the answer. Keep the explanation in these notes only.

Claude Code or Cursor, with the Netra MCP server **and this repo open in the same window**, can go all the way: from
the traces (every Harbor `search_web` on v4 answers "No pages found", Ember's don't) to `launchkit/tools/search_web.py`,
the `own_site` line, and Harbor's `rules.yaml` with no `own_site`. If nobody's agent gets there, prompt it: "The search
is the same code for every brand. What does it read that is different per brand?" Then show the line yourself. Do not
fix it: the session is about seeing and stopping.

### Step 4: why one search at a time

The research agent's model is set to `parallel_tool_calls=False`. With parallel tool calls a model can ask for five
searches in one message; they run together, and a guard that stops the agent after the second cannot cancel the three
already running. In the measurement before this was set, one guarded run made five searches with the guard firing four
times. Say this in one sentence when you show the guard.

The real fix: revert the line, or make it `if own_site and own_site in text`. Mention it; there is no branch for it.

### Step 5: the discussion, and the answers to steer towards

No alert is set up or shown in the hands-on; the room discusses. The questions are in `TICKETS.md`, step 5.

- **Which signal first.** Searches per request (1–5, then 5) and the research span's latency (about 23 s, then 37) move
  cleanly. The turn's latency moves less (about 37 s to 50 s).
- **The turn alert would have failed.** In the dry run, an alert on Harbor's turn latency above 50 seconds never fired:
  Harbor's v4 turns averaged 45 to 49 seconds. Most of a turn is work the release does not touch, so the change is
  diluted. An alert on the research span above 30 seconds fired about four and a half minutes into v4 traffic and stayed
  quiet on v3. Alert on the part that changed.
- **Once the guard is on, latency looks fine.** The guard cuts the loop short, so a latency alert goes quiet while the
  tool is still broken. What still tells you: the count of turns with `loop_guard.triggered = true`.
- **Production only.** Participants' development runs are slow on v4 too. An alert that counts them fires on every
  classroom, test and demo.

## Part 4 · Three tickets (15 minutes)

Three broken traces, already in the group's project (`replay.py --session` puts them there). On the lead's
screen, about 3 minutes each: describe the symptom only, let the room find the span that gives it away, then confirm.
Answers: `seeded-failures.md`. **The session ids are the script's numbers, not the ticket numbers.**

For every ticket: Netra → Traces → last 6 hours → Environment = development → Session ID as below → open the trace.

**G3 · Ticket 1 · The quiet error: `seeded-2`.** Before any method slide; let the room try for about 3 minutes. If
they stall: read what the tool returned, not only its status. Symptom: "Anything new from Breeze's competitors
this week?" got "Nothing new from Breeze this week", and nothing is red. Open the `run_tool` span: input `search_web`,
output `"status": "success"` with the result "Search quota exceeded for this month…". Every span green.

**G0, G2: the method, then the traps**, named as what the room just did. G2's middle box (an error flag misses
failures that never raise) is ticket 1.

**G4 · Tickets 2 and 3**, about 3 minutes each, symptom only. For one of them, ask your own coding agent through the
Netra MCP, live on screen: "Open the trace for session seeded-1 and tell me how the tool was chosen." It works on any
trace, not only Harbor's.

**Ticket 2 · The wrong tool: `seeded-1`.** Symptom: the Flask Trail 750's warranty came back as two years, "from what
the web says"; it is five. Open, in order:

1. `find_tool`: input "look up the warranty facts"; the output lists five tools with their descriptions.
2. `choose a tool`: metadata `tools.offered` (five names, `get_brand_facts` among them), `tools.descriptions` (one line
   each: `search_web: look up anything: products, warranties, prices, news`, `get_brand_facts: facts`) and
   `tools.picked = search_web`. The output has the arguments.
3. `run_tool`: `search_web`, web pages with no Harbor warranty.

Let the room say it: the right tool was offered and described as "facts"; the wrong one named warranties. Then say
what is scripted: the `choose a tool` span stands in for the model's choice (part 2's `demo-live` span is the real one).

**Ticket 3 · The missing step: `seeded-3`.** Symptom: "Remember: Maya prefers navy", and the memory write is not in
the trace: one `turn` span, nothing under it. Clear the Session ID filter, filter Name = `save_memory`: a root span in a
trace of its own, with no session, user or brand.

## Part 5 · A week after go-live (20 minutes)

Harbor's fix shipped. Three days, three decisions: Monday what we keep (D1, D2), Wednesday what it costs
(D3), Friday what wakes someone up (D4, D5). Each day opens with something live in the group's project, then a
question to the room.

### Monday (D1): the same request in development and in production

Two browser tabs, side by side. In each: Netra → Traces → last 6 hours → Session ID = `demo-live` in one, `demo-prod`
in the other → open the trace.

- The `turn` span: the request and the reply in development; "[not kept outside development]" in production.
- A `search_web` span in each: the query and "No pages found" in both. Tool inputs and results are kept.
- The first `openai.chat` span in each: the tools offered (`gen_ai.request.tools`) in both; the choice
  (`gen_ai.completion.0.content`) only in development.
- Tokens, time and cost: in both.

Then the redaction slide: `launchkit/observability.py`, `Redact` and `_before_export` (the leak story is in part 2's
notes).

### Wednesday (D3): what it costs

1. Netra → Traces → last 6 hours → Environment = production → Session ID = `8fa146f2` → open the trace (any trace
   works; this one is short).
2. Click the first `gpt-4.1-mini` span under `agno.agent.run.unknown`: its cost reads $0, and its token fields are
   empty.
3. Click the `openai.chat` span inside it: about 1,400 prompt tokens, about 20 completion tokens, and a cost of
   about $0.0006. This is where Netra puts the cost: the lowest span. The parent's $0 is what stops it counting twice.
4. Back on the trace: the total, about 12,400 tokens and $0.004, is the sum of the `openai.chat` spans.
5. Netra → Analytics, the same time range: the model usage panel, cost by model. Expected from the recording:
   gpt-4.1-mini about $0.45, gpt-5-nano about $0.06, about $0.52 in all. Its request count for gpt-4.1-mini (about
   2,000) is double the real calls: Netra counts the `gpt-4.1-mini` span and its `openai.chat` child as two requests.
   The cost is not doubled. That is the slide's double-counting point, live.
6. Cost by brand: Analytics' tenants-by-cost panel if it shows in the project, otherwise Dashboards → New widget
   (scope Traces, measure Total Cost, Total Count, group by tenant, filter Environment = production), shown and not
   saved. Expected: Harbor about $0.25, Alder about $0.16, Ember about $0.10. Harbor costs the most with fewer requests
   than Alder (53 against 56): nearly all its questions go to research, which means more model calls.

The figures are the recording's, the same in every project: replay keeps the tokens and Netra prices them again
(checked: a replayed `8fa146f2` costs the same $0.00402). Members' own development runs add to the totals if the
Environment filter is left off.

### Friday (D5): the numbers behind today

D4 (2 a.m., another tool loops) is a story slide: no live moment. D5, live:


- Dashboards → "Harbor since the release (Session 6)": Research latency by brand, then the two searches-per-request
  widgets.
- Traces → last 6 hours → Environment = development → metadata `loop_guard.triggered` = `true`: the members' guarded
  turns from hands-on step 4.
- Alerts → create a rule: show the form (the metric, a filter on the research span, the threshold, the window, the
  contact point) and close it **without saving**. Group projects have no contact point; nothing fires.

The last discussion (how much of a trace you need to replay it as a test) links back to Monday: `demo-prod` has no
prompt or reply, so it cannot be replayed exactly; `demo-live` can.

## Part 6 · Quiz and wrap-up (20 minutes)

Eight questions, presenter-led, from the deck. Then "Back to Maya" and the round: one thing each person will trace in a
service they own.

## Numbers you can quote

Maya's request, one turn at a time, gpt-4.1-mini through the proxy, five seconds a search:

| | Searches | Turn | Research span |
| --- | --- | --- | --- |
| v3 | 1 or 2 | 30–44 s (median 40) | 11–25 s (median 15) |
| v4, no guard | 5 (5 of 5) | 53–57 s (median 54) | 37–38 s |
| v4, `LOOP_GUARD=2` | 2 (5 of 5, guard recorded 5 of 5) | 28–33 s (median 30) | about 13 s |

In the recorded traffic (three brands at once): Harbor's research span about 23 s, then about 37 (1.6 times); its whole
turn about 37 s, then about 50 (1.35 times). A turn costs about $0.003 to $0.010; cost is not part of the story.

## If something goes wrong

| What happens | What to do |
| --- | --- |
| The dashboards show no jump | Check the filters (Environment = production first) and the time range: the replay is 30 minutes, ending when it was sent. Fall back on `0570f376` next to a Harbor v3 trace. |
| A session id finds nothing | Widen the time range. Then check `replay.py --session` printed "sent", and that the key it names (last four characters) is your group's. |
| A participant's Harbor search finds pages | `AGENT_VERSION=v3` in their `.env`. |
| A participant's turn does not research at all | Their request is not word for word. The short "What is Owala doing…?" alone skipped research a third of the time in testing. |
| The proxy is slow or down | Part 1: `demo-live`. Hands-on: skip step 3 and compare against `demo-live`; the guard's check runs offline: `uv run launchkit check obs`. |
| The MCP server is not connected for someone | Pair them with a neighbour from the same group; the README has both setups. |
| A member's agent finds no traces, or another group's | Their MCP server uses a different key from their `.env`. Add it again with the group's key. |
