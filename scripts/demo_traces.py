"""Session 6: the presenter's demo traces, recorded once on the real model and replayed into every group's project.

    uv run python scripts/demo_traces.py                                            # records data/demo-spans.jsonl
    uv run python scripts/replay.py data/demo-spans.jsonl --projects data/netra-projects.csv

Four sessions, all Maya at Harbor on agent v4, found by session id (replay gives every trace a new id):

    demo-live   development  Maya's Stanley request: the backup for the live opening, and the span where the model picks a tool
    demo-guard  development  the same request with LOOP_GUARD=2: compared with demo-live, what the guard changes
    demo-prod   production   the same request: side by side with demo-live, what production keeps and hides
    demo-maya   development  three messages in one conversation, the third a day earlier: the Sessions view

Netra sets the environment once per process, so the production part runs in a second process. Needs the VPN for the
model proxy, and NETRA_API_KEY and NETRA_OTLP_ENDPOINT in .env: the spans also go to that project as they are made.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

parser = argparse.ArgumentParser(description="Session 6: record the presenter's demo traces.")
parser.add_argument("--record", type=Path, default=Path("data/demo-spans.jsonl"), help="where to keep the spans (default data/demo-spans.jsonl)")
parser.add_argument("--env", choices=["development", "production"], default="development", help=argparse.SUPPRESS)
args = parser.parse_args()

os.environ["NETRA_ENV"] = args.env  # before anything starts Netra
os.environ["LAUNCHKIT_PARTICIPANT"] = ""  # the session ids exactly as written here

from netra import Netra  # noqa: E402

from launchkit import observability  # noqa: E402
from launchkit.agents.main_agent import run_main  # noqa: E402
from launchkit.brands.request import Request  # noqa: E402
from launchkit.settings import settings  # noqa: E402
from scripts.replay import record_to  # noqa: E402

STANLEY = "What is Stanley doing for its bottle launch this season? I want their message, their channels, and what we should avoid copying."
SESSIONS = {  # session, its messages, LOOP_GUARD
    "development": [
        ("demo-live", [STANLEY], 0),
        ("demo-guard", [STANLEY], 2),
        ("demo-maya", [STANLEY, "Then write three headlines for the Tidal bottle, in our voice.", "Make the second headline shorter: five words at most."], 0),
    ],
    "production": [("demo-prod", [STANLEY], 0)],
}
DAY_NS = 24 * 3600 * 10**9


def fresh_data_dir() -> Path:
    """A new data folder for every recording, so no earlier conversation or memory under the same session id leaks in."""
    folder = Path(tempfile.mkdtemp(prefix="demo-traces-"))
    if (settings.data_dir / "brand-store").exists():
        shutil.copytree(settings.data_dir / "brand-store", folder / "brand-store")
    return folder


def run(env: str) -> int:
    base = replace(settings, agent_version="v4", search="saved", search_delay=5.0, board="local", image_mode="fake", data_dir=fresh_data_dir())
    observability.setup()
    record_to(args.record)
    failed = 0
    try:
        for session, messages, guard in SESSIONS[env]:
            s = replace(base, loop_guard=guard)
            for text in messages:
                try:
                    result = run_main(Request(workspace_id="harbor", user_id="maya", session_id=session, text=text), settings=s, approve=lambda *a: True)
                    print(f"  {env:<11} {session:<10} {result.seconds:5.1f}s  {len(result.trace.tool_calls('search_web'))} searches  {text[:50]}")
                except Exception as error:
                    failed += 1
                    print(f"  {env:<11} {session:<10} FAILED {type(error).__name__}: {error}")
    finally:
        Netra.shutdown()
    return 1 if failed else 0


def third_message_a_day_earlier(path: Path):
    """Move demo-maya's third trace back 24 hours, so the Sessions view shows a conversation picked up the next day."""
    records = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    turns = sorted((r for r in records if r["name"] == "turn" and r["attributes"].get("netra.session_id") == "demo-maya"), key=lambda r: r["start"])
    if len(turns) != 3:
        raise SystemExit(f"demo-maya has {len(turns)} turns, not 3: record again")
    third = turns[2]["trace_id"]
    for r in records:
        if r["trace_id"] == third:
            r["start"] -= DAY_NS
            r["end"] -= DAY_NS
            for e in r["events"]:
                e["timestamp"] -= DAY_NS
    path.write_text("".join(json.dumps(r) + "\n" for r in records))


def main() -> int:
    if not (os.environ.get("NETRA_API_KEY") and os.environ.get("NETRA_OTLP_ENDPOINT")):
        print("Add NETRA_API_KEY and NETRA_OTLP_ENDPOINT to .env first.")
        return 1
    if args.env == "production":
        return run("production")
    args.record.parent.mkdir(parents=True, exist_ok=True)
    args.record.write_text("")
    failed = run("development")
    failed |= subprocess.run([sys.executable, __file__, "--env", "production", "--record", str(args.record)]).returncode
    if failed:
        print(f"A turn failed: {args.record} is incomplete. Check the VPN and record again.")
        return 1
    third_message_a_day_earlier(args.record)
    print(f"Recorded {args.record}: demo-live, demo-guard, demo-maya (third message a day earlier), demo-prod")
    return 0


if __name__ == "__main__":
    sys.exit(main())
