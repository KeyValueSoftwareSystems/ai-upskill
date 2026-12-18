"""Session 8: everything the incident workflow does that touches the world. One class, so a check can hand it fakes.

Each activity is safe to run twice: timeline lines and Slack posts are keyed (a key already there is skipped), and the
flag write checks its change-log key first. `slack` has post(channel, thread, text, blocks, key) and has(channel, thread,
key), find(channel, thread, key) -> the message or None, and update(channel, ts, text, blocks, key); `netra` has
minute(start_iso); `investigator` has step(inp, timeline, n) and postmortem(inp, timeline, reads). What Slack shows is
built in slack_view.py.
"""

import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone

from temporalio import activity

from launchkit import runtime_flags
from launchkit.oncall import limits, slack_view
from launchkit.oncall.tracing import tag, traced
from launchkit.oncall.intake import IncidentInput, dedupe_key, group_id, incidents_dir, set_open

LOCK = threading.Lock()


class SlackOut:
    """The real Slack. Every post carries its key in message metadata, so a retry can find it and not post twice."""

    def __init__(self, token: str | None = None):
        from slack_sdk import WebClient

        self.client = WebClient(token=token or os.environ["SLACK_BOT_TOKEN"])

    def find(self, channel: str, thread: str, key: str) -> dict | None:
        replies = self.client.conversations_replies(channel=channel, ts=thread, include_all_metadata=True, limit=200)
        return next((m for m in replies["messages"] if m.get("metadata", {}).get("event_payload", {}).get("key") == key), None)

    def has(self, channel: str, thread: str, key: str) -> bool:
        return self.find(channel, thread, key) is not None

    @staticmethod
    def body(blocks: list | None, color: str | None) -> dict:
        """A colour bar is an attachment; everything else is plain blocks."""
        if color:
            return {"attachments": [{"color": color, "blocks": blocks or []}]}
        return {"blocks": blocks} if blocks else {}

    def post(self, channel: str, thread: str, text: str, blocks: list | None, key: str, color: str | None = None):
        with traced("slack.post", key=key):
            self._post(channel, thread, text, blocks, key, color)

    def _post(self, channel: str, thread: str, text: str, blocks: list | None, key: str, color: str | None = None):
        self.client.chat_postMessage(channel=channel, thread_ts=thread, text=text, metadata={"event_type": "oncall", "event_payload": {"key": key}}, **self.body(blocks, color))

    def update(self, channel: str, ts: str, text: str, blocks: list | None, key: str, color: str | None = None):
        with traced("slack.update", key=key):
            self._update(channel, ts, text, blocks, key, color)

    def _update(self, channel: str, ts: str, text: str, blocks: list | None, key: str, color: str | None = None):
        self.client.chat_update(channel=channel, ts=ts, text=text, metadata={"event_type": "oncall", "event_payload": {"key": key}}, **self.body(blocks, color))


def postmortem_markdown(inp: IncidentInput, outcome: str, parts: dict) -> str:
    text = (f"# Postmortem: {inp.alert.alert_name} ({slack_view.ident(inp)}, {inp.incident_id})\n\nOutcome: {outcome}\n\n## Impact\n{parts['impact']}\n\n"
            f"## Cause\n{parts['cause']}\n\n## Action\n{parts['action']}\n\n## Verification\n{parts['verification']}\n\n## Follow-up\n{parts['follow_up']}\n")
    if parts.get("patch"):
        text += f"\n## Proposed patch (unverified, not applied)\n```diff\n{parts['patch'].strip()}\n```\n"
    return text


def mention(user: str) -> str:
    return f"<@{user}> " if user else ""


class Activities:
    def __init__(self, slack, netra, investigator):
        self.slack, self.netra, self.investigator = slack, netra, investigator

    def everything(self) -> list:
        """The activities a worker registers."""
        return [self.open_incident, self.set_card, self.investigate_step, self.post, self.post_proposal, self.note, self.recheck, self.apply_action,
                self.read_minute, self.write_postmortem, self.close_incident]

    # -- the timeline: the agent's memory and the postmortem's source --------------------------------------------

    def timeline_file(self, inp: IncidentInput):
        return incidents_dir() / inp.incident_id / "timeline.md"

    def line(self, inp: IncidentInput, key: str, kind: str, text: str):
        """One line, once: a key already written is skipped, so a retried activity never writes it twice."""
        file = self.timeline_file(inp)
        keys = file.with_name("keys.txt")
        with LOCK:
            file.parent.mkdir(parents=True, exist_ok=True)
            if keys.exists() and key in keys.read_text(encoding="utf-8").splitlines():
                return
            with file.open("a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%H:%M:%S')}  {kind:<8} {' '.join(text.split())}\n")
            with keys.open("a", encoding="utf-8") as f:
                f.write(key + "\n")

    def read_timeline(self, inp: IncidentInput) -> str:
        file = self.timeline_file(inp)
        return file.read_text(encoding="utf-8") if file.exists() else ""

    def say(self, inp: IncidentInput, key: str, text: str, blocks: list | None = None, color: str | None = None):
        """Post in the first alert's thread, unless this key is already there."""
        a = inp.alert
        if not self.slack.has(a.slack_channel, a.slack_ts, key):
            self.slack.post(a.slack_channel, a.slack_ts, text, blocks, key, color)

    def upsert(self, inp: IncidentInput, key: str, text: str, blocks: list, color: str | None = None):
        """One message that changes as the incident does: posted the first time, updated in place after. Safe to repeat."""
        a = inp.alert
        found = self.slack.find(a.slack_channel, a.slack_ts, key)
        if found:
            self.slack.update(a.slack_channel, found["ts"], text, blocks, key, color)
        else:
            self.slack.post(a.slack_channel, a.slack_ts, text, blocks, key, color)

    def meta_file(self, inp: IncidentInput):
        return self.timeline_file(inp).with_name("meta.json")

    def show_card(self, inp: IncidentInput, status: str):
        started = json.loads(self.meta_file(inp).read_text(encoding="utf-8"))["started"]
        text, blocks, color = slack_view.card(inp, status, started, time.time())
        self.upsert(inp, f"{inp.incident_id}:card", text, blocks, color)

    # -- activities -----------------------------------------------------------------------------------------------

    @activity.defn
    def open_incident(self, inp: IncidentInput):
        tag(inp)
        meta = self.meta_file(inp)
        with LOCK:
            if not meta.exists():  # what `launchkit oncall status` reads, and the card's start time
                meta.parent.mkdir(parents=True, exist_ok=True)
                meta.write_text(json.dumps({"short_id": inp.short_id, "incident_id": inp.incident_id, "alert_name": inp.alert.alert_name,
                                            "level": inp.alert.level, "started": time.time()}), encoding="utf-8")
        self.line(inp, dedupe_key(inp.alert), "alert", f"{inp.alert.transition}: {inp.alert.alert_name}, {inp.alert.current_value}")
        self.show_card(inp, "investigating")

    @activity.defn
    def set_card(self, inp: IncidentInput, status: str):
        tag(inp)
        self.show_card(inp, status)

    @activity.defn
    def investigate_step(self, inp: IncidentInput, step: int) -> dict:
        tag(inp)
        result = self.investigator.step(inp, self.read_timeline(inp), step)
        for i, text in enumerate(result.get("reads", [])):  # every file the agent opened, before what it concluded
            self.line(inp, f"step{step}:read{i}", "read", text)
        self.line(inp, f"step{step}", f"step {step}", f"{result['finding']} Evidence: {', '.join(result['evidence']) or 'none'}")
        tag(inp, **{"oncall.step": step, "oncall.next": result["next"], "oncall.evidence_traces": ",".join(result["evidence"])})
        text, blocks = slack_view.investigation(inp, self.read_timeline(inp))
        self.upsert(inp, f"{inp.incident_id}:steps", text, blocks)
        return result

    @activity.defn
    def post(self, inp: IncidentInput, key: str, text: str, page: bool = False):
        tag(inp)
        if page:  # a page is its own red message that mentions the person
            shown, blocks, color = slack_view.page(inp, os.environ.get("ONCALL_PAGE_USER", ""), text)
            self.say(inp, key, shown, blocks, color)
        else:
            self.say(inp, key, text)

    @activity.defn
    def post_proposal(self, inp: IncidentInput, proposal: dict):
        tag(inp)
        action = proposal["action"]
        text, blocks = slack_view.proposal(inp, proposal["finding"], proposal["evidence"], action, time.time() + limits.APPROVAL_TIMEOUT.total_seconds())
        self.line(inp, "propose", "propose", f"switch_image_provider(to={action['to']})")
        self.say(inp, f"{inp.incident_id}:proposal", text, blocks)

    @activity.defn
    def note(self, inp: IncidentInput, key: str, kind: str, text: str):
        tag(inp)
        self.line(inp, key, kind, text)
        if kind == "verify":
            shown, blocks = slack_view.verification(self.read_timeline(inp))
            self.upsert(inp, f"{inp.incident_id}:verify", shown, blocks)
        elif kind == "decision":  # the buttons go: whoever decided first is shown, and a second click has nothing to press
            a = inp.alert
            found = self.slack.find(a.slack_channel, a.slack_ts, f"{inp.incident_id}:proposal")
            if found and any(b.get("type") == "actions" for b in found.get("blocks", [])):
                self.slack.update(a.slack_channel, found["ts"], found.get("text", "Decision recorded."), slack_view.decided(found["blocks"], slack_view.decision_line(text, time.time())), f"{inp.incident_id}:proposal")

    @activity.defn
    def recheck(self, inp: IncidentInput, action: dict) -> dict:
        """On wake, act on current facts: the fix may already be in, or the system may have recovered by itself."""
        tag(inp)
        if runtime_flags.read().get("image_provider") == action["to"]:
            return {"skip": f"image_provider is already {action['to']}. Not acting again.", "already": True}
        now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        readings = [self.netra.minute((now - timedelta(minutes=n)).strftime("%Y-%m-%dT%H:%M:%SZ")) for n in (2, 1)]
        if limits.recovered(readings):
            return {"skip": "The error rate is already under the threshold with enough traffic. Not acting.", "already": False}
        return {"skip": None, "already": False}

    @activity.defn
    def apply_action(self, inp: IncidentInput, action: dict, approved_by: str) -> dict:
        tag(inp)
        if runtime_flags.read().get("oncall_enabled") is False:
            return {"refused": "the on-call kill switch (oncall_enabled) is off"}
        with traced("flags.apply_change", key=f"{inp.incident_id}:{action['name']}", to=action["to"], approved_by=approved_by):
            change = runtime_flags.apply_change(key=f"{inp.incident_id}:{action['name']}", field="image_provider", to=action["to"], by="oncall", approved_by=approved_by)
        verb = "was already" if change.get("already") and not change.get("by") else "applied:"  # our own earlier write, found again on a retry, is still "applied"
        self.line(inp, "applied", "applied", f"image_provider {change['from']} -> {change['to']} (key {change['key']}, approved by {approved_by})")
        shown, blocks = slack_view.applied(change, approved_by, verb.startswith("was"))
        self.say(inp, f"{inp.incident_id}:applied", shown, blocks)
        return change

    @activity.defn
    def read_minute(self, start_iso: str) -> dict | None:
        return self.netra.minute(start_iso)

    @activity.defn
    def write_postmortem(self, inp: IncidentInput, outcome: str, cost: float = 0.0):
        tag(inp)
        reads: list = []
        timeline = self.read_timeline(inp)
        parts = self.investigator.postmortem(inp, timeline, reads)
        for i, text in enumerate(reads):
            self.line(inp, f"postmortem:read{i}", "read", text)
        file = self.timeline_file(inp).with_name("postmortem.md")
        file.write_text(postmortem_markdown(inp, outcome, parts), encoding="utf-8")
        steps = sum(1 for _, kind, _ in slack_view.events(timeline) if kind.startswith("step"))
        text, blocks, color = slack_view.postmortem(inp, outcome, parts, steps, cost, slack_view.links(inp, inp.incident_id))
        self.say(inp, f"{inp.incident_id}:postmortem", text, blocks, color)

    @activity.defn
    def close_incident(self, inp: IncidentInput):
        """The group is free again: the next alert starts a new incident."""
        tag(inp)
        set_open(group_id(inp.alert), None)
