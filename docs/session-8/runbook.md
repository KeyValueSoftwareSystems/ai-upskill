# Session 8 runbook: run the on-call agent and see the live demo

The agent answers a Netra error-rate alert for LaunchKit. Netra posts to Slack, the agent starts one incident in the thread,
investigates through the Netra MCP, proposes one fix, waits for a person to approve, applies it once, checks recovery in
code, and posts a postmortem. When it can't fix the problem (a code bug), it hands over to a person.

New here? Start with `getting-started.md` (setup and the demo, in order). To check that it works rather than to demo it, use `verify.md`. For how it is built, `oncall-agent-spec.md`.

## What has been run live, and what has not

| | Status |
|---|---|
| Offline checks (`uv run launchkit check oncall`) | 29 pass |
| Netra's own alert as the trigger, scripted investigator | run live, with a real Approve click in Slack |
| Real model (`gpt-4.1`, a personal OpenAI key), provider outage | run live, recovered, about $0.04 an incident |
| Real model, code bug | run live: escalated, read the code and the brand file, proposed a patch |
| The latest prompt (`oncall-v4`) and the trace-count tool output | **unit-tested only, not run live.** They fix three problems the live runs showed: an invented count, a miscount from silent truncation, and calling a code bug "not a code bug" |
| The real model through the KeyValue LiteLLM proxy | not run (the proxy is behind the VPN); the code path is the same apart from the client |
| Killing the worker mid-incident, live | not rehearsed. The "one write after a kill" guarantee is covered by an offline check |
| Versioning a running incident (`workflow.patched`) | not built; the prompt version and model are pinned per incident |

## One-time setup

1. **Temporal CLI**: macOS `brew install temporal`; Linux `curl -sSf https://temporal.download/cli.sh | sh`, then
   `export PATH="$PATH:$HOME/.temporalio/bin"` (other systems: https://docs.temporal.io/cli). `uv run python -m launchkit.check_setup --oncall` checks it and downloads the
   test server the offline checks use.
2. **`.env`** (copy `.env.example`; `.env` is git-ignored and must never be shared). The on-call keys:
   - `NETRA_API_KEY`, `NETRA_OTLP_ENDPOINT`: the Netra project the demo sends to. The MCP address comes from the endpoint's host.
   - `SLACK_BOT_TOKEN` (xoxb-), `SLACK_APP_TOKEN` (xapp-, `connections:write`), `ONCALL_CHANNEL` (the channel id, starts with `C`).
   - `NETRA_SLACK_BOT_ID`: the `bot_id` of the Slack app that owns Netra's webhook. After Netra has posted once in the channel, `uv run launchkit oncall
     doctor` lists the bot ids it sees there. It must differ from our bot's, or the listener never sees an alert.
   - `ONCALL_APPROVERS`: Slack user ids (comma-separated) allowed to click Approve. **Empty means every click is refused.**
   - `ONCALL_PAGE_USER`: the Slack user id that is @mentioned when a person must take over.
   - `ONCALL_MODEL=gpt-4.1`. Model routes are below.
3. **Slack app** (ours, not Netra's; each developer makes their own: Socket Mode splits events between every listener on one app, so
   two people sharing one would get each other's alerts and clicks). api.slack.com/apps > Create New App > From a manifest > paste
   `slack-app-manifest.yaml` (scopes `chat:write`, `groups:history`, `channels:history`, `users:read`; events `message.groups`,
   `message.channels`; Interactivity on; Socket Mode on). Then the two tokens a manifest can't make: **Install to Workspace**, copy the *Bot
   User OAuth Token* (`xoxb-`, OAuth & Permissions) into `SLACK_BOT_TOKEN`; and under Basic Information > App-Level Tokens > Generate with
   scope `connections:write`, copy the `xapp-` token into `SLACK_APP_TOKEN`. Create a channel, `/invite @LaunchKit On-Call`, and put its id
   (channel name > About > the id at the bottom, starts with `C`) in `ONCALL_CHANNEL`. Your own Slack user id (profile > ⋮ > Copy member
   ID, starts with `U`) goes in `ONCALL_APPROVERS` and `ONCALL_PAGE_USER`.
4. **Netra alert rule** "LaunchKit image errors": first make a **Slack contact point** in the Netra UI (it holds a credential,
   so the MCP can't): type Slack, and paste an **Incoming Webhook URL** from a *separate* Slack app, not the On-Call app (the listener
   ignores its own app's messages); see `getting-started.md` 3.3. The URL is a secret. Then `uv run launchkit oncall setup-alert` (safe to run twice). It creates: scope Trace, Error Rate (%),
   service `launchkit-oncall-demo`, environment `production`, critical above 20 % and warning above 10 % for 2 minutes, every
   60 s, to your Slack contact point. The org needs the feature flags `TRACES`, `CUSTOM_DASHBOARD`, `PUBLIC_ENDPOINTS`.
5. **No other alert may match the demo's traffic.** An alert with no service filter fires on it too and starts a second
   incident. `uv run launchkit oncall doctor` lists any; pause them in the Netra UI.

`uv run launchkit oncall doctor` checks all of this and names the fix for anything wrong. Run it first.

## Choosing the model

| Route | How | Needs |
|---|---|---|
| Scripted (no model) | `ONCALL_MODEL=scripted` on the listener and on `inject` | Nothing. The same read-only Netra calls in a fixed order: for testing the plumbing |
| KeyValue's LiteLLM proxy (the demo) | the default: `LITELLM_API_KEY` and `LITELLM_BASE_URL` in `.env` | The VPN |
| Your own OpenAI key (testing off the VPN) | `OPENAI_API_KEY` in `.env`, and start the **worker** with `ONCALL_OPENAI_DIRECT=1` | The key. Off by default |

The worker makes the model calls, so only the worker needs `ONCALL_OPENAI_DIRECT=1`. The model is pinned per incident when
it starts (with the prompt version), so changing `.env` never affects a running incident. Cost is capped at $0.50 an
incident (`MAX_COST_USD`); a one-step incident cost about $0.04 on `gpt-4.1`.

## The live demo, triggered by Netra

**Quickest: two terminals.** `uv run launchkit oncall up` starts Temporal (if it isn't running), the worker and the listener in one terminal
(scripted by default; `--direct` uses your own OpenAI key, `--real` the proxy; Ctrl-C stops what it started). In a second terminal,
`uv run launchkit oncall demo provider` or `demo code` runs a whole scenario live: the traffic, the fault, Netra's own alert, your Approve
click, a PASS/FAIL report. What follows is what those two commands do, step by step.

Four processes, each in its own terminal, from the repo root. Start Temporal in your own terminal (it must outlive anything else):

```
temporal server start-dev --db-filename data/temporal.db      # Temporal UI: http://localhost:8233
uv run launchkit oncall worker                                 # direct key: ONCALL_OPENAI_DIRECT=1 uv run launchkit oncall worker
uv run launchkit oncall listen                                 # no VPN and no key: ONCALL_MODEL=scripted uv run launchkit oncall listen
uv run python scripts/oncall_traffic.py --minutes 30           # healthy poster traffic
```

Then `uv run launchkit oncall doctor`. Open Slack (the channel), the Temporal UI and Netra side by side.

**Scenario 1: a provider outage the agent fixes** (about 8 minutes)

1. Let healthy traffic run for a minute or two.
2. `uv run launchkit fault image --rate 0.33`: a third of image generations fail on provider `gpu`.
3. Within 1 to 2 minutes **Netra** posts `Warning` or `Critical: LaunchKit image errors` in the channel. The listener starts the
   incident and the agent replies in that thread. (No Netra yet? `uv run launchkit oncall inject` posts a saved real alert
   instead, labelled `[injected, not from Netra]`.)
4. The agent investigates (a few seconds) and posts a **Proposed fix**: `switch_image_provider(to=litellm)`, with its impact
   and how to undo it. **Click Approve** (you must be in `ONCALL_APPROVERS`) and confirm. The buttons are replaced by
   "Approved by @you".
5. It applies the fix once. About 4 minutes later (a 1-minute wait, then three whole minutes, each checked in code) the card
   turns green *Recovered* and the postmortem posts.
6. `uv run launchkit fault clear` before running again.

**Scenario 2: a code bug the agent can't fix** (about 4 minutes)

1. `uv run launchkit fault clear`, healthy traffic for a minute, then `uv run launchkit fault code`: every Ember poster fails
   (Ember has two colours; `accent_colour` expects three), on any provider.
2. Netra's alert fires as before. The agent reads the stack trace's file and Ember's rules file, and **escalates**: no buttons, no
   flag change, a red page to `ONCALL_PAGE_USER` naming the exception, file, line, the tenant and the code. The postmortem calls
   it a code bug and may include a proposed patch, labelled *unverified, not applied*.
3. `uv run launchkit fault clear` straight away. While the fault is still on, Netra's next change of state (Warning, Resolved,
   Critical again) starts another incident.

**Between runs.** Netra only notifies when the rule changes state, so wait until the rule is back to RESOLVED (2 to 3 minutes
of healthy traffic) before the next run. `e2e` does this by itself.

If something looks wrong on stage, `uv run launchkit oncall status` and `oncall show INC-0007` show where an incident is.

## One command with a pass/fail report

```
uv run launchkit oncall e2e --scenario provider --real-alert --auto-approve    # Netra's own alert; the approval is signalled
uv run launchkit oncall e2e --scenario code --real-alert
uv run launchkit oncall e2e --scenario provider --scripted --auto-approve      # no model, a saved alert: fully hands-off
```

It starts the traffic, turns the fault on, waits for the trigger, lets the agent run, then checks Temporal, the files, Slack and
Netra and prints PASS/FAIL for each. It turns the fault off and stops the traffic at the end. Flags: `--real-alert` (wait for Netra's
own alert; the listener must be running) instead of posting a saved one; `--auto-approve` (signal the approval to Temporal: the one
thing it doesn't exercise is the Slack click, so click once by hand too; and stop the listener for runs without `--real-alert`, or
Netra's real alert starts a second incident); `--scripted`; `--no-traffic`; `--warmup`, `--lag`. It needs Temporal and a worker running.
With `--real-alert` the listener's `ONCALL_MODEL` decides the model, and the worker must use the same route as `e2e`.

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
7. **Postmortem**: impact, cause, action, verification, follow-up, the proposed patch if the cause was a code bug, cost, and
   buttons to Netra's traces, the agent's own traces and the Temporal run.

From the terminal:

```
uv run launchkit oncall status            # the incidents: id, alert, Temporal state, how each ended
uv run launchkit oncall show INC-0007     # one incident: state, timeline, link to the Temporal run, postmortem path
temporal workflow show -w <incident id>   # Temporal's full event history (the long id is in `show`)
```

## How recovery is confirmed

Not by the model. After the fix, the workflow waits 1 minute (`VERIFY_DELAY`), then reads three whole minutes that begin after the
fix, each 15 s after it ends (`VERIFY_LAG`). For each it asks Netra for the **error rate** and the **request count** of that one
minute (service `launchkit-oncall-demo`, environment `production`). `limits.recovered()` says "recovered" only if every minute has a
reading, at least 10 requests (`MIN_REQUESTS`) and an error rate under 5 % (`RECOVERY_THRESHOLD`). A missing reading or a quiet
minute is a failed minute (Netra reports 0 % for a minute with no traffic). If it fails, a person is paged and nothing is rolled
back. Netra's own "Resolved" message goes on the timeline and never counts. It proves the demo service's error rate stayed under 5 %
for three minutes after the fix; it doesn't prove the fix caused it, and the rate covers all brands together.

## What you see in Temporal (http://localhost:8233)

Beyond the event history (every activity with its input and result):

| Where | What |
|---|---|
| Top of the workflow page | **Summary** `INC-0007 · alert (critical, 27.59 %)` and **Details** (what Netra said, the Slack thread, the limits, the Netra link) |
| **Current details** panel | Rewritten at every change: status, step, cost, latest finding, the proposal, the decision, the minutes, files read, outcome |
| Event history | Every activity and timer is labelled in words: "Investigate: step 2 of 8", "Waiting for an approver: 10 min, then a person is paged", "Read minute 07:22 from Netra (checked in code)" |
| Workflow list | Search attributes `ShortId`, `AlertName`, `Severity`, `IncidentStatus`, `Outcome`. Filter: `Outcome = "recovered"`, `ShortId = "INC-0007"` |
| Memo | model, prompt version, approvers, page user, Slack channel and thread, Netra link |
| Queries tab, `state` | Everything in one click: findings, evidence, files read, proposal, decision, minutes, outcome, cost |

The worker and the listener register the search attributes on start, so a fresh dev server works.

## Traces in Netra

| Service | What it is |
|---|---|
| `launchkit-oncall-demo` | LaunchKit's poster traffic: the failing traces the alert counts |
| `launchkit-oncall-listener` + `launchkit-oncall-agent` | One trace per incident: the listener's `SignalWithStartWorkflow`, the workflow run, every activity, and inside them each Netra MCP call, each file read (`code.read_source`), each Slack post and the one flag write. With the real model its prompts, tool calls and tokens are there too |

Spans carry `oncall.short_id` and `netra.session_id` (the INC id), so an incident's traces group as one session. A step's span lists
the failing LaunchKit trace ids it used in `oncall.evidence_traces`: paste one into Netra to open that poster request.

## What the agent can read and do

It has read-only Netra MCP tools, `read_flags` (the fault switch is hidden from it), and `search_code` / `read_source`
(`launchkit/oncall/code.py`) on `launchkit/` and `workspaces/` only: they refuse `.env`, `data/`, `..`, absolute paths and
anything else, and every file it opens is a `read` line on the timeline. `netra_query_traces` answers with true counts (failed,
by tenant) over every trace returned, and any cut result carries a visible `[CUT]` marker. It never edits code, applies a fix
itself, or decides recovery. The one allowed action is `switch_image_provider(to=litellm|placeholder)`, validated in code.
Kill switch: `"oncall_enabled": false` in `data/runtime/flags.json` makes the next apply refuse and escalate (no check covers it yet).

## Where things are

| What | Where |
|---|---|
| Limits (steps, cost, timeouts, recovery threshold, allowed actions, prompt version) | `launchkit/oncall/limits.py` |
| Parser, dedupe, grouping, the Slack listener | `launchkit/oncall/intake.py` |
| The workflow (no I/O) | `launchkit/oncall/workflow.py` |
| Activities (Slack, flags, timeline, Netra reads) | `launchkit/oncall/activities.py` |
| The model's investigation, its prompts, the trace summary | `launchkit/oncall/agent.py` |
| Netra MCP client and the per-minute reads | `launchkit/oncall/netra.py` |
| What the agent can read | `launchkit/oncall/code.py` |
| How the incident looks in Slack / in Temporal | `launchkit/oncall/slack_view.py`, `launchkit/oncall/temporal_view.py` |
| Spans | `launchkit/oncall/tracing.py` |
| `doctor`, `setup-alert`, `e2e`, `status`, `show` | `launchkit/oncall/doctor.py`, `e2e.py`, `commands.py` |
| Runtime flags and the two faults | `launchkit/runtime_flags.py`, `data/runtime/flags.json` |
| One incident's files | `data/incidents/<incident id>/` (`timeline.md`, `postmortem.md`, `meta.json`) |

## Things to know

- Approval needs the clicker's id in `ONCALL_APPROVERS`; anyone else gets a private "not on the approvers list". A click on a
  closed incident's old buttons says "already closed".
- If the listener was down it reads the channel history since its last saved message on start; dedupe makes repeats harmless.
- If the investigation doesn't converge it escalates after `MAX_STEPS` (8) or `MAX_COST_USD` ($0.50).
- When the model is unreachable the incident still pages and closes (it never fails silently).
- The real model's wording varies between runs. Its prompts are in `agent.py`; each change bumps `PROMPT_VERSION` in `limits.py`.
  Check any prompt change with one provider run and one code-bug run.
- Stop your processes by their process id, one by one: a `pkill -f` stops other people's workers too.
- The two spike alerts from Session 8's first day are paused; keep them paused.
