"""Session 6: production traffic for the dashboards. Real model, saved pages, five seconds a search, NETRA_ENV=production.

    uv run python scripts/traffic.py                        # an hour of traffic across Harbor, Ember and Alder; the v4 release halfway
    uv run python scripts/traffic.py --minutes 20 --release-at 0.4
    uv run python scripts/traffic.py --harbor-v4-live 12    # now: 12 of Harbor's v4 turns, for fresh traces
    uv run python scripts/traffic.py --minutes 30 --record data/traffic-spans.jsonl   # and keep every span, for replay.py

Harbor's team is researching competitors for the Tidal launch, so Harbor's traffic is competitor questions. Ember and
Alder ask competitor questions too, and some ordinary jobs. A few turns fail the way production does, a model call
that times out. Every brand moves from v3 to v4 at the release; only Harbor's research breaks.

Needs NETRA_API_KEY and NETRA_OTLP_ENDPOINT in .env, and the VPN for the model proxy. --console sends nothing: spans go
to the console, for a dry run with a scripted model (--model fake:retry).

--record keeps every span as it is sent, already redacted, so scripts/replay.py can send the same traffic to every
group's project without calling the model again.
"""

import argparse
import os
import random
import sys
import threading
import time
import uuid
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ["NETRA_ENV"] = "production"  # before anything starts Netra
os.environ["LAUNCHKIT_PARTICIPANT"] = ""  # production users, not a participant's

from netra import Netra  # noqa: E402

from launchkit import observability  # noqa: E402
from launchkit.agents.main_agent import run_main  # noqa: E402
from launchkit.brands.request import Request  # noqa: E402
from launchkit.settings import settings  # noqa: E402
from scripts.replay import record_to  # noqa: E402

ASK = "What is {name} doing for its {what} this season? I want their message, channels and what to avoid copying."
BRANDS = {
    "harbor": {
        "weight": 4,
        "users": ["maya", "sam", "tomas", "dana", "rhea"],
        "research": [("Owala", "bottle launch"), ("Stanley", "bottle launch"), ("Yeti", "bottle launch"), ("Hydro Flask", "bottle launch"), ("Klean Kanteen", "bottle launch"), ("Brook", "bottle launch")],
        "jobs": [],
    },
    "ember": {
        "weight": 3,
        "users": ["jonas", "priya", "li"],
        "research": [("Kiln Roasters", "autumn blend launch"), ("Northbank Coffee", "cold brew launch")],
        "jobs": ["Write three headlines for our autumn blend, in our voice.", "Which claims are we never allowed to make?"],
    },
    "alder": {
        "weight": 3,
        "users": ["dana", "owen", "ana"],
        "research": [("Campfire Iron", "skillet launch"), ("Ridgeline Cookware", "spring range launch")],
        "jobs": ["Write a tagline for the Ridge Skillet's spring range.", "What is the warranty on the Ridge Skillet?"],
    },
}
ERROR_RATE = 0.03


def one_turn(workspace: str, version: str, model: str | None, rng: random.Random) -> str:
    brand = BRANDS[workspace]
    if brand["jobs"] and rng.random() < 0.3:
        text = rng.choice(brand["jobs"])
    else:
        name, what = rng.choice(brand["research"])
        text = ASK.format(name=name, what=what)
    fails = rng.random() < ERROR_RATE
    s = replace(settings, agent_version=version, search="saved", search_delay=5.0, board="local", image_mode="fake", loop_guard=0,
                **({"model": model} if model else {}), **({"timeout": 1} if fails else {}))
    request = Request(workspace_id=workspace, user_id=rng.choice(brand["users"]), session_id=uuid.uuid4().hex[:8], text=text)
    started = time.monotonic()
    try:
        result = run_main(request, settings=s, approve=lambda *a: True)
        status = f"{len(result.trace.tool_calls('search_web'))} searches"
    except Exception as error:  # a failed turn is part of normal traffic: its trace shows the error
        status = f"error: {type(error).__name__}"
    return f"{time.strftime('%H:%M:%S')}  {workspace:<6} {request.user_id:<6} {version}  {time.monotonic() - started:5.1f}s  {status}"


def worker(deadline: float, release: float, model: str | None, harbor_only: bool, seed: int, left: list | None):
    rng = random.Random(seed)
    while time.monotonic() < deadline:
        if left is not None:
            try:
                left.pop()
            except IndexError:  # every live turn has been taken
                return
        workspace = "harbor" if harbor_only else rng.choices(list(BRANDS), weights=[b["weight"] for b in BRANDS.values()])[0]
        version = "v4" if harbor_only or time.monotonic() >= release else "v3"
        print(one_turn(workspace, version, model, rng), flush=True)
        if left is None:
            time.sleep(rng.uniform(2, 12))


def main() -> int:
    parser = argparse.ArgumentParser(description="Session 6: production traffic for the dashboards.")
    parser.add_argument("--minutes", type=float, default=60, help="how long to send traffic (default 60)")
    parser.add_argument("--release-at", type=float, default=0.5, help="when v4 ships, as a fraction of --minutes (default 0.5)")
    parser.add_argument("--workers", type=int, default=3, help="turns running at the same time (default 3)")
    parser.add_argument("--harbor-v4-live", type=int, metavar="N", help="send N of Harbor's v4 turns now, then stop")
    parser.add_argument("--model", help="a scripted model for a dry run, such as fake:retry")
    parser.add_argument("--console", action="store_true", help="send nothing to Netra: spans go to the console")
    parser.add_argument("--record", type=Path, metavar="FILE", help="also keep every span in FILE, for scripts/replay.py")
    args = parser.parse_args()

    if args.console:
        os.environ.pop("NETRA_OTLP_ENDPOINT", None)
    elif not (os.environ.get("NETRA_API_KEY") and os.environ.get("NETRA_OTLP_ENDPOINT")):
        print("Add NETRA_API_KEY and NETRA_OTLP_ENDPOINT to .env first (or pass --console for a dry run).")
        return 1
    observability.setup(console=args.console)
    if args.record:
        record_to(args.record)

    start = time.monotonic()
    if args.harbor_v4_live:
        left = [True] * args.harbor_v4_live
        deadline, release = start + 3600, start
        print(f"Harbor v4, {args.harbor_v4_live} turns now, {args.workers} at a time")
    else:
        left = None
        deadline, release = start + args.minutes * 60, start + args.minutes * 60 * args.release_at
        print(f"{args.minutes:g} minutes of traffic, {args.workers} at a time; v4 ships after {args.minutes * args.release_at:g} minutes")
    threads = [threading.Thread(target=worker, args=(deadline, release, args.model, bool(args.harbor_v4_live), n, left)) for n in range(args.workers)]
    try:
        for thread in threads:
            thread.start()
            time.sleep(1)
        for thread in threads:
            thread.join()
    finally:
        Netra.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
