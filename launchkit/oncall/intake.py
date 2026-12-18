"""Session 8: alert intake. A Netra message in Slack becomes one AlertReceived; AlertReceived becomes one incident.

The parser reads attachments[0].blocks (Netra posts no top-level text). Headers use Slack shortcodes
(":red_circle: Critical: <name>"), field labels vary a little (Threshold / Critical threshold, Triggered at / Resolved
at), and nothing in the message is machine-readable: a message belongs to an incident by project plus alert name.

route() is the one path an alert takes, from the listener, the catch-up after a restart, and `launchkit oncall inject`.
"""

import json
import os
import re
import time
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

from launchkit.settings import settings

HEADER = re.compile(r"^\s*(?::[\w+\-]+:|[^\w\s:]+)?\s*(?P<transition>[^:]+?):\s+(?P<name>.+?)\s*$")
LEVELS = {"critical": "critical", "escalated to critical": "critical", "warning": "warning", "back to warning": "warning", "resolved": "resolved"}


@dataclass
class AlertReceived:
    alert_name: str
    transition: str
    level: str  # critical | warning | resolved
    project: str
    current_value: str
    triggered_at: str
    traces_url: str
    window_start: str  # from the View Traces button; the agent's first search window
    window_end: str
    slack_channel: str
    slack_ts: str


@dataclass
class IncidentInput:
    """Pinned when the incident starts: a running incident keeps this prompt and model even if the code moves on."""
    alert: AlertReceived
    incident_id: str
    prompt_version: str
    model: str
    service: str
    environment: str
    short_id: str = ""  # INC-0007: what people say and type; the workflow id stays the long one


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def dedupe_key(alert: AlertReceived) -> str:
    return f"{alert.project}|{alert.alert_name}|{alert.transition}|{alert.triggered_at}"


def group_id(alert: AlertReceived) -> str:
    return f"{slug(alert.project)}-{slug(alert.alert_name)}"


def parse(event: dict) -> AlertReceived | None:
    """An Error Rate alert from Netra, or None for anything else (an online-eval alert, a human, a half message)."""
    blocks = next((a.get("blocks", []) for a in event.get("attachments", [])), [])
    header = next((b["text"]["text"] for b in blocks if b.get("type") == "header"), "")
    found = HEADER.match(header)
    level = LEVELS.get(found["transition"].lower()) if found else None
    fields = {}
    for block in blocks:
        for field in block.get("fields", []):
            label, _, value = field.get("text", "").partition("\n")
            fields[label.strip("* ")] = value.strip()
    if level is None or fields.get("Metric") != "Error Rate":
        return None
    url = next((e["url"] for b in blocks for e in b.get("elements", []) if e.get("url") and "/traces" in e["url"]), "")
    query = parse_qs(urlparse(url).query)
    return AlertReceived(
        alert_name=found["name"], transition=found["transition"], level=level, project=fields.get("Project", ""),
        current_value=fields.get("Current value", ""), triggered_at=fields.get("Triggered at") or fields.get("Resolved at", ""),
        traces_url=url, window_start=(query.get("startTime") or [""])[0], window_end=(query.get("endTime") or [""])[0],
        slack_channel=event.get("channel", ""), slack_ts=event.get("ts", ""),
    )


def incidents_dir():
    return settings.data_dir / "incidents"


def _read(name: str, default):
    try:
        return json.loads((incidents_dir() / name).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _write(name: str, value):
    incidents_dir().mkdir(parents=True, exist_ok=True)
    fresh = incidents_dir() / (name + ".tmp")
    fresh.write_text(json.dumps(value), encoding="utf-8")
    os.replace(fresh, incidents_dir() / name)


def next_short_id() -> str:
    """INC-0001, INC-0002, ...: a counter in data/incidents, under a lock (the listener and a catch-up may both start incidents)."""
    import fcntl

    incidents_dir().mkdir(parents=True, exist_ok=True)
    with open(incidents_dir() / "counter.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        n = _read("counter.json", {}).get("n", 0) + 1
        _write("counter.json", {"n": n})
    return f"INC-{n:04d}"


def first_time(key: str) -> bool:
    """True once per key: Slack's retries and a catch-up after a restart show the same message again."""
    seen = incidents_dir() / "seen.jsonl"
    if seen.exists() and key in {json.loads(line) for line in seen.read_text(encoding="utf-8").splitlines()}:
        return False
    incidents_dir().mkdir(parents=True, exist_ok=True)
    with seen.open("a", encoding="utf-8") as f:
        f.write(json.dumps(key) + "\n")
    return True


def open_incident(group: str) -> str | None:
    return _read("open.json", {}).get(group)


def set_open(group: str, incident_id: str | None):
    # ponytail: read-modify-write with no lock; the listener and the worker rarely touch it together. A lock if they do.
    opened = _read("open.json", {})
    if incident_id:
        opened[group] = incident_id
    else:
        opened.pop(group, None)
    _write("open.json", opened)


def last_ts() -> str:
    return _read("listener.json", {}).get("ts", "0")


def save_ts(ts: str):
    _write("listener.json", {"ts": max(ts, last_ts())})


async def still_running(incident_id: str, client) -> bool:
    """open.json says this incident is open; Temporal says whether it is. A workflow that was terminated or died never ran its
    close step, and an alert must not be signalled into it (Temporal would start a new run under the same id)."""
    try:
        return (await client.get_workflow_handle(incident_id).describe()).status.name == "RUNNING"
    except Exception:
        return False


async def route(alert: AlertReceived, client) -> str:
    """Start the group's incident, or tell the open one. Returns what happened: started, updated, duplicate, no open incident.
    Signal-with-start, so two messages arriving together can't start two workflows."""
    from launchkit.oncall import temporal_view
    from launchkit.oncall.limits import PROMPT_VERSION
    from launchkit.oncall.workflow import IncidentWorkflow

    if not first_time(dedupe_key(alert)):
        return "duplicate"
    group = group_id(alert)
    existing = open_incident(group)
    if existing is not None and not await still_running(existing, client):  # it crashed or was terminated before it could close itself
        set_open(group, None)
        existing = None
    if existing is None and alert.level == "resolved":
        return "no open incident"
    if alert.level == "resolved":  # never starts anything: a stale open.json entry must not start an incident
        try:
            await client.get_workflow_handle(existing).signal("netra_update", alert)
        except Exception:
            return "no open incident"
        return "updated"
    incident_id = existing or f"incident-{group}-{time.strftime('%Y%m%dT%H%M', time.gmtime())}"
    if existing is None:
        set_open(group, incident_id)
    pinned = IncidentInput(alert=alert, incident_id=incident_id, prompt_version=PROMPT_VERSION,
                           model=os.environ.get("ONCALL_MODEL", "gpt-4.1"), service="launchkit-oncall-demo", environment="production",
                           short_id=next_short_id() if existing is None else "")
    await client.start_workflow(IncidentWorkflow.run, pinned, id=incident_id, task_queue=os.environ.get("TEMPORAL_TASK_QUEUE", "oncall"),
                                start_signal="netra_update", start_signal_args=[alert], **temporal_view.start_options(pinned))
    return "updated" if existing else "started"


def approvers() -> set[str]:
    return {u.strip() for u in os.environ.get("ONCALL_APPROVERS", "").split(",") if u.strip()}


def build_app(client):
    """The Bolt app: Netra messages in, Approve/Reject clicks in, both become Temporal signals. `client` is a Temporal client."""
    from slack_bolt.async_app import AsyncApp

    from launchkit.oncall.workflow import Decision

    app = AsyncApp(token=os.environ["SLACK_BOT_TOKEN"])
    channel = os.environ["ONCALL_CHANNEL"]
    netra_bot = os.environ["NETRA_SLACK_BOT_ID"]

    async def reply(event: dict, text: str):
        """A note in the message's thread. Best effort: Slack refusing one reply must not stop the listener."""
        try:
            await app.client.chat_postMessage(channel=channel, thread_ts=event["ts"], text=text)
        except Exception as error:
            print(f"{time.strftime('%H:%M:%S')}  could not reply to {event.get('ts')}: {error}", flush=True)

    async def handle(event: dict):
        if event.get("channel") != channel or event.get("bot_id") != netra_bot:
            return
        alert = parse(event)
        if alert is None:
            print(f"{time.strftime('%H:%M:%S')}  unreadable Netra message {event.get('ts')}", flush=True)
            await reply(event, "Could not read this alert, so no incident was started.")
        else:
            outcome = await route(alert, client)
            print(f"{time.strftime('%H:%M:%S')}  {alert.transition}: {alert.alert_name} -> {outcome}", flush=True)
            if outcome == "no open incident":
                await reply(event, "No open incident for this alert.")
        save_ts(event["ts"])

    @app.event("message")
    async def on_message(event):
        await handle(event)

    async def on_click(ack, body, respond, approved: bool):
        await ack()
        user, incident_id = body["user"]["id"], body["actions"][0]["value"]
        if user not in approvers():
            await respond(text="You are not on the approvers list, so this click did nothing.", response_type="ephemeral", replace_original=False)
            return
        if not await still_running(incident_id, client):  # an old message's buttons outlive its incident: a stale click must do nothing
            await respond(text="That incident is already closed.", response_type="ephemeral", replace_original=False)
            return
        try:
            await client.get_workflow_handle(incident_id).signal("decision", Decision(approved, user, time.strftime("%H:%M:%S")))
        except Exception:  # the incident is already closed
            await respond(text="That incident is already closed.", response_type="ephemeral", replace_original=False)

    @app.action(re.compile("^link_"))
    async def link_clicked(ack):
        await ack()  # a link button opens its page; Slack still sends the click, and wants it acknowledged

    @app.action("approve")
    async def approve(ack, body, respond):
        await on_click(ack, body, respond, True)

    @app.action("reject")
    async def reject(ack, body, respond):
        await on_click(ack, body, respond, False)

    async def catch_up():
        """Netra messages posted while the listener was down, in order. Dedupe makes seeing one twice harmless.
        The very first start has nothing to catch up on: it starts from now, not from the channel's whole history."""
        if last_ts() == "0":
            save_ts(f"{time.time():.6f}")
            return
        history = await app.client.conversations_history(channel=channel, oldest=last_ts(), limit=200)
        for event in reversed(history["messages"]):
            await handle({**event, "channel": channel})

    app.catch_up = catch_up
    return app
