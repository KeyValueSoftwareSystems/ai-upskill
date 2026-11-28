# Session 6 · Facilitator guide

One problem, a retry loop, about 28 minutes, then the group exercise. Participants write no code. This branch
(`-solutions`) is `-prd` with `LOOP_GUARD=2` switched on and these notes.

## The story in one paragraph

Agent v4 shipped yesterday. One line in it makes research skip the brand's own pages:
`found = [text for text in found if own_site not in text]` in `launchkit/tools/search_web.py`. Ember and Alder have an
`own_site` in `rules.yaml`. Harbor's workspace is older and has none, so its `own_site` is `""`, and in Python `"" in
text` is true for every page: every Harbor search comes back "No pages found … Try different words." The research
agent's instruction, unchanged and sensible, says to try at least five different searches before reporting nothing, so
every Harbor competitor question now makes five searches, takes longer, and ends with an honest "there is no public
information". Nothing is red. The guard stops the loop after two and says so; the real fix is reverting the line.

## Before the day

1. **Netra project.** One project for the session. Share `NETRA_API_KEY` and `NETRA_OTLP_ENDPOINT` with participants
   (US: `https://api.getnetra.ai/telemetry`, EU: `https://api.eu.getnetra.ai/telemetry`). Never in the repo.
2. **Proxy key.** One shared session key, $30 to $40 budget, at least 600 requests and 1M tokens a minute. A turn is
   6 to 12 model calls, and 30 people pressing send together is about 300 calls in a minute.
3. **Dry run, on the session project, the day before:**
   - `uv run python -m launchkit.check_setup --netra`: every line ok.
   - `uv run python scripts/traffic.py --minutes 20` and check the dashboards show the jump (`alerts.md`).
   - `uv run python scripts/traffic.py --harbor-v4-live 30` and **check "Harbor research latency (Session 6)" fires**,
     and stayed quiet through the v3 part of the traffic. If v3's research span runs close to 30 seconds on the day's
     proxy, move the threshold, and the numbers in `TICKETS.md`, before the session.
   - Switch both alerts' contact point from the lead's test email to the session channel.
   - `uv run python scripts/seeded_failures.py` once: the three seeded traces, found with `session_id` contains `seeded`.
   - Ask the MCP question from `docs/obs-1.md` yourself, in Claude Code and in Cursor.
4. **On the morning:** start `uv run python scripts/traffic.py` (an hour, release at 30 minutes) at least an hour
   before the session, so the dashboards have both sides of the release. Keep that terminal open.

## The 28 minutes

| Min | Step | What you do | What they should see |
| --- | --- | --- | --- |
| 0–5 | 1 · What is set up | Walk `launchkit/observability.py` top to bottom: the instruments (OPENAI sees the proxy calls, LITELLM would see nothing; THREADING carries the turn into the research agents), ids from the request, the versions, `Redact`. | Why each line is there. |
| 5–10 | 2 · Dashboards | Have everyone filter `environment = production` first. Show searches per request and research-span latency by brand, before and after the release. | Harbor: mostly 1–3 searches, then 5 every time; research span ~22 s, then ~36 s. Ember and Alder flat near 12 s. |
| 10–15 | 3 · Trace + MCP | Open a Harbor v4 production trace. Then the MCP question. | Five empty searches; an honest answer; nothing red. |
| 15–19 | 4 · Their trace | They send Maya's request and find their own trace. | Development: prompts visible. Five searches, ~54 s. |
| 19–24 | 5 · The guard | Show `launchkit/guardrails/loop_guard.py` (on screen, about 15 lines). They set `LOOP_GUARD=2`, restart, resend. | Two searches, ~30 s, "I couldn't find research for this; here's what I can do without it." |
| 24–28 | 6 · Alerts | Show the guard's attributes in the trace list, then the two alerts. Ask why the first watches the research span, not the turn. | `loop_guard.triggered`, `research.searches` as a column; the research-latency alert firing; the guard alert. |

### Step 3: from the trace to the line

Claude Code or Cursor, with the Netra MCP server **and this repo open in the same window**, can go all the way: from
the traces (every Harbor `search_web` on v4 answers "No pages found", Ember's don't) to `launchkit/tools/search_web.py`,
the `own_site` line, and Harbor's `rules.yaml` with no `own_site`. If nobody's agent gets there, prompt it: "The search
is the same code for every brand. What does it read that is different per brand?" Then show the line yourself. Do not
fix it: the session is about seeing and stopping, and the presenter mentions the revert as the real fix.

### Step 5: why one search at a time

The research agent's model is set to `parallel_tool_calls=False`. With parallel tool calls a model can ask for five
searches in one message; they run together, and a guard that stops the agent after the second cannot cancel the three
already running. In the measurement before this was set, one guarded run made five searches with the guard firing four
times. Say this in one sentence when you show the guard.

### Step 6: what the alerts count

Both alerts count production traffic only: the traffic generator's. Participants' runs are development, and their
requests on v4 are slow too; filtered out, they cannot fire it or hide it. Re-run Harbor's v4 traffic for the alert at a
quiet moment, while people are reading or writing decisions, so the shared proxy is not also serving 30 participants:

```
uv run python scripts/traffic.py --harbor-v4-live 30
```

Start it at the beginning of step 5, so the alert fires during step 6. The research alert is evaluated every minute
over 10 minutes. The guard alert is evaluated every 15 minutes (Netra's shortest for a count) and is there to be read,
not to fire.

**The teaching point: the alert that did not work.** The first alert was on Harbor's turn latency, above 50 seconds,
from the one-at-a-time numbers. It never fired: with three brands' traffic at once Harbor's v4 turns averaged 45 to 49
seconds, and even a Harbor-only burst at 50 to 54 seconds left the 10-minute average at 49. Most of a turn is work the
release does not touch, so the change was diluted in the total. Ask the room why before you show them. The answer is
the research alert's filters: alert on the part that changed. `alerts.md` has the numbers.

### Step 1: why redaction runs as each span ends (a teaching point)

`Redact` cleans a span as it ends, just before Netra sends it. The first version cleaned attributes as they were set,
from the moment a span started, and its own check passed: it tested the processor on its own. In the first dry run on
the session project it leaked. Every production trace carried the prompts, the replies, the search queries and the
agents' inputs and outputs, 192 content attributes on one trace; only a few attributes were hidden. Netra's own
processors write those attributes their own way, some only when the span ends, so they never went through the
processor. The fix moved the cleaning to the last step before export, and the check now runs a production turn through
Netra's real pipeline and reads what the exporter would send. Two lessons: test redaction where the data leaves, not
where you think it is written; and look at a real production trace before you trust a setting.

## The real fix

Revert the line, or make it `if own_site and own_site in text`. Mention it; there is no branch for it. Then ask the
room the step 5 decision: the guard would have caught this, and the next tool break, without anyone knowing which line.

## Numbers you can quote

Measured on gpt-4.1-mini through the proxy, one turn at a time, five seconds a search, Maya's request:

| | Searches | Turn | Research span |
| --- | --- | --- | --- |
| v3 | 1 or 2 | 30–44 s (median 40) | 11–25 s (median 15) |
| v4, no guard | 5 (5 of 5) | 53–57 s (median 54) | 37–38 s |
| v4, `LOOP_GUARD=2` | 2 (5 of 5, guard recorded 5 of 5) | 28–33 s (median 30) | ~13 s |

A turn costs about $0.008 to $0.010; cost is not part of the story (v4 is slightly cheaper: no pages to read).

## If something goes wrong

| What happens | What to do |
| --- | --- |
| The dashboards show no jump | Check the filter is production, and that `traffic.py` ran past the release point. Fall back on one Harbor v3 trace next to one v4 trace. |
| The research alert does not fire | It needs about six minutes of v4 research spans in its 10-minute window. Check the live run is Harbor v4 and production, and the contact point. |
| A participant's Harbor search finds pages | `AGENT_VERSION=v3` in their `.env`. |
| A participant's turn does not research at all | Their request is not word for word. The short "What is Owala doing…?" alone skipped research a third of the time in testing. |
| The proxy is slow or down | The checks and the guard work offline: `uv run launchkit check obs`. The traces from the morning's traffic are still in Netra. |
| The MCP server is not connected for someone | Pair them with a neighbour; the README has both setups. |
