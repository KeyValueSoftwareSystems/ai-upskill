# How to check the on-call agent works

The on-call agent answers a Netra error-rate alert for LaunchKit: it starts one incident in Slack, investigates through the
Netra MCP, proposes one fix, waits for a person to approve, applies it once, checks recovery in code, and posts a
postmortem. If it can't fix the problem (a code bug), it hands over to a person.

**New here? Start with `getting-started.md`**: setup and the demo, in order. This page is for someone who didn't build it. Pick a level; each needs more setup and proves more. To run the live demo, read
`runbook.md`; for how it is built, `oncall-agent-spec.md`.

| Level | Needs | Takes | Proves |
|---|---|---|---|
| 1. Offline checks | Python env, one download | 2 min | Every safety rule, with a fake clock and fake Slack, Netra and model |
| 2. Live, scripted model | Slack app, Netra project, Temporal | 15 min | The whole chain on real Slack, Netra and Temporal, with Netra's own alert as the trigger. Only the model's reasoning is replaced by fixed reads |
| 3. Live, real model | Level 2 plus a model: your own OpenAI key, or the VPN | 15 min | The model's own investigation, code reading and postmortem |

## Level 1: offline checks

```
uv run python -m launchkit.check_setup --oncall     # once: Temporal CLI present, test server downloaded
uv run launchkit check oncall
```

Expected: `29 passed`. Each line is a promise. The ones to read first:

| Promise | The check that proves it |
|---|---|
| The whole chain works | "Alert, investigate, propose, approve, apply once, verify recovered in code, postmortem" |
| A fix is applied once, even if the worker dies mid-write | "apply_action writes the flag, then fails before returning: the retry finds the change..." |
| Ten copies of one alert are one incident | "Ten copies of one Netra message ... start one incident and one timeline line" |
| Nobody answering is not a silent stop | "Nobody approves: a page after the timeout, one more wait, then closed as expired and nothing changed" |
| It does not act on stale facts | "The system recovered by itself while the approval waited: the re-check ... acts on nothing" |
| "Fixed" is decided in code, never by the model | "The fix is applied but the error rate stays high: not recovered, a page, no rollback" |
| Quiet is not healthy | "Zero errors on three requests a minute is a quiet minute, not a healthy one" |
| The model can't run an action that isn't allowed | "The model proposes restart_server: escalated in code, no proposal posted, no flag touched" |
| A cost cap stops it | "Steps that cost more than MAX_COST_USD in total stop the investigation and page" |
| A down model doesn't leave a dead incident | "The model can't be reached: ... the incident pages and closes, and the next alert can start a new one" |
| A code bug is not "fixed" by switching provider | "Failures on every tenant ... propose the provider switch. Failures on one tenant with an IndexError: escalate" |
| It can read the code but nothing else | "read_source and search_code refuse .env, data/, a path climbing out, an absolute path..." |
| The real-model path works on our side | "With the real model path (Agno, the proxy client, structured output, tool calls) against a stand-in proxy ..." |
| The model is told true counts, and a cut is never silent | "A trace query's result reaches the model as true counts over every trace ..." |
| The Slack thread and the Temporal page show the whole incident | "One status card updated through the incident ...", "In Temporal: a summary and details at the top ..." |

## Level 2: live, with the scripted model, triggered by Netra

`ONCALL_MODEL=scripted` makes the investigation use the same read-only Netra calls in a fixed order instead of a model. Slack,
Netra, Temporal, the approval, the fix and the recovery check are all real. It needs no VPN and no key.

**Set up once**, with `runbook.md` ("One-time setup"): the Temporal CLI (macOS `brew install temporal`; Linux `curl -sSf https://temporal.download/cli.sh | sh`); your own Slack app (paste
`slack-app-manifest.yaml` into api.slack.com/apps > From a manifest; then the two tokens and the channel, see the runbook); a
Slack **contact point** in Netra (made in the UI: type Slack, paste an Incoming Webhook URL from a *separate* Slack app, not the On-Call app), then `uv run launchkit oncall setup-alert`; and your own
`.env` (copy `.env.example`; your Slack user id in `ONCALL_APPROVERS`, or your Approve click is refused). Never share `.env`.

**The quickest way: two terminals.** `uv run launchkit oncall up` (Temporal if needed, the worker and the listener, one terminal, Ctrl-C stops what it started), then in another `uv run launchkit oncall demo provider` or `demo code`: traffic, fault, Netra's own alert, your Approve click and a PASS/FAIL report. By hand, step by step:

**Then check the setup, and run it:**

```
temporal server start-dev --db-filename data/temporal.db      # its own terminal; UI: http://localhost:8233
uv run launchkit oncall worker
ONCALL_MODEL=scripted uv run launchkit oncall listen
uv run python scripts/oncall_traffic.py --minutes 30          # healthy poster traffic
uv run launchkit oncall doctor                                 # changes nothing; says what to fix
```

Let traffic run for a minute or two, then:

```
uv run launchkit fault clear                                   # start from a clean state
uv run launchkit fault image --rate 0.33                       # 33% of image generations fail on provider gpu
```

**Netra's own alert fires in 1 to 2 minutes** and posts to the channel. (Not yet? `ONCALL_MODEL=scripted uv run launchkit
oncall inject` posts a saved real alert straight away.) What you should see, in this order. Tick them off:

- [ ] **Slack**, in the alert's thread: a status card `INC-000N · <alert>` (amber bar, "Investigating" then "Waiting for
  approval"); an *Investigation* checklist with the steps and the files read; a *Proposed fix* card:
  `switch_image_provider(to=litellm)`, its impact, how to undo it, who can approve, when it expires.
- [ ] **Click Approve** (you must be in `ONCALL_APPROVERS`; there is a confirm dialog). The buttons are replaced by
  "Approved by @you at ...", a *Fix applied* message appears once, and the card goes Applying, then Verifying.
- [ ] **About 4 minutes later**: a *Verification* message with a ticked line per whole minute
  (`0.0% errors of 78 requests`), the card turns green *Recovered*, and a *Postmortem* posts with impact, cause, action,
  verification, follow-up, and buttons to Netra and Temporal.
- [ ] `data/runtime/flags.json`: `image_provider` is `litellm`, and `changes` has exactly one entry.
- [ ] **Temporal** (http://localhost:8233): open the workflow. The summary reads `INC-000N · <alert> (critical, ...)`; the
  *Current details* panel shows the finding, decision and minutes; events are labelled in words ("Investigate: step 2 of 8");
  Queries tab, `state`, returns the whole incident. In the list, filter `Outcome = "recovered"`.
- [ ] **Netra**: the traces of services `launchkit-oncall-listener` and `launchkit-oncall-agent`: one trace per incident with
  the Netra MCP calls, the files read, the Slack posts and the one flag write.
- [ ] **Terminal**: `uv run launchkit oncall status` lists the incident; `uv run launchkit oncall show INC-000N` prints its
  timeline.

Reset with `uv run launchkit fault clear`. Wait 2 to 3 minutes for Netra's rule to return to RESOLVED before the next run: it
only notifies when its state changes.

### Scenario 2: a code bug the agent can't fix

```
uv run launchkit fault clear
uv run launchkit fault code          # Ember's posters fail on any provider: its brand has 2 colours, the code expects 3
# wait for Netra's alert (1 to 2 minutes)
uv run launchkit fault clear         # as soon as the page is posted: a fault left on starts more incidents
```

Expected: **no proposal and no buttons.** A red message pages `ONCALL_PAGE_USER`. The finding names the exception
(`IndexError`), the file and line (`launchkit/adapters/image_providers.py:35 in accent_colour`), the code there, that
`workspaces/ember/rules.yaml` defines 2 colours, and that the failing traces are tenant `ember` while other brands succeed. With
the real model it reads both files itself. `flags.json` has no change. The card ends *Handed to a person*.

### The same thing as one command

```
uv run launchkit oncall e2e --scenario provider --scripted --auto-approve    # about 8 minutes, hands-off, no model
uv run launchkit oncall e2e --scenario code --scripted                       # about 4 minutes
```

`e2e` starts the traffic, turns a fault on, triggers the alert, lets the agent run, then checks Temporal, the files, Slack and
Netra and prints a PASS/FAIL line for each; every line must say PASS. It turns the fault off and stops the traffic at the end.
`--real-alert` waits for Netra's own alert instead of posting a saved one (the listener must be running);
`--auto-approve` signals the approval to Temporal instead of a Slack click, so it is the one thing that run does not exercise
(do the Approve click by hand once). Without `--real-alert`, leave the listener off, or Netra's real alert starts a second incident.
It needs Temporal and a worker running; `doctor` says if not.

## Level 3: live, with the real model

Same as Level 2 with a real model. The worker makes the model calls; the listener only records which model.

- **Your own OpenAI key** (no VPN): put `OPENAI_API_KEY` in `.env`, start the worker with `ONCALL_OPENAI_DIRECT=1`, and start
  the listener *without* `ONCALL_MODEL=scripted` (the default is `gpt-4.1`). `doctor` makes one 1-token call to prove the key works.
- **KeyValue's proxy** (the demo): connect the VPN; nothing else changes (`LITELLM_API_KEY`, `LITELLM_BASE_URL` in `.env`).
- One command: `ONCALL_OPENAI_DIRECT=1 uv run launchkit oncall e2e --scenario provider --real-alert --auto-approve`, then the same with
  `--scenario code`. Cost on `gpt-4.1` is a few cents an incident, capped at $0.50.

What is different from the scripted run:

- The investigation steps and the wording come from the model, and it opens files itself with `read_source`; each file it opens is
  a `read` line on the timeline. In our live runs it found the provider outage in one step and, for the code bug, read the code and
  Ember's rules file, called it a code bug, and proposed a patch.
- For a code bug the postmortem may include a **proposed patch**, labelled *unverified, not applied*. The agent never edits code.
- The model's prompts, tool calls and token usage are in Netra under `launchkit-oncall-agent`.
- **Read its postmortem critically.** Wording varies between runs, and models overstate. Check that every number it quotes is on the
  timeline or in the alert, and that it doesn't say "all requests" or "outage" for a partial failure. Our first real runs did both
  (and copied an example number out of the prompt), which is why the prompt is now at `oncall-v4`. **Report what you find.**

## Things to try to break it

| Try | Expect |
|---|---|
| `ONCALL_MODEL=scripted uv run launchkit oncall inject --times 10` | One incident, one timeline line; the other nine are "duplicate" |
| Click Approve twice quickly | One "Fix applied"; the second click finds the buttons gone |
| Click Approve on an older incident's message | A private "That incident is already closed" |
| Click Approve as someone not in `ONCALL_APPROVERS` | A private "not on the approvers list"; nothing changes |
| Stop `oncall_traffic.py` after you approve | Verification reads quiet minutes: *not recovered*, a red page, no rollback |
| Leave a proposal unanswered | After 10 minutes a page; after 10 more, closed as expired, nothing changed |
| Stop the worker (Ctrl-C) mid-incident, click Approve while it is down, start it again | Temporal holds the click; the incident carries on; still one write. Proven by the "apply once" check; not yet rehearsed live |

## Not verified yet

Said plainly, so nobody assumes otherwise:

- **The latest prompt (`oncall-v4`) and the trace-count tool output** are unit-tested but were not run live. The runs before them
  (real model, provider outage and code bug) passed, and the problems found in those runs are what v4 fixes. One provider run and
  one code-bug run on v4 should be the first thing you do with the real model.
- **The real model through the KeyValue proxy**: our real-model runs used a personal OpenAI key. The code path differs only in
  the client.
- **The kill-the-worker rehearsal**, live, for the demo.
- **The kill switch** (`"oncall_enabled": false` in `flags.json`): implemented, no check covers it.
- **Versioning a running incident** (`workflow.patched`): not built. The prompt version and model are pinned per incident.
- **Several incidents for one problem**: if the fault stays on after an incident closes, Netra's next change of state starts a new
  incident. That is by design, but it surprised us once during testing.
- **Timing**: `VERIFY_DELAY` and `VERIFY_LAG` in `launchkit/oncall/limits.py` are measured on one laptop (about 4 minutes from
  approval to Recovered), not tuned.

## When it doesn't work

Run `uv run launchkit oncall doctor` first: it checks all of this and names the fix.

| Symptom | Likely cause |
|---|---|
| Approve click: "not on the approvers list" | Your Slack user id isn't in `ONCALL_APPROVERS` in `.env`; restart the listener after changing it |
| Model calls time out, steps fail, the incident pages | The LiteLLM proxy is behind the VPN. Use `ONCALL_MODEL=scripted`, connect, or use your own key (`ONCALL_OPENAI_DIRECT=1` on the worker) |
| The investigation finds 0 failed traces | The fault or the traffic isn't running, or the alert came before failing traces reached Netra |
| Netra's alert never arrives | The rule is still firing from the last run (wait until RESOLVED); the rule is paused; or the listener isn't running |
| A second incident appears for the same failure | A second Netra alert rule matches the traffic. The demo's rule filters on service `launchkit-oncall-demo`; an alert with no filter also fires on it |
| "recovered" never arrives | Traffic stopped, or fewer than 10 requests a minute: quiet minutes fail on purpose |
| Workflow tasks failing after a Temporal reset | Search attributes are missing on a fresh dev server; restart the worker and the listener, which register them |
| Nothing in the Slack thread | The bot isn't in the channel, `ONCALL_CHANNEL` is wrong, or Netra's webhook belongs to the On-Call app itself (the listener ignores its own app: use a separate Slack app for the webhook) |
| Two workers or listeners answering | An old process is still running. Stop each by its process id; `pkill -f` stops other people's too |

## Where things are

| What | Where |
|---|---|
| The spec | `docs/session-8/oncall-agent-spec.md` |
| How to run the demo | `docs/session-8/runbook.md` |
| The workflow, limits, allowed actions | `launchkit/oncall/workflow.py`, `launchkit/oncall/limits.py` |
| Alert parsing, grouping, the Slack listener | `launchkit/oncall/intake.py` |
| The model's investigation and prompts | `launchkit/oncall/agent.py` |
| What the agent can read | `launchkit/oncall/code.py` |
| How the thread looks / what Temporal shows | `launchkit/oncall/slack_view.py`, `launchkit/oncall/temporal_view.py` |
| `doctor`, `setup-alert`, `e2e` | `launchkit/oncall/doctor.py`, `launchkit/oncall/e2e.py` |
| The checks | `checks/test_oncall.py` |
| One incident's files | `data/incidents/<incident id>/` (`timeline.md`, `postmortem.md`) |
