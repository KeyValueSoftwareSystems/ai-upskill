# Card · Harbor is slow since this morning's release

One problem, a retry loop, five steps. Nothing to build: read, ask, switch.

Your topic lead shares the dashboards. You look at traces through your coding agent, Claude Code or Cursor, with the
Netra MCP server connected and this repo open in the same window. Each step below gives the question to ask it; put
it in your own words if you like.

## Before you start

```
uv run python -m launchkit.check_setup --netra   # key, endpoint, one span reaching your group's project, the MCP server
uv run launchkit ui                              # the chat page
```

Check your agent can see the project: "Using Netra, list the five most recent traces in production."

## 1 · The dashboards (the lead's screen)

Production only. Harbor against Ember and Alder, before and after the release (`agent_version` v3, then v4):
searches per request, the research span's latency, the turn's latency.

> In production, how many search_web calls does a Harbor turn make on average on agent_version v3, and on v4? Use
> research.searches on the turn span (the root span named turn). And Ember's?

## 2 · One trace, and a question

The lead opens a Harbor v4 production trace on screen: five `search_web` calls, each "No pages found". The request,
prompts and replies are redacted; the searches, their results, the count and the timing are not.

> Why is Harbor slow since the v4 release? Compare Harbor's production traces on agent_version v3 and v4.

> Every Harbor search_web call on v4 returns "No pages found" and Ember's and Alder's don't. What in this repo could do that?

## 3 · Your own trace

Sign in as Maya at Harbor and send, word for word:

> What is Owala doing for its bottle launch this season? I want their message, channels and what to avoid copying.

Then:

> Find my latest trace: the session id contains <your name>. How many search_web calls did it make, what did each one
> return, how long did the turn take, and what was the final answer?

## 4 · The guard

Set `LOOP_GUARD=2` in `.env`, stop and start `uv run launchkit ui`, and send the same request. Then:

> Compare my last two traces: search_web calls, turn latency, the research span's latency, the final answer, and
> loop_guard.triggered.

Two searches, not five; about 30 seconds, not 54; and an answer that says it found nothing.

`uv run launchkit check obs` checks the guard offline: red until `LOOP_GUARD=2`.

## 5 · What would you alert on? (discussion)

> Which of my traces have loop_guard.triggered = true? Show loop_guard.attempts and research.searches on the turn span,
> and the loop_guard_triggered event.

Then the room discusses, with the questions in `TICKETS.md`, step 5: which signal should have warned you before Maya
did, and what still tells you the tool is broken once the guard hides the slowness. No alert is set up today.

## If your agent gets lost

- Name the fields: `session_id`, `tenant_id` (the brand), `environment`, and metadata `agent_version`,
  `research.searches`, `loop_guard.triggered`.
- Give it a time range: "in the last hour".
- Ask for a trace by id: the lead can read one off their screen.

## What this card does not do

It does not fix the release. The guard stops the loop and tells Maya the truth; Harbor's searches are still empty until
someone reverts the line in `launchkit/tools/search_web.py`. That is the next ticket, not this one.
