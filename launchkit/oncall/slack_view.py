"""Session 8: what the incident looks like in Slack. Pure functions: data in, Block Kit out, nothing sent from here.

One thread per incident, under Netra's alert, built from a few messages that are updated in place instead of a stream of
new ones:

    status card     the incident's state (Investigating, Waiting for approval, ... Recovered), updated as it changes
    investigation   one checklist, a line per step, with the files the agent read
    proposal        finding, evidence, the action, its impact; buttons until a decision, then who decided and when
    applied         the one write
    verification    a line per whole minute, checked in code
    page            its own red message, when a person has to take over
    postmortem      impact, cause, action, verification, follow-up, and the proposed patch if there is one

Every message still carries its key (see SlackOut), so a retry finds and updates it, never posts it twice.
"""

import os
import re
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from launchkit.oncall import limits

# status -> (emoji, label, colour of the card's bar). Anything else (a new outcome) falls back to grey.
STATUS = {
    "investigating": (":mag:", "Investigating", "#2E90FA"),
    "waiting for approval": (":hourglass_flowing_sand:", "Waiting for approval", "#F79009"),
    "applying": (":gear:", "Applying the fix", "#F79009"),
    "verifying": (":stethoscope:", "Verifying recovery", "#2E90FA"),
    "recovered": (":white_check_mark:", "Recovered", "#12B76A"),
    "handed to a person": (":rotating_light:", "Handed to a person", "#D92D20"),
    "not recovered, handed to a person": (":rotating_light:", "Not recovered, handed to a person", "#D92D20"),
    "expired, handed to a person": (":alarm_clock:", "Expired, handed to a person", "#D92D20"),
}
RED = "#D92D20"
TIME = "%H:%M:%S"


def clip(text: str, n: int) -> str:
    text = " ".join(str(text).split()) if "\n" not in str(text) else str(text)
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def when(epoch: float, fmt: str = "{time_secs}") -> str:
    """A time Slack shows in each reader's own zone."""
    return f"<!date^{int(epoch)}^{fmt}|{time.strftime('%H:%M:%S', time.gmtime(epoch))} UTC>"


def ident(inp) -> str:
    return inp.short_id or inp.incident_id


def short(trace_id: str) -> str:
    return trace_id[:8]


def events(timeline: str) -> list[tuple[str, str, str]]:
    """The timeline file as (time, kind, text) triples. A line is `HH:MM:SS  kind(8 wide) text`."""
    out = []
    for line in timeline.splitlines():
        m = re.match(r"^(\d\d:\d\d:\d\d)  (.{8}) (.*)$", line)
        if m:
            out.append((m[1], m[2].strip(), m[3]))
    return out


def section(text: str) -> dict:
    return {"type": "section", "text": {"type": "mrkdwn", "text": clip(text, 2900)}}


def context(text: str) -> dict:
    return {"type": "context", "elements": [{"type": "mrkdwn", "text": clip(text, 2900)}]}


def header(text: str) -> dict:
    return {"type": "header", "text": {"type": "plain_text", "text": clip(text, 148), "emoji": True}}


def link_button(label: str, url: str, n: int) -> dict:
    return {"type": "button", "text": {"type": "plain_text", "text": label, "emoji": True}, "url": url, "action_id": f"link_{n}"}


# -- the status card ---------------------------------------------------------------------------------------------------


def card(inp, status: str, started: float, updated: float) -> tuple[str, list, str]:
    emoji, label, colour = STATUS.get(status, (":grey_question:", status.capitalize(), "#667085"))
    a = inp.alert
    blocks = [header(f"{ident(inp)} · {a.alert_name}"),
              {"type": "section", "fields": [
                  {"type": "mrkdwn", "text": f"*Status*\n{emoji} {label}"},
                  {"type": "mrkdwn", "text": f"*Severity*\n{'Critical' if a.level == 'critical' else a.level.capitalize()} ({a.current_value})"},
                  {"type": "mrkdwn", "text": f"*Started*\n{when(started, '{time}')}"},
                  {"type": "mrkdwn", "text": f"*Open for*\n{_elapsed(updated - started)}"}]},
              context(f"{a.project} · `{inp.incident_id}` · updated {when(updated, '{time_secs}')}")]
    return f"{ident(inp)} {label}: {a.alert_name}", blocks, colour


def _elapsed(seconds: float) -> str:
    minutes, secs = divmod(int(max(seconds, 0)), 60)
    return f"{minutes} min {secs:02d} s" if minutes else f"{secs} s"


# -- the investigation checklist --------------------------------------------------------------------------------------


def investigation(inp, timeline: str) -> tuple[str, list]:
    """One message: a line per step, with the files the agent opened under it, built from the timeline each time."""
    blocks, reads, steps = [section(":mag: *Investigation*")], [], 0
    for _, kind, text in events(timeline):
        if kind == "read":
            reads.append(text)
        elif kind.startswith("step"):
            steps += 1
            finding, _, evidence = text.partition(" Evidence: ")
            body = f":white_check_mark: *{kind.capitalize()}*  {clip(finding, 900)}"
            blocks.append(section(body))
            notes = [f"`{r}`" for r in reads] + ([f"evidence: {' '.join('`' + short(e.strip()) + '`' for e in evidence.split(',') if e.strip() and e.strip() != 'none')}"] if evidence.strip() not in ("", "none") else [])
            if notes:
                blocks.append(context("  ·  ".join(notes)))
            reads = []
    return f"Investigation: {steps} step{'s' if steps != 1 else ''}", blocks


# -- the proposal -----------------------------------------------------------------------------------------------------


def proposal(inp, finding: str, evidence: list, action: dict, expires: float) -> tuple[str, list]:
    info = limits.ACTION_INFO.get(action["name"], {})
    call = f"{action['name']}(to={action['to']})"
    approvers = " ".join(f"<@{u.strip()}>" for u in os.environ.get("ONCALL_APPROVERS", "").split(",") if u.strip()) or "nobody is set"
    confirm = {"title": {"type": "plain_text", "text": "Apply this fix?"},
               "text": {"type": "mrkdwn", "text": f"This runs `{call}`. {info.get('impact', '').format(**action)}"},
               "confirm": {"type": "plain_text", "text": "Approve"}, "deny": {"type": "plain_text", "text": "Cancel"}}
    blocks = [header(f"Proposed fix · {ident(inp)}"),
              section(finding),
              {"type": "section", "fields": [
                  {"type": "mrkdwn", "text": f"*Action*\n`{call}`"},
                  {"type": "mrkdwn", "text": f"*Who can approve*\n{approvers}"},
                  {"type": "mrkdwn", "text": f"*Impact*\n{info.get('impact', 'Unknown.').format(**action)}"},
                  {"type": "mrkdwn", "text": f"*Undo*\n{info.get('undo', 'Ask a person.').format(**action)}"}]},
              context(f"Expires {when(expires, '{time}')}, then a person is paged" + (f"  ·  evidence: {' '.join('`' + short(e) + '`' for e in evidence[:3])}" if evidence else "")),
              {"type": "actions", "block_id": "decision", "elements": [
                  {"type": "button", "text": {"type": "plain_text", "text": "Approve"}, "action_id": "approve", "value": inp.incident_id, "style": "primary", "confirm": confirm},
                  {"type": "button", "text": {"type": "plain_text", "text": "Reject"}, "action_id": "reject", "value": inp.incident_id, "style": "danger"}]}]
    return f"Proposed fix: {call}. Waiting for an approver.", blocks


def decided(blocks: list, text: str) -> list:
    """The proposal with its buttons taken away, so a decision can't be clicked twice, and who decided in their place."""
    return [b for b in blocks if b.get("type") != "actions"] + [context(text)]


def decision_line(note: str, at: float) -> str:
    """From the timeline's `approved by <@U>` / `rejected by <@U>`."""
    approved = note.startswith("approved")
    return f"{':white_check_mark: *Approved*' if approved else ':no_entry: *Rejected*'} {note.split(' by ', 1)[-1]} at {when(at, '{time_secs}')}"


# -- applied, verification, page ---------------------------------------------------------------------------------------


def applied(change: dict, approver: str, was_already: bool) -> tuple[str, list]:
    verb = "was already in place" if was_already else "applied"
    text = f"Fix {verb}: image_provider {change['from']} → {change['to']}. Approved by <@{approver}>."
    return text, [section(f":white_check_mark: *Fix {verb}*\n`image_provider`  {change['from']} → *{change['to']}*   ·   approved by <@{approver}>"),
                  context(f"change key `{change['key'].split(':', 1)[-1]}` · written once; a retry finds it and does nothing")]


def verification(timeline: str) -> tuple[str, list]:
    """One line per whole minute read, from the timeline's verify lines: ok if under the threshold with enough requests."""
    lines, verdict = [], None
    for _, kind, text in events(timeline):
        if kind != "verify":
            continue
        m = re.match(r"^(\d\d:\d\d) ([\d.]+)% of (\d+)$", text)
        if m:
            good = float(m[2]) < limits.RECOVERY_THRESHOLD and int(m[3]) >= limits.MIN_REQUESTS
            lines.append(f"{':white_check_mark:' if good else ':warning:'}  `{m[1]}`  {m[2]}% errors of {m[3]} requests" + ("" if int(m[3]) >= limits.MIN_REQUESTS else "  _(too quiet to count)_"))
        elif text.startswith("no reading"):
            lines.append(f":grey_question:  `{text.split()[0]}`  no reading from Netra")
        elif text in ("recovered", "NOT recovered"):
            verdict = text
    done = len(lines)
    head = f":stethoscope: *Verification*  ({done}/{limits.VERIFY_WINDOW} whole minutes; each needs under {limits.RECOVERY_THRESHOLD:g}% errors and {limits.MIN_REQUESTS}+ requests)"
    blocks = [section(head + ("\n" + "\n".join(lines) if lines else "\n_waiting for the first whole minute_"))]
    if verdict:
        blocks.append(context(":white_check_mark: Checked in code: every minute passed." if verdict == "recovered" else ":x: Checked in code: not recovered."))
    return f"Verification: {done}/{limits.VERIFY_WINDOW} minutes read", blocks


def page(inp, user: str, reason: str) -> tuple[str, list, str]:
    who = f"<@{user}> " if user else ""
    return f"{who}paged: {reason}", [section(f":rotating_light: {who}*A person needs to take over {ident(inp)}*\n{clip(reason, 2500)}"),
                                     context("The agent has stopped. Nothing further will change without a person.")], RED


# -- the postmortem ---------------------------------------------------------------------------------------------------


def postmortem(inp, outcome: str, parts: dict, steps: int, cost: float, links: dict) -> tuple[str, list, str]:
    colour = STATUS.get(outcome, ("", "", "#667085"))[2]
    blocks = [header(f"Postmortem · {ident(inp)}"),
              section(f"*Outcome*\n{outcome.capitalize()}"),
              section(f"*Impact*\n{clip(parts['impact'], 800)}"),
              section(f"*Cause*\n{clip(parts['cause'], 1500)}"),
              section(f"*Action*\n{clip(parts['action'], 800)}"),
              section(f"*Verification*\n{clip(parts['verification'], 800)}"),
              section(f"*Follow-up*\n{clip(parts['follow_up'], 1200)}")]
    if parts.get("patch"):
        blocks.append(section(f"*Proposed patch* — unverified, not applied\n```{clip(parts['patch'].strip(), 2600)}```"))
    blocks.append(context(f"{steps} investigation step{'s' if steps != 1 else ''} · model {inp.model} · agent cost ${cost:.2f} (cap ${limits.MAX_COST_USD:.2f})"))
    buttons = [link_button(label, url, n) for n, (label, url) in enumerate(links.items()) if url]
    if buttons:
        blocks.append({"type": "actions", "elements": buttons})
    return f"Postmortem for {ident(inp)}: {outcome}", blocks, colour


def links(inp, incident_id: str) -> dict:
    """Where to look next: Netra's traces for the alert's window, the agent's own traces (service launchkit-oncall-agent), and the Temporal run."""
    temporal = os.environ.get("TEMPORAL_UI_URL", "http://localhost:8233").rstrip("/")
    return {"Failing traces in Netra": inp.alert.traces_url,
            "Agent's own traces": _with_filter(inp.alert.traces_url, "service:equals:string::launchkit-oncall-agent"),
            "Temporal run": f"{temporal}/namespaces/default/workflows/{incident_id}"}


def _with_filter(url: str, flt: str) -> str:
    """The same Netra page with a different filter (the alert's own filter swapped out). Empty if the alert had no link."""
    if not url:
        return ""
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query))
    query["filters"] = flt
    return urlunsplit(parts._replace(query=urlencode(query, safe=":")))
