"""Session 6: send recorded traces to a Netra project, as if LaunchKit had just made them. No model calls, no proxy cost.

    uv run python scripts/replay.py --session                     # before a session: all three recordings, into the project in .env
    uv run python scripts/replay.py data/traffic-spans.jsonl      # one recording
    uv run python scripts/replay.py --session --projects data/netra-projects.csv   # into several projects at once

--session sends the three recordings on the -solutions branch (docs/session-6/recordings/): half an hour of production
traffic with the v4 release halfway (traffic.py --record), the presenter's demo traces (demo_traces.py) and part 4's
three tickets (seeded_failures.py --record). The topic lead runs it 30 to 60 minutes before each session.

The recording holds every span exactly as Netra received it, already redacted. A replay gives every trace and span new
ids, so the same recording can go to the same project twice, and moves the times so the recording ends now (or
--ends-ago minutes ago), keeping every gap and duration. Each group's project then has the same hour of Harbor, Ember
and Alder, with the release halfway through.

Without --projects it sends to the project whose NETRA_API_KEY is in .env. --projects is a CSV with one line per
group, `name,api_key`, kept out of git under data/. Every project is on the endpoint in .env (NETRA_OTLP_ENDPOINT).
Never commit the keys.
"""

import argparse
import csv
import json
import os
import random
import sys
import threading
import time
from pathlib import Path

from dotenv import load_dotenv
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import Event, ReadableSpan
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.sdk.util.instrumentation import InstrumentationScope
from opentelemetry.trace import SpanContext, SpanKind, Status, StatusCode, TraceFlags

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
BATCH = 200
SESSION = [ROOT / "docs/session-6/recordings" / name for name in ("traffic-spans.jsonl", "demo-spans.jsonl", "seeded-spans.jsonl")]


def as_record(span: ReadableSpan) -> dict:
    """One span as a line of the recording."""
    return {
        "name": span.name,
        "trace_id": span.context.trace_id,
        "span_id": span.context.span_id,
        "parent_id": span.parent.span_id if span.parent else None,
        "kind": span.kind.name,
        "start": span.start_time,
        "end": span.end_time,
        "attributes": dict(span.attributes or {}),
        "events": [{"name": e.name, "timestamp": e.timestamp, "attributes": dict(e.attributes or {})} for e in span.events],
        "status": [span.status.status_code.name, span.status.description],
        "resource": dict(span.resource.attributes),
        "scope": [span.instrumentation_scope.name, span.instrumentation_scope.version] if span.instrumentation_scope else ["launchkit", None],
    }


class Recorder(SpanExporter):
    """Writes every span it is given to a file, one JSON line each, as this script reads them."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.file, self.lock = path.open("a"), threading.Lock()

    def export(self, spans):
        with self.lock:
            self.file.writelines(json.dumps(as_record(span)) + "\n" for span in spans)
            self.file.flush()
        return SpanExportResult.SUCCESS


def record_to(path: Path):
    """Keep every span the process sends from now on, as Netra receives it (after redaction)."""
    from opentelemetry import trace as otel

    from launchkit import observability

    observability._before_export(otel.get_tracer_provider(), SimpleSpanProcessor(Recorder(path)))
    print(f"Recording every span to {path}")


def as_spans(records: list[dict], ends_at_ns: int) -> list[ReadableSpan]:
    """The recording as fresh spans: new ids, the same shape, times moved so the last span ends at ends_at_ns."""
    shift = ends_at_ns - max(r["end"] for r in records)
    traces, spans = {}, {}
    trace_id = lambda old: traces.setdefault(old, random.getrandbits(128))
    span_id = lambda old: spans.setdefault(old, random.getrandbits(64))
    flags = TraceFlags(TraceFlags.SAMPLED)
    out = []
    for r in records:
        tid = trace_id(r["trace_id"])
        out.append(ReadableSpan(
            name=r["name"],
            context=SpanContext(tid, span_id(r["span_id"]), is_remote=False, trace_flags=flags),
            parent=SpanContext(tid, span_id(r["parent_id"]), is_remote=False, trace_flags=flags) if r["parent_id"] else None,
            resource=Resource(r["resource"]),
            attributes={k: tuple(v) if isinstance(v, list) else v for k, v in r["attributes"].items()},
            events=[Event(e["name"], e["attributes"], e["timestamp"] + shift) for e in r["events"]],
            kind=SpanKind[r["kind"]],
            status=Status(StatusCode[r["status"][0]], r["status"][1]),
            start_time=r["start"] + shift,
            end_time=r["end"] + shift,
            instrumentation_scope=InstrumentationScope(*r["scope"]),
        ))
    return out


def send(spans: list[ReadableSpan], endpoint: str, key: str) -> bool:
    url = endpoint.rstrip("/") + ("" if endpoint.endswith("/v1/traces") else "/v1/traces")
    exporter = OTLPSpanExporter(endpoint=url, headers={"x-api-key": key}, timeout=60)
    try:
        return all(exporter.export(spans[i:i + BATCH]) == SpanExportResult.SUCCESS for i in range(0, len(spans), BATCH))
    finally:
        exporter.shutdown()


def main() -> int:
    parser = argparse.ArgumentParser(description="Session 6: replay recorded production traffic into Netra projects.")
    parser.add_argument("recording", type=Path, nargs="*", help="recordings to send (or --session)")
    parser.add_argument("--session", action="store_true", help="the three recordings a session needs, from docs/session-6/recordings/")
    parser.add_argument("--projects", type=Path, help="CSV of name,api_key: one line per group's project")
    parser.add_argument("--ends-ago", type=float, default=0, help="minutes before now that the replayed traffic ends (default 0)")
    args = parser.parse_args()

    paths = SESSION if args.session else args.recording
    missing = [p for p in paths if not p.exists()]
    if not paths or missing:
        print(f"Nothing to send: {', '.join(map(str, missing)) or 'name a recording, or --session'}."
              + (" The session's recordings are on the session-06-observability-solutions branch." if args.session else ""))
        return 1
    endpoint = os.environ.get("NETRA_OTLP_ENDPOINT", "")
    if not endpoint:
        print("NETRA_OTLP_ENDPOINT is not in .env.")
        return 1
    if args.projects:
        with args.projects.open() as f:
            projects = [(row[0].strip(), row[1].strip()) for row in csv.reader(f) if len(row) >= 2 and not row[0].startswith("#")]
    else:
        key = os.environ.get("NETRA_API_KEY", "")
        projects = [(f"the project in .env (key ending {key[-4:]})" if len(key) > 8 else "the project in .env", key)]

    failed = 0
    for path in paths:
        records = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        if not records:
            print(f"{path.name}: empty, skipped")
            continue
        traces = len({r["trace_id"] for r in records})
        minutes = (max(r["end"] for r in records) - min(r["start"] for r in records)) / 60e9
        print(f"{path.name}: {len(records)} spans, {traces} traces, {minutes:.0f} minutes, ending {args.ends_ago:g} minutes ago")
        for name, key in projects:
            ok = bool(key) and send(as_spans(records, time.time_ns() - int(args.ends_ago * 60e9)), endpoint, key)
            failed += not ok
            print(f"  {name}: {'sent' if ok else 'FAILED (check the key, and that the project is on ' + endpoint + ')'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
