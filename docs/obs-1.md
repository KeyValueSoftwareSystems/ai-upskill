# Card · Harbor is slow since yesterday

One problem, a retry loop. Nothing to build: read, ask, switch.

## Before you start

```
uv run python -m launchkit.check_setup --netra   # key, endpoint, one span reaching the project, the MCP server
uv run launchkit ui                              # the chat page
```

In Netra, open the session project. **Filter `environment = production` before anything else**: the room's own runs
are development traffic, and they would bury the release's effect.

## 2 · The dashboards

Look at three things, Harbor against Ember and Alder, before and after the release (`agent_version` v3, then v4):

- searches per request: `research.searches` on the turn's span
- the research span's latency (span name `research`)
- the turn's latency

## 3 · One trace, and a question

Open one of Harbor's v4 production traces. Expand the `research` span: five `search_web` calls, each "No pages found".
The prompts are redacted; the count and the timing are not.

Ask in Claude Code or Cursor, with the Netra MCP server connected:

> Why is Harbor slow since yesterday? Compare Harbor's traces on agent_version v3 and v4 in production.

Then, with this repo open in the same window:

> Every Harbor search_web call on v4 returns "No pages found" and Ember's and Alder's don't. What in this repo could do that?

## 4 · Your own trace

Sign in as Maya at Harbor and send, word for word:

> What is Owala doing for its bottle launch this season? I want their message, channels and what to avoid copying.

Find your trace: filter session id contains your `LAUNCHKIT_PARTICIPANT`. Development, so the prompts are on it.

## 5 · The guard

Set `LOOP_GUARD=2` in `.env`, stop and start `uv run launchkit ui`, send the same request, and open both traces side by
side. Two searches, not five; about 30 seconds, not 54; and an answer that says it found nothing.

`uv run launchkit check obs` checks the guard offline: red until `LOOP_GUARD=2`.

## 6 · What would you alert on? (discussion)

On the guarded trace's turn span: `loop_guard.triggered = true`, `loop_guard.attempts = 2`, `research.searches = 2`.
The `loop_guard_triggered` event is on the `search_web` span where the guard stopped. In the trace list, filter
metadata `loop_guard.triggered` equals `true`, and add `research.searches` as a column.

Then the room discusses, with the questions in `TICKETS.md`, step 6: which signal should have warned you before Maya
did, and what still tells you the tool is broken once the guard hides the slowness. No alert is set up today.

## What this card does not do

It does not fix the release. The guard stops the loop and tells Maya the truth; Harbor's searches are still empty until
someone reverts the line in `launchkit/tools/search_web.py`. That is the next ticket, not this one.
