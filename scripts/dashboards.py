"""Session 6: the step-1 dashboard in a group's Netra project, through the project's Netra MCP server.

    uv run python scripts/dashboards.py            # into the project whose key is in .env: the topic lead, once
    uv run python scripts/dashboards.py --check    # says whether it is there, changes nothing
    uv run python scripts/dashboards.py --projects data/netra-projects.csv   # several projects at once

Makes the dashboard "Harbor since the release (Session 6)" and its six widgets, with their groupings. Netra's MCP
server does not keep a widget's data filters, so the filters, environment = production first, are added in the UI by
the topic lead: each widget's description lists them, and so does the facilitator guide. A project that already has
the dashboard is left alone, so running this again is safe.

--projects is the same git-ignored `name,api_key` CSV replay.py reads; without it, the key in .env. The MCP address is
on the endpoint's host.
"""

import argparse
import csv
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
DASHBOARD = "Harbor since the release (Session 6)"
PRODUCTION = "environment = production"
RESEARCH = "metadata netra.agent.name = research, metadata netra.span.type = AGENT"
WIDGETS = [  # name, scope, chart, measure, aggregation, group by, the filters the lead adds in the UI
    ("Harbor: searches per request, v3", "Traces", "Vertical Bar", "Request Count", "Total Count", "metadata['research.searches']", "metadata netra.tenant_id = harbor, metadata agent_version = v3"),
    ("Harbor: searches per request, v4", "Traces", "Vertical Bar", "Request Count", "Total Count", "metadata['research.searches']", "metadata netra.tenant_id = harbor, metadata agent_version = v4"),
    ("Research latency by brand", "Spans", "Vertical Bar", "Latency", "Average", "tenant_id", RESEARCH),
    ("Harbor research latency, v3 vs v4", "Spans", "Vertical Bar", "Latency", "Average", "metadata['agent_version']", f"metadata netra.tenant_id = harbor, {RESEARCH}"),
    ("Harbor research latency over time", "Spans", "Line Time Series", "Latency", "Average", None, f"metadata netra.tenant_id = harbor, {RESEARCH}"),
    ("Turn latency by brand", "Traces", "Vertical Bar", "Latency", "Average", "tenant_id", "none besides the environment"),
]


class Mcp:
    def __init__(self, url: str, key: str):
        self.url, self.client = url, httpx.Client(timeout=60)
        self.headers = {"x-api-key": key, "Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
        r = self.client.post(url, headers=self.headers, json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "launchkit-dashboards", "version": "1"}}})
        r.raise_for_status()
        if r.headers.get("mcp-session-id"):
            self.headers["mcp-session-id"] = r.headers["mcp-session-id"]
        self.client.post(url, headers=self.headers, json={"jsonrpc": "2.0", "method": "notifications/initialized"})

    def call(self, tool: str, arguments: dict):
        r = self.client.post(self.url, headers=self.headers, json={"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": tool, "arguments": arguments}})
        r.raise_for_status()
        lines = [line[5:].strip() for line in r.text.splitlines() if line.startswith("data:")]
        reply = json.loads(lines[-1]) if lines else r.json()
        result = reply.get("result") or {}
        text = "".join(part.get("text", "") for part in result.get("content", []))
        if result.get("isError") or "error" in reply:
            raise RuntimeError(f"{tool}: {text or reply.get('error')}")
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text


def listed(value) -> list:
    return value if isinstance(value, list) else (value.get("data") or value.get("items") or []) if isinstance(value, dict) else []


def build(mcp: Mcp, suffix: str = "") -> str:
    if any(d.get("name") == DASHBOARD + suffix for d in listed(mcp.call("netra_list_dashboards", {}))):
        return "already there, left alone"
    existing = {w.get("name"): w.get("id") for w in listed(mcp.call("netra_list_widgets", {}))}
    dashboard = mcp.call("netra_create_dashboard", {"name": DASHBOARD + suffix, "description": "Hands-on step 1: Harbor against Ember and Alder, before and after agent v4. Production only."})
    for n, (name, scope, chart, measure, aggregation, dimension, filters) in enumerate(WIDGETS):
        name += suffix
        widget_id = existing.get(name)
        if not widget_id:
            spec = {"name": name, "scope": scope, "chartType": chart, "metrics": {"measure": measure, "aggregation": aggregation},
                    "description": f"UI filters: {PRODUCTION}; {filters}", **({"dimension": {"field": dimension}} if dimension else {})}
            widget_id = mcp.call("netra_create_widget", spec)["id"]
        mcp.call("netra_place_widget", {"dashboardId": dashboard["id"], "widgetId": widget_id, "x": 6 * (n % 2), "y": 8 * (n // 2), "x_size": 6, "y_size": 8})
    return f"made, {len(WIDGETS)} widgets: the lead adds the filters"


def check(mcp: Mcp) -> str:
    dashboards = [d for d in listed(mcp.call("netra_list_dashboards", {})) if d.get("name") == DASHBOARD]
    return "dashboard there" if dashboards else "no dashboard yet"


def main() -> int:
    parser = argparse.ArgumentParser(description="Session 6: the step-1 dashboard in every group's Netra project.")
    parser.add_argument("--projects", type=Path, help="CSV of name,api_key: one line per group's project (default: the key in .env)")
    parser.add_argument("--check", action="store_true", help="only say whether each project has the dashboard")
    parser.add_argument("--suffix", default="", help=argparse.SUPPRESS)  # a trial run next to the real dashboard
    args = parser.parse_args()
    endpoint = os.environ.get("NETRA_OTLP_ENDPOINT", "")
    if not endpoint:
        print("NETRA_OTLP_ENDPOINT is not in .env.")
        return 1
    url = f"https://{urlsplit(endpoint).netloc}/mcp"
    if args.projects:
        with args.projects.open() as f:
            projects = [(row[0].strip(), row[1].strip()) for row in csv.reader(f) if len(row) >= 2 and not row[0].startswith("#")]
    else:
        key = os.environ.get("NETRA_API_KEY", "")
        if not key:
            print("NETRA_API_KEY is not in .env.")
            return 1
        projects = [(f"the project in .env (key ending {key[-4:]})", key)]
    failed = 0
    for name, key in projects:
        try:
            mcp = Mcp(url, key)
            print(f"  {name}: {check(mcp) if args.check else build(mcp, args.suffix)}")
        except Exception as error:  # one bad key must not stop the other groups
            failed += 1
            print(f"  {name}: FAILED ({type(error).__name__}: {str(error)[:160]})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
