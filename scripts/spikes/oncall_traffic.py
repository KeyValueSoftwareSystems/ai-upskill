"""Spike, throwaway: LaunchKit poster traffic that fails on purpose, to prove a Netra error-rate alert reaches Slack.

    uv run python scripts/spikes/oncall_traffic.py                          # 3 min healthy, 5 min at 40% failures, 6 min healthy
    uv run python scripts/spikes/oncall_traffic.py --phases 2:0,4:0.4,5:0   # minutes:fail-rate, in order
    uv run python scripts/spikes/oncall_traffic.py --console                # dry run: nothing sent to Netra

Each turn is a real run_main poster turn with the scripted model fake:good and fake images, so the harness draws the
picture outside Agno. A failed picture raises out of run_main, and the root `turn` span gets an exception event: what
Netra counts as an error. Spans go to Netra with environment `oncall-spike`; filter the alert rule on that.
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
os.environ["NETRA_ENV"] = "oncall-spike"  # before anything starts Netra
os.environ["LAUNCHKIT_PARTICIPANT"] = ""

from netra import Netra  # noqa: E402

from launchkit import observability  # noqa: E402
from launchkit.adapters import image_providers  # noqa: E402
from launchkit.agents.main_agent import run_main  # noqa: E402
from launchkit.brands.request import Request  # noqa: E402
from launchkit.settings import settings  # noqa: E402

ASKS = {
    "harbor": "Make a poster for the Tidal bottle launch",
    "ember": "Make a poster for our autumn blend",
    "alder": "Make a poster for the Ridge Skillet spring range",
}
fail_rate = 0.0  # the phase loop changes it; the image wrapper reads it

real_generate = image_providers.FakeImages.generate


def flaky_generate(self, *args, **kwargs):
    if random.random() < fail_rate:
        raise RuntimeError("provider gpu: upstream 503")
    return real_generate(self, *args, **kwargs)


image_providers.FakeImages.generate = flaky_generate


def one_turn(brand: str, data_dir: Path) -> str:
    s = replace(settings, model="fake:good", image_mode="fake", board="local", search="saved", loop_guard=0, data_dir=data_dir)
    request = Request(workspace_id=brand, user_id="spike", session_id=uuid.uuid4().hex[:8], text=ASKS[brand])
    try:
        run_main(request, settings=s, approve=lambda *a: True)
        outcome = "ok"
    except Exception as error:  # the failure is the point: its trace carries the exception
        outcome = f"FAILED {type(error).__name__}: {error}"
    return f"{time.strftime('%H:%M:%S')}  rate {fail_rate:.0%}  {brand:<6} {outcome}"


def worker(stop: threading.Event, data_dir: Path, seed: int):
    rng = random.Random(seed)
    while not stop.is_set():
        print(one_turn(rng.choice(list(ASKS)), data_dir), flush=True)
        stop.wait(rng.uniform(4, 8))


def main() -> int:
    global fail_rate
    parser = argparse.ArgumentParser(description="Spike: failing poster traffic for the Netra alert test.")
    parser.add_argument("--phases", default="3:0,5:0.4,6:0", help="minutes:fail-rate pairs, run in order (default 3:0,5:0.4,6:0)")
    parser.add_argument("--workers", type=int, default=3, help="turns running at the same time (default 3)")
    parser.add_argument("--console", action="store_true", help="send nothing to Netra")
    args = parser.parse_args()
    phases = [(float(m), float(r)) for m, r in (p.split(":") for p in args.phases.split(","))]

    if args.console:
        os.environ.pop("NETRA_OTLP_ENDPOINT", None)
    elif not (os.environ.get("NETRA_API_KEY") and os.environ.get("NETRA_OTLP_ENDPOINT")):
        print("Add NETRA_API_KEY and NETRA_OTLP_ENDPOINT to .env first (or pass --console).")
        return 1
    observability.setup(console=args.console)

    stop = threading.Event()
    data_dir = Path(tempfile.mkdtemp(prefix="oncall-spike-"))
    threads = [threading.Thread(target=worker, args=(stop, data_dir, n), daemon=True) for n in range(args.workers)]
    print("Warming up: one turn per brand, so the threads don't open the brand stores at once")
    for brand in ASKS:
        print(one_turn(brand, data_dir), flush=True)
    try:
        for thread in threads:
            thread.start()
            time.sleep(1)
        for minutes, rate in phases:
            fail_rate = rate
            print(f"\n=== {time.strftime('%H:%M:%S')}  fail rate {rate:.0%} for {minutes:g} min ===\n", flush=True)
            time.sleep(minutes * 60)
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
