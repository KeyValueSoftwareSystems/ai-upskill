"""Session 6's checks: the loop guard, and the tracing it is seen through. Offline, with the scripted model fake:retry.

    uv run pytest checks/test_obs.py          or: uv run launchkit check obs
    uv run launchkit check obs-enrich         requirement 1 only: the request's ids on every span, search.pages_found

Maya asks about Owala's launch. On v3 the first search finds pages. On v4 every Harbor search comes back empty, and the
research agent searches again with other words, as its instructions say, five times. With LOOP_GUARD=2 the guard stops
it after two, records loop_guard_triggered, and Maya gets an honest answer. On -prd the guard is off and requirement 1
is still to do, so those checks fail there and pass on -solutions; every other check passes on both.

The spans are read from an exporter in memory: nothing is sent to Netra.
"""

from dataclasses import replace

import pytest
from opentelemetry import trace as otel
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from launchkit import observability
from launchkit.agents.main_agent import build_catalogue, run_main
from launchkit.brands.workspace import load_workspace
from launchkit.guardrails.loop_guard import GAVE_UP
from launchkit.settings import ROOT, settings as defaults
from launchkit.trace import Trace

ASK = "What is Owala doing for its bottle launch this season? I want their message, channels and what to avoid copying."


@pytest.fixture(scope="module")
def spans():
    observability.setup(console=True)
    exporter = InMemorySpanExporter()
    otel.get_tracer_provider().add_span_processor(SimpleSpanProcessor(exporter))
    yield exporter
    from netra import Netra

    Netra.shutdown()


@pytest.fixture
def turn(settings, spans, request_for):
    """One of Maya's turns on the scripted model: its result, and the spans it sent."""

    def run(workspace="harbor", version="v4", guard=0, participant="check", ask=ASK):
        spans.clear()
        s = replace(settings, model="fake:retry", agent_version=version, loop_guard=guard, participant=participant, search_delay=0)
        result = run_main(request_for(workspace_id=workspace, text=ask), settings=s, approve=lambda *a: True)
        finished = spans.get_finished_spans()
        top = next(span for span in finished if span.name == "turn")
        return result, top, finished

    return run


def test_guard_stops_at_two(turn):
    """With LOOP_GUARD=2, Harbor on v4 stops after two empty searches, records loop_guard_triggered and says so honestly"""
    if defaults.loop_guard != 2:
        pytest.fail(f"LOOP_GUARD is {defaults.loop_guard} (off); set LOOP_GUARD=2 in .env, or in settings, to switch the guard on")
    result, top, finished = turn(guard=defaults.loop_guard)
    assert len(result.trace.tool_calls("search_web")) == 2, f"searches: {len(result.trace.tool_calls('search_web'))}, want 2"
    assert top.attributes["research.searches"] == 2
    assert top.attributes["loop_guard.triggered"] is True and top.attributes["loop_guard.attempts"] == 2
    events = [e for span in finished for e in span.events if e.name == "loop_guard_triggered"]
    assert events and events[0].attributes["tool"] == "search_web" and events[0].attributes["attempts"] == 2
    assert GAVE_UP in result.reply, f"reply: {result.reply[:200]}"


def test_v4_without_guard_loops(turn):
    """Without the guard, Harbor on v4 searches five times, finds nothing, and the turn says nothing went wrong"""
    result, top, _ = turn(guard=0)
    assert top.attributes["research.searches"] == 5
    assert top.attributes["loop_guard.triggered"] is False
    assert "no public information" in result.reply.lower()


def test_v3_finds_pages(turn):
    """On v3 the first search finds Owala's pages: one search, and a report with their addresses"""
    result, top, _ = turn(version="v3")
    assert top.attributes["research.searches"] == 1
    assert "Owala" in result.reply and ".com" in result.reply


def test_other_brands_unaffected(turn):
    """On v4 Ember's search still finds pages: the release broke Harbor only"""
    _, top, _ = turn(workspace="ember")
    assert top.attributes["research.searches"] == 1


def test_main_agent_search_is_guarded(settings):
    """The guard counts search_web wherever it is called: the main agent's own search stops at two as well"""
    s = replace(settings, agent_version="v4", loop_guard=2, search_delay=0)
    trace = Trace()
    catalogue = build_catalogue(s, trace, lambda *a: True, ws=load_workspace("harbor", s, trace))
    search = catalogue.entries["search_web"]
    answers = [catalogue.leash("search_web", search.fn, {"query": "Owala bottle launch"}) for _ in range(3)]
    assert answers[0].startswith("No pages found") and answers[1:] == [GAVE_UP, GAVE_UP]
    assert len(trace.tool_calls("search_web")) == 2


@pytest.mark.enrich
def test_one_trace_with_ids_and_versions(turn):
    """One trace per turn: the request and reply on its top span, the research agent's spans inside it, and every span carries the conversation, user, brand and versions"""
    result, top, finished = turn(version="v3")
    assert top.attributes.get("input") == ASK and top.attributes.get("output") == result.reply, "the turn's span lacks the request or the reply"
    mine = [span for span in finished if span.context.trace_id == top.context.trace_id]
    assert any(span.name == "research" for span in mine), "the research span is not in the turn's trace"
    assert len(mine) == len(finished), f"{len(finished) - len(mine)} spans left the turn's trace"
    want = {"netra.session_id": "check-t1", "netra.user_id": "check-maya", "netra.tenant_id": "harbor", "agent_version": "v3"}
    for span in mine:
        got = {key: span.attributes.get(key) for key in want}
        assert got == want, f"{span.name}: {got}"
        assert span.attributes.get("prompt_version"), f"{span.name} has no prompt_version"


@pytest.mark.enrich
def test_every_search_says_how_many_pages(turn):
    """Every search_web span says what it found: search.pages_found is 2 on Harbor's one v3 search and 0 on each of its five v4 searches"""
    for version, want in (("v3", [2]), ("v4", [0] * 5)):
        _, _, finished = turn(version=version)
        got = [span.attributes.get("search.pages_found") for span in finished if span.name == "search_web"]
        assert got == want, f"{version}: search.pages_found on the search_web spans is {got}, want {want}"


def test_redacted_outside_development(tmp_path):
    """Outside development, no request, prompt or reply reaches the exporter and keys are masked; tool results and the rest are kept"""
    import json
    import os
    import subprocess
    import sys

    script = tmp_path / "production_turn.py"
    script.write_text(PRODUCTION_TURN)
    env = {**os.environ, "NETRA_ENV": "production", "NETRA_OTLP_ENDPOINT": "", "LAUNCHKIT_PARTICIPANT": "", "PYTHONPATH": str(ROOT)}
    done = subprocess.run([sys.executable, str(script), str(tmp_path)], capture_output=True, text=True, env=env, cwd=ROOT, timeout=300)
    sent = [json.loads(line[5:]) for line in done.stdout.splitlines() if line.startswith("SENT ")]
    assert sent, f"no spans came back from the production turn:\n{done.stderr[-1500:]}"
    tool = lambda span: span["attributes"].get("netra.span.type") == "TOOL"
    leaks = [(span["name"], key) for span in sent if not tool(span) for key, value in span["attributes"].items()
             if observability.CONTENT.match(key) and value != observability.HIDDEN]
    assert not leaks, f"content left the process in production: {leaks[:8]}"
    searches = [span for span in sent if span["name"] == "search_web"]
    assert searches and all(span["attributes"].get("output") not in (None, observability.HIDDEN) for span in searches), "the search results were hidden"
    assert observability.TEST_SECRET not in json.dumps(sent), "the test key reached the exporter"
    kept = [span for span in sent if span["attributes"].get("gen_ai.request.model") and span["attributes"].get("agent_version") == "v3"]
    assert kept, "the model calls lost the attributes that are not content"


PRODUCTION_TURN = """
import json, sys
from dataclasses import replace
from pathlib import Path
from opentelemetry import trace as otel
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult
from launchkit import observability
from launchkit.agents.main_agent import run_main
from launchkit.brands.request import Request
from launchkit.settings import settings

observability.setup(console=True)


class Sent(SpanExporter):
    def export(self, spans):
        for span in spans:
            print("SENT " + json.dumps({"name": span.name, "attributes": {k: str(v) for k, v in span.attributes.items()}}), flush=True)
        return SpanExportResult.SUCCESS


observability._before_export(otel.get_tracer_provider(), SimpleSpanProcessor(Sent()))  # sees what the exporter sees
s = replace(settings, model="fake:retry", agent_version="v3", data_dir=Path(sys.argv[1]) / "data", image_mode="fake", search="saved", search_delay=0, board="local")
with observability.turn(Request(workspace_id="harbor", user_id="maya", session_id="p1", text="x"), s):
    otel.get_current_span().set_attribute("gen_ai.tool.arguments", '{"key": "%s"}' % observability.TEST_SECRET)
run_main(Request(workspace_id="harbor", user_id="maya", session_id="p2", text="What is Owala doing for its bottle launch this season?"), settings=s, approve=lambda *a: True)
"""
