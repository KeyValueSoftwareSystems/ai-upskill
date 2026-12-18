# Session 8 spec: the LaunchKit on-call agent

Status: built (18 December 2026) · Branch `session-08-long-running`. This is the design as written on 16 December; "As built" at the end says
where the build differs and what the live runs showed. To run it: `runbook.md`. To check it: `verify.md`.

Every claim about Netra in this document was checked against Netra's source on 16 December 2026: the backend
(`combat-ai-core`), the web app (`combat-fe`), the Python SDK (`netra-sdk-py`, no relevant change between the v1.3.0
LaunchKit pins and HEAD), the docs (`netra-ai-docs`) and the known-issues log (`chronicles-of-netra`). Source paths are
given where a fact drives a design choice. Section 12 lists what still has to be confirmed by running it.

## 1. What we are building and why

Session 8 teaches long-running agents (the session plan "Long-running agents: an on-call agent for LaunchKit", ten
stops). The session team builds **one complete, working on-call agent** in this repo and demos it live, end to end.

The demo story, one incident:

1. LaunchKit is serving poster requests. A fault switch makes about a third of image generations fail on the main
   image provider (`gpu`). Each failed request is a failed trace in Netra.
2. Netra's error-rate alert rule fires and posts `🔴 Critical: LaunchKit image errors` to the Slack channel
   `#launchkit-oncall`.
3. The on-call listener sees it and starts **one** incident. The agent replies in the alert's thread: "Investigating".
4. The agent investigates through the **Netra MCP** (failing traces, their spans, the exception messages and the
   `image.provider` attribute) and keeps an incident timeline file.
5. It posts its finding and a proposed fix in the thread: "Image generations fail on provider `gpu`
   (`upstream 503`). Switch to `litellm`." with **Approve** and **Reject** buttons.
6. It waits, costing nothing, until an approver clicks. On wake it re-checks the facts before acting.
7. It applies the fix **exactly once**: one write to a runtime flag file that LaunchKit reads on every image call.
8. It reads the error rate each minute for a verification window. A check in code, not the agent, decides
   "recovered".
9. It posts a postmortem built from the timeline and closes the incident. If it is not recovered, or nobody approves
   in time, it pages a person.

During the demo we also kill the worker mid-incident and show the fix still happens once.

Why this shape: each step is one of the plan's stops made concrete (section 11 maps them). The model chooses the
investigation steps; everything that touches production goes through code the model can't change.

## 2. Goals, non-goals, anti-goals

Goals
- A live demo on real LaunchKit traffic, a real Netra alert, real Slack, a real model making the decisions.
- The same incident runs offline in a check with a fake clock (Temporal's time-skipping test environment) and fakes
  for Slack, Netra and the model, in seconds.
- Kill the worker at any point; on restart the incident carries on and no action happens twice.
- Every Netra message about one failure (trigger, escalation, back to warning, resolved, and Slack's duplicate
  deliveries) lands in one incident.

Non-goals
- The agent writing or deploying code. Its fixes are runtime setting changes from an allowed list. It may *suggest*
  a code change in the postmortem.
- A general incident platform: one alert rule, one fault, one allowed fix is enough. The allowed-action list exists so
  it can grow, not so we fill it.
- A UI of our own. Slack is the interface; the Temporal web UI shows the step log.
- Running in production or on a shared server. One laptop, a Temporal dev server, a Slack app.

Anti-goals (it "works" but the demo fails)
- The agent says "resolved" and nothing in code checked it.
- The fix is applied twice (two writes, two "applied" posts) after a restart or a double click.
- The agent acts on a 20-minute-old approval when the system already recovered by itself.
- Limits that live only in the prompt.
- A demo that only works with a scripted on-call model: its decisions must be real.
- "Recovered" because traffic stopped: a quiet minute must not pass as a healthy one.

## 3. Verified facts that shape the design

### 3.1 How Netra counts an error

- A span counts as an error **only if it has an event named `exception`**. OTel status ERROR alone does not count
  (`combat-ai-core/src/telemetry/services/ingestion/error.extract.service.ts:13-45`).
- A **trace** counts as an error only if its **root span** has `has_error`. An exception on a child span does not mark
  the trace (`telemetry/queries/trace.query.ts:18`, `alerts/queries/alert.queries.ts:42`).
- Error Rate (Percentage) = failed / all, over the window (`alerts/queries/alert.queries.ts:80`).
- In the SDK, a `Netra.start_span(...)` block that exits with an exception sets status ERROR, **records the exception
  event** and re-raises (`netra-sdk-py/netra/span_wrapper.py:189-197`). `span.set_error(msg)` sets status only, so it
  does **not** count.
- Agno 3.1.3 catches an exception raised by a tool and hands it back to the model as a failed tool result; the run
  completes and the spans stay green (`.venv/.../agno/tools/function.py:2685-2689`). An image error inside an Agno tool
  call would therefore be invisible to Netra's error rate.

What LaunchKit already does, verified: with a scripted model such as `fake:good`, a poster turn ends with a poster spec
and the harness draws the picture itself, outside Agno: `make_picture` calls `generate.fn(...)` directly
(`launchkit/agents/main_agent.py:241-242, 321-337`). An exception there propagates out of `run_main`, out of
`observability.turn()`'s `Netra.start_span("turn")` (`launchkit/observability.py:106-119`), and the root `turn` span
gets status ERROR **and** an exception event. So a failing image generation in the poster traffic **is** a failed
trace for Netra, with no extra marking. The design depends on staying on this path (section 6.2).

### 3.2 Alert rules

- An alert config has one metric, a scope (Trace or Span), filters, and **one or two rules: a WARNING rule and a
  CRITICAL rule**, each with its own threshold, comparison (above/below) and window (`duration` × second/minute/hour/
  day) (`alerts/entities/alert-config.entity.ts`, `alert-rules.entity.ts`).
- Filters for trace scope: environment, service, tenant_id, user_id, session_id, model, provider
  (`alerts/queries/alert.queries.ts:27-33`; UI list in `combat-fe/src/utils/alertsConfig.ts:23-80`).
- **Evaluation is scheduled, not on ingest**, despite what the docs say: a repeating job per config every
  `reEvaluationIntervalSeconds` (default 60, allowed 1 s to 24 h), each run reading the sliding window
  `now() - duration` (`alerts/services/alert-scheduler.service.ts:32-45`). A trace counts in the window only if its
  first span started inside it.
  - Session 6's dry run recorded "15 minutes, the shortest Netra allows" for a Request Count alert
    (`docs/session-6/alerts.md`). The backend allows less; the UI may not. Spike 1 confirms what the UI lets us set.
- **Netra notifies only on state changes, never repeatedly while breaching, with no cooldown**
  (`alerts/services/alert-evaluation.service.ts:383-442`). The transitions and their Slack titles
  (`alerts/utils/alert-message.ts:144-179`):
  - `🔴 Critical: <name>` / `🟠 Warning: <name>` (a rule starts breaching)
  - `🔴 Escalated to critical: <name>`
  - `🟠 Back to warning: <name>` (critical stops, warning still breaching)
  - `🟢 Resolved: <name>`
  One notification per evaluation; CRITICAL is checked first.
- **Contact points for alerts: email and Slack only.** The backend enum also has webhook and GitHub dispatch, but they
  are silently dropped for alerts (`alert-evaluation.service.ts:116-159`); they exist only for Automations (prompt,
  test run, red-team events). No webhook route exists for alerts.
- Known delivery problems (`chronicles-of-netra/known-issues/nov-2026/backend/performance-audit.md`, BE-PERF-005):
  Slack delivery has no timeout and the Slack client retries up to ten times over about 30 minutes, and the
  notification queue runs one job at a time. **Expect late and duplicate Slack alerts.**

### 3.3 The Slack alert message

Built in `notifications/messages/notification-slack.ts:118-134` and `alerts/utils/alert-message.ts`:

- `{"attachments": [{"color", "fallback", "blocks": [...]}]}`, **no top-level `text`**. The parser reads
  `attachments[0].blocks` (the `fallback` string is a backup).
- Blocks: a `header` `"<emoji> <Transition>: <alert name>"`, a summary `section`, `section`s of two fields each, an
  `actions` block with one URL button, a `context` footer.
- Fields for an Error Rate alert: Current value, Warning threshold, Critical threshold, Metric (`Error Rate`), Warning
  condition, Critical condition, Organization, Project, Scope (`Trace`), Triggered at. Summary like "Error rate in
  <Project> has been above the 20% critical threshold for 2 minutes. It's at 33%, 65% over." (Online-eval alerts, like
  the one seen in Slack on 16 December, use different fields and "Still breaching"/"Recovered" sections; we don't use
  them.)
- Button: on a trigger, **View Traces**, a URL to Netra's traces page carrying the org, project, the rule's filters and
  `startTime`/`endTime` of the breaching window. On Resolved, **View Alert** (the alerts page).
- **No machine-readable ids**: no alert, rule or config id, no `block_id`, no `metadata`. A message is matched to an
  incident by project plus alert name.
- Posted either by an incoming webhook or by `chat.postMessage` with a bot token, depending on the contact point. Both
  carry a `bot_id` in the Slack event. The workspace already has a Netra Slack app (the 16 December message shows
  "Netra APP").

### 3.4 Querying Netra from the agent and from code

- **Netra MCP**: `POST https://api.getnetra.ai/mcp`, header `x-api-key`, stateless Streamable HTTP, scoped to the
  key's project, no rate limit (`mcp/mcp.service.ts:120-122`, `security/guards/api-key.guard.ts:97`). About 70 tools,
  some hidden unless the org has a feature flag on: trace tools need `TRACES`, `netra_query_metrics` needs
  `CUSTOM_DASHBOARD` (`mcp/agent/agent-tool-metadata.ts:119,185-186`). Tools the agent gets (read-only):
  - `netra_query_traces` (`mcp/tools/traces.tools.ts:57-146`): `startTime`, `endTime` (ISO 8601, required), `limit`
    1–100, `cursor`, `filters[]` of `{field, operator, type, value, key?}` over name, environment, service, metadata
    (custom attributes, `key: "image.provider"`), `has_error` (`equals` true/false), latency, cost, and more. Returns
    `{data: [trace], pageInfo}`; each trace has id, root name, times, environment, service, `has_error`, input, output.
  - `netra_get_trace_by_id`: a flat list of spans, each with `status` (OTLP JSON string), `events` (JSON string;
    exception events carry `exception.type` and `exception.message`), `metadata` (**all span attributes live here**;
    the tool's description promises `attributes`, but that field is empty), `has_error`, timings.
  - `netra_get_trace_field_schema`, `netra_get_trace_filter_values`: what can be filtered on and the values seen.
  - `netra_query_metrics` (`mcp/tools/metrics.tools.ts`): `measure: "Error Rate"`, `aggregation: "Percentage"`,
    `groupBy: "minute"`, `startTime`/`endTime` with milliseconds, filters on service/environment/metadata/has_error,
    optional `dimension` (e.g. `metadata['image.provider']`). At most 2000 buckets.
  - `netra_get_alert`, `netra_list_alerts`: the alert's config and current state.
  - Known issue: some `POST /mcp` calls return HTTP 400 for unknown reasons
    (`chronicles-of-netra/known-issues/oct-2026/backend/mcp-endpoint-per-request-overhead.md`). Retry them.
- **Error rate from code** (the recovery check): `Netra.dashboard.query_data(...)` POSTs to
  `/public/dashboard/query-data` (needs the org's `PUBLIC_ENDPOINTS` flag). Without a dimension it returns
  `{"timeRange": {...}, "data": [{"date": "YYYY-MM-DDTHH:MM:00", "value": number}]}`; on any error it returns `None`
  (`netra-sdk-py/netra/dashboard/client.py:182-191`). `Netra.dashboard` exists only after `Netra.init`.
  - **Empty minutes are filled with 0** (`fillMissingDates`). A minute with no traffic reads 0 % errors. The
    recovery check must also read the **request count** per minute and treat a minute with too few requests as
    failing.
  - The current minute is partial: read only completed minutes.
- `Netra.usage.list_traces` does return `has_error`, `service`, `environment` per trace, but cannot filter on them.
  We don't use it.
- Ingestion lag: OTLP → queue → ClickHouse is under a second server-side; the MCP tool's own description says "new
  traces take a few seconds to appear". The SDK's batch export adds a few seconds. Allow about 15 s.
- `service` comes from the resource attribute `service.name` (the SDK's `app_name`), `environment` from
  `deployment.environment` (the SDK's `environment`) (`span.processor.service.ts:155-156`). LaunchKit today hard-codes
  `app_name="launchkit"` (`launchkit/observability.py:84-90`).

### 3.5 LaunchKit today

- Image provider: `image_provider()` (`launchkit/adapters/gpu_images.py:24`) reads the env on every call.
  `make_images` (`launchkit/adapters/image_providers.py:107-113`) returns `FakeImages` when `image_mode == "fake"`,
  the provider is `placeholder`, or no image key is set; `FakeImages` ignores the provider and never fails. It is
  built once per turn; `generate()` runs once per picture.
- `Settings` (`launchkit/settings.py`) is frozen and read once at import. The worker can't change another process's
  env, so the fix needs a shared flag file read per call (6.1).
- `scripts/traffic.py` calls `run_main` in its own process (no web server) with `image_mode="fake"` and a chosen
  model; its turns are research, not posters.
- Models go through the LiteLLM proxy with the OpenAI client and Agno (`launchkit/adapters/models.py`). Agno 3.1.3
  has MCP tools; `mcp>=1.20` is already a dependency; `scripts/dashboards.py` has a raw JSON-RPC client for the Netra
  MCP.
- Existing pieces we do **not** reuse for the agent: `launchkit/jobs/` (hand-built step log) and `ask_on_page`
  (blocking approval). Temporal replaces both for this worker; they stay as the "hand-built" contrast for stop 9.

### 3.6 Slack and Temporal

- Socket Mode (outgoing websocket): no public URL. Needs an app-level token (`connections:write`), a bot token,
  interactivity on, event subscription `message.channels` (and `message.groups` if the channel is private), and the
  bot invited to the channel. Bot scopes: `channels:history` (`groups:history` if private), `chat:write`,
  `users:read`.
- Bolt ignores events from its own bot by default. **Netra must not post through our app's token or webhook**, or the
  listener never sees the alert. Use the Netra Slack app already in the workspace, or a separate incoming webhook.
- Reading message metadata back needs `include_all_metadata=true` on `conversations.history`/`conversations.replies`.
- Temporal Python SDK `temporalio`: signal-with-start is `client.start_workflow(..., start_signal=..., start_signal_args=...)`;
  waits are `workflow.wait_condition(fn, timeout=...)`; time is `workflow.now()`; versioning is `workflow.patched(id)`;
  tests use `WorkflowEnvironment.start_time_skipping()`, which downloads Temporal's test server once on first use.
  Dev server: Temporal CLI (`brew install temporal`), `temporal server start-dev --db-filename data/temporal.db`,
  UI on http://localhost:8233.

## 4. Approaches considered

Trigger (picked: **Slack Socket Mode**)
- Slack: Netra posts to a channel; our bot listens over Socket Mode; the incident thread, approval buttons and paging
  all live in Slack.
- Email: poll a mailbox with `imaplib`. Slow, fiddly auth, approval has to live elsewhere.
- Webhook: not possible; Netra does not send alerts to webhooks (3.2).
- Poll Netra's error rate ourselves: reliable, but Netra's alert rule is no longer what wakes the agent.
- Whatever the trigger, it becomes one `AlertReceived` value. Checks inject that value directly.

The fix (picked: **runtime setting change from an allowed list**)
- Settings change: one flag write, easy to make idempotent, check and undo. How AI SRE products act mid-incident.
- Code change: brings a deploy mid-incident, test runs, repo write access, and limits in code the agent can edit.
  Rejected; the postmortem may suggest code changes.

Durable execution (picked: **Temporal**)
- Hand-built on `launchkit/jobs/`: every part visible, ours to maintain.
- DBOS: a library, state in a database.
- Temporal: dev server alongside the app; workflow history, durable timers, signals, retries and a time-skipping test
  environment built in; its web UI shows the step log live. Used by Cursor, Replit, Strada, Town. Picked by the
  session lead. The hand-built `jobs/` code stays the contrast for stop 9.

## 5. Architecture

Four processes on one laptop:

```
 poster traffic (scripts/oncall_traffic.py) ──spans──▶ Netra ──alert──▶ Slack #launchkit-oncall
   runs run_main in its own process,                                      │ (Socket Mode)
   service launchkit-oncall-demo,                                         ▼
   reads data/runtime/flags.json per image                 Slack listener (uv run launchkit oncall listen)
                                                             alerts in, button clicks in → Temporal
                                                                          │
                                                                          ▼
                                                  Temporal dev server (temporal server start-dev)
                                                                          ▲
                                                                          │
                                                   Temporal worker (uv run launchkit oncall worker)
                                                     IncidentWorkflow + activities (Slack posts,
                                                     Netra MCP + error-rate reads, model, flags)
```

- "Production" is the traffic script: like `scripts/traffic.py`, it calls `run_main` in its own process.
  `launchkit ui` is not in the incident path.
- **The listener and the worker are separate processes.** The demo kills the *worker*; the listener stays up, so
  alerts and Approve clicks that arrive meanwhile become Temporal signals, which the Temporal server holds until the
  worker is back. If the listener restarts, it reads the channel history since its last saved `ts`
  (`data/incidents/listener.json`) and feeds missed Netra messages through the same path; dedupe makes that safe. A
  click lost while the listener is down is recovered by clicking again: the buttons stay until the workflow records a
  decision.
- The traffic process and the worker share only `data/runtime/flags.json` and `data/incidents/`.
- The worker traces itself to Netra under its own service, `launchkit-oncall-agent`, so the agent's own model and MCP
  calls are visible in Netra **and** don't count toward the demo's alert, which filters on `launchkit-oncall-demo`.
- New code lives in `launchkit/oncall/` (proposed; the builder may adjust): `intake.py` (listener, parser, dedupe),
  `workflow.py` (IncidentWorkflow, no I/O), `activities.py`, `actions.py` (allowed actions), `checks.py` (recovery
  check), `timeline.py`, `slack_out.py`, `netra.py` (MCP client, error-rate and count reads), `limits.py`.
  Plus `launchkit/runtime_flags.py`, used by both sides.
- CLI: `launchkit oncall listen`, `launchkit oncall worker`, `launchkit fault image --rate 0.33`,
  `launchkit fault clear`.

## 6. Components

### 6.1 Runtime flags and the fault

`data/runtime/flags.json`, read on every image call, written atomically (temp file + rename, as
`launchkit/jobs/record.py` does):

```json
{
  "image_provider": "gpu",
  "fault": {"image": {"provider": "gpu", "fail_rate": 0.33}},
  "oncall_enabled": true,
  "changes": [
    {"key": "incident-launchkit-image-errors-20261216T1041:switch_image_provider", "field": "image_provider",
     "from": "gpu", "to": "litellm", "by": "oncall", "approved_by": "U123", "at": "2026-12-16T10:42:00Z"}
  ]
}
```

- `image_provider()` reads `flags.json` first, then the env as today. A missing file means today's behaviour.
- `FakeImages.generate` (and `RealImages.generate`) read the provider and the fault on each call. When the active
  provider equals `fault.image.provider`, it raises `ImageProviderError("provider gpu: upstream 503")` with
  probability `fail_rate`. Switching provider recovers.
- Each generation runs inside `Netra.start_span("generate_image", attributes={"image.provider": <provider>})`. On a
  failure the block exits with the exception, so this child span gets the exception event and the attribute the
  agent needs; the exception carries on up to the `turn` root span, which makes the **trace** count as failed (3.1).
- The demo needs neither the real GPU nor paid image calls: the traffic uses `image_mode="fake"`, so "gpu" and
  "litellm" are both fakes with different names, and the fault applies to "gpu" only. (The plan: "the clock and the
  generators are fake; the model's decisions are real.")
- `changes` is the change log. Each change carries its idempotency key. Applying a change whose key is already logged
  is a no-op that returns the logged entry.

### 6.2 Poster traffic

`scripts/oncall_traffic.py`, modelled on `scripts/traffic.py`:
- Poster requests ("Make a poster for …") through `run_main` with the scripted model `fake:good`, so the picture is
  drawn by the harness outside Agno and an image error fails the turn (3.1). **Do not route the picture through an
  Agno tool call**; Agno would swallow the error.
- `image_mode="fake"`, `NETRA_ENV=production`, and service `launchkit-oncall-demo`: `observability.setup()` takes the
  service name from a new `LAUNCHKIT_SERVICE` env var (default `launchkit`) instead of the hard-coded `"launchkit"`.
- About one turn every 2 seconds (3 workers), so each minute has 20–40 traces and a minute's error rate is meaningful.
- Prints each turn's outcome, so the room sees failures start and stop.

### 6.3 Alert intake (the listener)

- Watches `#launchkit-oncall` for messages whose `bot_id` is `NETRA_SLACK_BOT_ID` (found in spike 1).
- Parses `attachments[0].blocks` into
  `AlertReceived(alert_name, transition, level, project, current_value, triggered_at, traces_url, slack_channel, slack_ts, raw)`:
  - `transition`/`alert_name` from the header (`"<emoji> <Transition>: <name>"`);
  - `level`: `critical` for "Critical" and "Escalated to critical", `warning` for "Warning" and "Back to warning",
    `resolved` for "Resolved";
  - fields by their labels; `traces_url` from the View Traces button (its `startTime`/`endTime` give the agent its
    first search window).
  Unparseable Netra messages are logged and answered in-thread with "Could not read this alert"; no incident.
- **Dedupe**: key `<project>|<alert_name>|<transition>|<triggered_at>`, kept in `data/incidents/seen.jsonl`. A key
  already seen (Slack's retries, a listener catch-up) is dropped.
- **Grouping**: incident group `<slug(project)>-<slug(alert_name)>`.
  - `critical` or `warning`, no open incident in the group → start a new `IncidentWorkflow` with id
    `incident-<group>-<YYYYMMDDTHHMM>`, recorded as the group's open incident in `data/incidents/open.json`.
  - Any level with an open incident → signal `netra_update(AlertReceived)` to it. Escalations and back-to-warning go
    on the timeline; the thread for all posts stays the **first** alert's thread.
  - `resolved` with no open incident → noted in that message's thread ("No open incident"), nothing started.
  - Workflow start and signal use signal-with-start, so a race between two messages can't start two workflows.
- **Button clicks** (`approve` / `reject`, value = workflow id) → signal `decision(approved, user_id, clicked_at)`.
  Only users in `ONCALL_APPROVERS` count; others get an ephemeral "not an approver". The workflow takes the first
  decision and ignores the rest.

### 6.4 IncidentWorkflow (Temporal)

The workflow holds no I/O. Every model call, Netra read, Slack post, flag write and file write is an activity, so its
result is saved in the workflow history and replay never re-runs it. Time comes from `workflow.now()`. That is stop
2's "the model's decisions, the clock and metric reads are saved as steps".

Input, pinned at start (stop 5): the first `AlertReceived`, `prompt_version`, `model`, the limits, the
`allowed_actions` version.

1. **Open** — activity `open_incident`: create `data/incidents/<id>/timeline.md`, reply in the alert's thread
   "Investigating <alert>, incident <id>".
2. **Investigate** — at most `MAX_STEPS` iterations of activity `investigate_step(incident_id, step_no)`: a **fresh**
   model session (no chat history) given the system prompt, the timeline file, and the read-only MCP tools
   `netra_query_traces`, `netra_get_trace_by_id`, `netra_get_trace_field_schema`, `netra_get_trace_filter_values`,
   `netra_query_metrics`, `netra_get_alert`, plus `read_flags`. The prompt tells it the service and environment to
   filter on, the alert's window, that attributes are under `metadata`, and that errors are exception events. It
   returns a structured decision:
   `{"next": "investigate" | "propose" | "escalate", "finding": str, "evidence": [trace ids], "action": {...} | null}`.
   The activity appends the finding and evidence to the timeline, keyed by step number, so a retried activity never
   appends twice. A one-line progress note goes to the thread per step. Out of steps without a proposal → escalate.
3. **Propose** — validate `action` against `ALLOWED_ACTIONS` **in code** (unknown action or argument → escalate,
   never execute). Post the proposal with Approve/Reject buttons.
4. **Wait for approval** — `workflow.wait_condition(lambda: decision is not None, timeout=APPROVAL_TIMEOUT)`. The
   worker holds nothing; Temporal keeps the timer. `netra_update` signals during the wait add timeline lines only.
   - Rejected → note in thread, page, close as "handed to a person".
   - Timeout → page `ONCALL_PAGE_USER` with an @mention, wait once more for `APPROVAL_TIMEOUT`, then close as
     "expired, handed to a person". (stop 4)
5. **Re-check on wake** — activity `recheck(action)`: the last 2 completed minutes' error rate and request count, and
   the current flags. If the error rate is already under the threshold with enough traffic, or the flag already holds
   the target, post that and go to Verify without acting. (stop 4: act on current facts)
6. **Apply** — activity `apply_action(action, key="<incident id>:<action name>")`. Check-first: if the key is in the
   change log or the flag already holds the target, return "already applied". Kill switch: if `oncall_enabled` is
   false, refuse and escalate. Retry policy: 3 attempts, then escalate. At most `MAX_ACTIONS` applied per incident,
   counted in workflow state.
7. **Verify** — wait for the fix to show up (`VERIFY_DELAY`, covering ingestion and SDK export), then once per minute
   for `VERIFY_WINDOW`, activity `read_minutes(last completed minute)` returns that minute's error rate **and**
   request count, from `Netra.dashboard.query_data` filtered on service `launchkit-oncall-demo` and environment
   `production` (fallback: `netra_query_metrics` through the MCP if the `PUBLIC_ENDPOINTS` flag is off). The check in
   `checks.py` says **recovered** only when every minute in the window has error rate under `RECOVERY_THRESHOLD` and
   at least `MIN_REQUESTS` requests. A `None` response or a quiet minute is a failed minute. The model has no tool
   that touches this. Not recovered → page a person with the timeline, close as "not recovered". No automatic
   rollback: going back to the failing provider can't help; a person decides.
   Netra's own `🟢 Resolved` message may arrive before or after; it goes on the timeline and is never the
   verification.
8. **Postmortem** — activity `write_postmortem`: a fresh model session reads the timeline and writes
   `data/incidents/<id>/postmortem.md` (what fired, cause with trace evidence, action, who approved, the verification
   minutes, a suggested code change if any). Post a summary and the file to the thread. Close and clear the group's
   entry in `open.json`.

Limits, all in code (stop 6), in `launchkit/oncall/limits.py`:

| Limit | Demo value |
|---|---|
| `MAX_STEPS` investigation steps | 8 |
| `MAX_ACTIONS` per incident | 1 |
| `MAX_COST_USD` per incident (model usage summed from LiteLLM responses) | 0.50 |
| `APPROVAL_TIMEOUT` | 10 min |
| `VERIFY_DELAY` before the first reading | 1 min |
| `VERIFY_WINDOW` | 3 completed minutes |
| `RECOVERY_THRESHOLD` | 5 % |
| `MIN_REQUESTS` per minute | 10 |
| activity timeouts | model 60 s, Netra 30 s, Slack 10 s |

Exceeding a cap escalates; it never fails silently. The tests use the same values; time skipping makes them instant.

`ALLOWED_ACTIONS`: `switch_image_provider(to: "litellm" | "placeholder")`.

### 6.5 Timeline file (stop 7)

`data/incidents/<id>/timeline.md`, append-only, one line per event, for example:

```
10:41:12  alert    🔴 Critical: LaunchKit image errors, 33% (threshold 20%)
10:41:40  step 1   14 of 41 traces 10:38-10:41 failed; all root turn spans, exception ImageProviderError "provider gpu: upstream 503" in generate_image, image.provider=gpu; t_ab12, t_cd34
10:42:05  step 2   0 failures where image.provider=litellm in the last 24 h (no litellm traffic); flags: image_provider=gpu
10:42:30  propose  switch_image_provider(to=litellm)
10:51:30  decision approved by @maya
10:51:31  applied  image_provider gpu -> litellm (key incident-…:switch_image_provider)
10:53:00  verify   10:52 0.0% of 31; 10:53 0.0% of 28; 10:54 0.0% of 33 -> recovered
10:55:40  alert    🟢 Resolved: LaunchKit image errors
```

Each investigation step reads this file, not a chat history. It is the agent's memory and the postmortem's source.
Lines are keyed (step number or activity key) so a retry never writes a line twice.

### 6.6 Slack out

All posts go in the first alert's thread. A post that must not repeat (proposal, "applied", page, postmortem) is an
activity that first reads the thread (`conversations.replies`, `include_all_metadata=true`) for a message whose
`metadata.event_payload.key` equals its key, and skips if found; otherwise it posts with that metadata. That is "save
the message before sending it", done check-first (stop 3).

### 6.7 Versioning (stop 5)

- Workflow input pins `prompt_version` and `model`; activities use the pinned values, not current settings.
- Workflow code changes during a running incident go behind `workflow.patched("<change-id>")`, so running incidents
  replay on the old path. Demo (good to cover): restart the worker with a patched change while an incident waits for
  approval, and show it carry on.
- The agent's own fix is a flag change, not a deploy, so the worker never restarts because of its own fix.

## 7. Configuration

`.env` additions:

```
LAUNCHKIT_SERVICE=launchkit-oncall-demo   # for the traffic process; the worker sets launchkit-oncall-agent
TEMPORAL_ADDRESS=localhost:7233
TEMPORAL_TASK_QUEUE=oncall
SLACK_APP_TOKEN=xapp-...
SLACK_BOT_TOKEN=xoxb-...
ONCALL_CHANNEL=C0123456789
NETRA_SLACK_BOT_ID=B0123456789            # from spike 1
ONCALL_APPROVERS=U111,U222
ONCALL_PAGE_USER=U111
ONCALL_MODEL=gpt-4.1                      # through the LiteLLM proxy
NETRA_MCP_URL=https://api.getnetra.ai/mcp
```

Netra, in the project the demo sends to:
- Org feature flags on: `TRACES`, `CUSTOM_DASHBOARD` (for `netra_query_metrics`), `PUBLIC_ENDPOINTS` (for
  `Netra.dashboard.query_data`). Spike 3 confirms.
- Alert rule "LaunchKit image errors": Scope **Trace**, Metric **Error Rate**, aggregation Percentage, filters
  Service = `launchkit-oncall-demo` and Environment = `production`; CRITICAL rule: above 20 % for 2 minutes; WARNING
  rule: above 10 % for 2 minutes (optional; it shows escalation in the thread); evaluation interval 60 s (or the
  shortest the UI allows; spike 1); contact point: Slack → `#launchkit-oncall`, through the Netra Slack app or an
  incoming webhook that is **not** our on-call app's.
- If the project is shared with participants, the Service filter keeps their traffic out of the rule and the readings.

Expected timing: the alert posts about 1–2 minutes after the fault starts (2-minute window, 60 s interval, Slack
delivery). Spike 5 measures it.

## 8. Demo runbook (target about 15 minutes on stage)

1. Terminals: `temporal server start-dev --db-filename data/temporal.db`, `uv run launchkit oncall listen`,
   `uv run launchkit oncall worker`, `uv run python scripts/oncall_traffic.py --minutes 30`. Browser tabs: Netra,
   Temporal UI, Slack.
2. Healthy traffic for a few minutes: error rate near 0.
3. `uv run launchkit fault image --rate 0.33`. In 1–2 minutes Netra posts `🔴 Critical`; the agent replies in the
   thread; the Temporal UI shows the workflow and each activity as it completes.
4. **Kill the worker** (Ctrl-C) during an investigation step. Restart it; the history resumes from the last finished
   step.
5. The proposal appears. Kill the worker again, click Approve while it is down, restart it: the decision was held by
   Temporal, and the thread shows one "applied".
6. Watch the verification minutes. Netra's `🟢 Resolved` arrives. The postmortem posts.
7. Optional: restart the worker with a patched change while an incident waits, to show versioning.

Fallback if Netra's alert is late on the day: `uv run launchkit oncall inject` posts a saved copy of a real Netra
message (from spike 1) into the channel through a separate incoming webhook, labelled as injected, so the rest runs
unchanged. Slack's retries already showed duplicates are real; `inject --times 10` shows ten copies becoming one
incident.

## 9. Checks

`checks/test_oncall.py`, marker `oncall`, run with `uv run launchkit check oncall`. Uses
`WorkflowEnvironment.start_time_skipping()`, a fake Slack (records posts, lets the test click), a fake Netra (canned
traces built from spike 4's saved responses, and a per-minute error-rate and count series the test controls), and a
scripted model returning fixed decisions. No network at test time; `uv run python -m launchkit.check_setup` fetches
Temporal's test server once.

1. One incident end to end: alert → investigate → propose → approve → apply once → verify recovered → postmortem.
2. Kill mid-fix: `apply_action` writes the flag then raises before returning; on retry the change log has one entry
   and the thread one "applied".
3. Ten copies of the same Netra message → one workflow, one timeline line.
4. Critical, then escalated/back-to-warning/resolved messages → all on one incident's timeline, no second workflow.
5. No approval: page after `APPROVAL_TIMEOUT`, closed as expired after the second wait; no flag change.
6. Recovered while waiting: re-check finds the rate under threshold with traffic; no flag change.
7. Agent says fixed, check disagrees: the series stays high after apply → not recovered, page.
8. Quiet minutes (count under `MIN_REQUESTS`, rate 0) during verification → not recovered.
9. Disallowed action: the scripted model proposes `restart_server` → escalated, nothing executed.
10. Parser: the saved real Netra messages (spike 1) parse to the right level, transition, name and window; an
    online-eval message and a non-Netra message start nothing.

Plus one LaunchKit-side test, no Temporal, through `run_main` with `fake:good` and `FakeImages`, spans captured with
`InMemorySpanExporter` as `checks/test_obs.py` does: fault on → the `turn` root span has an `exception` event and the
`generate_image` span carries `image.provider=gpu`; flag to `litellm` → no exception events.

## 10. Build order

1. Spikes (section 12), saving every real payload as a fixture.
2. LaunchKit side: `runtime_flags.py`, the fault, the `generate_image` span, `LAUNCHKIT_SERVICE`, poster traffic, the
   LaunchKit-side test. Confirm in Netra that the error rate moves and the alert posts.
3. Listener and parser against the saved messages (test 10).
4. Workflow with fake activities and the checks (tests 1–9).
5. Real activities: MCP investigation, Slack posts, error-rate reads, postmortem.
6. Full dry run of the runbook, then the timing pass.

## 11. Where each plan stop shows up

| Stop | Shown by |
|---|---|
| 1 Why long-running | The incident: model picks steps, steps depend on each other, outlasts a process, waits for approval and recovery |
| 2 Durable execution | Temporal history; model decisions, clock and metric reads as activities; kill and resume |
| 3 Safe actions | Change-log key and check-first in `apply_action`; check-first Slack posts; dedupe and grouping of Netra messages |
| 4 Waiting | `wait_condition` with timeout, page on expiry, re-check on wake, verification window |
| 5 Versioning | Pinned prompt and model; `workflow.patched`; the fix is a flag, not a deploy |
| 6 Guardrails | `ALLOWED_ACTIONS`, caps, retries and timeouts per activity, `oncall_enabled` kill switch, the Slack thread as the live timeline |
| 7 Context | `timeline.md`, a fresh model session per step |
| 8 Verification | `checks.py` recovery check the model can't reach, quiet minutes failing; postmortem from the timeline |
| 9 Build or adopt | Temporal here vs the hand-built `launchkit/jobs/` from earlier sessions; what Temporal didn't give us: keys, checks, proof |
| 10 Hands-on | Section 8 runbook and section 9 checks |

## 12. Still to confirm by running it (spikes, first)

The source answers how each piece works; these confirm our project's settings and save real payloads as fixtures.

1. **Alert rule and Slack message.** Create the rule (section 7). Note the shortest evaluation interval and window the
   UI accepts. Run the fault and save every message it posts (Critical, Escalated, Back to warning, Resolved) from
   `conversations.history` as `fixtures/oncall/netra_alert_*.json`. Note the Netra app's `bot_id`.
2. **The failure counts.** With the fault on, confirm in Netra that the failing traces show `has_error` and the
   `generate_image` span has `image.provider` under metadata.
3. **Feature flags and error-rate reads.** Call `Netra.dashboard.query_data` (Error Rate, Percentage, minute,
   service and environment filters) and a request count the same way; save both responses. If it returns `None`,
   check `PUBLIC_ENDPOINTS` and fall back to `netra_query_metrics`. Confirm `netra_query_metrics` appears in the MCP
   tool list (`CUSTOM_DASHBOARD`).
4. **MCP from an Agno agent.** Connect Agno's MCP tools to `NETRA_MCP_URL` with the `x-api-key` header and the
   allowlist in 6.4. Run `netra_query_traces` with `has_error` and the service filter, then `netra_get_trace_by_id`;
   save both responses. Confirm the agent can name the exception and the provider.
5. **Timing.** Fault on → Slack post, and fix → Netra `Resolved`. These set the demo's pacing and `VERIFY_DELAY`.

## 13. Calls made in writing this (check these)

- Listener and worker are separate processes; the demo kills the worker only.
- Approval timeout 10 min, then a page and one more 10 min, then close as expired.
- Verification: 1 min delay, then 3 completed minutes each under 5 % with at least 10 requests.
- No automatic rollback when verification fails: page a person.
- Netra messages are grouped by project and alert name, deduped by transition and time; no cooldown (Netra sends no
  repeats while breaching).
- One allowed action (`switch_image_provider`), at most one action per incident.
- Poster traffic uses `fake:good` so the harness draws the picture and errors reach the root span; only the on-call
  agent's model is real. Images are fakes named after providers.
- A dedicated Service, `launchkit-oncall-demo`, filters the alert and the readings; the worker traces as
  `launchkit-oncall-agent`.
- Agent model `gpt-4.1` through the LiteLLM proxy.

## 14. Left to the builder

File layout inside `launchkit/oncall/`, the system prompt wording, the Slack message copy and Block Kit layout, the
exact shape of `open.json` and `seen.jsonl`, activity retry details beyond those listed, and whether `launchkit fault`
is a CLI subcommand or a script.

## 15. As built (18 December 2026)

What changed from the design above, and what running it showed. Everything here was seen in a live run unless it says otherwise.

**Differences from the design**

- **Slack headers use shortcodes**, not emoji: `:red_circle: Critical: <name>`. The parser takes either. The Netra bot is found by its
  `bot_id` (`NETRA_SLACK_BOT_ID`); the channel is private, so the listener needs `groups:history` and the event `message.groups`.
- **The agent reads LaunchKit's code** (section 2 said it never would): `search_code` and `read_source` are read-only, limited to
  `launchkit/` and `workspaces/`, refuse `.env`, `data/` and path tricks, and every file opened is a `read` line on the timeline. It
  still never edits code or applies anything beyond the one allowed action. A patch in the postmortem is labelled unverified.
- **A second scenario**: a code bug (`launchkit fault code`) that no allowed action fixes, so the agent escalates. It is the one that
  shows the limits.
- **Short ids** (`INC-0007`) for people; the workflow id stays the long one. `launchkit oncall status` and `show`.
- **What Slack shows** is a status card that changes in place, a step checklist, a proposal card whose buttons are replaced by the
  decision, a line per verified minute, a red page, and a structured postmortem (section 6.6 was one post per event).
- **What Temporal shows**: summary and details, a current-details panel, search attributes, memo, a `state` query with the whole incident,
  labelled activities and timers. **Netra** shows one trace per incident from the listener to the last activity (the Temporal
  OpenTelemetry interceptor plus spans for each MCP call, code read, Slack post and the flag write).
- **Model routes**: KeyValue's LiteLLM proxy (default), your own OpenAI key (`ONCALL_OPENAI_DIRECT=1` on the worker), and
  `ONCALL_MODEL=scripted` (the same Netra reads, no model).
- **`doctor`, `setup-alert`, `e2e`** so a team can set up, check and run the whole thing with a pass/fail report.
- **Verification** reads the minute's own bucket from `Netra.dashboard.query_data` (a one-minute query returns two buckets, the second
  zero-filled, and the response is wrapped in `{"success", "data": {"data": [...]}}`).

**What the live runs found, and fixed**

- A stale `open.json` entry (an incident terminated before it could close) made the next alert join a dead run: `route()` now asks
  Temporal whether the incident is running, and the Approve handler refuses a click on one that isn't.
- A down model made the workflow fail silently: a failed step or postmortem now escalates and closes.
- The real model **invented a number** (it copied an example count from the prompt), **overstated** a partial failure as "all requests"
  and "outage", **miscounted** because a long trace list was cut silently, and called a code line that assumes data "not a code bug".
  Fixes: no example numbers in prompts, a rule to report numbers and say "likely" for inferences, true counts computed from the full
  result with a visible `[CUT]` marker, and a rule that a code line assuming data is a code bug. Prompt version `oncall-v4`.
  **v4 is unit-tested but not run live.**
- Netra only notifies when a rule changes state, and an alert that is still firing starts no new incident. A fault left on after an
  incident closes starts another one at Netra's next state change.

**Not done**: the kill-the-worker rehearsal live, versioning a running incident (`workflow.patched`), a check for the kill switch, and
a run through the KeyValue proxy (the real-model runs used a personal OpenAI key).
