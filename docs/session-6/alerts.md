# Session 6 · Dashboards and the alert

Set up once on the session project, before the dry run. Steps follow Netra's docs (docs.getnetra.ai); confirm each
screen during the dry run.

## The production filter

Everything the room looks at in steps 2, 3 and 6 is production: the traffic generator's turns. Participants' own runs
are development. Every widget, saved view and the alert below filters `Environment = production`.

## Dashboard: "Harbor since the release"

Dashboards → New dashboard → add widgets. Widget filters: Environment = production.

| Widget | Scope | Metric | Group by | Shows |
| --- | --- | --- | --- | --- |
| Turn latency by brand | Traces | Latency, Average (and P95) | Tenant ID | Harbor up from ~40 s to ~54 s at the release; Ember and Alder flat |
| Requests by brand | Traces | Request Count | Tenant ID | Traffic is steady across the release, so the jump is not load |
| Errors | Traces | Error Rate | Tenant ID | The ~3% normal errors, on every brand, before and after |

**Searches per request** (`research.searches`) and the **research span's latency** have no built-in widget metric: Netra
groups only by Environment, User, Session and Tenant, and has no span-name metric in its docs. The options, best first;
confirm which works in the dry run:

1. **Trace list, saved view "Harbor research".** Filter Environment = production and Tenant = harbor; add
   `research.searches` and `agent_version` as columns; sort by time. The column reads 1, 1, 2, 1 … then 5, 5, 5 at the
   release. Open any trace for the `research` span's duration.
2. **Widget, scope Spans, Latency Average, group by Tenant ID, filtered to the research span**, if the widget's Metadata
   filter matches span names or attributes.
3. **A custom metric** ("Custom: select a custom metric" in the widget editor), if the project has one for span counts.

Record which one works here, and use it in step 2.

## The alert: Harbor latency

Alert rules → New rule.

| Field | Value |
| --- | --- |
| Scope | Trace |
| Metric | Latency, Average |
| Filters | Tenant ID = harbor; Environment = production |
| Condition | Greater than 50000 ms |
| Time window | 10 to 15 minutes |
| Notify | the lead's contact point (email or Slack) |

Why 50 seconds: measured, Harbor's v3 turns took 30 to 44 seconds, v4 turns 53 to 57, guarded turns 28 to 33. It fires on
v4 and clears with the guard on. The margin is 6 to 9 seconds each side, so check it in the dry run against the day's
proxy and move it if v3 runs close.

Netra's alerts use Cost, Latency, Error Rate and Token Count, filtered by Model, Tenant, Environment and Service. They
cannot count a span event or a custom attribute, so there is no alert on `loop_guard_triggered` itself; the guard's
firing is found in the trace list (`loop_guard.triggered = true`).

## To fire it live

At a quiet moment (start of step 5), in the lead's terminal:

```
uv run python scripts/traffic.py --harbor-v4-live 12
```

Twelve Harbor v4 turns, three at a time, about four minutes. The alert evaluates over its window, so expect it during
step 6.
