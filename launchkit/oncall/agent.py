"""Session 8: the investigator, a real model deciding the next step, and the postmortem writer.

Each step is a fresh Agno session (no chat history): it reads the timeline file, which is the agent's memory. Its tools
are read-only: Netra's MCP server, limited to six tools, and the runtime flags. What it returns is a Decision; code
decides what happens next (limits.py), and the model has no tool that applies a fix or reads the recovery check.
"""

import json
import re
from dataclasses import replace
from typing import Literal

from agno.agent import Agent
from pydantic import BaseModel

from launchkit import runtime_flags
from launchkit.adapters.pricing import cost_usd
from launchkit.agents.poster_flow import raise_if_failed
from launchkit.oncall import code, limits
from launchkit.oncall.intake import IncidentInput
from launchkit.oncall.netra import Mcp
from launchkit.settings import ROOT, settings
from launchkit.trace import Trace

NETRA_TOOLS = {"netra_query_traces", "netra_get_trace_by_id", "netra_get_trace_field_schema", "netra_get_trace_filter_values", "netra_query_metrics", "netra_get_alert"}
SCRIPTED = "scripted"  # ONCALL_MODEL=scripted: fixed Netra calls instead of a model, for testing without the LiteLLM proxy
MAX_TOOL_TEXT = 6000  # characters of one tool result the model reads; the rest is cut so a step stays cheap

SYSTEM = """You are the on-call agent for LaunchKit, a marketing assistant. A Netra error-rate alert fired. Find out why
and either propose one fix or escalate. You investigate in steps; each step you see the incident timeline so far and
may call tools, then you answer with a decision.

Facts about the data:
- Filter every Netra query on service "{service}" and environment "{environment}".
- The alert window was {start} to {end} (UTC). Use it for your first search, then widen it if you need to.
- A trace is an error when its root span has an exception event. Errors are exception events on spans, not a status.
- Span attributes are under `metadata` in netra_get_trace_by_id (for example image.provider), not under `attributes`.
- netra_query_traces takes startTime and endTime (ISO 8601, required), limit, and filters: a list of
  {{"field": ..., "operator": "equals", "type": "boolean", "value": true}} (field has_error), or
  {{"field": "service", "operator": "equals", "type": "string", "value": "..."}}. Custom attributes use field "metadata" with a "key".
- netra_get_trace_by_id takes traceId. netra_get_trace_field_schema and netra_get_trace_filter_values say what can be filtered.

Before you propose a provider fix, check the failures really follow the provider: group the failed traces by tenant_id and by
exception type. If the exception is not an ImageProviderError, or every failure is one tenant while other tenants succeed
on the same provider, switching provider will not help: escalate. Say in `finding` the exception, the file and line from
its stack trace, which tenant fails and what the others do. A guess at the cause must be called a guess.

You can read LaunchKit's source, never change it: `read_source(path, start, end)` and `search_code(pattern)`, on launchkit/
and workspaces/. When the exception is a code error, open the file and line its stack trace names (a few lines either side)
and the data that code reads (for a brand: workspaces/<tenant>/rules.yaml). Quote the offending line in `finding` and say what
about the data makes it fail. Do not claim what you did not read.

Decide with `next`:
- "investigate": you need another step. Put what you found so far in `finding` and the trace ids you saw in `evidence`.
- "propose": you know the cause and an allowed fix applies. Allowed: switch_image_provider with to = "litellm" or "placeholder".
  Put the cause, with the exception message and the provider, in `finding`; trace ids in `evidence`; the fix in `action`.
- "escalate": you cannot find a cause, or no allowed action fits. Say why in `finding`.
Propose as soon as the evidence is clear: at most {steps} steps are allowed. Keep `finding` to two sentences."""


def _where(stacktrace: str) -> str:
    """The innermost frame of a Python stack trace, as `launchkit/file.py:12 in name`."""
    frames = re.findall(r'File "([^"]+)", line (\d+), in (\w+)', stacktrace)
    if not frames:
        return "an unknown place"
    file, line, name = frames[-1]
    return f"{file.removeprefix(str(ROOT) + '/')}:{line} in {name}"


def _read_the_code(where: str, tenant: str, reads: list) -> str:
    """Scripted mode's version of what the model does with read_source: open the line the stack trace names, and the tenant's
    brand file, and say what is there. Empty if the frame is not in a readable file."""
    import yaml

    file, _, rest = where.partition(":")
    line = int(rest.split(" ")[0]) if rest[:1].isdigit() else 0
    text = ""
    try:
        got = code.read_source(file, line, line, reads).splitlines()
        text = f"The code there is `{got[1][6:].strip()}`. " if len(got) > 1 else ""
        brand = code.resolve(f"workspaces/{tenant}/rules.yaml")
        code.read_source(f"workspaces/{tenant}/rules.yaml", 1, 40, reads)
        colours = (yaml.safe_load(brand.read_text(encoding="utf-8")) or {}).get("colours") or {}
        text += f"workspaces/{tenant}/rules.yaml defines {len(colours)} colours ({', '.join(colours)}). "
    except (code.Refused, OSError, ValueError):
        pass
    return text


class Postmortem(BaseModel):
    impact: str
    cause: str
    action: str
    verification: str
    follow_up: str
    patch: str | None = None  # a unified diff, only for a code bug the agent has read


class Action(BaseModel):
    name: str
    to: str


class Plan(BaseModel):
    next: Literal["investigate", "propose", "escalate"]
    finding: str
    evidence: list[str]
    action: Action | None


class Investigator:
    def __init__(self, mcp: Mcp | None = None):
        self.mcp = mcp

    def tools(self, reads: list):
        """The model's tools. `reads` is this step's own list: every file it opens or searches is added, for the timeline."""

        def netra(tool: str, arguments: dict) -> str:
            """Call a read-only Netra tool: one of netra_query_traces, netra_get_trace_by_id, netra_get_trace_field_schema, netra_get_trace_filter_values, netra_query_metrics, netra_get_alert. `arguments` is that tool's arguments."""
            if tool not in NETRA_TOOLS:
                return f"{tool} is not available. Use one of {sorted(NETRA_TOOLS)}"
            self.mcp = self.mcp or Mcp()
            try:
                return self.mcp.call(tool, arguments)[:MAX_TOOL_TEXT]
            except Exception as error:
                return f"error: {error}"

        def read_flags() -> str:
            """The runtime flags LaunchKit reads on every image call: image_provider, oncall_enabled and the change log."""
            return json.dumps({k: v for k, v in runtime_flags.read().items() if k != "fault"})  # the demo's fault switch is not production data

        def read_source(path: str, start: int = 1, end: int = 0) -> str:
            """Read LaunchKit's source, read-only: numbered lines `start` to `end` of a file, path relative to the repo root (for example launchkit/adapters/image_providers.py or workspaces/ember/rules.yaml). At most 80 lines a call."""
            return code.read_source(path, start, end, reads)

        def search_code(pattern: str, folder: str = "launchkit") -> str:
            """Find which lines of LaunchKit's source (launchkit/ or workspaces/) mention a word, as file:line: text."""
            return code.search_code(pattern, folder, reads)

        return [netra, read_flags, read_source, search_code]

    def agent(self, inp: IncidentInput, system: str, schema, tools) -> Agent:
        from launchkit.adapters.models import resolve_model
        from launchkit.agents.main_agent import loose

        model = resolve_model(replace(settings, model=inp.model), Trace())  # the pinned model, not today's setting
        return Agent(model=model, system_message=system, output_schema=schema, tools=loose(tools) if tools else None)

    def step(self, inp: IncidentInput, timeline: str, n: int) -> dict:
        if inp.model == SCRIPTED:
            return self.scripted_step(inp, n)
        a = inp.alert
        system = SYSTEM.format(service=inp.service, environment=inp.environment, start=a.window_start, end=a.window_end, steps=limits.MAX_STEPS)
        reads: list = []
        run = self.agent(inp, system, Plan, self.tools(reads)).run(f"Step {n} of {limits.MAX_STEPS}. Incident timeline so far:\n\n{timeline}")
        raise_if_failed(run)  # a provider error is the cause; without this it surfaces as a confusing Plan validation error
        plan = run.content if isinstance(run.content, Plan) else Plan.model_validate(run.content)
        m = run.metrics
        cost = cost_usd(inp.model, m.input_tokens or 0, m.cache_read_tokens or 0, m.output_tokens or 0)
        return {"next": plan.next, "finding": plan.finding, "evidence": plan.evidence, "cost": cost or 0.0, "reads": reads,
                "action": {"name": plan.action.name, "to": plan.action.to} if plan.action else None}

    def scripted_step(self, inp: IncidentInput, n: int) -> dict:
        """No model: the same read-only Netra calls a model would make, in a fixed order. Step 1 counts the failed traces in
        the alert window; step 2 opens one, reads the exception and image.provider, and proposes switching away from that
        provider if it is the one in use. For testing the plumbing (Slack, Temporal, Netra, approval, apply, verify) when the
        LiteLLM proxy can't be reached. Not for the demo: there the model's decisions are the point."""
        self.mcp = self.mcp or Mcp()
        a, reads = inp.alert, []
        scope = [{"field": "service", "operator": "equals", "type": "string", "value": inp.service},
                 {"field": "environment", "operator": "equals", "type": "string", "value": inp.environment}]
        query = lambda filters: json.loads(self.mcp.call("netra_query_traces", {"startTime": a.window_start, "endTime": a.window_end, "limit": 100, "filters": filters}))["data"]  # noqa: E731
        failed = query(scope + [{"field": "has_error", "operator": "equals", "type": "boolean", "value": True}])
        ids = [t["id"] for t in failed[:3]]
        decide = lambda nxt, finding, action=None: {"next": nxt, "finding": finding, "evidence": ids, "cost": 0.0, "action": action, "reads": reads}  # noqa: E731
        if not failed:
            return decide("escalate", f"No failed traces for {inp.service} between {a.window_start} and {a.window_end}.")
        if n == 1:
            total = len(query(scope))
            return decide("investigate", f"{len(failed)} of {total}{'+' if total == 100 else ''} traces between {a.window_start} and {a.window_end} failed. Opening one.")
        everyone = query(scope)
        spans = json.loads(self.mcp.call("netra_get_trace_by_id", {"traceId": failed[0]["id"]}))
        # The root `turn` span carries the exception too but not the provider: the provider is on the generate_image span.
        provider = next((s["metadata"]["image.provider"] for s in spans if (s.get("metadata") or {}).get("image.provider")), None)
        for span in sorted(spans, key=lambda s: not (s.get("metadata") or {}).get("image.provider")):  # the span that names the provider first
            events = json.loads(span["events"]) if isinstance(span.get("events"), str) else span.get("events") or []
            error = next((e["attributes"] for e in events if e.get("name") == "exception"), None)
            if not error:
                continue
            kind = error.get("exception.type", "").rsplit(".", 1)[-1]
            cause = f'{kind} "{error.get("exception.message")}" in {span["name"]}, image.provider={provider}.'
            failing = {t.get("tenant_id") for t in failed}
            if kind == "ImageProviderError" and provider and not (len(failing) == 1 and len({t.get("tenant_id") for t in everyone}) > 1):
                if provider != runtime_flags.read().get("image_provider", "gpu"):
                    return decide("escalate", f"{cause} But {provider} is no longer the provider in use.")
                return decide("propose", f"Image generations fail on provider {provider}: {cause}",
                              {"name": "switch_image_provider", "to": "litellm" if provider != "litellm" else "placeholder"})
            where = _where(error.get("exception.stacktrace", ""))
            if len(failing) == 1:
                ok = sum(1 for t in everyone if not t["has_error"])
                tenant = next(iter(failing))
                return decide("escalate", f"{kind} \"{error.get('exception.message')}\" at {where}. {_read_the_code(where, tenant, reads)}All {len(failed)} failed traces are tenant {tenant}; "
                                          f"{ok} traces for other tenants succeeded on the same provider ({provider}), so switching provider would not help. "
                                          "No allowed action fixes this: it needs a code change, to be decided by a person.")
            return decide("escalate", f"{kind} \"{error.get('exception.message')}\" at {where}: not a provider error, so no allowed action fixes it.")
        return decide("escalate", "The failed trace has no exception: not a fault an allowed action fixes.")

    def postmortem(self, inp: IncidentInput, timeline: str, reads: list | None = None) -> dict:
        """The postmortem's parts, as a dict (a Postmortem). `reads` collects the files the writer opens, for the timeline."""
        if inp.model == SCRIPTED:
            return _scripted_postmortem(timeline)
        reads = [] if reads is None else reads
        system = ("Write a postmortem from this incident timeline, in parts: impact (what fired, how bad), cause (with trace ids as evidence), "
                  "action (what was done and who approved it, or that nothing was and a person was paged), verification (the minutes), follow_up. "
                  "Use only what the timeline and the code you read say. If the cause is a code bug in LaunchKit, read the file with read_source "
                  "and put a minimal fix in `patch` as a unified diff (```diff is added for you: give only the diff lines), and say in follow_up that "
                  "it is proposed, unverified and not applied. If the cause is not a code bug, or you have not read the code, leave patch empty.")
        run = self.agent(inp, system, Postmortem, [t for t in self.tools(reads) if t.__name__ in ("read_source", "search_code")]).run(timeline)
        raise_if_failed(run)
        return (run.content if isinstance(run.content, Postmortem) else Postmortem.model_validate(run.content)).model_dump()


def _scripted_postmortem(timeline: str) -> dict:
    """No model: the parts, read out of the timeline's own lines."""
    lines = [m.groups() for m in (re.match(r"^(\d\d:\d\d:\d\d)  (.{8}) (.*)$", line) for line in timeline.splitlines()) if m]
    of = lambda kind: [text for _, k, text in lines if k.strip() == kind or k.startswith(kind + " ")]  # noqa: E731
    steps, verify, closed = of("step"), of("verify"), of("closed")
    return {"impact": (of("alert") or ["unknown"])[0],
            "cause": (steps[-1].split(" Evidence:")[0] if steps else "not established"),
            "action": (of("applied") or ["None: handed to a person."])[0],
            "verification": "; ".join(verify) or "Not run.",
            "follow_up": (closed or ["open"])[0], "patch": None}
