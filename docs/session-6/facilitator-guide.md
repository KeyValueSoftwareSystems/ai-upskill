# Session 6 · Facilitator guide

One problem, a retry loop, about 28 minutes, then the group exercise. Participants write no code. This branch
(`-solutions`) is `-prd` with `LOOP_GUARD=2` switched on and these notes.

## The story in one paragraph

Agent v4 shipped this morning: the replayed traffic puts the release about half an hour before the session. One line
in it makes research skip the brand's own pages:
`found = [text for text in found if own_site not in text]` in `launchkit/tools/search_web.py`. Ember and Alder have an
`own_site` in `rules.yaml`. Harbor's workspace is older and has none, so its `own_site` is `""`, and in Python `"" in
text` is true for every page: every Harbor search comes back "No pages found … Try different words." The research
agent's instruction, unchanged and sensible, says to try at least five different searches before reporting nothing, so
every Harbor competitor question now makes five searches, takes longer, and ends with an honest "there is no public
information". Nothing is red. The guard stops the loop after two and says so; the real fix is reverting the line.

## Before the day

1. **Netra projects.** One project per group, eleven in all, on one Netra host. Each group's members get that project's
   `NETRA_API_KEY`; the endpoint is the same for everyone (`NETRA_OTLP_ENDPOINT`). Never in the repo. Only the topic
   lead has dashboard access; members see their traces through the Netra MCP server, which takes the same key.
2. **The keys file.** `data/netra-projects.csv`, git-ignored, one line per group:

   ```
   # name,api_key
   group-01,<that project's key>
   group-02,<...>
   ```

3. **Proxy budget.** Participants use their own LiteLLM keys for their own turns. The lead's key pays only for one
   traffic recording, about $0.40 to $0.80 for 30 minutes, and a dry run. A session key with its own small budget ($5)
   keeps this off anyone's personal quota.
4. **Record once, the day before** (the lead's terminal, VPN on, `.env` pointing at any one project):

   ```
   uv run python scripts/traffic.py --minutes 30 --release-at 0.5 --record data/traffic-spans.jsonl
   uv run python scripts/seeded_failures.py --console --record data/seeded-spans.jsonl      # scripted, free
   ```

   Check the recording project's dashboards show the jump (`alerts.md`, top half). The recording is already redacted.
5. **Dry run on one project:** `uv run python -m launchkit.check_setup --netra`, and the MCP question from
   `docs/obs-1.md` in Claude Code and in Cursor.
6. **On the morning, into all eleven projects** (no model calls, about a minute):

   ```
   uv run python scripts/replay.py data/traffic-spans.jsonl --projects data/netra-projects.csv
   uv run python scripts/replay.py data/seeded-spans.jsonl --projects data/netra-projects.csv
   ```

   Every project gets the same 30 minutes of Harbor, Ember and Alder, ending now, with the release halfway, and the
   three seeded traces. A key that fails is listed as FAILED; the others still go. Replay again any time: new ids each
   time, so it adds traffic, it never overwrites.

## The 28 minutes

The topic lead has the group project's dashboards and shares their screen. Members have the project's key only: they
send traces from the chat page and read them through their coding agent with the Netra MCP server. Each step's question
for the agent is on the card (`docs/obs-1.md`).

| Min | Step | Topic lead (screen shared) | Members (their agent) | What they should see |
| --- | --- | --- | --- | --- |
| 0–5 | 1 · What is set up | Walk `launchkit/observability.py` top to bottom: the instruments (OPENAI sees the proxy calls, LITELLM would see nothing; THREADING carries the turn into the research agents), ids from the request, the versions, `Redact`. | Read along. | Why each line is there. |
| 5–10 | 2 · Dashboards | Filter `environment = production` first. Searches per request and research latency by brand, before and after the release. | Optional: ask for Harbor's searches on v3 against v4. | Harbor: mostly 1–3 searches, then 5 every time; research span ~22 s, then ~36 s. Ember and Alder flat near 12 s. |
| 10–15 | 3 · Trace + MCP | Open a Harbor v4 production trace. | "Why is Harbor slow since the v4 release?", then where the empty searches come from in the repo. | Five empty searches; an honest answer; nothing red; the `own_site` line. |
| 15–19 | 4 · Their trace | Help anyone whose agent cannot find their trace. | Send Maya's request; ask for their latest trace by name. | Development: prompts visible. Five searches, ~54 s. |
| 19–24 | 5 · The guard | Show `launchkit/guardrails/loop_guard.py` (about 15 lines). | Set `LOOP_GUARD=2`, restart, resend; ask the agent to compare their two traces. | Two searches, ~30 s, "I couldn't find research for this; here's what I can do without it." |
| 24–28 | 6 · Discussion | Optional: the trace list filtered on `loop_guard.triggered`. Run the discussion; no alert is set up or shown. | Ask for their traces with `loop_guard.triggered = true`. | The room's answers to the questions in `TICKETS.md`. |

**Before the session, check every member's agent can see the project.** A member without the MCP server sees nothing
of their own from step 3 on: pair them with a neighbour from the same group. `check_setup --netra` fails until Claude
Code or Cursor has the server on the project's address.

### Step 3: from the trace to the line

`READY-MADE.md` on `-prd` does not explain the bug, on purpose: in the dry run, a participant's agent quoted the first
version of it as the answer. Keep the explanation in these notes only.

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

### Step 6: the discussion, and the answers to steer towards

No alert is set up or shown in the session; the room discusses. The questions are in `TICKETS.md`, step 6. What the dry
run found, to steer with (`alerts.md` has the numbers):

- **Which signal first.** Searches per request (1–3, then 5) and the research span's latency (about 22 s, then 36) move
  cleanly. The turn's latency moves less (about 36 s to 46 s in mixed traffic).
- **The turn alert would have failed.** In the dry run, an alert on Harbor's turn latency above 50 seconds never fired:
  with three brands' traffic at once Harbor's v4 turns averaged 45 to 49 seconds, and even a Harbor-only burst left the
  10-minute average at 49. Most of a turn is work the release does not touch, so the change is diluted in the total. An
  alert on the research span above 30 seconds did fire, about four and a half minutes into v4 traffic, and stayed quiet
  on v3. Alert on the part that changed.
- **Once the guard is on, latency looks fine.** The guard cuts the loop short, so a latency alert goes quiet while the
  tool is still broken. What still tells you: the count of turns with `loop_guard.triggered = true`. That is what the
  guard's mark is for.
- **Production only.** Participants' development runs are slow on v4 too. An alert that counts them fires on every
  classroom, test and demo.

If the room wants to see one: the two alerts from the dry run are in the session project (`alerts.md`, bottom half). Show
them only after the discussion, or not at all.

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
| A participant's Harbor search finds pages | `AGENT_VERSION=v3` in their `.env`. |
| A participant's turn does not research at all | Their request is not word for word. The short "What is Owala doing…?" alone skipped research a third of the time in testing. |
| The proxy is slow or down | The checks and the guard work offline: `uv run launchkit check obs`. The traces from the morning's traffic are still in Netra. |
| The MCP server is not connected for someone | Pair them with a neighbour from the same group; the README has both setups. |
| A member's agent finds no traces, or another group's | Their MCP server uses a different key from their `.env`. Add it again with the group's key. |
