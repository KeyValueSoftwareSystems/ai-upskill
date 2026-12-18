"""Session 8: reading Netra, for the agent (its MCP server) and for the recovery check (per-minute error rate and count)."""

import json
import os
import time
from datetime import datetime, timedelta, timezone

import httpx

from launchkit.check_setup import netra_mcp_url
from launchkit.oncall.tracing import traced

ISO = "%Y-%m-%dT%H:%M:%S.000Z"


class Mcp:
    """A raw JSON-RPC client for Netra's MCP server, lifted from scripts/dashboards.py. Stateless: no session to keep."""

    def __init__(self, url: str | None = None, key: str | None = None):
        # The MCP server lives on the telemetry endpoint's host (api.getnetra.ai, api.demo.getnetra.ai, ...).
        self.url = url or os.environ.get("NETRA_MCP_URL") or netra_mcp_url(os.environ["NETRA_OTLP_ENDPOINT"])
        self.client = httpx.Client(timeout=30)
        self.headers = {"x-api-key": key or os.environ["NETRA_API_KEY"], "Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
        r = self.post({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "launchkit-oncall", "version": "1"}}})
        if r.headers.get("mcp-session-id"):
            self.headers["mcp-session-id"] = r.headers["mcp-session-id"]
        self.post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def post(self, body: dict):
        """Some POST /mcp calls return HTTP 400 for no known reason (Netra's known-issues log). Try again."""
        for attempt in range(3):
            r = self.client.post(self.url, headers=self.headers, json=body)
            if r.status_code != 400 or attempt == 2:
                r.raise_for_status()
                return r
            time.sleep(1)

    def call(self, tool: str, arguments: dict):
        with traced(f"netra.mcp.{tool}", **{"netra.tool": tool, "netra.arguments": json.dumps(arguments)[:500]}):
            return self._call(tool, arguments)

    def _call(self, tool: str, arguments: dict):
        r = self.post({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": tool, "arguments": arguments}})
        lines = [line[5:].strip() for line in r.text.splitlines() if line.startswith("data:")]
        reply = json.loads(lines[-1]) if lines else r.json()
        result = reply.get("result") or {}
        text = "".join(part.get("text", "") for part in result.get("content", []))
        if result.get("isError") or "error" in reply:
            raise RuntimeError(f"{tool}: {text or reply.get('error')}")
        return text

    def tools(self) -> list[str]:
        r = self.post({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
        lines = [line[5:].strip() for line in r.text.splitlines() if line.startswith("data:")]
        return [t["name"] for t in (json.loads(lines[-1]) if lines else r.json())["result"]["tools"]]


class NetraReads:
    """One minute's error rate (percent) and request count for the demo's service and environment, from Netra's
    dashboard query. Empty minutes read 0 % errors, so the count is read too: the caller treats a quiet minute as failed."""

    def __init__(self, service: str = "launchkit-oncall-demo", environment: str = "production"):
        self.service, self.environment = service, environment

    def query(self, measure, aggregation, start: str, end: str):
        from netra import Netra
        from netra.dashboard.models import ChartType, Filter, FilterConfig, FilterField, GroupBy, Metrics, Operator, Scope, Type

        filters = [Filter(field=FilterField.SERVICE, operator=Operator.EQUALS, type=Type.STRING, value=self.service),
                   Filter(field=FilterField.ENVIRONMENT, operator=Operator.EQUALS, type=Type.STRING, value=self.environment)]
        return Netra.dashboard.query_data(scope=Scope.TRACES, chart_type=ChartType.LINE_TIME_SERIES, metrics=Metrics(measure=measure, aggregation=aggregation),
                                          filter=FilterConfig(start_time=start, end_time=end, group_by=GroupBy.MINUTE, filters=filters))

    def minute(self, start_iso: str) -> dict | None:
        """The completed minute starting at start_iso (UTC, ISO 8601): {"rate": percent, "count": requests}, or None if Netra could not answer."""
        from netra.dashboard.models import Aggregation, Measure

        begin = datetime.fromisoformat(start_iso.replace("Z", "+00:00")).astimezone(timezone.utc)
        start, end = begin.strftime(ISO), (begin + timedelta(minutes=1)).strftime(ISO)
        rate = self.query(Measure.ERROR_RATE, Aggregation.PERCENTAGE, start, end)
        count = self.query(Measure.REQUEST_COUNT, Aggregation.TOTAL_COUNT, start, end)
        # Real reply (checked 18 Dec): {"success": true, "data": {"timeRange": ..., "data": [{"date": "...T10:41:00Z", "value": 41.38}, ...]}}.
        # A one-minute window comes back as two buckets, the end minute filled with 0, so take only this minute's bucket.
        minute = begin.strftime("%Y-%m-%dT%H:%M:00Z")
        rate, count = self.bucket(rate, minute), self.bucket(count, minute)
        if rate is None or count is None:
            return None
        return {"rate": float(rate), "count": int(count)}

    @staticmethod
    def bucket(reply, minute: str):
        if not isinstance(reply, dict) or reply.get("success") is False:
            return None
        series = reply.get("data", {})
        series = series.get("data", []) if isinstance(series, dict) else series
        return next((point["value"] for point in series if point.get("date") == minute), None)
