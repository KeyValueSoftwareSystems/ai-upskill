# Session 6 · Dashboards and alerts

The session does not use alerts live: hands-on step 5 is a discussion, and part 5 shows the create-rule form with nothing saved. The dashboards below are for step 1. The alerts were built
and tested in the dry run, and are background for steering the discussion; show them after it, or not at all.

Everything here was checked against the session project through Netra's MCP server (the same queries the UI's widgets
and alert editor build). Where the UI's labels differ from the field names below, the field names are what to look for.

## The production filter

Everything the room looks at in steps 1 and 2 is production: the traffic generator's turns. Participants' own runs
are development. Every widget, saved view and alert below filters `environment = production`.

## Dashboard: "Harbor since the release"

Dashboards → New dashboard → add widgets. Every widget: filter `environment = production`.

| Widget | Scope | Metric | Group by | Extra filters | What it showed in the dry run |
| --- | --- | --- | --- | --- | --- |
| Searches per request | Traces | Request Count | `metadata['research.searches']` | `tenant_id = harbor` | before the release 1, 2, 3, 4 and 5 mixed; after it, 5 every time |
| Research latency by brand | Spans | Latency, Average | `tenant_id` | metadata `netra.agent.name = research`, metadata `netra.span.type = AGENT` | Harbor 31 s, Ember 14 s, Alder 12 s |
| Harbor research latency by version | Spans | Latency, Average | `metadata['agent_version']` | as above, and `tenant_id = harbor` | v3 22 s, v4 36 s |
| Turn latency by version | Traces | Latency, Average | `metadata['agent_version']` | `tenant_id = harbor` | v3 36 s, v4 45 s |
| Requests by brand | Traces | Request Count | `tenant_id` | | steady across the release: the jump is not load |

The research filters match two spans per turn, the `research` span and the agent run inside it, which last the same
time; the averages are not affected.

## Trace list

- **Your own traces:** filter `session_id` contains your name. String fields have `contains`, not "starts with".
- **Searches as a column:** add the metadata column `research.searches` (and `agent_version`).
- **The guard:** filter metadata `loop_guard.triggered` equals `true`. The turn span also carries `loop_guard.attempts`;
  the `loop_guard_triggered` event is on the `search_web` span where the guard stopped.
- **Seeded failures:** filter `session_id` contains `seeded`. The orphan is found by span name: `name = save_memory`.

## Alert 1: Harbor research latency (created)

In the session project as **Harbor research latency over 30 s (Session 6)**.

| Field | Value |
| --- | --- |
| Scope (resource) | Span |
| Metric | Latency, Average |
| Filters | `environment = production`, `tenant_id = harbor`, metadata `netra.agent.name = research`, metadata `netra.span.type = AGENT` |
| Condition | is above 30 for 10 minutes. **The alert's latency is in seconds**, though widget queries return milliseconds |
| Evaluated | every 60 seconds |
| Severity | Critical |
| Contact point | **Session 6 test (Kiran, switch before the session)**: an email to the lead. Switch it to the session channel before the day. |

UI: Alert rules → New rule → Observability → resource Span → metric Latency, aggregation Average → add the four filters
→ rule "is above" 30 (seconds), 10 minutes → evaluation interval 1 minute → contact point.

Why 30 seconds: in the dry run Harbor's research span ran at a 10-minute average of 22 to 27 seconds on v3, crossed 30
about six minutes after the release, and held at 35 to 36 on v4.

A first copy, **Harbor research latency (Session 6)**, was created with 30000, read as seconds: it can never fire.
Delete it in the UI (the MCP server cannot delete alerts).

## Alert 2: Loop guard firing (created)

In the session project as **Loop guard firing (Session 6)**. What you would watch once the guard is on: the loop is
stopped, but the tool is still broken. It does not need to fire in the demo.

| Field | Value |
| --- | --- |
| Scope (resource) | Trace |
| Metric | Request Count |
| Filters | `environment = production`, metadata `loop_guard.triggered = true` |
| Condition | is above 3 for 10 minutes |
| Evaluated | every 15 minutes (the shortest Netra allows for Request Count) |
| Severity | Warning |
| Contact point | as alert 1 |

Netra's alerts filter; they do not group. "Per brand" means one copy of this alert per brand, each with a `tenant_id`
filter. One alert over all brands is enough for the session.

## The alert that did not work: turn latency (a teaching point)

The first plan was Harbor's average **turn** latency above 50 seconds, from the one-at-a-time measurement (v3 about 40 s,
v4 about 54 s). It would never have fired:

- With three brands' traffic running at once, Harbor's v4 turns averaged 45 to 49 seconds, not 54.
- During a live Harbor-only re-run, turns took 50 to 54 seconds a minute, yet the 10-minute average held at 49: the window
  still held the slower traffic from before.
- A threshold low enough to fire, about 43 seconds, sat within a few seconds of v3's own peaks (up to 42).

Most of a turn is the main agent's own work, which the release does not touch, so the change is diluted in the total.
The research span is the part that changed: about 22 seconds on v3 and 36 on v4 whatever else is running. Alert on the
part that changed. Ask the room why the turn alert failed before showing them this.

## How alert 1 was tested in the dry run

In the lead's terminal:

```
uv run python scripts/traffic.py --harbor-v4-live 30
```

Thirty Harbor v4 turns, three at a time, about ten minutes. In the dry run: after 12 minutes of v3 traffic the alert
was quiet (current value 21 s); the v4 burst started at 19:57:25 UTC and the alert **fired at 20:02:03**, about four and
a half minutes in, at 36 s, with the v3 spans still in its window. On a quiet project, with no v3 spans in the window,
it fires sooner.

## The leaked traces from the dry run

The first dry run sent 99 production traces with their prompts and replies, before redaction moved to the span's end
(see the facilitator guide): 28 November, 19:03:22 to 19:23:44 UTC. Netra's MCP server cannot delete traces. Keep that
window out of screenshots, or delete them in the UI if the project allows it. All of it is test data.
