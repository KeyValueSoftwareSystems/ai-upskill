"""Session 8: `launchkit oncall doctor` and `launchkit oncall setup-alert`.

doctor checks everything the demo depends on, changes nothing, and says what to fix. It is the first thing to run when
something doesn't work. setup-alert creates the Netra alert rule the agent answers, in your own project, once.

Both talk to Netra through its MCP server (the same one the agent uses). Slack contact points can't be created that way (they
hold credentials): create the Slack one in Netra's UI, then setup-alert finds it.
"""

import asyncio
import json
import os
import socket
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from launchkit.check_setup import Check
from launchkit.settings import ROOT

RULE = "LaunchKit image errors"
SERVICE = "launchkit-oncall-demo"
ENVIRONMENT = "production"
REQUIRED_ENV = ("NETRA_API_KEY", "NETRA_OTLP_ENDPOINT", "SLACK_BOT_TOKEN", "SLACK_APP_TOKEN", "ONCALL_CHANNEL", "NETRA_SLACK_BOT_ID", "ONCALL_APPROVERS", "ONCALL_PAGE_USER")
SLACK_SCOPES = ("chat:write", "users:read")  # plus groups:history for a private channel, channels:history for a public one
MCP_TOOLS = ("netra_query_traces", "netra_get_trace_by_id", "netra_query_metrics", "netra_get_alert", "netra_list_alerts", "netra_create_alert", "netra_list_contact_points")


def model_route() -> str | None:
    """How the real model would be reached: "direct" (your OpenAI key, ONCALL_OPENAI_DIRECT=1), "proxy" (KeyValue's LiteLLM), or None."""
    if os.environ.get("ONCALL_OPENAI_DIRECT") == "1" and os.environ.get("OPENAI_API_KEY"):
        return "direct"
    return "proxy" if os.environ.get("LITELLM_API_KEY") and os.environ.get("LITELLM_BASE_URL") else None


def reachable(host: str, port: int, seconds: float = 3) -> bool:
    try:
        socket.create_connection((host, port), seconds).close()
        return True
    except OSError:
        return False


def decode(text: str):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return text


def alert_configs(mcp) -> list[dict]:
    """Every alert in the project with its filters (the list call doesn't carry them)."""
    out = []
    for row in decode(mcp.call("netra_list_alerts", {})):
        config = decode(mcp.call("netra_get_alert", {"alertConfigId": row["alertConfig"]["id"]}))["alertConfig"]
        out.append(config)
    return out


def filters_of(config: dict) -> dict:
    return {f["field"]: f["value"] for f in config.get("filters") or [] if f.get("operator") == "equals"}


def rivals(configs: list[dict]) -> list[dict]:
    """Enabled trace error-rate alerts, not ours, that the demo's traffic also trips: no filter on the service (or on the environment),
    or the same ones. Each would start a second incident for the same failure."""
    out = []
    for config in configs:
        f = filters_of(config)
        if (config.get("enabled") and config.get("resourceType") == "trace" and config.get("metricType") == "Error Rate" and config["name"] != RULE
                and f.get("service", SERVICE) == SERVICE and f.get("environment", ENVIRONMENT) == ENVIRONMENT):
            out.append(config)
    return out


def other_bot_ids() -> list[str]:
    """Bot ids that posted in the on-call channel recently, other than our own bot's: Netra's webhook app is one of them. Empty if Slack can't be read."""
    try:
        from slack_sdk import WebClient

        slack = WebClient(token=os.environ["SLACK_BOT_TOKEN"])
        me = slack.auth_test().get("bot_id")
        recent = slack.conversations_history(channel=os.environ["ONCALL_CHANNEL"], limit=50)["messages"]
        return sorted({m["bot_id"] for m in recent if m.get("bot_id") and m["bot_id"] != me})
    except Exception:
        return []


async def pollers(client) -> int:
    """How many workers are polling the on-call task queue."""
    from temporalio.api.enums.v1 import TaskQueueType
    from temporalio.api.taskqueue.v1 import TaskQueue
    from temporalio.api.workflowservice.v1 import DescribeTaskQueueRequest

    described = await client.workflow_service.describe_task_queue(DescribeTaskQueueRequest(
        namespace=client.namespace, task_queue=TaskQueue(name=os.environ.get("TEMPORAL_TASK_QUEUE", "oncall")), task_queue_type=TaskQueueType.TASK_QUEUE_TYPE_WORKFLOW))
    return len(described.pollers)


async def doctor() -> int:
    from launchkit.oncall.commands import start_tracing
    from launchkit.oncall.netra import Mcp, NetraReads

    c = Check()
    missing = [k for k in REQUIRED_ENV if not os.environ.get(k, "").strip()]
    c.start("Settings in .env")
    if missing:
        c.fail(f"Missing or empty: {', '.join(missing)}. See .env.example. ONCALL_APPROVERS is your Slack user id (without it every Approve click is refused)")
    else:
        c.ok("all present")

    # -- Temporal -------------------------------------------------------------------------------------------------
    address = os.environ.get("TEMPORAL_ADDRESS", "localhost:7233")
    c.start("Temporal server")
    client = None
    host, _, port = address.partition(":")
    if reachable(host, int(port or 7233)):
        try:
            from temporalio.client import Client

            client = await asyncio.wait_for(Client.connect(address), 5)
            c.ok(address)
        except Exception as error:
            c.fail(f"Reached {address} but could not talk to it ({error})")
    else:
        c.fail(f"Nothing at {address}. Start it: temporal server start-dev --db-filename data/temporal.db  (Temporal CLI: macOS brew install temporal; Linux curl -sSf https://temporal.download/cli.sh | sh)")
    if client:
        c.start("Worker polling the task queue")
        workers = await pollers(client)
        c.ok(f"{workers} on '{os.environ.get('TEMPORAL_TASK_QUEUE', 'oncall')}'") if workers else c.fail("No worker. Start it: uv run launchkit oncall worker")

    # -- Slack ----------------------------------------------------------------------------------------------------
    if os.environ.get("SLACK_BOT_TOKEN") and os.environ.get("ONCALL_CHANNEL"):
        from slack_sdk import WebClient
        from slack_sdk.errors import SlackApiError

        slack = WebClient(token=os.environ["SLACK_BOT_TOKEN"])
        c.start("Slack bot token")
        try:
            me = slack.auth_test()
            scopes = {s.strip() for s in me.headers.get("x-oauth-scopes", "").split(",")}
            c.ok(f"bot {me['user']}")
            c.start("Slack scopes")
            need = [s for s in SLACK_SCOPES if s not in scopes] + ([] if scopes & {"groups:history", "channels:history"} else ["groups:history (private channel) or channels:history"])
            c.fail(f"Missing: {', '.join(need)}. Add them under OAuth & Permissions and reinstall the app") if need else c.ok()
            c.start("Slack channel (bot can read it)")
            recent = []
            try:  # conversations.history needs only the history scope the listener already needs (conversations.info would need groups:read too)
                recent = slack.conversations_history(channel=os.environ["ONCALL_CHANNEL"], limit=50)["messages"]
                c.ok()
            except SlackApiError as error:
                c.fail(f"The bot cannot read ONCALL_CHANNEL ({error.response['error']}): wrong channel id, the bot is not invited (/invite @<the bot>), or a history scope is missing")
            c.start("Netra posts via its own Slack app")
            netra_id = os.environ.get("NETRA_SLACK_BOT_ID", "").strip()
            others = sorted({m["bot_id"] for m in recent if m.get("bot_id") and m["bot_id"] != me.get("bot_id")})
            if netra_id and netra_id == me.get("bot_id"):
                c.fail("NETRA_SLACK_BOT_ID is our bot's own id: the listener ignores its own bot, so it would never see an alert. Netra's webhook must belong to a different Slack app than this one: use the bot id of the messages Netra posts")
            elif netra_id and netra_id in others:
                c.ok("seen posting in the channel")
            elif others:
                c.skip(f"NETRA_SLACK_BOT_ID {'is not among' if netra_id else 'is not set; these are'} the bots that posted in the last 50 messages: {', '.join(others)}. Netra's is the one that posts alerts")
            else:
                c.skip("no other bot has posted in the channel yet. Send a test alert from Netra (or run the fault), then run doctor again: it lists the bot ids it sees")
            c.start("Approvers are Slack users")
            bad = []
            for user in [u.strip() for u in os.environ.get("ONCALL_APPROVERS", "").split(",") if u.strip()]:
                try:
                    if slack.users_info(user=user)["user"].get("is_bot"):
                        bad.append(user)
                except SlackApiError:
                    bad.append(user)
            c.fail(f"Not a person in this workspace: {', '.join(bad)}") if bad else (c.ok() if os.environ.get("ONCALL_APPROVERS") else c.fail("ONCALL_APPROVERS is empty"))
        except SlackApiError as error:
            c.fail(f"Slack refused the token ({error.response['error']}). SLACK_BOT_TOKEN is the xoxb- token")
        if os.environ.get("SLACK_APP_TOKEN"):
            c.start("Slack app token (Socket Mode)")
            try:
                WebClient().apps_connections_open(app_token=os.environ["SLACK_APP_TOKEN"])
                c.ok()
            except SlackApiError as error:
                c.fail(f"Slack refused it ({error.response['error']}). SLACK_APP_TOKEN is the xapp- token with connections:write; Socket Mode must be on")

    # -- Netra ----------------------------------------------------------------------------------------------------
    if os.environ.get("NETRA_API_KEY") and os.environ.get("NETRA_OTLP_ENDPOINT"):
        c.start("Netra MCP")
        try:
            mcp = Mcp()
            have = set(mcp.tools())
            gone = [t for t in MCP_TOOLS if t not in have]
            c.fail(f"These tools are missing: {', '.join(gone)}. The org needs the TRACES and CUSTOM_DASHBOARD feature flags") if gone else c.ok(f"{len(have)} tools")
        except Exception as error:
            mcp = None
            c.fail(f"Could not reach it ({error}). Check NETRA_API_KEY and NETRA_OTLP_ENDPOINT")
        if mcp:
            start_tracing("launchkit-oncall-doctor")
            c.start("Error-rate reads (recovery check)")
            minute = (datetime.now(timezone.utc) - timedelta(minutes=2)).replace(second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
            c.ok() if NetraReads().minute(minute) is not None else c.fail("Netra's query-data call returned nothing: the org needs the PUBLIC_ENDPOINTS feature flag, or the key is for a different project")
            c.start(f"Alert rule '{RULE}'")
            try:
                configs = alert_configs(mcp)
                ours = next((x for x in configs if x["name"] == RULE), None)
                if ours is None:
                    c.fail("Not found. Create it: uv run launchkit oncall setup-alert")
                else:
                    f = filters_of(ours)
                    wrong = [] if ours.get("enabled") else ["it is paused"]
                    wrong += [] if f.get("service") == SERVICE and f.get("environment") == ENVIRONMENT else [f"its filters must be service={SERVICE} and environment={ENVIRONMENT}"]
                    c.fail("; ".join(wrong).capitalize() + ". Fix it in the Netra UI, or delete it and run: uv run launchkit oncall setup-alert") if wrong else c.ok(f"every {ours.get('reEvaluationIntervalSeconds')} s")
                others = rivals(configs)
                c.start("No rival alert on the demo traffic")
                c.fail(f"These enabled alerts also match it, so a second incident starts: {', '.join(x['name'] for x in others)}. Pause them in the Netra UI") if others else c.ok()
            except Exception as error:
                c.fail(f"Could not read the alerts ({error})")
            c.start("Poster traffic reaching Netra")
            now = datetime.now(timezone.utc)
            try:
                seen = len(decode(mcp.call("netra_query_traces", {"startTime": (now - timedelta(minutes=3)).strftime("%Y-%m-%dT%H:%M:%S.000Z"), "endTime": now.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "limit": 100,
                                                                   "filters": [{"field": "service", "operator": "equals", "type": "string", "value": SERVICE}]}))["data"])
                c.ok(f"{seen}{'+' if seen == 100 else ''} traces in the last 3 minutes") if seen >= 10 else c.skip(f"{seen} traces: not running. Start it: uv run python scripts/oncall_traffic.py --minutes 30")
            except Exception as error:
                c.skip(f"could not check ({error})")

    # -- the model and the state of the demo ----------------------------------------------------------------------
    c.start("Model route")
    route = model_route()
    if route == "direct":
        try:
            from openai import OpenAI

            OpenAI(timeout=20, max_retries=0).chat.completions.create(model=os.environ.get("ONCALL_MODEL", "gpt-4.1"), messages=[{"role": "user", "content": "ok"}], max_tokens=1)
            c.ok(f"{os.environ.get('ONCALL_MODEL', 'gpt-4.1')} with your OPENAI_API_KEY, not the proxy (ONCALL_OPENAI_DIRECT=1); a 1-token test call worked")
        except Exception as error:
            c.fail(f"The OpenAI call failed ({str(error)[:120]}). Check OPENAI_API_KEY, and that the key can use {os.environ.get('ONCALL_MODEL', 'gpt-4.1')}")
    elif route == "proxy":
        base = urlsplit(os.environ["LITELLM_BASE_URL"])
        if reachable(base.hostname, base.port or (443 if base.scheme == "https" else 80)):
            c.ok(f"{os.environ.get('ONCALL_MODEL', 'gpt-4.1')} through the LiteLLM proxy")
        else:
            c.skip("the proxy is not reachable (VPN?): connect, or test with your own key (OPENAI_API_KEY and ONCALL_OPENAI_DIRECT=1), or use ONCALL_MODEL=scripted")
    else:
        c.skip("no model route: set LITELLM_API_KEY and LITELLM_BASE_URL (the demo), or OPENAI_API_KEY and ONCALL_OPENAI_DIRECT=1 (testing), or use ONCALL_MODEL=scripted")
    from launchkit import runtime_flags

    flags = runtime_flags.read()
    c.start("Faults and provider right now")
    c.ok(f"image_provider={flags.get('image_provider', 'gpu')}, fault={json.dumps(flags.get('fault')) if flags.get('fault') else 'off'}, {len(flags.get('changes', []))} change(s)")

    print()
    print("Everything the demo needs is in place." if not c.failed else "Fix the items marked FAIL and run `uv run launchkit oncall doctor` again.")
    return 1 if c.failed else 0


def setup_alert(args, mcp=None) -> int:
    """Create the alert rule the agent answers: error rate of the demo's traces, critical above 20 % for 2 minutes, warning
    above 10 %, checked every 60 seconds, to your Slack contact point. Safe to run twice: an existing rule is left alone."""
    from launchkit.oncall.netra import Mcp

    mcp = mcp or Mcp()
    configs = alert_configs(mcp)
    if any(x["name"] == args.name for x in configs):
        existing = next(x for x in configs if x["name"] == args.name)
        print(f"'{args.name}' already exists (id {existing['id']}, {'enabled' if existing.get('enabled') else 'PAUSED'}). Nothing changed.")
        return 0
    points = decode(mcp.call("netra_list_contact_points", {}))
    slack = [p for p in points if p["type"] == "slack" and (not args.contact_point or p["name"] == args.contact_point)]
    if len(slack) != 1:
        names = ", ".join(f"{p['name']} ({p['type']})" for p in points) or "none"
        print(f"I need exactly one Slack contact point to send alerts to; found {len(slack)} matching. Contact points in this project: {names}.\n"
              "Slack contact points hold credentials, so they are created in the Netra UI only (a Slack contact point: paste an Incoming Webhook URL from a separate Slack app, not this one, for your on-call channel).\n"
              "Then run this again, with --contact-point NAME if there is more than one.")
        return 1
    metric = next(m for m in decode(mcp.call("netra_list_alert_metrics", {})) if m["metric_type"] == "Error Rate")
    rule = lambda severity, threshold: {"comparisonType": "is_above", "thresholdValue": threshold, "duration": 2, "durationUnit": "MINUTE", "type": "NUMBER", "severity": severity}  # noqa: E731
    created = decode(mcp.call("netra_create_alert", {
        "name": args.name, "description": f"Session 8 on-call demo: failed poster traces from {SERVICE} in {ENVIRONMENT}. Checked every {args.interval} s.",
        "alertType": "observability", "resourceType": "trace", "metricId": metric["id"], "metricAggregationMethod": "Percentage",
        "reEvaluationIntervalSeconds": args.interval, "alertRules": [rule("CRITICAL", args.critical), rule("WARNING", args.warning)], "contactPoints": [slack[0]["id"]],
        "filters": [{"kind": "field", "field": "service", "operator": "equals", "value": SERVICE}, {"kind": "field", "field": "environment", "operator": "equals", "value": ENVIRONMENT}]}))
    print(f"Created '{created['name']}' (id {created['id']}): critical above {args.critical:g} % and warning above {args.warning:g} % for 2 minutes, checked every {args.interval} s, to Slack contact point '{slack[0]['name']}'.")
    others = rivals(configs)
    if others:
        print(f"Heads up: these enabled alerts also match the demo's traffic and would start a second incident: {', '.join(x['name'] for x in others)}. Pause them in the Netra UI.")
    print("Netra posts to Slack through its own app. Put that app's bot id in NETRA_SLACK_BOT_ID (shown on its first message), then run: uv run launchkit oncall doctor")
    return 0
