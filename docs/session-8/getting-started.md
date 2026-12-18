# Getting started: set up the on-call agent and see the live demo

**What it is.** The agent answers a Netra error-rate alert for LaunchKit. Netra posts to Slack, the agent starts one incident in the
thread, investigates through the Netra MCP, proposes one fix, waits for a person to click **Approve**, applies it once, checks
recovery **in code** (not by the model), and posts a postmortem. If it can't fix the problem (a real code bug), it hands over to a
person instead of guessing.

> **Never paste a token, API key or webhook URL into Slack, a ticket or a commit.** Your `.env` is git-ignored: keep it that way.
>
> **Use your own Slack app and your own Netra project.** Socket Mode splits events between every listener on one Slack app, so two
> people sharing an app get each other's alerts and Approve clicks. One Netra project means one set of traces and one alert rule for
> everyone: take turns, or make your own.

The other pages: `verify.md` (how to check it works, and what is not verified yet), `runbook.md` (the demo and how it works),
`oncall-agent-spec.md` (the design, with an "As built" section).

**Contents:** [1 What you need](#1-what-you-need) · [2 Slack app](#2-create-your-slack-app) · [3 Netra project and alert](#3-create-your-netra-project-and-alert) · [4 Repo and `.env`](#4-the-repo-and-your-env) · [5 Start it](#5-start-everything-one-terminal) · [6 Run the demo](#6-run-the-demo-and-see-it-work) · [7 Real model](#7-check-it-with-the-real-model) · [Report back](#what-to-send-back) · [Troubleshooting](#when-something-doesnt-work)

## 1. What you need

- `git` and [`uv`](https://docs.astral.sh/uv/).
- The Temporal CLI. macOS: `brew install temporal`. Linux: `curl -sSf https://temporal.download/cli.sh | sh`, then add it to your PATH with
  `export PATH="$PATH:$HOME/.temporalio/bin"` (Homebrew on Linux works too: `brew install temporal`). Other systems: <https://docs.temporal.io/cli>.
- A channel to use (a private one is fine), and permission to create Slack apps in the workspace.
- A Netra account where you can create a project https://demo.getnetra.ai.
- For section 7 only: either your own OpenAI API key, or the VPN plus KeyValue's LiteLLM proxy key.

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
3. **Slack contact point (an incoming webhook).** This is the one thing that can't be scripted, because it holds a credential. In Netra
   add a **Contact point** of type **Slack** and paste an **Incoming Webhook URL** for your alerts channel. To get the URL, make a
   **second, separate** Slack app for it. It must **not** be the LaunchKit On-Call app from section 2: the listener ignores messages
   from its own app, so alerts posted through that app's webhook would never be seen.
   1. <https://api.slack.com/apps> → **Create New App** → **From scratch** → name it `Netra Alerts` → pick the workspace.
   2. **Incoming Webhooks** → turn **Activate Incoming Webhooks** on → **Add New Webhook to Workspace** → choose your alerts channel
      from section 2 → **Allow**.
   3. Copy the **Webhook URL** (starts `https://hooks.slack.com/services/`) and paste it into the Netra contact point. The URL is a
      secret: paste it into Netra only.
4. **Create the alert rule** with one command, once section 4 is done: `uv run launchkit oncall setup-alert`. It creates
   "LaunchKit image errors": the error rate of service `launchkit-oncall-demo` in environment `production`, critical above 20 % and
   warning above 10 % for 2 minutes, checked every 60 s, sent to your Slack contact point. It is safe to run twice. It warns you if another enabled alert would also fire on the demo's traffic: pause that one in Netra, or a second incident starts for every failure.
5. **Netra's bot id** (`NETRA_SLACK_BOT_ID`). Netra's alerts arrive through the webhook app (`Netra Alerts`), so they carry *its* bot
   id. You need it before you can start the agent, and you get it by making that app post once. Send a test message through the
   webhook (use your own URL; it never goes in Slack or a commit):

   ```bash
   curl -X POST -H 'Content-type: application/json' --data '{"text":"test"}' '<your webhook URL>'
   ```

   Then, after section 4 has put the Slack settings in `.env`, `uv run launchkit oncall up` (or `uv run launchkit oncall doctor`) lists
   the bot ids it sees in your channel. The one that posted the test is `NETRA_SLACK_BOT_ID`. It must differ from the LaunchKit
   On-Call bot's own id, or the listener never sees an alert.

**Also needed:** your Netra org must have the feature flags `TRACES`, `CUSTOM_DASHBOARD` and `PUBLIC_ENDPOINTS` on (the agent reads traces and the
per-minute error rate through them). `uv run launchkit oncall doctor` tells you if one is missing; a Netra admin can switch them on.

## 4. The repo and your `.env`

```bash
git fetch && git checkout session-08-long-running
uv sync                          # the first sync is large (it installs torch): allow a few minutes
cp .env.example .env             # .env is git-ignored: never commit or share it
uv run launchkit check oncall    # the offline checks; nothing else needed yet. Expect: 31 passed
```

Open `.env` and set these. The rest of the file is for other sessions and can stay as it is.

```bash
NETRA_API_KEY=<your Netra project API key>
NETRA_OTLP_ENDPOINT=https://<your Netra host>/telemetry
SLACK_BOT_TOKEN=xoxb-<from section 2>
SLACK_APP_TOKEN=xapp-<from section 2>
ONCALL_CHANNEL=C<channel id>
NETRA_SLACK_BOT_ID=B<the webhook app's bot id: get it with the test message in 3.5>
ONCALL_APPROVERS=U<your Slack member id>
ONCALL_PAGE_USER=U<your Slack member id>
```

For section 7 only (the real model), add **one** of:

```bash
OPENAI_API_KEY=sk-<your own key>        # then start with: uv run launchkit oncall up --direct
LITELLM_API_KEY=<KeyValue proxy key>    # and LITELLM_BASE_URL=https://llm.keyvalue.systems/v1 (needs the VPN); then: uv run launchkit oncall up --real
```

Then create the alert (3.4):

```bash
uv run launchkit oncall setup-alert
```

It needs your Netra key and the Slack contact point from 3.3. If it says there is no Slack contact point, make it in Netra first.

## 5. Start everything (one terminal)

From the repo root:

```bash
uv run launchkit oncall up
```

That's the whole setup of the running system. It starts **Temporal** (unless one is already running: it then uses it), the **worker**
(does the work for each incident) and the **Slack listener** (hears Netra's alerts and your Approve clicks). It prints their output
in one terminal, each line tagged `[worker]` or `[listener]`, and says **Ready** when they are up:

```
[worker] Worker on task queue oncall. ...
[listener] Bolt app is running!

Ready. Temporal UI: http://localhost:8233   Slack channel: the one in ONCALL_CHANNEL
In a second terminal:  uv run launchkit oncall demo provider ...
```

- It runs the agent in **scripted** mode (no model, no key) until section 7.
- **Ctrl-C stops exactly what it started**, and leaves a Temporal you started yourself alone.
- It tells you what is missing if `.env` is incomplete, if the Temporal CLI isn't installed, or if another worker is already running.
- **First time:** if `NETRA_SLACK_BOT_ID` is still empty it stops and lists the bot ids it sees in your channel (after the webhook test
  message from 3.5). Put Netra's in `.env` and run it again.
- Temporal's UI is <http://localhost:8233>.

In a **second terminal**, check the whole setup with `uv run launchkit oncall doctor`. It changes nothing; anything marked **FAIL**
says what to fix. "Skipped" for the poster traffic (it isn't running yet) and for the model is fine for now.

## 6. Run the demo and see it work

About 10 minutes. Open three windows side by side: your Slack channel, Temporal (<http://localhost:8233>) and Netra. In the second
terminal:

### Scenario 1: a provider outage the agent fixes

```bash
uv run launchkit oncall demo provider        # about 8 minutes
```

It starts the poster traffic, gives it 45 seconds of healthy requests, turns the fault on (a third of image generations fail on
provider `gpu`), waits for **Netra's own alert**, and tells you when to act. You will see, in this order:

1. **Slack**, in the alert's thread (Netra's alert arrives 1 to 2 minutes after the fault):
   - a status card `INC-0001 · LaunchKit image errors`,
   - an **Investigation** checklist,
   - a **Proposed fix**: `switch_image_provider(to=litellm)`, with its impact and how to undo it.
2. The terminal says **`==> Approve the proposal for INC-0001 in Slack now`**. **Click Approve** and confirm. The buttons turn into
   "Approved by @you".
3. About 4 minutes later: a **Verification** message with a ticked line per minute (`0.0% errors of 78 requests`), the card goes
   green **Recovered**, and a **Postmortem** posts.
4. The terminal prints a **PASS/FAIL report** (Temporal, the files, Slack, Netra), turns the fault off and stops the traffic.

You don't need to reset anything between runs: it waits for Netra's rule to return to RESOLVED by itself (a few minutes if the last
run just ended), because Netra only notifies when its state changes.

**What to look at**

- **Temporal:** open the workflow. There is a summary, a live _Current details_ panel, and the _Queries_ tab's `state` shows the
  whole incident. The workflow list filters on `Outcome = "recovered"`.
- **Netra:** the traces of services `launchkit-oncall-listener` and `launchkit-oncall-agent`: one trace per incident, with each
  Netra MCP call, each file read, each Slack post and the one flag write.
- **The fix:** `data/runtime/flags.json` has `image_provider: litellm` and exactly one entry in `changes`.
- **Terminal:** `uv run launchkit oncall show INC-0001` prints the incident's timeline.

No alert after 5 minutes? `demo` says so. Run `uv run launchkit oncall doctor`: the usual causes are a paused rule, the Slack contact
point, or a second alert rule matching the traffic.

### Scenario 2: a code bug the agent can't fix

```bash
uv run launchkit oncall demo code            # about 4 minutes
```

Ember's posters fail (its brand has 2 colours; the code expects 3). Expect **no proposal and no buttons**: a red message pages you
with the exception, the file and line (`launchkit/adapters/image_providers.py`), the code, and which tenant fails. Nothing for you to
click. It turns the fault off at the end (a fault left on would start more incidents).

### Hands-off, and by hand

- `uv run launchkit oncall demo provider --auto-approve` signals the approval instead of waiting for your click. Do the Approve click by
  hand at least once: that is the one thing this skips.
- By hand, what `demo` does for you: `uv run python scripts/oncall_traffic.py --minutes 30` in one terminal; then
  `uv run launchkit fault image --rate 0.33` (or `fault code`), click Approve when the proposal appears, and `uv run launchkit fault clear`.
- No Netra alert yet, and you want the rest? `ONCALL_MODEL=scripted uv run launchkit oncall inject` posts a saved real alert. This needs
  the poster traffic running, because the agent reads real traces from Netra.

### Try to break it

| Try                                                               | Expect                                                                     |
| ----------------------------------------------------------------- | -------------------------------------------------------------------------- |
| `ONCALL_MODEL=scripted uv run launchkit oncall inject --times 10` | one incident, one timeline line; the other nine are "duplicate"            |
| Click Approve twice quickly                                       | one "Fix applied"                                                          |
| Click Approve on an older incident's message                      | a private "That incident is already closed"                                |
| Stop `oncall_traffic.py` after you approve                        | verification reads quiet minutes: _not recovered_, a red page, no rollback |
| Leave a proposal unanswered                                       | after 10 minutes a page; after 10 more, closed as expired, nothing changed |

More in `verify.md`.

## 7. Check it with the real model

This is the part we most need from you. Until now the agent used a scripted stand-in for the model. Now switch to `gpt-4.1`.

1. Stop `oncall up` (Ctrl-C) and start it with the real model:
   - with your own OpenAI key (no VPN): `uv run launchkit oncall up --direct`
   - or with the VPN and the proxy key: `uv run launchkit oncall up --real`
2. Run scenario 1 and scenario 2 again: `uv run launchkit oncall demo provider`, then `uv run launchkit oncall demo code`.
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

- the **incident ids** (`uv run launchkit oncall show INC-000N`), and which scenario and model you ran;
- anything that didn't match the steps above, and any step you had to work out yourself (so we can fix the guide);
- any **wrong or invented number** in a postmortem: quote the sentence and say where the real number is.

## When something doesn't work

Run `uv run launchkit oncall doctor` first: it names the fix. The common ones:

| Symptom                                    | Likely cause                                                                                                  |
| ------------------------------------------ | ------------------------------------------------------------------------------------------------------------- |
| Approve click: "not on the approvers list" | your Slack user ID isn't in `ONCALL_APPROVERS`; restart the listener after changing `.env`                    |
| The alert never arrives                    | the rule is still firing from the last run (wait until RESOLVED), is paused, or the listener isn't running    |
| A second incident for one failure          | another Netra alert also matches the traffic: `doctor` lists it                                               |
| Nothing appears in the Slack thread        | the bot isn't in the channel, `ONCALL_CHANNEL` is wrong, or `NETRA_SLACK_BOT_ID` is the On-Call bot's own id (the Netra webhook must belong to a different Slack app)         |
| Model calls time out, incidents page       | the proxy needs the VPN: use your own key (`ONCALL_OPENAI_DIRECT=1` on the worker) or `ONCALL_MODEL=scripted` |
| "recovered" never arrives                  | traffic stopped or is under 10 requests a minute: quiet minutes fail on purpose                               |
| Two workers or listeners answering         | an old process is still running. `oncall up` refuses to start if a worker is already polling; stop that one by its process id |

The full table is in `verify.md`.
