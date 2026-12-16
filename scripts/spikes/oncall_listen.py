"""Spike, throwaway: the on-call listener's first job. Prints every message in the on-call channel, saves its raw JSON,
and says what the agent would do with a Netra alert.

    uv run --with slack_bolt python scripts/spikes/oncall_listen.py

Needs SLACK_BOT_TOKEN (xoxb-), SLACK_APP_TOKEN (xapp-, connections:write) and ONCALL_CHANNEL (the channel id) in .env.
The bot must be in the channel, and Netra must post through its own Slack app, not this one: Bolt ignores its own bot.
"""

import json
import os
import re
import time
from pathlib import Path

from dotenv import load_dotenv
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

load_dotenv()
CHANNEL = os.environ["ONCALL_CHANNEL"]
OUT = Path(__file__).resolve().parents[2] / "fixtures" / "oncall"
HEADER = re.compile(r"^\S+\s+(?P<transition>[^:]+):\s+(?P<name>.+)$")  # "🔴 Critical: LaunchKit image errors"

app = App(token=os.environ["SLACK_BOT_TOKEN"])


def header(event: dict) -> str:
    """Netra puts everything in attachments[].blocks, with no top-level text."""
    for attachment in event.get("attachments", []):
        for block in attachment.get("blocks", []):
            if block.get("type") == "header":
                return block["text"]["text"]
        if attachment.get("fallback"):
            return attachment["fallback"]
    return event.get("text", "")


@app.event("message")
def on_message(event):
    if event.get("channel") != CHANNEL:
        return
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"slack_event_{event.get('ts', time.time())}.json"
    path.write_text(json.dumps(event, indent=2, ensure_ascii=False), encoding="utf-8")
    title = header(event).strip()
    print(f"\n{time.strftime('%H:%M:%S')}  bot_id={event.get('bot_id')}  app_id={event.get('app_id')}  subtype={event.get('subtype')}")
    print(f"   saved   {path.relative_to(OUT.parents[1])}")
    print(f"   header  {title!r}")
    match = HEADER.match(title)
    if not match:
        print("   -> not a Netra alert header: ignored")
        return
    transition = match["transition"].lower()
    level = "resolved" if "resolved" in transition else "critical" if "critical" in transition else "warning" if "warning" in transition else "unknown"
    action = "would start or join an incident" if level in ("critical", "warning") else "would note it on the open incident"
    print(f"   -> {match['transition']!r} on {match['name']!r}, level {level}: {action}")


if __name__ == "__main__":
    me = app.client.auth_test()
    print(f"Listening as {me['user']} (bot_id {me.get('bot_id')}) on channel {CHANNEL}. Post anything there to test.")
    SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"]).start()
