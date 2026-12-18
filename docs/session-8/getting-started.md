# Getting started: set up the on-call agent and see the live demo

This is the first page to read if you didn't build the on-call agent. It takes you from nothing to a running demo, in order. About
45 minutes the first time, 15 on later runs.

**What it is.** The agent answers a Netra error-rate alert for LaunchKit. Netra posts to Slack, the agent starts one incident in the
thread, investigates through the Netra MCP, proposes one fix, waits for a person to click **Approve**, applies it once, checks
recovery **in code** (not by the model), and posts a postmortem. If it can't fix the problem (a real code bug), it hands over to a
person instead of guessing.

> **Never paste a token or API key into Slack, a ticket or a commit.** This page shows placeholders only. Your `.env` is git-ignored:
> keep it that way. To share a credential with a teammate, use a password manager or a direct message you will delete.
>
> **Use your own Slack app and your own Netra project.** Socket Mode splits events between every listener on one Slack app, so two
> people sharing an app get each other's alerts and Approve clicks. One Netra project means one set of traces and one alert rule for
> everyone: take turns, or make your own.

The other pages: `verify.md` (how to check it works, and what is not verified yet), `runbook.md` (the demo and how it works),
`oncall-agent-spec.md` (the design, with an "As built" section).

**Contents:** [1 What you need](#1-what-you-need) · [2 Slack app](#2-create-your-slack-app) · [3 Netra project and alert](#3-create-your-netra-project-and-alert) · [4 Repo and `.env`](#4-the-repo-and-your-env) · [5 Terminals](#5-the-terminals) · [6 Run the demo](#6-run-the-demo-and-see-it-work) · [7 Real model](#7-check-it-with-the-real-model) · [Report back](#what-to-send-back) · [Troubleshooting](#when-something-doesnt-work)

## 1. What you need

- A Mac or Linux machine with `git`, [`uv`](https://docs.astral.sh/uv/) and the Temporal CLI (`brew install temporal`).
- Permission to create apps in the Slack workspace, and a channel to use (a private one is fine).
- A Netra account where you can create a project (or a Netra admin to do section 3 with you).
- For section 7 only: either your own OpenAI API key, or the VPN plus KeyValue's LiteLLM proxy key.

You do **not** need a GPU, Docker, Notion, the LiteLLM proxy or any model key for sections 2 to 6. The poster traffic uses a scripted
model and fake images, and the agent runs in "scripted" mode (the same read-only Netra calls in a fixed order, no model) until section 7.

## 2. Create your Slack app

About 10 minutes.

1. Go to <https://api.slack.com/apps> → **Create New App** → **From a manifest** → pick the workspace → paste the contents of
   [`slack-app-manifest.yaml`](slack-app-manifest.yaml) → **Create**. It sets the bot scopes `chat:write`, `groups:history`,
   `channels:history`, `users:read`; the events `message.groups` and `message.channels`; Interactivity on; Socket Mode on.
2. **OAuth & Permissions** → **Install to Workspace** → Allow. Copy the **Bot User OAuth Token** (starts `xoxb-`). This is
   `SLACK_BOT_TOKEN`.
3. **Basic Information** → **App-Level Tokens** → **Generate Token and Scopes** → any name, add the scope `connections:write` →
   Generate. Copy the token (starts `xapp-`). This is `SLACK_APP_TOKEN`.
4. Create a channel for alerts (for example `#oncall-yourname`) and, in it, type `/invite @LaunchKit On-Call`.
5. **Channel ID:** click the channel name → **About** → the ID at the bottom (starts `C`). This is `ONCALL_CHANNEL`.
6. **Your Slack user ID:** your profile picture → **Profile** → ⋮ → **Copy member ID** (starts `U`). Use it for both
   `ONCALL_APPROVERS` (who may click Approve; **empty means every click is refused**) and `ONCALL_PAGE_USER` (who is @mentioned
   when a person must take over).

If Slack rejects the manifest, make the same settings by hand: the scopes and events above, **Interactivity & Shortcuts** on,
**Socket Mode** on.

## 3. Create your Netra project and alert

About 10 minutes.

1. In Netra, create a new **project** (your own, so other people's traffic doesn't mix with yours). In its settings create an **API
   key**. This is `NETRA_API_KEY`. (Menu names may differ a little: look for API keys under the project's settings.)
2. The telemetry endpoint is your Netra host plus `/telemetry`, for example `https://<your Netra host>/telemetry`. This is
   `NETRA_OTLP_ENDPOINT`. The agent finds the MCP server from the same host.
3. Your Netra org needs three feature flags on: `TRACES`, `CUSTOM_DASHBOARD`, `PUBLIC_ENDPOINTS`. If `uv run launchkit oncall doctor`
   later says the error-rate read returned nothing, ask a Netra admin to switch them on.
4. **Slack contact point.** This is the one thing that can't be scripted, because it holds credentials. In Netra add a **Contact
   point** of type **Slack**, authorise Netra's Slack app, and choose the channel from section 2. If Netra says it can't post,
   `/invite` the Netra app into the channel.
5. **Create the alert rule** with one command, once section 4 is done: `uv run launchkit oncall setup-alert`. It creates
   "LaunchKit image errors": the error rate of service `launchkit-oncall-demo` in environment `production`, critical above 20 % and
   warning above 10 % for 2 minutes, checked every 60 s, sent to your Slack contact point. It is safe to run twice.
6. **No other alert may match the demo's traffic.** An alert with no service filter also fires on it and starts a second incident.
   `doctor` lists any; pause them in the Netra UI.
7. **Netra's bot id.** After Netra has posted in your channel once, `uv run launchkit oncall doctor` lists the bot ids it sees there.
   Netra's is the one that posts alerts. This is `NETRA_SLACK_BOT_ID`. It must differ from your own bot's, or the listener never sees
   an alert (it ignores its own bot).

## 4. The repo and your `.env`

```bash
git fetch && git checkout session-08-long-running
uv sync                          # the first sync is large (it installs torch): allow a few minutes
cp .env.example .env             # .env is git-ignored: never commit or share it
uv run launchkit check oncall    # the offline checks; nothing else needed yet. Expect: 29 passed
```

Open `.env` and set these. The rest of the file is for other sessions and can stay as it is.

```bash
NETRA_API_KEY=<your Netra project API key>
NETRA_OTLP_ENDPOINT=https://<your Netra host>/telemetry
SLACK_BOT_TOKEN=xoxb-<from section 2>
SLACK_APP_TOKEN=xapp-<from section 2>
ONCALL_CHANNEL=C<channel id>
NETRA_SLACK_BOT_ID=B<Netra's bot id, see 3.7; fill it in after Netra's first message>
ONCALL_APPROVERS=U<your Slack member id>
ONCALL_PAGE_USER=U<your Slack member id>
```

For section 7 only (the real model), add **one** of:

```bash
OPENAI_API_KEY=sk-<your own key>        # then start the worker with ONCALL_OPENAI_DIRECT=1
LITELLM_API_KEY=<KeyValue proxy key>    # and LITELLM_BASE_URL=https://llm.keyvalue.systems/v1 (needs the VPN)
```

Then create the alert (3.5) and check everything:

```bash
uv run launchkit oncall setup-alert
uv run launchkit oncall doctor
```

`doctor` changes nothing. Anything marked **FAIL** says what to fix. "Skipped" for the traffic and the model is fine for now.

## 5. The terminals

All from the repo root. Leave each one running.

| Terminal | Command | You should see |
|---|---|---|
| 1. Temporal (the workflow engine; keep it in its own terminal so it outlives the others) | `temporal server start-dev --db-filename data/temporal.db` | the UI at <http://localhost:8233> |
| 2. The worker (does the work for each incident) | `uv run launchkit oncall worker` | `Worker on task queue oncall.` |
| 3. The Slack listener (hears Netra's alerts and your Approve clicks) | `ONCALL_MODEL=scripted uv run launchkit oncall listen` | `Listening on Slack...` and `Bolt app is running!` |
| 4. Poster traffic (the "production" LaunchKit that Netra watches) | `uv run python scripts/oncall_traffic.py --minutes 30` | a line per request: `HH:MM:SS  gpu  harbor  ok` |
| 5. You (steer the demo) | the commands below | |

Terminal 5:

```bash
uv run launchkit oncall doctor      # check everything
uv run launchkit oncall status      # the incidents so far
uv run launchkit fault clear        # reset between runs
```

Stop a terminal with Ctrl-C. If you ever stop processes from another shell, stop them by their process id, one at a time: `pkill -f`
also stops other people's.

## 6. Run the demo and see it work

About 15 minutes. Open three windows side by side: your Slack channel, Temporal (<http://localhost:8233>) and Netra.

### Scenario 1: a provider outage the agent fixes

1. Let the traffic run for a minute or two (healthy).
2. In terminal 5: `uv run launchkit fault image --rate 0.33`. A third of image generations now fail on provider `gpu`.
3. Within 1 to 2 minutes **Netra's own alert** posts in your channel, and the agent replies in that thread with:
   - a status card `INC-0001 · LaunchKit image errors`,
   - an **Investigation** checklist,
   - a **Proposed fix**: `switch_image_provider(to=litellm)`, with its impact and how to undo it.

   Alert late? `ONCALL_MODEL=scripted uv run launchkit oncall inject` posts a saved real one.
4. **Click Approve** and confirm. The buttons turn into "Approved by @you".
5. About 4 minutes later: a **Verification** message with a ticked line per minute (`0.0% errors of 78 requests`), the card goes
   green **Recovered**, and a **Postmortem** posts.
6. `uv run launchkit fault clear`, then wait 2 to 3 minutes for Netra's rule to return to RESOLVED. It only notifies when its state
   changes, so the next run needs it clear.

**What to look at**

- **Temporal:** open the workflow. There is a summary, a live *Current details* panel, and the *Queries* tab's `state` shows the
  whole incident. The workflow list filters on `Outcome = "recovered"`.
- **Netra:** the traces of services `launchkit-oncall-listener` and `launchkit-oncall-agent`: one trace per incident, with each
  Netra MCP call, each file read, each Slack post and the one flag write.
- **The fix:** `data/runtime/flags.json` has `image_provider: litellm` and exactly one entry in `changes`.
- **Terminal:** `uv run launchkit oncall show INC-0001` prints the incident's timeline.

### Scenario 2: a code bug the agent can't fix

`uv run launchkit fault code` makes Ember's posters fail (its brand has 2 colours; the code expects 3). Expect **no proposal and no
buttons**: a red message pages you with the exception, the file and line (`launchkit/adapters/image_providers.py`), the code, and which
tenant fails. Run `uv run launchkit fault clear` as soon as the page appears, or Netra's next alert starts another incident.

### The same thing as one command

With a PASS/FAIL report. Stop the listener in terminal 3 first (or Netra's real alert starts a second incident):

```bash
uv run launchkit oncall e2e --scenario provider --scripted --auto-approve    # about 8 minutes
uv run launchkit oncall e2e --scenario code --scripted                       # about 4 minutes
```

`--auto-approve` signals the approval to Temporal instead of a Slack click, so do the Approve click by hand once as well.

### Try to break it

| Try | Expect |
|---|---|
| `ONCALL_MODEL=scripted uv run launchkit oncall inject --times 10` | one incident, one timeline line; the other nine are "duplicate" |
| Click Approve twice quickly | one "Fix applied" |
| Click Approve on an older incident's message | a private "That incident is already closed" |
| Stop `oncall_traffic.py` after you approve | verification reads quiet minutes: *not recovered*, a red page, no rollback |
| Leave a proposal unanswered | after 10 minutes a page; after 10 more, closed as expired, nothing changed |

More in `verify.md`.

## 7. Check it with the real model

This is the part we most need from you. Until now the agent used a scripted stand-in for the model. Now switch to `gpt-4.1`.

1. Stop terminals 2 and 3 (Ctrl-C), then restart them **without** the scripted setting:
   - with your own OpenAI key: `ONCALL_OPENAI_DIRECT=1 uv run launchkit oncall worker`
   - or with the VPN and the proxy key: `uv run launchkit oncall worker`
   - in both cases the listener is plain: `uv run launchkit oncall listen`
2. Run scenario 1 and scenario 2 again. Or with one command:
   `ONCALL_OPENAI_DIRECT=1 uv run launchkit oncall e2e --scenario provider --real-alert --auto-approve`, then `--scenario code`.
3. A few cents per incident; the agent caps itself at $0.50.

**What to look for.** The model chooses the investigation steps and opens files itself: each file it opens is a `read` line on the
timeline. For the code bug it should read the file and Ember's rules file, call it a code bug, and may propose a patch, always
labelled "unverified, not applied" (the agent never edits code).

**Read its postmortem critically.** Is every number real (on the timeline or in the alert)? Does it say "all requests" or "outage"
for a partial failure? Is the cause right? Earlier runs had it invent a number and overstate; the latest prompt fixes those.

**Honest status.**

- Done and passing: the offline checks, the live demo triggered by Netra's own alert, and real-model runs of both scenarios.
- **Not yet run live:** the latest prompt fixes (`oncall-v4`), the real model through KeyValue's proxy (our runs used a personal OpenAI
  key), and killing the worker mid-incident. So the first thing to try with the real model is one outage and one code bug on this branch.

## What to send back

Reply in the team thread with:

- the **incident ids** (`uv run launchkit oncall show INC-000N`) and which scenario and model you ran;
- anything that didn't match the steps above;
- any **wrong or invented number** in a postmortem (quote the sentence and where the real number is);
- what you'd change in this guide.

## When something doesn't work

Run `uv run launchkit oncall doctor` first: it names the fix. The common ones:

| Symptom | Likely cause |
|---|---|
| Approve click: "not on the approvers list" | your Slack user ID isn't in `ONCALL_APPROVERS`; restart the listener after changing `.env` |
| The alert never arrives | the rule is still firing from the last run (wait until RESOLVED), is paused, or the listener isn't running |
| A second incident for one failure | another Netra alert also matches the traffic: `doctor` lists it |
| Nothing appears in the Slack thread | the bot isn't in the channel, `ONCALL_CHANNEL` is wrong, or `NETRA_SLACK_BOT_ID` is your own bot's id |
| Model calls time out, incidents page | the proxy needs the VPN: use your own key (`ONCALL_OPENAI_DIRECT=1` on the worker) or `ONCALL_MODEL=scripted` |
| "recovered" never arrives | traffic stopped or is under 10 requests a minute: quiet minutes fail on purpose |
| Two workers or listeners answering | an old process is still running: stop each by its process id |

The full table is in `verify.md`.
