# Session 8 runbook: running the on-call agent

Everything below was built and checked offline (`uv run launchkit check oncall`, 23 checks) and run live with the scripted
investigator (`ONCALL_MODEL=scripted`). Not yet run live: the real model (it is behind the VPN) and the kill-the-worker
rehearsal. To check that it works, start with `verify.md`.

## One-time setup

1. **Temporal CLI**: `brew install temporal`. Check: `uv run python -m launchkit.check_setup --oncall` (also downloads the
   test server the checks use).
2. **`.env`** (see `.env.example`). Already added: `TEMPORAL_ADDRESS`, `TEMPORAL_TASK_QUEUE`, `NETRA_SLACK_BOT_ID`
   (`B0CT293A946`), `ONCALL_MODEL`. The MCP URL comes from `NETRA_OTLP_ENDPOINT`'s host
   (`api.demo.getnetra.ai` for this project); set `NETRA_MCP_URL` only to override it. **Fill in by hand**:
   - `ONCALL_APPROVERS`: Slack user ids (comma-separated) allowed to click Approve. Empty means nobody can approve.
   - `ONCALL_PAGE_USER`: the Slack user id that gets @mentioned when the agent pages.
   - `SLACK_BOT_TOKEN` (xoxb-), `SLACK_APP_TOKEN` (xapp-, `connections:write`), `ONCALL_CHANNEL` (the private channel id,
     it starts with `C`).
   - `NETRA_API_KEY` and `NETRA_OTLP_ENDPOINT` are already set.
   `LAUNCHKIT_SERVICE` is left unset in `.env`: the traffic script sets `launchkit-oncall-demo` and the worker sets
   `launchkit-oncall-agent` themselves.
3. **Slack app** (our on-call app, not Netra's): Socket Mode on; bot scopes `chat:write`, `groups:history` (the channel is
   private), `users:read`; event subscription `message.groups`; **Interactivity on** (the Approve/Reject buttons);
   the bot invited to the channel. Netra must keep posting through its own Slack app: Bolt ignores its own bot.
4. **Netra alert rule** "LaunchKit image errors": create it with `uv run launchkit oncall setup-alert` (needs a Slack contact
   point made in the Netra UI first; safe to run twice). In this project it was **created 18 Dec through the MCP** (id `8e5411d1-7bad-46cb-9333-2638c0b4a4c7`,
   contact point `launchkit-oncall-channel`): scope Trace, metric Error Rate (Percentage), filters Service =
   `launchkit-oncall-demo` and Environment = `production`; Critical above 20 % for 2 minutes; Warning above 10 % for
   2 minutes (optional); evaluation interval 60 s; contact point Slack to the channel. Org flags `TRACES`,
   `CUSTOM_DASHBOARD` and `PUBLIC_ENDPOINTS` on.
5. Confirmed 18 Dec: `Netra.dashboard.query_data` answers (per-minute error rate and count matched the 16 Dec spike), and
   all six read-only tools the agent uses, `netra_query_metrics` included, are in the MCP tool list.
   Spike alerts: `launchkit-oncall-alert-60s` filters on environment `oncall-spike`, so demo traffic never fires it.
   `launchkit-oncall-alert` (15 min) has **no filters** and fires on demo traffic, starting a second incident. It was
   **paused in the Netra UI on 18 Dec** (the MCP has no update or delete tool for alerts); keep it paused.

## The demo

First `uv run launchkit oncall doctor` (checks the setup, changes nothing). To run the whole thing as one command with a pass/fail
report: `uv run launchkit oncall e2e --scenario provider --scripted --auto-approve` (see `verify.md`).

Five terminals (all from the repo root):

```
temporal server start-dev --db-filename data/temporal.db      # UI: http://localhost:8233
uv run launchkit oncall listen
uv run launchkit oncall worker
uv run python scripts/oncall_traffic.py --minutes 30
uv run launchkit fault image --rate 0.33                       # when the room has seen healthy traffic
```

1. Let healthy traffic run for a few minutes (the error rate sits near 0).
2. `uv run launchkit fault image --rate 0.33`. About 1 to 2 minutes later Netra posts the Critical alert; the agent replies
   in its thread ("Investigating") and posts a note per step. Temporal UI: the workflow and each activity as it finishes.
3. **Kill the worker** (Ctrl-C) during an investigation step; start it again: the incident carries on.
4. The proposal appears with Approve and Reject. Kill the worker again, click Approve while it is down, start it: the
   click was held as a signal. The thread shows one "applied"; `data/runtime/flags.json` has one entry in `changes`.
5. Watch the verification minutes (three whole minutes after the fix, each needing 10 or more requests under 5 %
   errors). Netra's Resolved message lands on the timeline. The postmortem posts; files are in
   `data/incidents/<incident id>/` (`timeline.md`, `postmortem.md`).
6. Run it again: `uv run launchkit fault clear` (fault off, provider back to `gpu`, change log emptied), then step 2.

Fallback if Netra's alert is late: `uv run launchkit oncall inject` posts a saved real alert (labelled `[injected, not from
Netra]`) and routes it. `inject --times 10` shows ten copies becoming one incident. Fixtures: `critical`,
`critical_15min`, `resolved` in `fixtures/oncall/`. Note that the agent's investigation reads real traces from Netra, so
the fault and traffic must be running for the investigation to find anything.

## What the room sees in Slack

One thread under Netra's alert, built from a few messages that change in place (`launchkit/oncall/slack_view.py`):

1. **Status card** (coloured bar): `INC-0007 · <alert>`, status (Investigating, Waiting for approval, Applying the fix,
   Verifying recovery, then Recovered or Handed to a person), severity, start time, how long it has been open.
2. **Investigation**: one checklist, a line per step, with the files the agent opened and short trace ids as evidence.
3. **Proposed fix**: finding, the action as code, impact, how to undo, who can approve, when it expires. Approve asks to
   confirm. Once the workflow records the decision the buttons are replaced by "Approved by @you at 12:03".
4. **Fix applied**: the one write, with its change key.
5. **Verification**: a line per whole minute (`0.0% errors of 76 requests`), ticked when it passes the check in code.
6. **Page** (red), only when a person has to take over: @mention and the reason.
7. **Postmortem**: impact, cause, action, verification, follow-up, the proposed patch if the cause was a code bug
   (labelled unverified, not applied), cost, and buttons to Netra's traces, the agent's own traces and the Temporal run.

Seeing it from the terminal:

```
uv run launchkit oncall status            # the incidents: id, alert, Temporal state, how each ended
uv run launchkit oncall show INC-0007     # one incident: state, timeline, link to the Temporal run, postmortem path
temporal workflow show -w <incident id>   # Temporal's full event history (the long id is in `show`)
```

## What you see in Temporal (http://localhost:8233)

Beyond the event history (every activity with its input and result):

| Where | What |
|---|---|
| Top of the workflow page | **Summary** `INC-0007 · alert (critical, 27.59 %)` and **Details** (what Netra said, the Slack thread, the limits, the Netra link), set at start |
| **Current details** panel | Rewritten at every change: status, step, cost, latest finding, the proposal, the decision, the verification minutes, files read, outcome |
| Event history | Every activity and timer is labelled in words: "Investigate: step 2 of 8", "Waiting for an approver: 10 min, then a person is paged", "Read minute 07:22 from Netra (checked in code)" |
| Workflow list | Search attributes `ShortId`, `AlertName`, `Severity`, `IncidentStatus`, `Outcome`. Filter: `Outcome = "recovered"`, `ShortId = "INC-0007"`, `IncidentStatus = "waiting for approval"` |
| Memo | model, prompt version, approvers, page user, Slack channel and thread, Netra link |
| Queries tab, `state` | Everything in one click: findings, evidence, files read, proposal, decision, minutes, outcome, cost |

The worker and the listener register the search attributes on start (`temporal_view.register`), so a fresh dev server works.

## Traces in Netra

Three services in the same project, one trace per incident across the last two:

| Service | What it is |
|---|---|
| `launchkit-oncall-demo` | LaunchKit's poster traffic: the failing traces the alert counts |
| `launchkit-oncall-listener` + `launchkit-oncall-agent` | One trace per incident: the listener's `SignalWithStartWorkflow`, the workflow run, every activity (`RunActivity:investigate_step`, ...), and inside them each Netra MCP call, each file the agent read (`code.read_source`), each Slack post or update and the one flag write (`flags.apply_change`) |

Activity spans carry `oncall.short_id`, `oncall.alert` and `netra.session_id` (the INC id), so Netra groups an incident's
traces as one session. A step's span lists the failing LaunchKit trace ids it used in `oncall.evidence_traces`: paste one
into Netra to open that poster request. The agent's services send prompts and tool results (`NETRA_ENV` defaults to
`development` for them); the demo traffic stays `production`, with customer content redacted.

## The agent reads the code

`search_code` and `read_source` (`launchkit/oncall/code.py`) are read-only and limited to `launchkit/` and `workspaces/`:
they refuse `.env`, `data/`, `..`, absolute paths and anything else (Session 4's `resolve_in_workspace` does the path
check). Every file it opens or searches is a `read` line on the timeline. The postmortem writer has the same two tools, to
base a proposed patch on the real file. Nothing the agent reads is ever applied.

## Scenario 2: a bug in the code, which the agent can't fix

Same processes as above. Run `uv run launchkit fault clear` first, let healthy traffic run, then:

```
uv run launchkit fault code        # every Ember poster fails: Ember has two colours, the code expects three
```

Ember is about a third of the traffic, so the error rate passes the 20 % threshold the same way. The failures are an
`IndexError` in `launchkit/adapters/image_providers.py` (`accent_colour`), on whatever provider is in use. The agent:

1. finds the failed traces and opens one: the exception and `image.provider`;
2. checks who fails: every failure is tenant `ember`, other brands succeed on the same provider, and the exception is not
   an `ImageProviderError`: switching provider would not help;
3. **escalates**: pages `ONCALL_PAGE_USER` with the exception, the file and line from the stack trace, and which tenant
   fails. No Approve/Reject buttons, no flag change (`changes` stays empty). The postmortem says it was handed to a person.

What it does **not** do: read or edit LaunchKit's code. It only sees what Netra holds (the stack trace). A suggested code
change in the postmortem is the model's unverified inference from that. The fix is a person's: handle brands with fewer
than three colours in `accent_colour`. `fault clear` turns the bug off.

The agent's `read_flags` tool hides the `fault` switch, so it can't read the answer from the flags file. In
`ONCALL_MODEL=scripted` runs the investigator tells the two scenarios apart in code (exception type and which tenants
fail), without a model.

## Where things are

| What | Where |
|---|---|
| Limits (steps, cost, timeouts, recovery threshold, allowed actions) | `launchkit/oncall/limits.py` |
| Parser, dedupe, grouping, listener | `launchkit/oncall/intake.py` |
| The workflow (no I/O) | `launchkit/oncall/workflow.py` |
| Activities (Slack, flags, timeline, Netra reads) | `launchkit/oncall/activities.py` |
| The model's investigation and the Netra MCP client | `launchkit/oncall/agent.py`, `launchkit/oncall/netra.py` |
| What the agent can read of LaunchKit's code | `launchkit/oncall/code.py` |
| How the incident looks in Slack | `launchkit/oncall/slack_view.py` |
| Runtime flags and the fault | `launchkit/runtime_flags.py`, `data/runtime/flags.json` |
| Incident state | `data/incidents/` (`open.json`, `seen.jsonl`, `listener.json`, one folder per incident) |

Kill switch: set `"oncall_enabled": false` in `data/runtime/flags.json`; the next apply is refused and escalates.

## Things to know

- Approval needs the clicker's id in `ONCALL_APPROVERS`; anyone else gets a private "not an approver".
- If the listener was down, it reads the channel history since its last saved message on start (`listener.json`); dedupe
  makes repeats harmless.
- If the investigation does not converge, it escalates after `MAX_STEPS` (8) or `MAX_COST_USD` ($0.50). Tune the prompt in
  `launchkit/oncall/agent.py` (`SYSTEM`) until the model proposes `switch_image_provider(to=litellm)` within 4 steps.
- `VERIFY_DELAY` (1 minute) and `VERIFY_LAG` (15 s) in `limits.py` are guesses until fix-to-Resolved is timed.
- Not built: the optional `workflow.patched` versioning demo (plan step 4.5).
