"""Session 8: IncidentWorkflow, one Temporal workflow per incident.

No I/O in here. Every model call, Netra read, Slack post, flag write and file write is an activity, so its result is
saved in the workflow history and a replay never runs it again. Time is workflow.now(). Kill the worker anywhere and
the incident carries on from the last finished step.

Steps: open, investigate (at most MAX_STEPS), propose, wait for approval, re-check, apply once, verify in code,
postmortem. Every cap escalates: a page, never a silent stop.
"""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError

with workflow.unsafe.imports_passed_through():
    from launchkit.oncall import limits, temporal_view
    from launchkit.oncall.activities import Activities
    from launchkit.oncall.intake import AlertReceived, IncidentInput, dedupe_key


@dataclass
class Decision:
    approved: bool
    user: str
    at: str


@workflow.defn
class IncidentWorkflow:
    def __init__(self):
        self.inp: IncidentInput | None = None
        self.decision: Decision | None = None
        self.seen: set[str] = set()
        self.status = "starting"
        self.step = 0
        self.actions = 0
        self.cost = 0.0
        # what the Temporal page shows (state query, details panel): the incident as it goes
        self.findings: list[str] = []
        self.evidence: list[str] = []
        self.reads: list[str] = []
        self.proposal_text = ""
        self.decision_text = ""
        self.verification: list[str] = []
        self.outcome = ""

    @workflow.signal
    async def netra_update(self, alert: AlertReceived):
        """Escalation, back to warning, resolved, or the first alert again: a timeline line, never a second incident."""
        await workflow.wait_condition(lambda: self.inp is not None)
        if dedupe_key(alert) in self.seen:
            return
        self.seen.add(dedupe_key(alert))
        await self.act(Activities.note, self.inp, dedupe_key(alert), "alert", f"{alert.transition}: {alert.alert_name}, {alert.current_value}", summary=f"Timeline: Netra says {alert.transition}")

    @workflow.signal(name="decision")
    def on_decision(self, decision: Decision):
        """The first decision counts; later clicks are ignored."""
        if self.decision is None:
            self.decision = decision

    @workflow.query
    def state(self) -> dict:
        """Everything about the incident, in one click on the Queries tab."""
        a = self.inp.alert if self.inp else None
        return {"status": self.status, "step": self.step, "actions": self.actions, "cost_usd": round(self.cost, 4),
                "short_id": self.inp.short_id if self.inp else "", "alert": a.alert_name if a else "", "severity": a.level if a else "",
                "findings": self.findings, "evidence": self.evidence, "reads": self.reads, "proposal": self.proposal_text,
                "decision": self.decision_text, "verification": self.verification, "outcome": self.outcome,
                "model": self.inp.model if self.inp else "", "incident_id": self.inp.incident_id if self.inp else ""}

    def refresh(self):
        """Rewrite the details panel at the top of the workflow page."""
        workflow.set_current_details(temporal_view.details(self.state()))

    async def set_status(self, status: str):
        """The state: for the query, the details panel, the search attribute (list filter) and the Slack card."""
        self.status = status
        self.refresh()
        workflow.upsert_search_attributes([temporal_view.KEYS["IncidentStatus"].value_set(status)])
        await self.act(Activities.set_card, self.inp, status, summary=f"Slack card: {status}")

    async def act(self, fn, *args, timeout: timedelta = limits.SLACK_TIMEOUT, attempts: int = 5, summary: str | None = None):
        return await workflow.execute_activity_method(fn, args=list(args), start_to_close_timeout=timeout, retry_policy=RetryPolicy(maximum_attempts=attempts), summary=summary)

    @workflow.run
    async def run(self, inp: IncidentInput) -> str:
        self.inp = inp
        self.seen.add(dedupe_key(inp.alert))
        self.status = "investigating"
        self.refresh()
        await self.act(Activities.open_incident, inp, summary="Open the incident: timeline, Slack status card")
        proposal = None
        for self.step in range(1, limits.MAX_STEPS + 1):
            if self.cost >= limits.MAX_COST_USD:
                return await self.escalate(f"cost cap ${limits.MAX_COST_USD:.2f} reached after {self.step - 1} steps")
            try:
                result = await self.act(Activities.investigate_step, inp, self.step, timeout=limits.MODEL_TIMEOUT, attempts=3,
                                        summary=f"Investigate: step {self.step} of {limits.MAX_STEPS}")
            except ActivityError as error:  # the model or Netra is down: a person takes over, the incident does not just fail
                return await self.escalate(f"investigation step {self.step} failed 3 times: {error.cause or error}")
            self.cost += result["cost"]
            self.findings.append(f"Step {self.step}: {result['finding']}")
            self.evidence = list(result["evidence"])
            self.reads += result.get("reads", [])
            self.refresh()
            if result["next"] == "escalate":
                return await self.escalate(result["finding"])
            if result["next"] == "propose":
                proposal = result
                break
        if proposal is None:
            return await self.escalate(f"no proposal after {limits.MAX_STEPS} steps")
        problem = limits.validate_action(proposal["action"])
        if problem:
            return await self.escalate(f"the proposed action was refused: {problem}")

        self.proposal_text = f"{proposal['action']['name']}(to={proposal['action']['to']})"
        await self.set_status("waiting for approval")
        await self.act(Activities.post_proposal, inp, proposal, summary="Post the proposed fix with Approve / Reject")
        if not await self.wait_for_decision():
            await self.act(Activities.post, inp, f"{inp.incident_id}:page-1", f"No decision after {_minutes(limits.APPROVAL_TIMEOUT)} minutes. Paging.", True, summary="Page the on-call person: no decision yet")
            if not await self.wait_for_decision():
                return await self.finish("expired, handed to a person", "No decision after the second wait either. Nothing was changed.")
        decision = self.decision
        self.decision_text = f"{'approved' if decision.approved else 'rejected'} by {decision.user} at {decision.at}"
        self.refresh()
        await self.act(Activities.note, inp, "decision", "decision", f"{'approved' if decision.approved else 'rejected'} by <@{decision.user}>", summary=f"Record the decision: {self.decision_text}")
        if not decision.approved:
            return await self.escalate(f"<@{decision.user}> rejected the fix")

        await self.set_status("applying")
        check = await self.act(Activities.recheck, inp, proposal["action"], timeout=limits.NETRA_TIMEOUT, summary="Re-check the current facts before acting")
        if check["skip"]:
            await self.act(Activities.note, inp, "recheck", "recheck", check["skip"], summary="Timeline: nothing to apply")
            await self.act(Activities.post, inp, f"{inp.incident_id}:recheck", check["skip"], False, summary="Slack: nothing to apply")  # every argument given: the converter matches types by position
            applied = check["already"]
        else:
            if self.actions >= limits.MAX_ACTIONS:
                return await self.escalate("the action cap is reached")
            try:
                done = await self.act(Activities.apply_action, inp, proposal["action"], decision.user, attempts=3, summary="Apply the fix once (check-first, keyed)")
            except ActivityError as error:
                return await self.escalate(f"the fix could not be applied: {error.cause or error}")
            if done.get("refused"):
                return await self.escalate(done["refused"])
            self.actions += 1
            applied = True

        await self.set_status("verifying")
        recovered = await self.verify()
        if recovered:
            return await self.finish("recovered", "Verified in code: every minute under the threshold with enough requests.")
        if not applied:
            return await self.escalate("the error rate was already fine, but verification did not confirm it")
        return await self.finish("not recovered, handed to a person", "The error rate did not recover after the fix. Not rolling back: a person decides.", page=True)

    async def wait_for_decision(self) -> bool:
        try:
            await workflow.wait_condition(lambda: self.decision is not None, timeout=limits.APPROVAL_TIMEOUT,
                                          timeout_summary=f"Waiting for an approver: {_minutes(limits.APPROVAL_TIMEOUT)} min, then a person is paged")
            return True
        except asyncio.TimeoutError:
            return False

    async def verify(self) -> bool:
        """VERIFY_WINDOW whole minutes that start after the fix, each read once it has ended and Netra has had time to take it in."""
        await workflow.sleep(limits.VERIFY_DELAY, summary=f"Wait {_minutes(limits.VERIFY_DELAY)} min: the fix has to reach Netra before the first reading")
        first = (workflow.now() - limits.VERIFY_DELAY).replace(second=0, microsecond=0) + timedelta(minutes=1)
        readings = []
        for n in range(limits.VERIFY_WINDOW):
            start = first + timedelta(minutes=n)
            wait = start + timedelta(minutes=1) + limits.VERIFY_LAG - workflow.now()
            if wait > timedelta(0):
                await workflow.sleep(wait, summary=f"Wait for minute {start:%H:%M} to end ({n + 1} of {limits.VERIFY_WINDOW})")
            reading = await self.act(Activities.read_minute, start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), timeout=limits.NETRA_TIMEOUT,
                                     summary=f"Read minute {start:%H:%M} from Netra (checked in code)")
            readings.append(reading)
            shown = "no reading" if reading is None else f"{reading['rate']:.1f}% of {reading['count']}"
            self.verification.append(f"{start:%H:%M} {shown}")
            self.refresh()
            await self.act(Activities.note, self.inp, f"verify-{n}", "verify", f"{start:%H:%M} {shown}", summary=f"Timeline + Slack: minute {start:%H:%M}")
        ok = limits.recovered(readings)
        await self.act(Activities.note, self.inp, "verified", "verify", "recovered" if ok else "NOT recovered", summary=f"Verdict, in code: {'recovered' if ok else 'NOT recovered'}")
        return ok

    async def escalate(self, reason: str) -> str:
        return await self.finish("handed to a person", reason, page=True)

    async def finish(self, outcome: str, text: str, page: bool = False) -> str:
        inp = self.inp
        self.outcome = f"{outcome}: {text}"
        await self.act(Activities.note, inp, "outcome", "closed", f"{outcome}: {text}", summary=f"Timeline: closed, {outcome}")
        workflow.upsert_search_attributes([temporal_view.KEYS["Outcome"].value_set(outcome)])
        await self.set_status(outcome)
        if page or outcome.startswith("expired"):  # a person takes over: their own red message. A recovery needs none: the card says it
            await self.act(Activities.post, inp, f"{inp.incident_id}:outcome", f"{outcome.capitalize()}. {text}", True, summary="Page a person: they take over")
        try:
            await self.act(Activities.write_postmortem, inp, outcome, self.cost, timeout=limits.MODEL_TIMEOUT, attempts=3, summary="Write the postmortem (file and Slack)")
        except ActivityError as error:  # no postmortem must never leave the incident open: the timeline is the record
            await self.act(Activities.post, inp, f"{inp.incident_id}:postmortem", f"No postmortem: it could not be written ({error.cause or error}). The timeline is the record.", False,
                           summary="Slack: no postmortem, the timeline is the record")
        await self.act(Activities.close_incident, inp, summary="Close: free the alert group for the next incident")
        await workflow.wait_condition(workflow.all_handlers_finished)
        return outcome


def _minutes(delta: timedelta) -> int:
    return int(delta.total_seconds() // 60)
