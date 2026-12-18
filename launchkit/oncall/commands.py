"""`launchkit oncall ...` and `launchkit fault ...`: the Session 8 commands."""

import asyncio
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from launchkit import runtime_flags
from launchkit.settings import ROOT


def add_oncall_parser(sub):
    oncall = sub.add_parser("oncall", help="Session 8: the on-call agent. worker and listen run for the whole demo; inject is the fallback")
    actions = oncall.add_subparsers(dest="action", required=True)
    actions.add_parser("worker", help="the Temporal worker: IncidentWorkflow and its activities")
    actions.add_parser("listen", help="the Slack listener: Netra alerts and Approve/Reject clicks become Temporal signals")
    inject = actions.add_parser("inject", help="post a saved real Netra alert (labelled injected) and route it, as if Netra had sent it")
    inject.add_argument("--times", type=int, default=1, help="route the same message this many times: it must still be one incident")
    inject.add_argument("--fixture", default="critical", help="which saved alert in fixtures/oncall: critical, critical_15min or resolved")
    actions.add_parser("doctor", help="check everything the demo needs (Temporal, Slack, Netra, the alert rule, traffic, the model) and say what to fix; changes nothing")
    setup = actions.add_parser("setup-alert", help="create the Netra alert rule the agent answers, in your project (once; an existing rule is left alone)")
    setup.add_argument("--name", default="LaunchKit image errors")
    setup.add_argument("--contact-point", default=None, help="the Slack contact point's name (needed only if there is more than one)")
    setup.add_argument("--interval", type=int, default=60, help="seconds between evaluations (default 60)")
    setup.add_argument("--critical", type=float, default=20, help="critical above this error rate, percent (default 20)")
    setup.add_argument("--warning", type=float, default=10, help="warning above this error rate, percent (default 10)")
    e2e = actions.add_parser("e2e", help="run the whole demo end to end (traffic, fault, alert, agent) and report PASS/FAIL for every place you would look")
    e2e.add_argument("--scenario", choices=["provider", "code"], default="provider", help="provider: a provider outage the agent fixes. code: a code bug it can't fix, so it hands over")
    e2e.add_argument("--scripted", action="store_true", help="the scripted investigator instead of the model (no VPN needed)")
    e2e.add_argument("--auto-approve", action="store_true", help="signal the approval to Temporal instead of waiting for a click in Slack (hands-off; needs no listener)")
    e2e.add_argument("--real-alert", action="store_true", help="wait for Netra's real alert instead of posting a saved one (the Slack listener must be running)")
    e2e.add_argument("--no-traffic", action="store_true", help="the poster traffic is already running (scripts/oncall_traffic.py)")
    e2e.add_argument("--warmup", type=int, default=45, help="seconds of healthy traffic before the fault (default 45)")
    e2e.add_argument("--lag", type=int, default=60, help="seconds after the fault for failing traces to reach Netra (default 60)")
    up = actions.add_parser("up", help="start everything the demo needs in this terminal (Temporal if needed, the worker, the Slack listener); Ctrl-C stops what it started")
    up.add_argument("--real", action="store_true", help="use the real model through the LiteLLM proxy (needs the VPN) instead of the scripted investigator")
    up.add_argument("--direct", action="store_true", help="use the real model with your own OPENAI_API_KEY, not the proxy (implies --real)")
    demo = actions.add_parser("demo", help="run a scenario live: traffic, fault, Netra's alert, the agent, then a PASS/FAIL report. You click Approve in Slack for the provider outage")
    demo.add_argument("scenario", choices=["provider", "code"], help="provider: an outage the agent fixes. code: a bug it can't fix, so it hands over")
    demo.add_argument("--auto-approve", action="store_true", help="signal the approval instead of waiting for your click in Slack")
    status = actions.add_parser("status", help="the incidents so far: id, alert, state in Temporal, how it ended")
    status.add_argument("--all", action="store_true", help="every incident (default: the last 10)")
    show = actions.add_parser("show", help="one incident: its Temporal state, its timeline and its postmortem")
    show.add_argument("incident", help="INC-0007, the long incident id, or any part of it that is unique")
    oncall.set_defaults(func=cmd_oncall)

    fault = sub.add_parser("fault", help="Session 8: switch the image fault on or off, for the on-call demo")
    faults = fault.add_subparsers(dest="action", required=True)
    image = faults.add_parser("image", help="make this share of image generations fail on a provider")
    image.add_argument("--rate", type=float, default=0.33)
    image.add_argument("--provider", default="gpu")
    faults.add_parser("code", help="a bug in LaunchKit's code: brands with fewer than three colours (Ember) fail on any provider. The agent can't fix it, so it escalates")
    faults.add_parser("clear", help="fault off, image provider back to gpu, change log emptied: the demo can run again")
    fault.set_defaults(func=cmd_fault)


def cmd_fault(args):
    if args.action == "image":
        runtime_flags.set_fault(args.provider, args.rate)
        print(f"Image fault on: {args.rate:.0%} of {args.provider} generations fail. Flags: {runtime_flags.path()}")
    elif args.action == "code":
        runtime_flags.set_code_fault()
        print(f"Code fault on: every Ember poster fails (its brand has two colours, the code expects three). Flags: {runtime_flags.path()}")
    else:
        runtime_flags.clear_fault()
        print("Fault off. image_provider is back to gpu.")
    return 0


def up_(args):
    from launchkit.oncall.up import up

    return up(args)


def demo_(args):
    """`demo` is e2e with the choices made for a live demo: Netra's own alert as the trigger, the model whatever the listener was started with."""
    import argparse

    from launchkit.oncall.e2e import e2e

    return e2e(argparse.Namespace(scenario=args.scenario, scripted=False, auto_approve=args.auto_approve, real_alert=True, no_traffic=False, warmup=45, lag=60))


def e2e_(args):
    from launchkit.oncall.e2e import e2e

    return e2e(args)


def doctor_():
    from launchkit.oncall.doctor import doctor

    return doctor()


def setup_alert_(args):
    from launchkit.oncall.doctor import setup_alert

    return setup_alert(args)


def cmd_oncall(args):
    return {"worker": lambda: asyncio.run(worker()), "listen": lambda: asyncio.run(listen()), "inject": lambda: asyncio.run(inject(args)),
            "status": lambda: asyncio.run(status(args)), "show": lambda: asyncio.run(show(args)),
            "doctor": lambda: asyncio.run(doctor_()), "setup-alert": lambda: setup_alert_(args), "e2e": lambda: asyncio.run(e2e_(args)),
            "up": lambda: asyncio.run(up_(args)), "demo": lambda: asyncio.run(demo_(args))}[args.action]() or 0


async def connect():
    """The Temporal client. With Netra running in this process, it carries the OpenTelemetry interceptor: a span for every workflow
    start, signal, workflow run and activity, one trace per incident from the listener's start to the worker's last activity."""
    from netra import Netra
    from temporalio.client import Client

    interceptors = []
    if Netra.is_initialized():
        from temporalio.contrib.opentelemetry import TracingInterceptor

        interceptors = [TracingInterceptor()]
    return await Client.connect(os.environ.get("TEMPORAL_ADDRESS", "localhost:7233"), interceptors=interceptors)


def start_tracing(service: str):
    """Send this process's spans to Netra as `service`. Content is kept (NETRA_ENV defaults to development here): the agent's prompts
    and tool results are what you want to read in its traces, and none of it is a customer's."""
    os.environ["LAUNCHKIT_SERVICE"] = service
    os.environ.setdefault("NETRA_ENV", "development")
    from launchkit import observability

    observability.setup()


async def worker():
    start_tracing("launchkit-oncall-agent")  # not the demo's service: the agent's own calls must not count toward the alert
    from temporalio.worker import Worker

    from launchkit.oncall import temporal_view
    from launchkit.oncall.activities import Activities, SlackOut
    from launchkit.oncall.agent import Investigator
    from launchkit.oncall.netra import NetraReads
    from launchkit.oncall.workflow import IncidentWorkflow

    if not os.environ.get("NETRA_OTLP_ENDPOINT"):
        print("NETRA_OTLP_ENDPOINT is not set: Netra reads fail, so verification can never say recovered.")
    queue = os.environ.get("TEMPORAL_TASK_QUEUE", "oncall")
    acts = Activities(SlackOut(), NetraReads(), Investigator())
    client = await connect()
    await temporal_view.register(client)  # the search attributes the workflow updates must exist before it runs
    async with Worker(client, task_queue=queue, workflows=[IncidentWorkflow], activities=acts.everything(), activity_executor=ThreadPoolExecutor(8)):
        print(f"Worker on task queue {queue}. Ctrl-C to stop; the incident carries on when it is back.", flush=True)
        await asyncio.Event().wait()


async def listen():
    from slack_bolt.adapter.socket_mode.async_handler import AsyncSocketModeHandler

    from launchkit.oncall import temporal_view
    from launchkit.oncall.intake import build_app

    start_tracing("launchkit-oncall-listener")
    client = await connect()
    await temporal_view.register(client)
    app = build_app(client)
    await app.catch_up()
    print("Listening on Slack. Netra alerts and Approve/Reject clicks go to Temporal.", flush=True)
    await AsyncSocketModeHandler(app, os.environ["SLACK_APP_TOKEN"]).start_async()


async def inject(args):
    """A saved real Netra message, with the time and window moved to now, posted labelled in the channel for its thread, then
    routed like any alert. Not through the listener: Bolt ignores our own bot's posts, so the listener would never see it."""
    from slack_sdk import WebClient

    from launchkit.oncall.intake import dedupe_key, parse, route

    event = json.loads((ROOT / "fixtures" / "oncall" / f"netra_alert_{args.fixture}.json").read_text(encoding="utf-8"))
    alert = parse(event)
    now = datetime.now(timezone.utc)
    stamp = lambda t: t.strftime("%Y-%m-%dT%H:%M:%S.000Z")  # noqa: E731
    channel = os.environ["ONCALL_CHANNEL"]
    posted = WebClient(token=os.environ["SLACK_BOT_TOKEN"]).chat_postMessage(
        channel=channel, text=f"[injected, not from Netra] {alert.transition}: {alert.alert_name}, {alert.current_value}")
    alert = replace(alert, triggered_at=now.strftime("%b %d, %Y at %I:%M %p UTC") + f" ({int(time.time())})", window_start=stamp(now - timedelta(minutes=3)),
                    window_end=stamp(now), slack_channel=channel, slack_ts=posted["ts"])
    from netra import Netra

    from launchkit.oncall import temporal_view

    start_tracing("launchkit-oncall-listener")  # inject plays the listener: the incident's trace starts here
    client = await connect()
    await temporal_view.register(client)
    outcomes = [await route(alert, client) for _ in range(args.times)]
    print(f"Routed {args.times}x {dedupe_key(alert)}: {', '.join(outcomes)}")
    if Netra.is_initialized():
        Netra.shutdown()  # a short-lived process: send its spans before it exits


# -- status and show: the incidents, from the files and from Temporal ---------------------------------------------------


def incidents() -> list[dict]:
    """Every incident folder, newest first. One written before short ids has no meta.json: it still shows, by its long id."""
    from launchkit.oncall.intake import incidents_dir

    rows = []
    for folder in incidents_dir().glob("incident-*"):
        try:
            meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            meta = {"short_id": "", "incident_id": folder.name, "alert_name": "", "started": folder.stat().st_mtime}
        rows.append({**meta, "folder": folder})
    return sorted(rows, key=lambda row: row["started"], reverse=True)


def outcome_of(folder) -> str:
    """How it ended, from the timeline's closed line; empty while it is open."""
    try:
        lines = [line for line in (folder / "timeline.md").read_text(encoding="utf-8").splitlines() if " closed " in line[8:20]]
    except FileNotFoundError:
        return ""
    return lines[-1][19:].split(":", 1)[0] if lines else ""


async def temporal_state(incident_id: str, client) -> dict:
    """The workflow's status in Temporal, and for a running one its own `state` query (step, actions, cost). Empty if Temporal is down."""
    if client is None:
        return {}
    try:
        handle = client.get_workflow_handle(incident_id)
        described = await handle.describe()
        state = {"temporal": described.status.name.title()}
        if described.status.name == "RUNNING":
            live = await handle.query("state")
            state.update(now=live["status"], step=live["step"], cost=live["cost_usd"])
        return state
    except Exception:
        return {}


async def try_connect():
    try:
        return await asyncio.wait_for(connect(), timeout=3)
    except Exception:
        return None


async def status(args):
    from rich.console import Console
    from rich.table import Table

    console, rows = Console(), incidents()
    if not rows:
        console.print("No incidents yet.")
        return 0
    client = await try_connect()
    table = Table(title="On-call incidents" + ("" if client else "  (Temporal is not reachable: files only)"))
    for column in ("ID", "Alert", "Started", "Temporal", "Now / outcome"):
        table.add_column(column)
    for row in rows if args.all else rows[:10]:
        state = await temporal_state(row["incident_id"], client)
        ended = outcome_of(row["folder"])
        doing = f"{state['now']} (step {state['step']}, ${state['cost']:.2f})" if "now" in state else ended or ("?" if not state else state["temporal"])
        table.add_row(row.get("short_id") or "-", row.get("alert_name") or "-", time.strftime("%b %d %H:%M:%S", time.localtime(row["started"])),
                      state.get("temporal", "?"), doing)
    console.print(table)
    console.print("Detail: [bold]uv run launchkit oncall show INC-0007[/bold]")
    return 0


async def show(args):
    from rich.console import Console

    console, wanted = Console(highlight=False, soft_wrap=True), args.incident.lower()
    found = [row for row in incidents() if wanted in (row.get("short_id", "").lower(), row["incident_id"].lower()) or (wanted in row["incident_id"].lower())]
    exact = [row for row in found if wanted in (row.get("short_id", "").lower(), row["incident_id"].lower())]
    found = exact or found
    if len(found) != 1:
        console.print(f"[red]{'No incident' if not found else str(len(found)) + ' incidents'} match {args.incident!r}.[/red] Try: uv run launchkit oncall status")
        return 1
    row = found[0]
    folder = row["folder"]
    state = await temporal_state(row["incident_id"], await try_connect())
    temporal = os.environ.get("TEMPORAL_UI_URL", "http://localhost:8233").rstrip("/")
    console.print(f"[bold]{row.get('short_id') or row['incident_id']}[/bold]  {row.get('alert_name', '')}  ({row.get('level', '')})")
    console.print(f"  started   {time.strftime('%b %d %H:%M:%S', time.localtime(row['started']))}")
    console.print(f"  temporal  {state.get('temporal', 'not reachable')}" + (f" · now {state['now']} · step {state['step']} · ${state['cost']:.2f}" if "now" in state else ""))
    console.print(f"  outcome   {outcome_of(folder) or 'still open'}")
    console.print(f"  see it    {temporal}/namespaces/default/workflows/{row['incident_id']}")
    console.print(f"  history   temporal workflow show -w {row['incident_id']}")
    console.print("\n[bold]timeline[/bold]")
    try:
        console.print((folder / "timeline.md").read_text(encoding="utf-8").rstrip(), markup=False)
    except FileNotFoundError:
        console.print("  (no timeline yet)")
    post = folder / "postmortem.md"
    console.print(f"\n[bold]postmortem[/bold]  {post.relative_to(ROOT) if post.exists() else 'not written yet'}")
    return 0
