"""Session 8: the "production" LaunchKit the on-call agent watches. Poster requests, about 20 or more a minute.

    uv run python scripts/oncall_traffic.py --minutes 30      # healthy until `launchkit fault image` turns the fault on
    uv run python scripts/oncall_traffic.py --console         # dry run: nothing sent to Netra

Each turn is a real run_main poster turn with the scripted model fake:good and fake images, so the harness draws the
picture outside Agno. A failed picture raises out of run_main, and the root `turn` span gets an exception event: what
Netra counts as an error. The fault lives in data/runtime/flags.json (launchkit/runtime_flags.py), so it is switched on
and off from another terminal, and the on-call agent's fix reaches this process the same way. Spans go to Netra as
service launchkit-oncall-demo, environment production: the alert rule filters on both.
"""

import argparse
import os
import random
import sys
import tempfile
import threading
import time
import uuid
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()
os.environ["NETRA_ENV"] = "production"  # before anything starts Netra
os.environ["LAUNCHKIT_SERVICE"] = "launchkit-oncall-demo"
os.environ["LAUNCHKIT_PARTICIPANT"] = ""

from netra import Netra  # noqa: E402

from launchkit import observability  # noqa: E402
from launchkit.adapters.gpu_images import image_provider  # noqa: E402
from launchkit.agents.main_agent import run_main  # noqa: E402
from launchkit.brands.request import Request  # noqa: E402
from launchkit.settings import settings  # noqa: E402

ASKS = {
    "harbor": "Make a poster for the Tidal bottle launch",
    "ember": "Make a poster for our autumn blend",
    "alder": "Make a poster for the Ridge Skillet spring range",
}


def one_turn(brand: str, data_dir: Path) -> str:
    s = replace(settings, model="fake:good", image_mode="fake", board="local", search="saved", loop_guard=0, data_dir=data_dir)
    request = Request(workspace_id=brand, user_id="traffic", session_id=uuid.uuid4().hex[:8], text=ASKS[brand])
    try:
        run_main(request, settings=s, approve=lambda *a: True)
        outcome = "ok"
    except Exception as error:  # the failure is the point: its trace carries the exception
        outcome = f"FAILED {type(error).__name__}: {error}"
    return f"{time.strftime('%H:%M:%S')}  {image_provider():<11} {brand:<6} {outcome}"


def worker(stop: threading.Event, data_dir: Path, seed: int):
    rng = random.Random(seed)
    while not stop.is_set():
        print(one_turn(rng.choice(list(ASKS)), data_dir), flush=True)
        stop.wait(rng.uniform(1.5, 3))


def main() -> int:
    parser = argparse.ArgumentParser(description="Poster traffic for the on-call demo.")
    parser.add_argument("--minutes", type=float, default=30, help="how long to run (default 30)")
    parser.add_argument("--workers", type=int, default=3, help="turns running at the same time (default 3)")
    parser.add_argument("--console", action="store_true", help="send nothing to Netra")
    args = parser.parse_args()

    if args.console:
        os.environ.pop("NETRA_OTLP_ENDPOINT", None)
    elif not (os.environ.get("NETRA_API_KEY") and os.environ.get("NETRA_OTLP_ENDPOINT")):
        print("Add NETRA_API_KEY and NETRA_OTLP_ENDPOINT to .env first (or pass --console).")
        return 1
    observability.setup(console=args.console)

    stop = threading.Event()
    data_dir = Path(tempfile.mkdtemp(prefix="oncall-traffic-"))
    threads = [threading.Thread(target=worker, args=(stop, data_dir, n), daemon=True) for n in range(args.workers)]
    print("Warming up: one turn per brand, so the threads don't open the brand stores at once")
    for brand in ASKS:
        print(one_turn(brand, data_dir), flush=True)
    try:
        for thread in threads:
            thread.start()
            time.sleep(1)
        print(f"\n=== {time.strftime('%H:%M:%S')}  traffic for {args.minutes:g} min; Ctrl-C to stop ===\n", flush=True)
        time.sleep(args.minutes * 60)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        for thread in threads:
            thread.join(timeout=30)
        Netra.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
