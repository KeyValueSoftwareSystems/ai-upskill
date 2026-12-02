"""Session 6: every turn as one trace in Netra, set up the way production needs it.

LaunchKit's own Trace (launchkit/trace.py) shows one turn on the chat page, then it is gone. This sends the same turn
to Netra, an OpenTelemetry tool, where every turn of every person at every brand can be found, compared and counted.

What is set up here, and why:
  1. The instruments that see the model calls. The calls go through KeyValue's LiteLLM proxy, but the openai client
     makes them, so OPENAI sees them; LITELLM sees nothing. THREADING carries the turn into the research agents' threads.
  2. Who the turn is for: conversation, user and brand (tenant) come from the signed-in request, never from the model.
     Requirement 1: still to do, in turn() below.
  3. Which prompt and which build answered: prompt_version and agent_version on every span.
  4. Content by environment: kept in development, where it is test data. Everywhere else, what the customer typed and
     what the model wrote are redacted; what went into and came out of the tools stays, so a trace can still be debugged.

Without NETRA_OTLP_ENDPOINT nothing is sent and nothing changes: LaunchKit's own trace still shows every turn.
"""

import os
import re
from contextlib import contextmanager

from netra import Netra, NetraInstruments
from opentelemetry import baggage, context
from opentelemetry import trace as otel
from opentelemetry.sdk.trace import SpanProcessor

# What a turn carries in its context, and the attribute each becomes on every span.
STAMPED = {
    "session_id": "netra.session_id",
    "user_id": "netra.user_id",
    "tenant_id": "netra.tenant_id",
    "prompt_version": "prompt_version",
    "agent_version": "agent_version",
}

# A fake key, shaped like a real one. The checks put it in a tool input to prove it never leaves outside development.
TEST_SECRET = "sk-test0000LAUNCHKITdemo0000fake"

CONTENT = re.compile(r"^(gen_ai\.(prompt|completion)\.\d+\.content|input|output|.+\.arguments|.+\.result)$")
SECRET = re.compile(r"sk-[A-Za-z0-9_-]{8,}|Bearer\s+\S+")
HIDDEN = "[not kept outside development]"


class Stamp(SpanProcessor):
    """Copies the turn's ids and versions onto every span as it starts, the model call's own span included.
    Netra tags some spans itself, not all; cost and latency per brand add up the spans that carry the brand."""

    def on_start(self, span, parent_context=None):
        for key, value in baggage.get_all(context.get_current() if parent_context is None else parent_context).items():
            if key in STAMPED:
                span.set_attribute(STAMPED[key], str(value))


class Redact(SpanProcessor):
    """Outside development: the customer's request, the prompts and the model's replies are a customer's, so they never
    leave the process. Tool spans keep what went in and came out ("No pages found for ..."): that is what you debug
    from. Anything shaped like a key is masked everywhere, tool spans included. Token counts and timings are kept.
    Netra's own switches don't do this in SDK 1.3.0: trace_content=False still records prompts, and
    enable_scrubbing also wipes the token counts, so cost goes blank."""

    def on_end(self, span):
        # Netra's processors write content until the span ends, so clean it here, the last step before export.
        tool = (span.attributes or {}).get("netra.span.type") == "TOOL"
        span._attributes = {key: self.clean(key, value, tool) for key, value in (span.attributes or {}).items()}

    @staticmethod
    def clean(key, value, tool=False):
        if CONTENT.match(key) and not tool:
            return HIDDEN
        return SECRET.sub("[secret]", value) if isinstance(value, str) else value


def _before_export(provider, processor):
    """Netra adds its exporter last. A processor that changes what is sent has to run just before it."""
    processors = provider._active_span_processor
    *others, exporter = processors._span_processors
    processors._span_processors = (*others, processor, exporter)


def setup(console: bool = False):
    """Start Netra, once per process. Every turn calls this; only the first call does anything.
    console=True starts it without a Netra project, for the checks: spans go to the console and the checks' exporter."""
    if Netra.is_initialized() or not (os.environ.get("NETRA_OTLP_ENDPOINT") or console):
        return
    env = os.environ.get("NETRA_ENV", "development")
    Netra.init(
        app_name="launchkit",
        environment=env,
        instruments={NetraInstruments.AGNO, NetraInstruments.OPENAI, NetraInstruments.THREADING},
        trace_content=env == "development",
    )
    provider = otel.get_tracer_provider()
    provider.add_span_processor(Stamp())
    if env != "development":
        _before_export(provider, Redact())


def _named(value: str, settings) -> str:
    """A group shares one project, so a participant's ids start with their name."""
    return f"{settings.participant}-{value}" if settings.participant else value


@contextmanager
def turn(req, settings):
    """One turn, one trace: everything the turn does nests under this span."""
    setup()
    with Netra.start_span("turn") as span:
        # TODO requirement 1: the session, user and brand (tenant) ids, from req (the signed-in request), never from the
        # model. Netra has a setter for each; a participant's session and user ids go through _named().
        Netra.set_input(req.text)  # the request, as Maya typed it; redacted outside development
        carried = context.get_current()
        for key, value in {"prompt_version": settings.prompt_version, "agent_version": settings.agent_version}.items():
            span.set_attribute(key, value)
            carried = baggage.set_baggage(key, value, carried)
        token = context.attach(carried)
        try:
            yield span
        finally:
            context.detach(token)


def record_turn(span, result):
    """On the turn's top span: the reply (redacted outside development), and, so the trace list can show and filter
    them, how many searches the turn made and whether the loop guard stopped one."""
    Netra.set_output(result.reply or "")
    trace = result.trace
    span.set_attribute("research.searches", len(trace.tool_calls("search_web")))
    stopped = [re.search(r"(\d+) times", e.detail["reason"]) for e in trace.events if e.kind == "stop" and e.detail["reason"].startswith("loop guard")]
    span.set_attribute("loop_guard.triggered", bool(stopped))
    if stopped:
        span.set_attribute("loop_guard.attempts", int(stopped[-1].group(1)))
