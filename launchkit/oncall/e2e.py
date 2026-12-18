"""Session 8: `launchkit oncall e2e`, the whole demo as one command with a pass/fail report.

It starts the poster traffic, turns a fault on, triggers the alert, lets the agent run, and then checks what actually
happened in every place a person would look: Temporal, the files, Slack and Netra. Two scenarios:

    provider   the image provider fails; the agent proposes the switch, a person approves, it applies once, verifies, recovers
    code       a bug in LaunchKit's code; the agent can't fix it, so it hands over to a person and changes nothing

The approval is the one step a person normally does. `--auto-approve` signals the approval to Temporal directly (not through a
Slack click: that is the one thing it does not exercise), which makes the run hands-off. Without it the command waits for
you to click Approve in Slack, and the Slack listener must be running.

It needs a Temporal server and a worker already running (`launchkit oncall doctor` checks). It starts and stops the traffic
itself and turns the fault off at the end.
"""

import asyncio
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

from launchkit import runtime_flags
from launchkit.settings import ROOT

FIXTURE = "critical"
GREEN, RED_BAR = "#12B76A", "#D92D20"
T0 = time.time()


def say(text: str):
    print(f"[{int(time.time() - T0) // 60:02d}:{int(time.time() - T0) % 60:02d}] {text}", flush=True)


async def until(predicate, seconds: float, every: float = 2.0):
    """The predicate's value once it is truthy, or None after `seconds`. The predicate may be async."""
    end = time.time() + seconds
    while time.time() < end:
        value = predicate()
        value = await value if asyncio.iscoroutine(value) else value
        if value:
            return value
        await asyncio.sleep(every)
    return None


def blocks_of(message: dict) -> list:
    attachments = message.get("attachments") or []
    return attachments[0].get("blocks", []) if attachments and attachments[0].get("blocks") else [b for b in message.get("blocks", []) if b.get("type") != "rich_text"]


def color_of(message: dict) -> str | None:
    return (message.get("attachments") or [{}])[0].get("color")


def thread(channel: str, ts: str) -> dict[str, list]:
    """The incident's messages in Slack, by key (the part after the incident id): {"card": [message], "applied": [message], ...}."""
    from slack_sdk import WebClient

    out: dict[str, list] = {}
    for m in WebClient(token=os.environ["SLACK_BOT_TOKEN"]).conversations_replies(channel=channel, ts=ts, include_all_metadata=True, limit=200)["messages"][1:]:
        key = m.get("metadata", {}).get("event_payload", {}).get("key", "")
        out.setdefault(key.split(":", 1)[-1], []).append(m)
    return out


async def trace_in_netra(short_id: str) -> bool:
    """Is there a trace of this incident in Netra (service launchkit-oncall-listener, spans tagged with its INC id)?"""
    from launchkit.oncall.netra import Mcp

    mcp, now, fmt = Mcp(), datetime.now(timezone.utc), "%Y-%m-%dT%H:%M:%S.000Z"
    traces = json.loads(mcp.call("netra_query_traces", {"startTime": (now - timedelta(minutes=30)).strftime(fmt), "endTime": now.strftime(fmt), "limit": 10,
                                                        "filters": [{"field": "service", "operator": "equals", "type": "string", "value": "launchkit-oncall-listener"}]}))["data"]
    for trace in traces:
        for span in json.loads(mcp.call("netra_get_trace_by_id", {"traceId": trace["id"]})):
            if (span.get("metadata") or {}).get("oncall.short_id") == short_id:
                return True
    return False


def rule_status() -> str | None:
    """The state of our alert rule in Netra (FIRING, RESOLVED, ...), or None if it doesn't exist."""
    from launchkit.oncall.doctor import RULE, alert_configs
    from launchkit.oncall.netra import Mcp

    return next((c.get("status") for c in alert_configs(Mcp()) if c["name"] == RULE), None)


async def e2e(args) -> int:
    from launchkit.oncall import commands, doctor, intake
    from launchkit.oncall.workflow import Decision

    scripted = args.scripted
    os.environ["ONCALL_MODEL"] = "scripted" if scripted else os.environ.get("ONCALL_MODEL", "gpt-4.1")  # inject pins this into the incident
    if not scripted and not args.real_alert:  # with Netra's own alert the listener (started by `oncall up`) decides the model
        from urllib.parse import urlsplit

        route = doctor.model_route()
        base = urlsplit(os.environ.get("LITELLM_BASE_URL", ""))
        if route is None or (route == "proxy" and not doctor.reachable(base.hostname, base.port or 443)):
            print("No model to call: the LiteLLM proxy is not reachable (VPN?) and ONCALL_OPENAI_DIRECT=1 with OPENAI_API_KEY is not set.\n"
                  "Connect the VPN, or test with your own key, or run with --scripted (the same Netra reads, no model).")
            return 2
        say(f"Model route: {'your OPENAI_API_KEY, direct' if route == 'direct' else 'the LiteLLM proxy'}. The worker must use the same route (it makes the model calls).")
    client = await commands.try_connect()
    if client is None or not await doctor.pollers(client):
        print("Temporal and a worker must be running first:\n  temporal server start-dev --db-filename data/temporal.db\n  uv run launchkit oncall worker\nThen `uv run launchkit oncall doctor` to check the rest.")
        return 2
    if not args.auto_approve and args.scenario == "provider":
        say("Not auto-approving: the Slack listener must be running (uv run launchkit oncall listen), and YOU click Approve in Slack.")
    scenario = args.scenario
    if args.real_alert:
        status = rule_status()
        if status is None:
            print("The alert rule 'LaunchKit image errors' does not exist in this Netra project: uv run launchkit oncall setup-alert")
            return 2
        say(f"Trigger: Netra's own alert (rule is {status}). The Slack listener (`uv run launchkit oncall up`) must be running; it decides the model.")
    approval = "no approval needed: it should hand over" if scenario == "code" else ("auto-approved by signal" if args.auto_approve else "approved by a person in Slack")
    who = "the model the listener runs (see `oncall up`)" if args.real_alert else ("scripted investigator" if scripted else "real model")
    say(f"Scenario '{scenario}', {who}, {approval}. About {'8' if scenario == 'provider' else '4'} minutes.")

    traffic, log = None, None
    results: list[tuple[bool, str]] = []
    check = lambda ok, text: results.append((bool(ok), text))  # noqa: E731
    try:
        runtime_flags.clear_fault()
        if not args.no_traffic:
            log = open(intake.incidents_dir().parent / "e2e-traffic.log", "w", encoding="utf-8")
            traffic = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "oncall_traffic.py"), "--minutes", "25"], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
            say(f"Poster traffic started; {args.warmup} s of healthy requests first.")
            await asyncio.sleep(args.warmup)
        if args.real_alert:  # an incident still running from an earlier alert would swallow Netra's next message ("updated"), and no new one would start
            async def busy():
                return [i for i in intake._read("open.json", {}).values() if await intake.still_running(i, client)]

            if await busy():
                say("An incident from an earlier alert is still open; waiting for it to finish before turning the fault on...")
                if not await until(lambda: _none(busy()), 360, 10):
                    say("It did not finish in 6 minutes: see `uv run launchkit oncall status`.")
                    return 1
        if args.real_alert and rule_status() == "FIRING":
            say("Netra's rule is still FIRING from earlier; Netra only notifies on a change of state. Waiting for it to resolve on healthy traffic...")
            if not await until(lambda: rule_status() != "FIRING", 360, 10):
                say("The rule did not resolve in 6 minutes: is the traffic healthy and running?")
                return 1
        if scenario == "provider":
            runtime_flags.set_fault("gpu", 0.33)
            say(f"Fault on: 33% of image generations fail on provider gpu. Waiting {args.lag} s for the failing traces to reach Netra.")
        else:
            runtime_flags.set_code_fault()
            say(f"Code fault on: Ember's posters fail (two colours, the code expects three). Waiting {args.lag} s for the failing traces to reach Netra.")
        await asyncio.sleep(args.lag)

        # -- trigger -----------------------------------------------------------------------------------------------
        if args.real_alert:
            say("Waiting for Netra's real alert (the Slack listener must be running)...")
            started = await until(lambda: next((r for r in commands.incidents() if r["started"] > T0 and r.get("alert_name") == "LaunchKit image errors"), None), 300, 5)
            if not started:
                say("No incident started within 5 minutes: is the alert rule on, and the listener running? (uv run launchkit oncall doctor)")
                return 1
            incident_id = started["incident_id"]
        else:
            say("Posting a saved real Netra alert and routing it (what the listener does for a real one).")
            await commands.inject(argparse_namespace(times=1, fixture=FIXTURE))
            alert = intake.parse(json.loads((ROOT / "fixtures" / "oncall" / f"netra_alert_{FIXTURE}.json").read_text(encoding="utf-8")))
            incident_id = intake.open_incident(intake.group_id(alert))
        handle = client.get_workflow_handle(incident_id)
        meta = json.loads((intake.incidents_dir() / incident_id / "meta.json").read_text(encoding="utf-8")) if (intake.incidents_dir() / incident_id / "meta.json").exists() else {}
        short = meta.get("short_id", "")
        say(f"Incident {short or incident_id} started.")

        # -- approval ----------------------------------------------------------------------------------------------
        if scenario == "provider":
            # With Netra's own alert the incident starts during the wait above, so it may already be waiting, or already approved by a person
            # in Slack. Either way it must have proposed something.
            state = await until(lambda: _proposed(handle), 120)
            check(state, "the agent investigated and proposed a fix")
            if state and state["decision"]:
                say(f"Already decided ({state['decision']}): a person approved it in Slack.")
            elif state and args.auto_approve:
                approver = (os.environ.get("ONCALL_APPROVERS", "").split(",")[0].strip()) or "UE2E"
                await handle.signal("decision", Decision(True, approver, "e2e script"))
                say(f"Approved by signal as {approver} (not through a Slack click).")
            elif state:
                say(f"==> Approve the proposal for {short or incident_id} in Slack now (in the thread under the alert). Waiting up to 10 minutes.")
        wait = 720 if scenario == "provider" else 180
        try:
            outcome = await asyncio.wait_for(handle.result(), wait)
        except Exception as error:  # timeout or a failed workflow
            outcome = None
            check(False, f"the incident finished within {wait // 60} minutes ({type(error).__name__})")
        say(f"Incident finished: {outcome}")

        # -- what happened, in every place a person would look -----------------------------------------------------------
        timeline = (intake.incidents_dir() / incident_id / "timeline.md").read_text(encoding="utf-8")
        flags = runtime_flags.read()
        changes = flags.get("changes", [])
        if scenario == "provider":
            check(outcome == "recovered", f"outcome is 'recovered' (was {outcome!r})")
            check(len(changes) == 1 and flags.get("image_provider") == "litellm", f"exactly one change, image_provider -> litellm (flags: {flags.get('image_provider')}, {len(changes)} change(s))")
            check(timeline.count(" applied ") == 1 and " propose " in timeline and " decision " in timeline, "timeline: one proposal, one decision, one 'applied'")
            check(timeline.count(" verify ") >= 4 and "verify   recovered" in timeline, "timeline: three whole minutes read, then 'recovered' decided in code")
        else:
            check(outcome == "handed to a person", f"outcome is 'handed to a person' (was {outcome!r})")
            check(not changes and " propose " not in timeline, "nothing was proposed or changed")
            check(re.search(r"tenant\W+ember", timeline, re.I) and "image_providers.py" in timeline, "the finding names the tenant (ember) and the file")
            check(len(re.findall(r"^\d\d:\d\d:\d\d  read +", timeline, flags=re.M)) >= 1, "the agent opened source files (read lines on the timeline)")
        check((intake.incidents_dir() / incident_id / "postmortem.md").exists(), "postmortem.md was written")
        if not args.real_alert:
            alert = intake.parse(json.loads((ROOT / "fixtures" / "oncall" / f"netra_alert_{FIXTURE}.json").read_text(encoding="utf-8")))
            check(intake.open_incident(intake.group_id(alert)) is None, "the alert group was freed for the next incident")

        described = await handle.describe()
        state = await handle.query("state")
        found = {key.name: value for key, value in described.typed_search_attributes}
        check(found.get("Outcome") == outcome and found.get("ShortId") == short, f"Temporal: search attributes Outcome={found.get('Outcome')!r}, ShortId={found.get('ShortId')!r}")
        check(state["findings"] and state["outcome"] and (scenario == "code" or state["decision"]), "Temporal: the state query holds the findings, the decision and the outcome")

        if os.environ.get("SLACK_BOT_TOKEN"):
            memo = await described.memo()
            msgs = thread(memo["slack_channel"], memo["slack_thread_ts"])
            words = lambda key: json.dumps(blocks_of(msgs[key][0])) if key in msgs else ""  # noqa: E731
            check(len(msgs.get("card", [])) == 1 and ("Recovered" if scenario == "provider" else "Handed to a person") in words("card"), "Slack: one status card, ending on the outcome")
            check("Step 1" in words("steps") and len(msgs.get("steps", [])) == 1, "Slack: one investigation checklist")
            if scenario == "provider":
                check(len(msgs.get("proposal", [])) == 1 and not any(b.get("type") == "actions" for b in blocks_of(msgs["proposal"][0])) and "Approved" in words("proposal"),
                      "Slack: one proposal, its buttons replaced by who approved")
                check(len(msgs.get("applied", [])) == 1, "Slack: one 'Fix applied' message")
                check(words("verify").count(":white_check_mark:") >= 3, "Slack: a ticked line per verified minute")
                check("outcome" not in msgs, "Slack: no page (nobody had to take over)")
            else:
                check("proposal" not in msgs, "Slack: no proposal, so no buttons to click")
                check("outcome" in msgs and color_of(msgs["outcome"][0]) == RED_BAR, "Slack: a red page for the person who takes over")
            check("*Impact*" in words("postmortem") and "link_" in words("postmortem"), "Slack: a postmortem with its parts and link buttons")
        else:
            say("SLACK_BOT_TOKEN is not set: skipping the Slack checks.")
        if short and os.environ.get("NETRA_API_KEY"):
            await asyncio.sleep(10)  # the spans of the last activities are still being exported
            seen = await until(lambda: trace_in_netra(short), 60, 10)
            check(seen, f"Netra: a trace of {short} (listener -> workflow -> activities -> Netra MCP calls, code reads, Slack posts)")
    finally:
        runtime_flags.clear_fault()
        if traffic:
            traffic.terminate()
            try:
                traffic.wait(timeout=30)
            except subprocess.TimeoutExpired:
                traffic.kill()
        if log:
            log.close()

    print("\nResult")
    for ok, text in results:
        print(f"  {'PASS' if ok else 'FAIL'}  {text}")
    failed = [t for ok, t in results if not ok]
    print(f"\n{len(results) - len(failed)} of {len(results)} checks passed." + ("" if not failed else "  Look at: uv run launchkit oncall show " + (short or incident_id)))
    return 1 if failed else 0


async def _none(pending) -> bool:
    return not await pending


async def _proposed(handle):
    """The incident's state once it has proposed a fix (whether or not it has been decided since), else None."""
    try:
        state = await handle.query("state")
        return state if state["proposal"] else None
    except Exception:
        return None


def argparse_namespace(**kwargs):
    import argparse

    return argparse.Namespace(**kwargs)
