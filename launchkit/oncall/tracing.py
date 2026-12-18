"""Session 8: the on-call agent's own spans, for Netra.

The Temporal interceptor (see commands.connect) already makes a span for every workflow run and activity, one trace per
incident from the listener's start to the worker's last activity. These add what happens inside an activity: each Netra MCP
call, each file the agent reads, each Slack post, the one flag write. Plain OpenTelemetry, so they cost nothing and do
nothing when Netra is not running (the checks, the status command).
"""

import functools
from contextlib import contextmanager

from opentelemetry import trace as otel


@contextmanager
def traced(name: str, **attributes):
    with otel.get_tracer("launchkit.oncall").start_as_current_span(name, attributes={k: v for k, v in attributes.items() if v is not None}) as span:
        yield span


def spanned(name: str):
    """A function's calls as spans named `name`, with its first argument (the path, the pattern) on the span."""
    def wrap(fn):
        @functools.wraps(fn)
        def inner(first, *args, **kwargs):
            with traced(name, argument=str(first)[:200]):
                return fn(first, *args, **kwargs)
        return inner
    return wrap


def tag(inp, **extra):
    """Which incident this activity's span belongs to, so Netra can show the whole incident as one session."""
    otel.get_current_span().set_attributes({"oncall.incident": inp.incident_id, "oncall.short_id": inp.short_id, "oncall.alert": inp.alert.alert_name,
                                            "netra.session_id": inp.short_id or inp.incident_id, **extra})
