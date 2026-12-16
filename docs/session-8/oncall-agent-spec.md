# Session 8 spec: the LaunchKit on-call agent

Status: approved design, ready to plan · 16 December 2026 · Branch `session-08-long-running`

## 1. What we are building and why

Session 8 teaches long-running agents (see the session plan, "Long-running agents: an on-call agent for LaunchKit",
ten stops). The session team builds **one complete, working on-call agent** in this repo and demos it live, end to end.

The demo story, one incident:

1. LaunchKit is serving poster requests. A fault switch makes about a third of image generations fail on the main
   image provider (`gpu`).
2. Netra's error-rate alert rule fires and posts to the Slack channel `#launchkit-oncall`.
3. The on-call worker sees the alert in Slack, opens **one** incident, and replies in the alert's thread: "Investigating".
4. The agent investigates through the **Netra MCP** (failing traces, their spans, the error messages) and keeps an
   incident timeline file.
5. It posts its finding and a proposed fix in the thread: "Image generations fail on provider `gpu`. Switch to
   `litellm`." with **Approve** and **Reject** buttons.
6. It waits, costing nothing, until an approver clicks. On wake it re-checks the facts before acting.
7. It applies the fix **exactly once**: one write to a runtime flag that the LaunchKit server reads on every call.
8. It watches the error rate for a verification window. A check in code, not the agent, decides "recovered".
9. It posts a postmortem built from the timeline and closes the incident. If it is not recovered, or nobody approves
   in time, it pages a person.

During the demo we also kill the worker mid-fix and show the fix still happens once.

Why this shape: each step is one of the plan's stops made concrete (section 10 maps them). The model chooses the
investigation steps; everything that touches production goes through code the model can't change.

## 2. Goals, non-goals, anti-goals

Goals
- A live demo on real LaunchKit traffic, real Netra alerts, real Slack, a real model making the decisions.
- The same incident runs offline in a check with a fake clock (Temporal's time-skipping test environment), fakes for
  Slack, Netra and the model, in seconds.
- Kill the worker at any point; on restart the incident carries on and no action happens twice.
- Ten alerts for one failure make one incident.

Non-goals
- The agent writing or deploying code. Its fixes are runtime setting changes from an allowed list. It may *suggest*
  a code change in the postmortem.
- A general incident platform: one alert rule, one fault, one allowed fix is enough. The allowed-action list exists so
  it can grow, not so we fill it.
- A UI of our own. Slack is the interface; the Temporal web UI shows the step log.
- Running in production or on a shared server. One laptop, a Temporal dev server, a Slack app.

Anti-goals (it "works" but the demo fails)
- The agent says "resolved" and nothing in code checked it.
- The fix is applied twice (two writes, two Slack "applied" messages) after a restart or a double click.
- The agent acts on a 20-minute-old approval when the system already recovered by itself.
- Limits that live only in the prompt.
- A demo that only works with a scripted model: the model's decisions must be real.

## 3. Constraints we found

Netra (docs at https://docs.getnetra.ai, checked 16 December 2026)
- Alert rules are created in the Netra UI only (Alert Rules → Create Alert Rule): scope Trace or Span, metric
  Error Rate ("percentage of failed requests"), operator, threshold, optional time window, optional filters
  (Model, Tenant ID, Environment, Service). Contact points available for alerts today: **email and Slack**.
- The Slack alert message format is not documented, but we have seen one (an online-eval alert, 16 December 2026,
  in the "Amal Test" project). What it shows:
  - It is posted by the Slack app **Netra** (APP badge) as a rich message: an orange side bar, so the content sits in
    an attachment's blocks, not in the message's plain `text`. The parser must read `attachments[].blocks` (and fall
    back to `text`).
  - Title: `<status emoji> <transition>: <alert name>`, e.g. `🟠 Back to warning: 2222…`. Then one sentence of summary.
  - Fields: Online eval, Organization, Project, Scope, and a time ("Downgraded at Dec 16, 2026 at 5:15 AM UTC").
  - Sections "Recovered" and "Still breaching", each listing checks as: metric name, its threshold in words
    ("Critical when below 50% for 30 days"), a status dot (🟢/🟠/🔴) and the value ("51.14%").
  - Rules have **two levels, warning and critical**, and Netra posts on **state changes** (breach, upgrade,
    downgrade, recovered), not on every evaluation.
  - The link is a **View Alert** button (the alert's page in Netra), not a trace link. The agent finds the traces
    itself through the MCP.
  The error-rate alert we will use may label its fields differently ("Metric" instead of "Online eval"). Spike 1 still
  captures one as raw JSON before the parser is written.
- Because posts are state changes, one incident sees a few messages (warning, then critical, then back to warning,
  then recovered), not a flood. The intake still groups them into one incident.
- Trace queries from code: the SDK `Netra.usage` API has no error or status field. The **Netra MCP** has
  `netra_query_traces` (with `has_error`, time range, session/user filters, cursor paging), `netra_get_trace_by_id`
  (all spans of a trace) and `netra_get_session_details`. Endpoint `https://api.getnetra.ai/mcp`, header `x-api-key`.
  Session 6 used it (`docs/session-6/reference.md` §5–6, `scripts/dashboards.py` has a raw JSON-RPC client).
- Error rate from code: `Netra.dashboard.query_data(scope=..., metrics=Metrics(measure=Measure.ERROR_RATE, ...),
  filter=FilterConfig(start_time, end_time, group_by=MINUTE, filters=[...]))`. The response is an undocumented dict
  (spike 3).

LaunchKit today
- Image provider: `image_provider()` in `launchkit/adapters/gpu_images.py` reads the env on every call
  (`gpu` | `litellm` | `placeholder`); `RealImages.generate` in `launchkit/adapters/image_providers.py` branches on it.
  Nothing fails over by itself. `make_images` returns `FakeImages` when `settings.image_mode == "fake"`.
- `Settings` (`launchkit/settings.py`) is frozen and read once at import. The worker is a different process, so it
  can't change the server's env: the fix needs a shared flag file read per call (section 6.1).
- Tracing: `launchkit/observability.py` (`netra-sdk==1.3.0`), root span `turn`, ids on every span. A tool that raises
  inside Agno may be turned into a tool result and **not** mark the trace as failed. We must make a failed image
  generation mark its span and the turn as errors, or Netra's error rate never moves (spike 2).
- Models go through the LiteLLM proxy with the OpenAI client and Agno (`launchkit/adapters/models.py`). No anthropic
  SDK. Agno has MCP tools support; `mcp>=1.20` is already a dependency.
- Traffic: `scripts/traffic.py` runs research turns with a scripted or real model and `image_mode="fake"`. It makes no
  images, so we need poster traffic (section 6.2).
- Existing pieces we do **not** reuse for the agent: `launchkit/jobs/` (hand-built step log) and `ask_on_page`
  (blocking approval). Temporal replaces both for this worker. They stay as the "hand-built" contrast for stop 9.

Slack
- Socket Mode (outgoing websocket): no public URL or tunnel. Needs an app-level token (`connections:write`), a bot
  token, interactivity on, and the bot invited to `#launchkit-oncall`.
- Bot scopes: `channels:history` (to see Netra's message), `chat:write`, `users:read` (to show who approved).
  Events: `message.channels`.

Repo
- Python ≥ 3.12, `uv`. New dependencies: `temporalio`, `slack_bolt`. The Temporal CLI (`brew install temporal`) runs
  the dev server: `temporal server start-dev --db-filename data/temporal.db` (UI on http://localhost:8233).

## 4. Approaches considered

Trigger (picked: **Slack Socket Mode**)
- Slack: Netra posts to a channel, our bot listens over Socket Mode; the incident thread, approval buttons and paging
  all live in Slack. Costs a Slack app and parsing an undocumented message.
- Email: poll a mailbox with `imaplib`. Slow, fiddly auth, approval has to live elsewhere.
- Poll Netra's error rate ourselves: most reliable, but Netra's alert rule is no longer what wakes the agent.
- Whatever the trigger, it becomes one `AlertReceived` value. Checks inject that value directly.

The fix (picked: **runtime setting change from an allowed list**)
- Settings change: one flag write, easy to make idempotent, check and undo. How AI SRE products act mid-incident.
- Code change: matches "propose a fix" literally, but brings a deploy mid-incident, minutes-long test runs, repo write
  access, and limits that live in code the agent can edit. Rejected; the postmortem may suggest code changes.

Durable execution (picked: **Temporal**)
- Hand-built on `launchkit/jobs/`: every part visible, ours to maintain.
- DBOS: library, state in a database, hides the parts.
- Temporal: dev server alongside the app; workflow history, durable timers, signals, retries and a time-skipping test
  environment built in; its web UI shows the step log live. The industry reference (Cursor, Replit, Strada, Town).
  Picked by the session lead. The hand-built `jobs/` code stays the contrast for stop 9.

## 5. Architecture

Four processes on one laptop:

```
 poster traffic (scripts/oncall_traffic.py) ──spans──▶ Netra ──alert──▶ Slack #launchkit-oncall
   runs run_main in its own process,                                      │ (Socket Mode)
   reads data/runtime/flags.json per call                                 ▼
                                               Slack listener (uv run launchkit oncall listen)
                                                 alerts in, button clicks in → Temporal signals
                                                              │
                                                              ▼
                                        Temporal dev server (temporal server start-dev)
                                                              ▲
                                                              │
                                               Temporal worker (uv run launchkit oncall worker)
                                                 IncidentWorkflow + activities (Slack posts, Netra, model, flags)
```

- The LaunchKit "production" is the traffic script itself: like `scripts/traffic.py`, it calls `run_main` in its own
  process. `launchkit ui` is not in the incident path and need not run. Whichever process calls `run_main` reads the
  flag file, raises the fault and marks the spans.
- **The listener and the worker are separate processes** (decided after review). The demo kills the *worker*: the
  listener stays up, so alerts and Approve clicks that arrive meanwhile become Temporal signals, which the Temporal
  server holds until the worker is back. Killing the listener is not part of the demo; on start it reads the channel
  history since its last saved `ts` (`data/incidents/listener.json`) and feeds any missed Netra alerts through the
  same signal-with-start, which dedupes. A click lost while the listener is down is recovered by clicking again: the
  buttons stay until the workflow records a decision.
- The traffic process and the worker share only `data/runtime/flags.json` and `data/incidents/`.
- New code lives in `launchkit/oncall/` (proposed layout, the builder may adjust):
  `intake.py` (Slack listener, alert parsing), `workflow.py` (IncidentWorkflow, no I/O),
  `activities.py` (everything with I/O), `actions.py` (the allowed actions), `checks.py` (recovery check),
  `timeline.py`, `slack_out.py`, `netra.py` (MCP client and error-rate query), `worker.py` (starts both halves).
  Plus `launchkit/runtime_flags.py`, used by both sides.
- CLI: `launchkit oncall listen` and `launchkit oncall worker`. `launchkit fault image --rate 0.33` / `launchkit fault clear` set and
  clear the fault (writing the flag file).

## 6. Components

### 6.1 Runtime flags and the fault

`data/runtime/flags.json`, read on every call, written atomically (temp file + rename, as `launchkit/jobs/record.py`
does):

```json
{
  "image_provider": "gpu",
  "fault": {"image": {"provider": "gpu", "fail_rate": 0.33}},
  "oncall_enabled": true,
  "changes": [
    {"key": "incident-netra-image-errors-20261216-1:switch_image_provider", "field": "image_provider",
     "from": "gpu", "to": "litellm", "by": "oncall", "approved_by": "U123", "at": "2026-12-16T10:42:00Z"}
  ]
}
```

- `image_provider()` reads `flags.json` first, then the env as today. A missing file means today's behaviour.
- The fault is keyed to a provider: when the active provider is `fault.image.provider`, generation raises
  `ImageProviderError("provider gpu: upstream 503")` with probability `fail_rate`. Switching provider recovers.
- The demo does **not** need the real GPU or paid image calls: `make_images` returns `FakeImages` for
  `image_mode="fake"` (also for `placeholder` or no image key). `FakeImages` ignores the provider today; make it read
  the provider flag and apply the fault, so "gpu" and "litellm" are both fakes with different names and the fault applies
  to "gpu" only. (The plan: "the clock and the generators are fake; the model's decisions are real.")
- A failed generation sets the image span to error (`span.set_error(...)`, attribute `image.provider`) and the `turn`
  span to error, so the trace counts as failed for Netra. Spike 2 confirms Netra counts it.
- `changes` is the change log. Each change carries the idempotency key. Applying a change whose key is already in the
  log is a no-op that returns the logged result.

### 6.2 Poster traffic

`scripts/oncall_traffic.py`: a steady stream of poster turns through `run_main` (like `scripts/traffic.py`), each
calling `generate_image`, with `NETRA_ENV=production`, one service/environment the alert rule filters on. Roughly one
turn every 3–5 seconds across 3 workers, so a 5-minute window has 60+ traces. To keep it cheap and deterministic the
traffic uses a scripted model that always calls `generate_image` (add one to `launchkit/adapters/fakes.py` if no
existing fake does). Only the on-call agent uses a real model.

### 6.3 Alert intake

- The Slack listener watches `#launchkit-oncall` for messages from Netra's integration (match the bot/app id from
  spike 1, configured as `NETRA_SLACK_BOT_ID`). It parses them into:
  `AlertReceived(alert_name, project, transition, level, checks, at, alert_url, slack_channel, slack_ts, raw)`, where
  `transition` is the title's word(s) before the colon, `level` is `critical` | `warning` | `recovered` (from the title
  and the status dots), `checks` is the list of `(metric, threshold_text, level, value)` under "Still breaching", and
  `alert_url` is the View Alert link.
  - A message whose level is `warning` or `critical` opens or joins an incident.
  - A `recovered` message never opens one. For an open incident it is a signal `netra_recovered`, noted in the
    timeline. It is **not** the verification: our check in code still decides.
  - Unparseable Netra messages are logged and answered in-thread with "Could not read this alert" (no incident).
- **Incident key**: `incident-<slug(project)>-<slug(alert_name)>`. The intake calls Temporal **signal-with-start** on workflow id
  `incident-<slug>`: if no incident for that rule is running it starts one, otherwise it signals `alert_repeated`
  to the running one. Ten alerts in a minute → one workflow, alert count 10. This is stop 3's grouping.
- **Cooldown after close** (decided after review): Netra's 5-minute window can keep alerting after a 3-minute
  verification closes the incident, and may post a "resolved" message. For `COOLDOWN` (15 min) after an incident
  closes as recovered, alerts for the same rule are only noted in the closed incident's thread and timeline, with no
  new incident. Netra "resolved" messages are noted the same way and never start an incident. After the cooldown, a
  new alert starts a new incident. An incident closed as *not* recovered or *handed to a person* has no cooldown.
- Workflow id reuse: once an incident is closed and the cooldown has passed, a new alert for the same rule starts a new incident. Make the
  workflow id unique per incident by suffixing a date-time when starting, and let the listener find the running one
  with a lookup (a small `data/incidents/open.json` index, or a Temporal visibility query). Builder's choice; the
  check in section 9 decides it works.
- Button clicks (`approve` / `reject`) → signal `decision(approved: bool, user_id, clicked_at)` to the workflow id
  carried in the button's value. Only Slack users in `ONCALL_APPROVERS` count; others get an ephemeral "not an
  approver". The workflow ignores any decision after the first.

### 6.4 IncidentWorkflow (Temporal)

The workflow holds no I/O. Every model call, Netra read, Slack post, flag write and file write is an activity, so its
result is saved in the workflow history and replay never re-runs it. Time comes from `workflow.now()`. That is stop
2's "the model's decisions and the clock and metric reads are saved as steps".

Input, pinned at start (stop 5): the alert, `prompt_version`, `model`, `limits`, `allowed_actions` version.

States and steps:

1. **Open** — activity `open_incident`: create `data/incidents/<id>/timeline.md`, reply in the alert's thread
   "Investigating <rule>, incident <id>". Saves the thread `ts`.
2. **Investigate** — loop, at most `MAX_STEPS` (8). Each iteration is one activity `investigate_step(incident_id,
   step_no)`: a **fresh** model session (no chat history) with the system prompt, the timeline file, and read-only
   tools: `netra_query_traces`, `netra_get_trace_by_id`, `netra_get_session_details`, and `read_flags`. It returns a
   structured decision:
   `{"next": "investigate" | "propose" | "escalate", "finding": str, "evidence": [trace ids], "action": {...} | null}`.
   The activity appends the step's finding and evidence to the timeline (keyed by step number, so a retried activity
   does not append twice). The workflow posts a one-line progress note to the thread per step (activity).
   Out of steps without a proposal → escalate.
3. **Propose** — validate `action` against `ALLOWED_ACTIONS` **in code** (unknown action or argument → escalate,
   never execute). Post the proposal with Approve/Reject buttons.
4. **Wait for approval** — `workflow.wait_condition(decision received, timeout=APPROVAL_TIMEOUT)`. The worker holds
   nothing while it waits; Temporal keeps the timer. Re-alerts during the wait only bump the counter and add one
   timeline line.
   - Rejected → note in thread, escalate (page), close as "handed to a person".
   - Timeout → page `ONCALL_PAGE_USER` with an @mention, keep waiting once more for `APPROVAL_TIMEOUT`, then close
     as "expired, handed to a person". (stop 4's expiry and escalation)
5. **Re-check on wake** — activity `recheck(action)`: read the current error rate and current flags. If the error rate
   is already under the threshold, or the flag already has the target value, post that and skip to Verify without
   acting. (stop 4: act on current facts)
6. **Apply** — activity `apply_action(action, key="<incident id>:<action name>")`. Check-first: if the key is in the
   change log or the flag already holds the target value, return "already applied". Otherwise write the flag. Kill
   switch: if `oncall_enabled` is false, refuse and escalate. Retry policy: 3 attempts, then escalate. At most
   `MAX_ACTIONS` (1) applied per incident, counted in workflow state.
7. **Verify** — every 30 s for `VERIFY_WINDOW`, activity `read_error_rate(window=last 1 minute)`. The check in
   `checks.py` says recovered only when **every** reading in the window is under the threshold and there was traffic
   (a reading with zero traces fails, so "no traffic" never passes as "fixed"). The model has no tool that touches
   this. Not recovered → page a person with the timeline, close as "not recovered". No automatic rollback: going
   back to the failing provider can't help; a person decides.
8. **Postmortem** — activity `write_postmortem`: a fresh model session reads the timeline and writes
   `data/incidents/<id>/postmortem.md` (what fired, cause with trace evidence, action, who approved, verification
   readings, suggested code change if any). Post a summary and the file to the thread. Close.

Limits, all in code (stop 6), in `launchkit/oncall/limits.py`:

| Limit | Demo value | Test value |
|---|---|---|
| `MAX_STEPS` investigation steps | 8 | 8 |
| `MAX_ACTIONS` per incident | 1 | 1 |
| `MAX_COST_USD` per incident (sum of model usage from LiteLLM responses) | 0.50 | — |
| `APPROVAL_TIMEOUT` | 10 min | 10 min (skipped) |
| `VERIFY_WINDOW` | 3 min | 3 min (skipped) |
| `COOLDOWN` after a recovered close | 15 min | 15 min (skipped) |
| activity timeouts | model 60 s, Netra 30 s, Slack 10 s | same |

Exceeding a cap escalates; it never fails silently.

`ALLOWED_ACTIONS` for the demo: `switch_image_provider(to: "litellm" | "placeholder")`. One entry is enough.

### 6.5 Timeline file (stop 7)

`data/incidents/<id>/timeline.md`, append-only, one line per event:
`10:41:12  alert   Netra "Image errors > 20%" value 33% (count 1)`,
`10:41:40  step 1  12 of 36 traces since 10:36 failed; all on span generate_image, provider gpu; evidence t_ab12, t_cd34`,
`10:43:05  propose switch_image_provider(to=litellm)`, `10:51:30  approved by @maya`, `10:51:31  applied (key …)`,
`10:54:31  verify  6/6 readings under 20% (max 2.1%)`.
Each investigation step reads this file, not a chat history. It is the agent's memory and the postmortem's source.
Lines are keyed (step number or activity key) so a retry never writes a line twice.

### 6.6 Slack out

All posts are threaded under the Netra alert message. A post that must not repeat (proposal, "applied", page,
postmortem) is an activity that first checks the thread for a message carrying its key in `metadata`
(`chat.postMessage` `metadata.event_payload.key`) and skips if present. This is "save the message before sending it"
done check-first (stop 3).

### 6.7 Versioning (stop 5)

- Workflow input pins `prompt_version` and `model`; activities use the pinned values, not current settings.
- Workflow code changes during a running incident use `workflow.patched("<change-id>")`, so running incidents
  replay on the old path. The demo's "deploy mid-incident" (good to cover): restart the worker with a patched change
  while an incident waits for approval, and show it carry on.
- The agent's own fix is a flag change, not a deploy, so the worker never restarts because of its own fix.

## 7. Configuration

`.env` additions:

```
TEMPORAL_ADDRESS=localhost:7233
TEMPORAL_TASK_QUEUE=oncall
SLACK_APP_TOKEN=xapp-...
SLACK_BOT_TOKEN=xoxb-...
ONCALL_CHANNEL=C0123456789
NETRA_SLACK_BOT_ID=B0123456789        # from spike 1
ONCALL_APPROVERS=U111,U222
ONCALL_PAGE_USER=U111
ONCALL_MODEL=gpt-4.1                  # via the LiteLLM proxy
NETRA_MCP_URL=https://api.getnetra.ai/mcp
```

Netra project: use a project only the demo sends to, or, if it is shared with participants, give the demo traffic its
own app name / Service (`launchkit-oncall-demo`) and filter on it in the alert rule **and** in every `query_data` and
MCP query the worker makes. Otherwise anyone else's traffic moves the error rate and the verification readings.

Netra alert rule (UI): name "LaunchKit image errors", scope Trace, Error Rate > 20 %, time window 5 minutes (or the
nearest Netra offers), filter Environment = production and Service = `launchkit-oncall-demo`, contact point Slack →
`#launchkit-oncall`.

## 8. Demo runbook (target ~15 minutes on stage)

1. Terminals: `temporal server start-dev --db-filename data/temporal.db`, `uv run launchkit oncall listen`,
   `uv run launchkit oncall worker`, `uv run python scripts/oncall_traffic.py --minutes 30`. Browser: Netra, Temporal UI,
   Slack.
2. Healthy traffic for a few minutes: error rate near 0.
3. `uv run launchkit fault image --rate 0.33`. Netra alert fires within the window; Slack shows it; the agent replies
   in the thread; Temporal UI shows the workflow and each activity as it completes.
4. Proposal appears. **Kill the worker** (Ctrl-C) during an investigation step, or click Approve while it is down,
   restart it, show the history resumes and the thread shows one "applied". The listener stays up throughout.
5. Approve. Watch verification readings. Postmortem posts.
6. Optional: during step 4, fire extra alerts (or show Netra re-posting) to show one incident; restart the worker with
   a patched change to show versioning.

Fallback if Netra's alert is slow on the day: `uv run launchkit oncall --inject-alert` posts a copy of a captured
Netra message into the channel (marked as an injected test), so the rest of the flow runs unchanged.

## 9. Checks

`checks/test_oncall.py`, marker `oncall`, run with `uv run launchkit check oncall`. Uses
`temporalio.testing.WorkflowEnvironment.start_time_skipping()`, a fake Slack (records posts, lets the test click),
a fake Netra (canned traces and an error-rate series the test controls), and a scripted model returning fixed
decisions. No network at test time. `start_time_skipping()` downloads Temporal's test server once on first use;
`uv run launchkit check oncall` triggers that download in setup (`check_setup`), so the check itself runs offline.

1. One incident end to end: alert → investigate → propose → approve → apply once → verify recovered → postmortem.
   Flag changed once, one "applied" post, incident closed recovered.
2. Kill mid-fix: `apply_action` writes the flag then raises before returning (simulated worker death); on retry the
   change log has exactly one entry and one "applied" post.
3. Ten alerts → one workflow with alert count 10.
4. No approval: page after `APPROVAL_TIMEOUT`, closed as expired after the second wait; no flag change.
5. Recovered while waiting: re-check finds the rate under threshold; no flag change.
6. Agent says fixed, check disagrees: error-rate series stays high after apply → not recovered, page, not closed as
   recovered.
7. Disallowed action: the scripted model proposes `restart_server` → escalated, nothing executed.
8. Zero traffic during verification → not recovered.
9. Alert for the same rule within `COOLDOWN` after a recovered close → noted, no new incident; after `COOLDOWN` → new
   incident.

Plus one integration test for the LaunchKit side, no Temporal, through `run_main` with `FakeImages`: fault on →
generations on `gpu` fail and the `turn` span is an error; flag to `litellm` → they succeed.

## 10. Where each plan stop shows up

| Stop | Shown by |
|---|---|
| 1 Why long-running | The incident: model picks steps, steps depend on each other, outlasts a process, waits for approval and recovery |
| 2 Durable execution | Temporal history; model decisions, clock and metric reads as activities; kill and resume |
| 3 Safe actions | Change-log key + check-first in `apply_action`; check-first Slack posts; signal-with-start grouping |
| 4 Waiting | `wait_condition` with timeout, page on expiry, re-check on wake, verification window |
| 5 Versioning | Pinned prompt/model in input; `workflow.patched`; fix is a flag, not a deploy |
| 6 Guardrails | `ALLOWED_ACTIONS`, caps, retries/timeouts per activity, `oncall_enabled` kill switch, Slack thread as live timeline |
| 7 Context | `timeline.md`, fresh model session per step |
| 8 Verification | `checks.py` recovery check the model can't reach; postmortem from the timeline |
| 9 Build or adopt | Temporal here vs the hand-built `launchkit/jobs/` from earlier sessions; what Temporal didn't give us: keys, checks, proof |
| 10 Hands-on | Section 8 runbook and section 9 checks |

## 11. Unknowns to settle first (spikes, before building the workflow)

1. **Netra's Slack alert message**: the eval-alert screenshot (section 3) gives the layout, but the parser needs raw
   JSON. Create the error-rate rule, force it with a short fault, and save every message it posts (breach, level
   change, recovered) from `conversations.history` as `fixtures/oncall/netra_alert_*.json`. Write the parser against
   those. Note the Netra app's `bot_id` for `NETRA_SLACK_BOT_ID`.
2. **Does Netra count our failure?** With the fault on, confirm the traces show as errors and the Error Rate metric
   moves. If Agno swallows the tool error, set the span/turn error ourselves (6.1).
3. **Error-rate query from code**: call `Netra.dashboard.query_data` for ERROR_RATE by minute and save a response
   fixture. Note ingestion lag; if lag is over a minute, widen `VERIFY_WINDOW` or read our own counts as a second
   source (decide then).
4. **Netra MCP from an Agno agent**: list tools, call `netra_query_traces` with `has_error` and a time range, save
   the schema. Confirm the agent can find the failing span and its error message.
5. **Alert timing**: how long from fault-on to Slack post. This sets the demo's pacing.

## 12. Calls made in writing this (check these)

- Listener and worker are separate processes; the demo kills the worker only.
- Approval timeout 10 min, then a page and one more 10 min, then close as expired.
- Verification: every 30 s reading under threshold for 3 min, and zero traffic counts as failing.
- No automatic rollback when verification fails: page a person.
- 15-minute cooldown after a recovered close.
- One allowed action (`switch_image_provider`), at most one action per incident.
- Poster traffic uses a scripted model; only the on-call agent's model is real. Images are fakes named after providers.
- Dedicated Netra project or Service filter for the demo.
- Agent model `gpt-4.1` through the LiteLLM proxy.

## 13. Left to the builder

File layout inside `launchkit/oncall/`, the system prompt wording, the Slack message copy and Block Kit layout, how
the listener finds the running incident (index file or Temporal visibility), activity retry details beyond those
listed, the fake for poster traffic, and whether `launchkit fault` is a CLI subcommand or a script.
