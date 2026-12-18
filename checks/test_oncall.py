"""Session 8's checks: the on-call agent, offline. Temporal's time-skipping server, and fakes for Slack, Netra and the model.

    uv run pytest checks/test_oncall.py          or: uv run launchkit check oncall

A real Netra alert (fixtures/oncall) starts an incident; the model's decisions are scripted, the clock is fake, so a
ten-minute approval timeout and three verification minutes take no time. The first run downloads Temporal's test server
(uv run python -m launchkit.check_setup does it ahead of time).
"""

import asyncio
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest
from opentelemetry import trace as otel
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from launchkit import observability, runtime_flags
from launchkit.adapters.image_providers import ImageProviderError
from launchkit.agents.main_agent import run_main
from launchkit.oncall import intake, limits, temporal_view
from launchkit.oncall.activities import Activities
from launchkit.oncall.intake import group_id, parse, route
from launchkit.oncall.workflow import Decision, IncidentWorkflow
from launchkit.settings import ROOT, settings as defaults

FIXTURES = ROOT / "fixtures" / "oncall"
PROPOSE = {"next": "propose", "finding": "Image generations fail on provider gpu (upstream 503).", "evidence": ["t_ab12"], "cost": 0.01,
           "action": {"name": "switch_image_provider", "to": "litellm"}}
LOOK = {"next": "investigate", "finding": "14 of 41 traces failed; exception ImageProviderError in generate_image, image.provider=gpu.", "evidence": ["t_ab12"], "cost": 0.01, "action": None}


ENV = []


def alert_from(name="netra_alert_critical"):
    return parse(json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8")))


# -- the fakes ---------------------------------------------------------------------------------------------------------


class FakeSlack:
    """Messages by key, as Slack holds them: post adds one, update changes it in place. `posts` lists only what was newly posted."""

    def __init__(self):
        self.posts = []  # (key, text), a new message each
        self.messages = {}  # key -> {"ts", "text", "blocks", "color"}
        self.updates = []  # (key, text)

    def find(self, channel, thread, key):
        return self.messages.get(key)

    def has(self, channel, thread, key):
        return key in self.messages

    def post(self, channel, thread, text, blocks, key, color=None):
        self.posts.append((key, text))
        self.messages[key] = {"ts": key, "text": text, "blocks": blocks or [], "color": color}

    def update(self, channel, ts, text, blocks, key, color=None):
        self.updates.append((key, text))
        self.messages[key] = {"ts": ts, "text": text, "blocks": blocks or [], "color": color}

    def keys(self, suffix):
        return [text for key, text in self.posts if key.endswith(suffix)]

    def message(self, suffix):
        return next(m for key, m in self.messages.items() if key.endswith(suffix))

    def words(self, suffix):
        """All the text in one message's blocks, for asserting on what a reader sees."""
        return json.dumps(self.message(suffix)["blocks"])


class FakeNetra:
    """The error rate follows the real flag: 30 % while images come from gpu, 0 % after the switch. `quiet` and `stuck` break that."""

    def __init__(self, healthy=False, quiet=False, stuck=False):
        self.healthy, self.quiet, self.stuck = healthy, quiet, stuck

    def minute(self, start_iso):
        fixed = (self.healthy or runtime_flags.read().get("image_provider") == "litellm") and not self.stuck
        return {"rate": 0.0 if fixed else 30.0, "count": 3 if self.quiet else 30}


class ScriptedModel:
    """The investigator with its decisions written in advance: the last one repeats."""

    def __init__(self, *steps):
        self.steps, self.seen = list(steps), 0

    def step(self, inp, timeline, n):
        self.seen += 1
        return dict(self.steps[min(n - 1, len(self.steps) - 1)])

    def postmortem(self, inp, timeline, reads=None):
        return {"impact": "i", "cause": "Postmortem written from the timeline.", "action": "a", "verification": "v", "follow_up": "f", "patch": None}


# -- the harness -------------------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def loop():
    return asyncio.new_event_loop()


@pytest.fixture(scope="module")
def env(loop):
    from temporalio.contrib.opentelemetry import TracingInterceptor

    # The same client the listener and worker use: with the tracing interceptor, and the search attributes registered.
    environment = loop.run_until_complete(WorkflowEnvironment.start_time_skipping(interceptors=[TracingInterceptor()]))
    loop.run_until_complete(temporal_view.register(environment.client))
    ENV[:] = [environment]
    yield environment
    loop.run_until_complete(environment.shutdown())


@pytest.fixture
def world(tmp_path, monkeypatch, loop, env):
    """Flags and incident files in a temp folder; returns run(scenario, ...) which starts a worker and runs the scenario."""
    mine = replace(defaults, data_dir=tmp_path / "data")
    monkeypatch.setattr(runtime_flags, "settings", mine)
    monkeypatch.setattr(intake, "settings", mine)
    monkeypatch.setenv("ONCALL_PAGE_USER", "UPAGE")
    queue = f"oncall-{uuid.uuid4().hex[:6]}"
    monkeypatch.setenv("TEMPORAL_TASK_QUEUE", queue)

    class World:
        slack = FakeSlack()

        def run(self, scenario, model=None, netra=None):
            acts = Activities(self.slack, netra or FakeNetra(), model or ScriptedModel(LOOK, PROPOSE))

            async def go():
                async with Worker(env.client, task_queue=queue, workflows=[IncidentWorkflow], activities=acts.everything(), activity_executor=ThreadPoolExecutor(4)):
                    return await scenario(env.client)

            return loop.run_until_complete(go())

        def timeline(self, incident_id):
            return (intake.incidents_dir() / incident_id / "timeline.md").read_text(encoding="utf-8")

        def flags(self):
            return runtime_flags.read()

    return World()


async def start(client, alert):
    """Route the alert as the listener would; returns the incident's workflow handle and id."""
    outcome = await route(alert, client)
    assert outcome == "started"
    incident_id = intake.open_incident(group_id(alert))
    return client.get_workflow_handle(incident_id), incident_id


async def result(handle):
    """A handle from get_workflow_handle skips no time: unlock it here, as the test environment's own handles do."""
    async with ENV[0].time_skipping_unlocked():
        return await handle.result()


async def until(handle, status):
    for _ in range(400):
        if (await handle.query("state"))["status"] == status:
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"never reached {status}")


async def click(handle, approved=True):
    await until(handle, "waiting for approval")
    await handle.signal("decision", Decision(approved, "U1", "now"))


# -- 1 to 9: the incident ----------------------------------------------------------------------------------------------


def test_one_incident_end_to_end(world):
    """Alert, investigate, propose, approve, apply once, verify recovered in code, postmortem"""
    async def scenario(client):
        handle, incident_id = await start(client, alert_from())
        await click(handle)
        return incident_id, await result(handle)

    incident_id, outcome = world.run(scenario)
    assert outcome == "recovered"
    assert [c["to"] for c in world.flags()["changes"]] == ["litellm"] and world.flags()["image_provider"] == "litellm"
    assert len(world.slack.keys(":applied")) == 1 and len(world.slack.keys(":proposal")) == 1
    timeline = world.timeline(incident_id)
    assert "propose  switch_image_provider(to=litellm)" in timeline and "approved by <@U1>" in timeline and "recovered" in timeline
    assert (intake.incidents_dir() / incident_id / "postmortem.md").exists()
    assert intake.open_incident(group_id(alert_from())) is None, "the group should be free for the next incident"


def test_the_thread_reads_like_a_product(world, monkeypatch):
    """One status card updated through the incident (Recovered at the end), a step checklist, a proposal whose buttons are replaced by who approved, a line per verified minute, no stray posts, and a postmortem with links"""
    monkeypatch.setenv("ONCALL_APPROVERS", "U1")

    async def scenario(client):
        handle, incident_id = await start(client, alert_from())
        await click(handle)
        return incident_id, await result(handle)

    incident_id, outcome = world.run(scenario)
    slack = world.slack
    assert outcome == "recovered"
    # the card: posted once, then changed in place, ending on the outcome, with the short id
    assert len(slack.keys(":card")) == 1 and "INC-" in slack.message(":card")["text"] and "Recovered" in slack.words(":card")
    states = [text for key, text in slack.updates if key.endswith(":card")]
    assert [t.split(": ")[0].split(" ", 1)[1] for t in states] == ["Waiting for approval", "Applying the fix", "Verifying recovery", "Recovered"]
    # the investigation is one message with a line per step, not a post per step
    assert len(slack.keys(":steps")) == 1 and "Step 1" in slack.words(":steps")
    # the proposal: buttons while waiting (checked below through the blocks), none after the decision, and who decided
    proposal = slack.message(":proposal")
    assert not any(b["type"] == "actions" for b in proposal["blocks"]) and "Approved" in slack.words(":proposal") and "<@U1>" in slack.words(":proposal")
    # verification: a ticked line per whole minute
    assert slack.words(":verify").count(":white_check_mark:") >= limits.VERIFY_WINDOW and "0.0% errors" in slack.words(":verify")
    # nothing that needs a person, so no red page
    assert not slack.keys(":outcome") and not slack.keys(":page-1")
    # the postmortem: parts, and buttons that link out
    words = slack.words(":postmortem")
    assert all(part in words for part in ("*Impact*", "*Cause*", "*Action*", "*Verification*", "*Follow-up*")) and "Temporal run" in words and "link_" in words


def test_proposal_card_says_what_the_click_does(world, monkeypatch):
    """While waiting, the proposal shows the action, its impact, the undo, who can approve and when it expires, with Approve (confirming) and Reject; the page for a missing approval is red and mentions the person"""
    monkeypatch.setenv("ONCALL_APPROVERS", "U1,U2")

    async def scenario(client):
        handle, incident_id = await start(client, alert_from())
        await until(handle, "waiting for approval")
        shown = json.dumps(world.slack.message(":proposal")["blocks"])
        await handle.signal("decision", Decision(False, "U1", "now"))
        return shown, await result(handle)

    shown, outcome = world.run(scenario)
    assert outcome == "handed to a person"
    for fragment in ("switch_image_provider(to=litellm)", "Image generation for every brand", "Set image_provider back", "<@U1> <@U2>", "!date^", '"action_id": "approve"', '"confirm"', '"action_id": "reject"'):
        assert fragment in shown, fragment
    page = world.slack.message(":outcome")
    assert page["color"] == "#D92D20" and "<@UPAGE>" in page["text"] and "Rejected" in world.slack.words(":proposal")


def test_a_dead_incident_does_not_swallow_the_next_alert(world):
    """open.json names an incident whose workflow is gone (terminated, never closed): the next alert starts a fresh incident with its own id and short id, not a run glued onto the dead one"""
    alert = alert_from()
    intake.set_open(group_id(alert), "incident-ghost-that-never-ran")

    async def scenario(client):
        handle, incident_id = await start(client, alert)
        await click(handle)
        return incident_id, await result(handle)

    incident_id, outcome = world.run(scenario)
    assert incident_id != "incident-ghost-that-never-ran" and outcome == "recovered"
    assert "INC-" in world.slack.message(":card")["text"]


def test_temporal_page_tells_the_whole_story(world):
    """In Temporal: a summary and details at the top, the memo, search attributes (short id, alert, severity, status, outcome) for the list filters, and one state query with findings, files read, proposal, decision, minutes and outcome"""
    async def scenario(client):
        handle, incident_id = await start(client, alert_from())
        await click(handle)
        await result(handle)
        described = await handle.describe()
        return await handle.query("state"), described, await described.static_summary(), await described.static_details(), await described.memo()

    state, described, summary, details, memo = world.run(scenario)
    # the state query: the whole incident in one click
    assert state["short_id"].startswith("INC-") and state["status"] == "recovered" and state["alert"] == "launchkit-oncall-alert-60s"
    assert state["findings"] and state["proposal"] == "switch_image_provider(to=litellm)" and state["decision"].startswith("approved by U1")
    assert len(state["verification"]) == limits.VERIFY_WINDOW and state["outcome"].startswith("recovered")
    # the summary line, the details panel and the memo set when it started
    options = temporal_view.start_options(intake.IncidentInput(alert=alert_from(), incident_id="i", prompt_version="v", model="m", service="s", environment="e", short_id="INC-0042"))
    assert options["static_summary"].startswith("INC-0042 · launchkit-oncall-alert-60s")
    assert all(part in options["static_details"] for part in ("Slack thread", "Limits", "Netra traces"))
    # (Temporal's test server does not hand the summary and details back from describe; the dev server does: seen live)
    assert summary is None or summary.startswith(state["short_id"])
    assert memo["short_id"] == state["short_id"] and memo["severity"] == "critical" and memo["model"] and memo["slack_thread_ts"]
    # search attributes, for the workflow list's filters and columns
    found = {key.name: value for key, value in described.typed_search_attributes}
    assert found["ShortId"] == state["short_id"] and found["Severity"] == "critical" and found["IncidentStatus"] == "recovered" and found["Outcome"] == "recovered"
    # the details panel text itself
    panel = temporal_view.details(state)
    assert state["short_id"] in panel and "Decision:" in panel and "Verification:" in panel and "Outcome:" in panel


def test_kill_mid_fix_applies_once(world, monkeypatch):
    """apply_action writes the flag, then fails before returning: the retry finds the change, so one entry and one 'applied' post"""
    real, failures = runtime_flags.apply_change, []

    def writes_then_fails(**kwargs):
        change = real(**kwargs)
        if not failures:
            failures.append(1)
            raise RuntimeError("worker killed after the write")
        return change

    monkeypatch.setattr(runtime_flags, "apply_change", writes_then_fails)

    async def scenario(client):
        handle, _ = await start(client, alert_from())
        await click(handle)
        return await result(handle)

    assert world.run(scenario) == "recovered"
    assert failures and len(world.flags()["changes"]) == 1
    assert len(world.slack.keys(":applied")) == 1 and "applied" in world.slack.keys(":applied")[0]


def test_ten_copies_one_incident(world):
    """Ten copies of one Netra message (Slack's retries, a catch-up) start one incident and one timeline line"""
    async def scenario(client):
        alert = alert_from()
        handle, incident_id = await start(client, alert)
        outcomes = [await route(alert, client) for _ in range(9)]
        await click(handle, approved=False)
        await result(handle)
        return incident_id, outcomes

    incident_id, outcomes = world.run(scenario)
    assert outcomes == ["duplicate"] * 9
    assert world.timeline(incident_id).count(" alert ") == 1 and len(world.slack.keys(":card")) == 1


def test_escalation_and_resolved_join_one_incident(world):
    """Escalated, back to warning and resolved messages go on the one incident's timeline; no second workflow"""
    async def scenario(client):
        first = alert_from()
        handle, incident_id = await start(client, first)
        outcomes = []
        for transition, level, at in [("Escalated to critical", "critical", "10:43"), ("Back to warning", "warning", "10:44"), ("Resolved", "resolved", "10:45")]:
            outcomes.append(await route(replace(first, transition=transition, level=level, triggered_at=at), client))
        await click(handle, approved=False)
        await result(handle)
        return incident_id, outcomes

    incident_id, outcomes = world.run(scenario)
    assert outcomes == ["updated"] * 3
    timeline = world.timeline(incident_id)
    assert "Escalated to critical" in timeline and "Back to warning" in timeline and "Resolved" in timeline
    assert len(world.slack.keys(":card")) == 1


def test_no_approval_pages_then_expires(world):
    """Nobody approves: a page after the timeout, one more wait, then closed as expired and nothing changed"""
    async def scenario(client):
        handle, _ = await start(client, alert_from())
        return await result(handle)

    assert world.run(scenario) == "expired, handed to a person"
    assert any(key.endswith(":page-1") and "<@UPAGE>" in text for key, text in world.slack.posts)
    assert "image_provider" not in world.flags() and not world.flags().get("changes")


def test_recovered_while_waiting_changes_nothing(world):
    """The system recovered by itself while the approval waited: the re-check sees it and acts on nothing"""
    async def scenario(client):
        handle, _ = await start(client, alert_from())
        await click(handle)
        return await result(handle)

    assert world.run(scenario, netra=FakeNetra(healthy=True)) == "recovered"
    assert not world.flags().get("changes") and any(key.endswith(":recheck") for key, _ in world.slack.posts)


def test_agent_says_fixed_but_check_disagrees(world):
    """The fix is applied but the error rate stays high: not recovered, a page, no rollback"""
    async def scenario(client):
        handle, _ = await start(client, alert_from())
        await click(handle)
        return await result(handle)

    assert world.run(scenario, netra=FakeNetra(stuck=True)) == "not recovered, handed to a person"
    assert len(world.flags()["changes"]) == 1
    assert any(key.endswith(":outcome") and "<@UPAGE>" in text for key, text in world.slack.posts)


def test_quiet_minutes_do_not_count_as_healthy(world):
    """Zero errors on three requests a minute is a quiet minute, not a healthy one"""
    async def scenario(client):
        handle, _ = await start(client, alert_from())
        await click(handle)
        return await result(handle)

    assert world.run(scenario, netra=FakeNetra(quiet=True)) == "not recovered, handed to a person"


def test_disallowed_action_is_never_executed(world):
    """The model proposes restart_server: escalated in code, no proposal posted, no flag touched"""
    bad = {**PROPOSE, "action": {"name": "restart_server", "to": "now"}}

    async def scenario(client):
        handle, _ = await start(client, alert_from())
        return await result(handle)

    assert world.run(scenario, model=ScriptedModel(bad)) == "handed to a person"
    assert not world.slack.keys(":proposal") and not world.flags().get("changes")


def test_cost_cap_escalates(world):
    """Steps that cost more than MAX_COST_USD in total stop the investigation and page"""
    dear = {**LOOK, "cost": 0.30}

    async def scenario(client):
        handle, _ = await start(client, alert_from())
        return await result(handle)

    model = ScriptedModel(dear)
    assert world.run(scenario, model=model) == "handed to a person" and model.seen == 2



def test_model_down_escalates_and_frees_the_group(world):
    """The model can't be reached (LiteLLM behind a VPN): investigation and postmortem fail, yet the incident pages and closes, and the next alert can start a new one"""

    class Down(ScriptedModel):
        def step(self, inp, timeline, n):
            raise ConnectionError("Request timed out")

        def postmortem(self, inp, timeline, reads=None):
            raise ConnectionError("Request timed out")

    async def scenario(client):
        handle, _ = await start(client, alert_from())
        return await result(handle)

    alert = alert_from()
    assert world.run(scenario, model=Down()) == "handed to a person"
    assert intake.open_incident(group_id(alert)) is None

# -- 10: the parser ----------------------------------------------------------------------------------------------------


def test_parser_reads_real_netra_messages():
    """The saved real messages parse to the right level, transition, name and window; other messages start nothing"""
    critical = alert_from("netra_alert_critical")
    assert (critical.level, critical.transition, critical.alert_name) == ("critical", "Critical", "launchkit-oncall-alert-60s")
    assert critical.window_start == "2026-12-16T10:40:01.230Z" and critical.window_end == "2026-12-16T10:42:01.230Z"
    assert critical.project == "Sarath-upskill" and critical.current_value == "27.59 %" and critical.triggered_at == "Dec 16, 2026 at 10:42 AM UTC"
    assert alert_from("netra_alert_critical_15min").alert_name == "launchkit-oncall-alert"
    resolved = alert_from("netra_alert_resolved")
    assert (resolved.level, resolved.triggered_at) == ("resolved", "Dec 16, 2026 at 10:49 AM UTC") and resolved.traces_url == ""
    assert group_id(critical) == group_id(resolved).replace("alert-60s", "alert-60s") == "sarath-upskill-launchkit-oncall-alert-60s"
    event = json.loads((FIXTURES / "netra_alert_critical.json").read_text(encoding="utf-8"))
    emoji = json.loads(json.dumps(event).replace(":red_circle: Critical", "🔴 Escalated to critical"))
    assert (parse(emoji).level, parse(emoji).transition) == ("critical", "Escalated to critical")
    online_eval = json.loads(json.dumps(event).replace("*Metric*\\nError Rate", "*Metric*\\nFaithfulness").replace(":red_circle: Critical", ":red_circle: Still breaching"))
    assert parse(online_eval) is None and parse({"text": "hello", "ts": "1.0"}) is None and parse({}) is None


# -- the LaunchKit side ------------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def spans():
    observability.setup(console=True)
    exporter = InMemorySpanExporter()
    otel.get_tracer_provider().add_span_processor(SimpleSpanProcessor(exporter))
    yield exporter
    from netra import Netra

    Netra.shutdown()


def test_fault_marks_trace(settings, spans, request_for, monkeypatch):
    """With the fault on, the failed picture gives the turn span an exception event and generate_image carries image.provider=gpu; switched to litellm, no exception"""
    monkeypatch.setattr(runtime_flags, "settings", settings)
    s = replace(settings, model="fake:good")
    runtime_flags.set_fault("gpu", 1.0)
    runtime_flags.apply_change("seed", "image_provider", "gpu", "check", "check")

    def turn():
        spans.clear()
        try:
            run_main(request_for(text="Make a poster for the Tidal bottle launch"), settings=s, approve=lambda *a: True)
            error = None
        except ImageProviderError as e:
            error = e
        finished = spans.get_finished_spans()
        return error, next(x for x in finished if x.name == "turn"), next(x for x in finished if x.name == "generate_image")

    error, top, picture = turn()
    assert error is not None and "upstream 503" in str(error)
    assert any(e.name == "exception" for e in top.events) and any(e.name == "exception" for e in picture.events)
    assert picture.attributes["image.provider"] == "gpu"
    runtime_flags.apply_change("fix", "image_provider", "litellm", "check", "check")
    error, top, picture = turn()
    assert error is None and not any(e.name == "exception" for e in top.events)
    assert picture.attributes["image.provider"] == "litellm"


def test_minute_read_takes_only_its_own_bucket():
    """A saved real query-data reply: the minute's own bucket is read, the zero-filled end bucket is not added in"""
    from launchkit.oncall.netra import NetraReads

    reply = json.loads((FIXTURES / "netra_query_data_error_rate.json").read_text(encoding="utf-8"))
    assert NetraReads.bucket(reply, "2026-12-16T10:41:00Z") == 41.38
    assert NetraReads.bucket(reply, "2026-12-16T10:45:00Z") is None
    assert NetraReads.bucket(None, "2026-12-16T10:41:00Z") is None


# -- the second scenario: a bug in the code, not the provider ------------------------------------------------------------


def test_code_fault_fails_only_the_brand_with_two_colours(settings, spans, request_for, monkeypatch):
    """With the code fault on, Ember's poster (two colours) fails whatever the provider, with an IndexError inside generate_image; Harbor (three) is fine; fault clear ends it"""
    monkeypatch.setattr(runtime_flags, "settings", settings)
    s = replace(settings, model="fake:good")

    def turn(brand):
        try:
            run_main(request_for(workspace_id=brand, text="Make a poster for our launch"), settings=s, approve=lambda *a: True)
            return None
        except Exception as error:
            return error

    runtime_flags.set_code_fault()
    for provider in ("gpu", "litellm"):
        runtime_flags.apply_change(f"to-{provider}", "image_provider", provider, "check", "check")
        assert isinstance(turn("ember"), IndexError), provider
    assert turn("harbor") is None
    runtime_flags.clear_fault()
    assert turn("ember") is None


ACCENT_LINE = next(n for n, line in enumerate((ROOT / "launchkit/adapters/image_providers.py").read_text(encoding="utf-8").splitlines(), 1) if "return list(colours.values())[2]" in line)


class FakeMcp:
    """Netra's two trace tools, canned: every failed trace has the same exception and provider; which tenants failed is the test's choice."""

    def __init__(self, failed_tenants, error_type, message, provider="gpu"):
        self.traces = [{"id": f"t{i}", "tenant_id": t, "has_error": t in failed_tenants} for i, t in enumerate(["alder", "ember", "harbor"] * 10)]
        trace = f'File "{ROOT}/launchkit/adapters/image_providers.py", line {ACCENT_LINE}, in accent_colour\n    return list(colours.values())[2]'
        event = [{"name": "exception", "attributes": {"exception.type": error_type, "exception.message": message, "exception.stacktrace": trace}}]
        # As in Netra: the root turn span has the exception but no provider; generate_image has both.
        self.spans = [{"name": "turn", "events": json.dumps(event), "metadata": {}},
                      {"name": "generate_image", "events": json.dumps(event), "metadata": {"image.provider": provider}}]

    def call(self, tool, arguments):
        if tool == "netra_get_trace_by_id":
            return json.dumps(self.spans)
        wanted = [f for f in arguments["filters"] if f["field"] == "has_error"]
        return json.dumps({"data": [t for t in self.traces if not wanted or t["has_error"]]})


def investigate(monkeypatch, tmp_path, mcp):
    from launchkit.oncall.agent import Investigator
    from launchkit.oncall.intake import IncidentInput

    monkeypatch.setattr(runtime_flags, "settings", replace(defaults, data_dir=tmp_path))
    inp = IncidentInput(alert=alert_from(), incident_id="i", prompt_version="v", model="scripted", service="launchkit-oncall-demo", environment="production")
    return Investigator(mcp).scripted_step(inp, 2)


def test_investigator_tells_a_provider_outage_from_a_code_bug(monkeypatch, tmp_path):
    """Failures on every tenant with an ImageProviderError: propose the provider switch. Failures on one tenant with an IndexError: escalate with the file and line, propose nothing"""
    outage = investigate(monkeypatch, tmp_path, FakeMcp({"alder", "ember", "harbor"}, "launchkit.adapters.image_providers.ImageProviderError", "provider gpu: upstream 503"))
    assert outage["next"] == "propose" and outage["action"] == {"name": "switch_image_provider", "to": "litellm"}
    bug = investigate(monkeypatch, tmp_path, FakeMcp({"ember"}, "builtins.IndexError", "list index out of range"))
    assert bug["next"] == "escalate" and bug["action"] is None
    assert f"launchkit/adapters/image_providers.py:{ACCENT_LINE} in accent_colour" in bug["finding"] and "tenant ember" in bug["finding"] and "switching provider would not help" in bug["finding"] and "(gpu)" in bug["finding"]


def test_agent_cannot_read_the_fault_switch(monkeypatch, tmp_path):
    """read_flags, the model's tool, shows the provider and the change log but not the demo's fault switch"""
    from launchkit.oncall.agent import Investigator

    monkeypatch.setattr(runtime_flags, "settings", replace(defaults, data_dir=tmp_path))
    runtime_flags.set_code_fault()
    runtime_flags.set_fault("gpu", 0.3)
    flags = json.loads(Investigator().tools([])[1]())
    assert "fault" not in flags


def test_agent_reads_the_code_it_names(monkeypatch, tmp_path):
    """The scripted investigator opens the line the stack trace names and the brand's rules file: the finding quotes the code and says Ember defines 2 colours; both reads are returned for the timeline"""
    bug = investigate(monkeypatch, tmp_path, FakeMcp({"ember"}, "builtins.IndexError", "list index out of range"))
    assert "`return list(colours.values())[2]`" in bug["finding"] and "workspaces/ember/rules.yaml defines 2 colours" in bug["finding"]
    assert bug["reads"][0] == f"read launchkit/adapters/image_providers.py:{ACCENT_LINE}-{ACCENT_LINE}" and bug["reads"][1].startswith("read workspaces/ember/rules.yaml:")


def test_code_tools_stay_inside_the_source(monkeypatch):
    """read_source and search_code refuse .env, data/, a path climbing out, an absolute path and files outside launchkit/ and workspaces/; allowed reads are numbered and capped; every call is recorded"""
    from launchkit.oncall import code

    reads = []
    for path in (".env", "data/runtime/flags.json", "../etc/passwd", "/etc/passwd", "pyproject.toml", "workspaces/../.env", "launchkit/__pycache__/x.py"):
        assert code.read_source(path, reads=reads).startswith("Refused"), path
    assert code.search_code("secret", folder="data", reads=reads).startswith("Refused")
    assert code.search_code("secret", folder="..", reads=reads).startswith("Refused")
    assert len(reads) == 9 and all(r.startswith("refused") for r in reads)
    ok = code.read_source("launchkit/adapters/image_providers.py", 1, 500, reads)
    assert ok.splitlines()[0].startswith("launchkit/adapters/image_providers.py lines 1-80") and len(ok.splitlines()) == 81
    assert any("accent_colour" in hit for hit in code.search_code("accent_colour").splitlines())
    assert reads[-1] == "read launchkit/adapters/image_providers.py:1-80"


# -- the team's setup helpers ------------------------------------------------------------------------------------------


class FakeAlertsMcp:
    """Netra's alert tools, canned: what exists, the contact points, and a record of what was created."""

    def __init__(self, existing=(), points=(("c1", "team-slack", "slack"),)):
        self.existing = list(existing)
        self.points = [{"id": i, "name": n, "type": t} for i, n, t in points]
        self.created = []

    def call(self, tool, arguments):
        if tool == "netra_list_alerts":
            return json.dumps([{"alertConfig": {"id": c["id"], "name": c["name"]}} for c in self.existing])
        if tool == "netra_get_alert":
            return json.dumps({"alertConfig": next(c for c in self.existing if c["id"] == arguments["alertConfigId"])})
        if tool == "netra_list_contact_points":
            return json.dumps(self.points)
        if tool == "netra_list_alert_metrics":
            return json.dumps([{"id": "m-latency", "metric_type": "Latency"}, {"id": "m-error", "metric_type": "Error Rate"}])
        self.created.append(arguments)
        return json.dumps({"id": "new-id", "name": arguments["name"]})


def alert_args(**changes):
    import argparse

    return argparse.Namespace(**{"name": "LaunchKit image errors", "contact_point": None, "interval": 60, "critical": 20, "warning": 10, **changes})


def test_setup_alert_creates_the_rule_once(capsys):
    """setup-alert makes 'LaunchKit image errors': error rate of service launchkit-oncall-demo in production, critical above 20 % and warning above 10 % for 2 minutes, every 60 s, to the one Slack contact point; run again, it creates nothing"""
    from launchkit.oncall import doctor

    mcp = FakeAlertsMcp()
    assert doctor.setup_alert(alert_args(), mcp) == 0
    (made,) = mcp.created
    assert made["name"] == "LaunchKit image errors" and made["metricId"] == "m-error" and made["metricAggregationMethod"] == "Percentage" and made["reEvaluationIntervalSeconds"] == 60
    assert made["contactPoints"] == ["c1"] and made["resourceType"] == "trace"
    assert {(r["severity"], r["thresholdValue"], r["duration"], r["durationUnit"]) for r in made["alertRules"]} == {("CRITICAL", 20, 2, "MINUTE"), ("WARNING", 10, 2, "MINUTE")}
    assert {(f["field"], f["value"]) for f in made["filters"]} == {("service", "launchkit-oncall-demo"), ("environment", "production")}
    again = FakeAlertsMcp(existing=[{"id": "a1", "name": "LaunchKit image errors", "enabled": True}])
    assert doctor.setup_alert(alert_args(), again) == 0 and not again.created and "already exists" in capsys.readouterr().out


def test_setup_alert_needs_a_slack_contact_point(capsys):
    """Slack contact points are made in the Netra UI: with none (only email), or two and no name given, setup-alert creates nothing and says what to do; with --contact-point it picks the named one"""
    from launchkit.oncall import doctor

    only_email = FakeAlertsMcp(points=(("e1", "mail", "email"),))
    assert doctor.setup_alert(alert_args(), only_email) == 1 and not only_email.created and "Netra UI" in capsys.readouterr().out
    two = FakeAlertsMcp(points=(("c1", "team-a", "slack"), ("c2", "team-b", "slack")))
    assert doctor.setup_alert(alert_args(), two) == 1 and not two.created
    assert doctor.setup_alert(alert_args(contact_point="team-b"), two) == 0 and two.created[0]["contactPoints"] == ["c2"]


def test_doctor_spots_alerts_that_also_fire_on_the_demo_traffic():
    """An enabled error-rate alert with no filters (or the demo's own) is a rival that starts a second incident; one for another environment, a paused one, and ours are not"""
    from launchkit.oncall import doctor

    def alert(name, enabled=True, **filters):
        return {"id": name, "name": name, "enabled": enabled, "resourceType": "trace", "metricType": "Error Rate",
                "filters": [{"field": k, "value": v, "operator": "equals"} for k, v in filters.items()]}

    configs = [alert("LaunchKit image errors", service="launchkit-oncall-demo", environment="production"), alert("everything"), alert("paused everything", enabled=False),
               alert("spike", environment="oncall-spike"), alert("other service", service="checkout"), alert("demo only", service="launchkit-oncall-demo")]
    assert {c["name"] for c in doctor.rivals(configs)} == {"everything", "demo only"}


# -- the real-model path, against a stand-in for the LiteLLM proxy -----------------------------------------------------


class FakeProxy:
    """A local OpenAI-compatible server that answers like a model would: the investigation asks Netra, opens the file the stack
    trace names, then decides; the postmortem opens the file and writes its parts and a patch. It exercises everything on our side
    of the real path (Agno's tool calls, structured output, the tools' arguments, the read log, the cost) with no VPN. It says nothing
    about whether gpt-4.1 would reason the same way."""

    def __init__(self):
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        proxy = self
        self.requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                proxy.requests.append(body)
                reply = json.dumps(proxy.answer(body)).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(reply)))
                self.end_headers()
                self.wfile.write(reply)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()

    @staticmethod
    def completion(message, finish):
        return {"id": "fake", "object": "chat.completion", "created": 0, "model": "gpt-4.1", "choices": [{"index": 0, "message": {"role": "assistant", **message}, "finish_reason": finish}],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 100, "total_tokens": 1100}}

    def answer(self, body):
        postmortem = "postmortem" in json.dumps(body["messages"][0]).lower()
        done = sum(1 for m in body["messages"] if m["role"] == "tool")
        call = lambda name, arguments: self.completion({"content": None, "tool_calls": [{"id": f"call_{done}", "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}]}, "tool_calls")  # noqa: E731
        if postmortem:
            if done == 0:
                return call("read_source", {"path": "launchkit/adapters/image_providers.py", "start": 30, "end": 40})
            parts = {"impact": "Ember posters failed.", "cause": "IndexError in accent_colour: Ember has two colours.", "action": "None; handed to a person.", "verification": "Not run.",
                     "follow_up": "Proposed, unverified, not applied.", "patch": "-    return list(colours.values())[2]\n+    return list(colours.values())[-1]"}
            return self.completion({"content": json.dumps(parts)}, "stop")
        if done == 0:
            return call("netra", {"tool": "netra_query_traces", "arguments": {"startTime": "2026-12-16T10:40:00.000Z", "endTime": "2026-12-16T10:43:00.000Z"}})
        if done == 1:
            return call("read_source", {"path": "launchkit/adapters/image_providers.py", "start": 30, "end": 45})
        plan = {"next": "escalate", "finding": "IndexError in accent_colour: the code takes a third colour and Ember has two. All failures are tenant ember.", "evidence": ["t1", "t4"], "action": None}
        return self.completion({"content": json.dumps(plan)}, "stop")


def test_the_real_model_path_works_end_to_end(monkeypatch, tmp_path):
    """With the real model path (Agno, the proxy client, structured output, tool calls) against a stand-in proxy: the investigation calls Netra and read_source through its tools and returns a decision with its reads and cost, and the postmortem returns its parts and a patch"""
    from launchkit.oncall.agent import Investigator
    from launchkit.oncall.intake import IncidentInput

    proxy = FakeProxy()
    try:
        monkeypatch.setenv("LITELLM_API_KEY", "test-key")
        monkeypatch.setenv("LITELLM_BASE_URL", proxy.url)
        monkeypatch.setattr(runtime_flags, "settings", replace(defaults, data_dir=tmp_path))
        mcp = FakeMcp({"ember"}, "builtins.IndexError", "list index out of range")
        asked = []
        real_call = mcp.call
        mcp.call = lambda tool, arguments: (asked.append(tool), real_call(tool, arguments))[1]
        inp = IncidentInput(alert=alert_from(), incident_id="i", prompt_version="v", model="gpt-4.1", service="launchkit-oncall-demo", environment="production", short_id="INC-0042")
        step = Investigator(mcp).step(inp, "12:00:00  alert    Critical", 1)
        assert step["next"] == "escalate" and step["action"] is None and "accent_colour" in step["finding"] and step["evidence"] == ["t1", "t4"]
        assert asked == ["netra_query_traces"], "the model's netra tool reached Netra's MCP"
        assert step["reads"] == ["read launchkit/adapters/image_providers.py:30-45"], "the file it opened is recorded for the timeline"
        assert 0 < step["cost"] < 0.05, "cost is computed from the proxy's token counts"
        reads = []
        parts = Investigator(mcp).postmortem(inp, "12:00:00  alert    Critical\n12:00:05  step 1   ...", reads)
        assert parts["cause"].startswith("IndexError") and parts["patch"].startswith("-") and set(parts) == {"impact", "cause", "action", "verification", "follow_up", "patch"}
        assert reads == ["read launchkit/adapters/image_providers.py:30-40"], "the postmortem writer's reads are recorded too"
        # what the model was given: the system prompt with the facts, the tools by name, and no way to apply a fix
        first = proxy.requests[0]
        names = {t["function"]["name"] for t in first["tools"]}
        assert names == {"netra", "read_flags", "read_source", "search_code"} and "launchkit-oncall-demo" in json.dumps(first["messages"][0])
        # a model copies what it is shown: no prompt may contain a number it could repeat as if it had measured it ("14 of 41")
        import re

        systems = [json.dumps(r["messages"][0]) for r in proxy.requests]
        assert len(systems) >= 2 and all(not re.search(r"\b\d+ of \d+\b", text) for text in systems), "a prompt contains an example count the model could copy"
        assert all("code bug" in text for text in systems), "both prompts say that a code line assuming data is a code bug"
    finally:
        proxy.close()


def test_a_personal_openai_key_is_used_only_when_asked(monkeypatch):
    """The agent goes through the LiteLLM proxy by default; with ONCALL_OPENAI_DIRECT=1 and an OPENAI_API_KEY it calls OpenAI directly (for testing off the VPN); the flag without a key changes nothing"""
    from launchkit.adapters.models import ProxyChat
    from launchkit.oncall import doctor
    from launchkit.oncall.agent import Investigator
    from launchkit.oncall.intake import IncidentInput

    inp = IncidentInput(alert=alert_from(), incident_id="i", prompt_version="v", model="gpt-4.1", service="s", environment="e")
    monkeypatch.setenv("LITELLM_API_KEY", "proxy-key")
    monkeypatch.setenv("LITELLM_BASE_URL", "https://proxy.example/v1")
    monkeypatch.delenv("ONCALL_OPENAI_DIRECT", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert isinstance(Investigator().agent(inp, "x", None, None).model, ProxyChat) and doctor.model_route() == "proxy"
    monkeypatch.setenv("ONCALL_OPENAI_DIRECT", "1")
    assert isinstance(Investigator().agent(inp, "x", None, None).model, ProxyChat) and doctor.model_route() == "proxy", "the flag alone, with no key, changes nothing"
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    model = Investigator().agent(inp, "x", None, None).model
    assert not isinstance(model, ProxyChat) and model.id == "gpt-4.1" and doctor.model_route() == "direct"
    monkeypatch.delenv("ONCALL_OPENAI_DIRECT")
    assert isinstance(Investigator().agent(inp, "x", None, None).model, ProxyChat), "a key in the environment alone does not switch the route"


def test_trace_queries_give_the_model_true_counts():
    """A trace query's result reaches the model as true counts over every trace (failed, by tenant) with a compact list, so a long list is never cut to its first few rows and miscounted; any other long result is cut with a visible [CUT] marker"""
    from launchkit.oncall.agent import MAX_TOOL_TEXT, Investigator

    mcp = FakeMcp({"ember"}, "builtins.IndexError", "list index out of range")
    mcp.traces = [{"id": f"t{i}", "tenant_id": ["alder", "ember", "harbor"][i % 3], "has_error": i % 3 == 1, "name": "turn", "padding": "x" * 900} for i in range(60)]
    netra = Investigator(mcp).tools([])[0]
    out = netra("netra_query_traces", {"startTime": "a", "endTime": "b", "limit": 100, "filters": []})
    got = json.loads(out)
    assert got["summary"]["returned"] == 60 and got["summary"]["failed"] == 20 and got["summary"]["failed_by_tenant"] == {"ember": 20}
    assert got["summary"]["returned_by_tenant"] == {"alder": 20, "ember": 20, "harbor": 20} and got["traces_shown"] == 30 and len(out) < MAX_TOOL_TEXT
    mcp.call = lambda tool, arguments: "y" * (MAX_TOOL_TEXT + 500)
    cut = netra("netra_get_trace_by_id", {"traceId": "t1"})
    assert "[CUT: 500 more characters not shown" in cut


# -- `launchkit oncall up`: one terminal for everything ----------------------------------------------------------------


def alive(pid):
    import os

    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def child(marker):
    import sys

    return [sys.executable, "-u", "-c", f"import os, time; print('pid', os.getpid()); print('{marker}'); time.sleep(120)"]


def test_up_runs_the_processes_prefixed_says_when_ready_and_stops_only_its_own(loop, capsys):
    """`oncall up` starts each process, prefixes every output line with its name, announces readiness once both have said so, and on stop ends exactly the processes it started"""
    import re

    from launchkit.oncall.up import Spec, supervise

    stop, announced = asyncio.Event(), []

    async def scenario():
        task = asyncio.ensure_future(supervise([Spec("worker", child("worker is up"), ready="worker is up"), Spec("listener", child("listener is up"), ready="listener is up")],
                                               on_ready=lambda: announced.append(1) or stop.set(), stop=stop, handle_signals=False))
        return await asyncio.wait_for(task, 30)

    why = loop.run_until_complete(scenario())
    out = capsys.readouterr().out
    assert announced == [1] and why == "stopped"
    assert "[worker] worker is up" in out and "[listener] listener is up" in out
    pids = [int(m) for m in re.findall(r"\] pid (\d+)", out)]
    assert len(pids) == 2 and not any(alive(p) for p in pids), "both children were stopped"


def test_up_stops_everything_when_one_process_dies(loop, capsys):
    """If one process exits on its own, `oncall up` says which and stops the others instead of carrying on half-alive"""
    import re
    import sys

    from launchkit.oncall.up import Spec, supervise

    dying = [sys.executable, "-u", "-c", "print('listener is up'); raise SystemExit(3)"]
    why = loop.run_until_complete(asyncio.wait_for(supervise([Spec("worker", child("worker is up"), ready="worker is up"), Spec("listener", dying, ready="listener is up")], handle_signals=False), 30))
    out = capsys.readouterr().out
    assert why == "listener stopped on its own"
    assert not any(alive(int(p)) for p in re.findall(r"\] pid (\d+)", out)), "the surviving worker was stopped too"
