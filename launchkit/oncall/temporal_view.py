"""Session 8: what the Temporal web UI shows for an incident, beyond the event history.

    summary and details   the line and the panel at the top of the workflow page (static, set at start)
    current details       a markdown panel the workflow rewrites at every change: where the incident is right now
    search attributes     ShortId, AlertName, Severity, IncidentStatus, Outcome: columns and filters in the workflow list
    memo                  the facts that don't change: model, approvers, the Slack thread, the Netra link
    state query           everything in one click (Queries tab): findings, files read, the proposal, the decision, the minutes

Pure functions and keys; imported by the workflow (inside its sandbox) and by the listener that starts it.
"""

import os

from temporalio.common import SearchAttributeKey, SearchAttributePair, TypedSearchAttributes

from launchkit.oncall import limits

KEYS = {name: SearchAttributeKey.for_keyword(name) for name in ("ShortId", "AlertName", "Severity", "IncidentStatus", "Outcome")}


async def register(client):
    """Make the search attributes exist on the Temporal server (a dev server forgets nothing it has, but starts with none of ours).
    Adds only the missing ones. The worker and the listener call this before they touch a workflow."""
    from temporalio.api.enums.v1 import IndexedValueType
    from temporalio.api.operatorservice.v1 import AddSearchAttributesRequest, ListSearchAttributesRequest
    from temporalio.service import RPCError, RPCStatusCode

    try:
        known = (await client.operator_service.list_search_attributes(ListSearchAttributesRequest(namespace=client.namespace))).custom_attributes
    except RPCError:  # Temporal's test server can add attributes but not list them
        known = {}
    missing = {k.name: IndexedValueType.INDEXED_VALUE_TYPE_KEYWORD for k in KEYS.values() if k.name not in known}
    if missing:
        try:
            await client.operator_service.add_search_attributes(AddSearchAttributesRequest(namespace=client.namespace, search_attributes=missing))
        except RPCError as error:
            if error.status != RPCStatusCode.ALREADY_EXISTS:
                raise


def start_options(inp) -> dict:
    """What to pass to start_workflow besides the input: the summary, the details panel, the memo, the first search attributes."""
    a = inp.alert
    name = inp.short_id or inp.incident_id
    return {
        "static_summary": f"{name} · {a.alert_name} ({a.level}, {a.current_value})",
        "static_details": (f"### {name} · {a.alert_name}\n\n"
                           f"**Netra said:** {a.transition} at {a.triggered_at}, {a.current_value}. Window {a.window_start} to {a.window_end}.\n\n"
                           f"**Slack thread:** channel `{a.slack_channel}`, message `{a.slack_ts}`\n\n"
                           f"**Limits:** {limits.MAX_STEPS} steps, {limits.MAX_ACTIONS} action, ${limits.MAX_COST_USD:.2f}; approval waits {int(limits.APPROVAL_TIMEOUT.total_seconds() // 60)} min; "
                           f"recovery = {limits.VERIFY_WINDOW} whole minutes under {limits.RECOVERY_THRESHOLD:g}% with {limits.MIN_REQUESTS}+ requests\n\n"
                           f"**Netra traces:** {a.traces_url or 'none'}"),
        "memo": {"short_id": inp.short_id, "alert": a.alert_name, "severity": a.level, "model": inp.model, "prompt_version": inp.prompt_version,
                 "service": inp.service, "environment": inp.environment, "approvers": os.environ.get("ONCALL_APPROVERS", ""),
                 "page_user": os.environ.get("ONCALL_PAGE_USER", ""), "slack_channel": a.slack_channel, "slack_thread_ts": a.slack_ts, "netra_traces": a.traces_url},
        "search_attributes": TypedSearchAttributes([SearchAttributePair(KEYS["ShortId"], inp.short_id or inp.incident_id), SearchAttributePair(KEYS["AlertName"], a.alert_name),
                                                    SearchAttributePair(KEYS["Severity"], a.level), SearchAttributePair(KEYS["IncidentStatus"], "investigating")]),
    }


def details(state: dict) -> str:
    """The panel at the top of the workflow page while it runs: the incident in a dozen lines."""
    lines = [f"### {state['short_id'] or 'Incident'} · {state['alert']}",
             f"**{state['status'].capitalize()}** · step {state['step']} of {limits.MAX_STEPS} · agent cost ${state['cost_usd']:.2f} (cap ${limits.MAX_COST_USD:.2f}) · actions {state['actions']} of {limits.MAX_ACTIONS}"]
    if state["findings"]:
        lines.append(f"**Latest finding:** {state['findings'][-1]}")
    if state["proposal"]:
        lines.append(f"**Proposed:** `{state['proposal']}`")
    if state["decision"]:
        lines.append(f"**Decision:** {state['decision']}")
    if state["verification"]:
        lines.append("**Verification:** " + " · ".join(state["verification"]))
    if state["reads"]:
        lines.append("**Read:** " + ", ".join(f"`{r}`" for r in state["reads"][-4:]))
    if state["outcome"]:
        lines.append(f"**Outcome:** {state['outcome']}")
    return "\n\n".join(lines)
