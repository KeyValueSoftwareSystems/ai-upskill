"""Session 8: `launchkit oncall up`, everything the demo needs in one terminal.

Starts Temporal (if it isn't already running), the worker and the Slack listener as child processes, prefixes each line of their output
with its name so one terminal shows all three, says when they are ready, and stops exactly the ones it started on Ctrl-C. Run
`launchkit oncall demo provider` (or `code`) in a second terminal to run a scenario.

Stopping by its own child ids is the point: `pkill -f` also stops other people's workers.
"""

import asyncio
import os
import shutil
import signal
import sys
from dataclasses import dataclass, field

from launchkit.settings import ROOT

COLOURS = {"temporal": "36", "worker": "32", "listener": "35"}  # cyan, green, magenta
CLI = "import sys; from launchkit.cli import main; sys.exit(main(['oncall', '{}']))"


@dataclass
class Spec:
    name: str
    cmd: list
    env: dict = field(default_factory=dict)
    ready: str | None = None  # a line of output that means it is up


def label(name: str) -> str:
    tint = COLOURS.get(name, "37")
    return f"\033[{tint}m[{name}]\033[0m" if sys.stdout.isatty() else f"[{name}]"


async def supervise(specs: list[Spec], on_ready=None, stop: asyncio.Event | None = None, quiet: tuple = (), handle_signals: bool = True) -> str:
    """Run the specs until `stop` is set, Ctrl-C, or one of them exits. Prints each line prefixed with the name (lines containing any of
    `quiet` are dropped). Calls `on_ready()` once every spec with a ready marker has printed it. Always stops what it started. Returns why it ended."""
    stop = stop or asyncio.Event()
    waiting = {s.name for s in specs if s.ready}
    procs: dict[str, asyncio.subprocess.Process] = {}
    died: list[str] = []
    announced = False

    async def pump(spec: Spec, proc):
        nonlocal announced
        async for raw in proc.stdout:
            line = raw.decode(errors="replace").rstrip()
            if line and not any(q in line for q in quiet):
                print(f"{label(spec.name)} {line}", flush=True)
            if spec.ready and spec.ready in line:
                waiting.discard(spec.name)
                if not waiting and not announced and on_ready:
                    announced = True
                    on_ready()
        if not stop.is_set():
            died.append(spec.name)
            stop.set()

    tasks = []
    try:
        for spec in specs:
            # a new session: Ctrl-C goes to us, not to the children, and we stop them one by one below
            proc = await asyncio.create_subprocess_exec(*spec.cmd, cwd=ROOT, env={**os.environ, "PYTHONUNBUFFERED": "1", **spec.env}, stdout=asyncio.subprocess.PIPE,
                                                        stderr=asyncio.subprocess.STDOUT, start_new_session=True)
            procs[spec.name] = proc
            tasks.append(asyncio.create_task(pump(spec, proc)))
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM) if handle_signals else ():
            try:
                loop.add_signal_handler(sig, stop.set)
            except NotImplementedError:  # not on every platform
                pass
        await stop.wait()
    finally:
        stop.set()
        for name, proc in reversed(list(procs.items())):  # the listener first, Temporal last
            if proc.returncode is None:
                proc.terminate()
        for name, proc in procs.items():
            try:
                await asyncio.wait_for(proc.wait(), 8)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
        for task in tasks:
            task.cancel()
    return f"{', '.join(died)} stopped on its own" if died else "stopped"


async def up(args) -> int:
    from launchkit.oncall import commands, doctor

    missing = [k for k in doctor.REQUIRED_ENV if not os.environ.get(k, "").strip()]
    if missing:
        print(f"Missing in .env: {', '.join(missing)}.\nSee docs/session-8/getting-started.md (sections 2 to 4).")
        if missing == ["NETRA_SLACK_BOT_ID"]:
            ids = doctor.other_bot_ids()
            print("NETRA_SLACK_BOT_ID is the bot id of the Slack app that owns Netra's webhook. " + (f"Bots that posted in your channel: {', '.join(ids)}. Put Netra's (the one that posts the alerts, not your On-Call bot) in .env."
                  if ids else "No other bot has posted in your channel yet: send a test message through the webhook (getting-started.md 3.5), then run this again."))
        return 2
    real = args.real or args.direct
    if real and not args.direct and doctor.model_route() != "proxy":
        print("--real needs the LiteLLM proxy (LITELLM_API_KEY and LITELLM_BASE_URL in .env, and the VPN), or --direct with your own OPENAI_API_KEY.")
        return 2
    if args.direct and not os.environ.get("OPENAI_API_KEY"):
        print("--direct needs OPENAI_API_KEY in .env.")
        return 2

    address = os.environ.get("TEMPORAL_ADDRESS", "localhost:7233")
    host, _, port = address.partition(":")
    port = int(port or 7233)
    ours = None  # the Temporal process, if this command started it
    try:
        if doctor.reachable(host, port):
            print(f"Temporal is already running at {address}: using it.")
        elif not shutil.which("temporal"):
            print("The Temporal CLI is not installed. macOS: brew install temporal. Linux: curl -sSf https://temporal.download/cli.sh | sh, then add ~/.temporalio/bin to your PATH (https://docs.temporal.io/cli).")
            return 2
        else:
            ours = await start_temporal(host, port)
            if ours is None:
                return 2
        client = await commands.try_connect()
        if client is not None and await doctor.pollers(client):
            print("A worker is already polling the task queue (not started by this command). Stop it first, so there is one worker with one model route.")
            return 2

        model = "scripted (no model: the same Netra reads in a fixed order)" if not real else ("gpt-4.1 with your OPENAI_API_KEY" if args.direct else "gpt-4.1 through the LiteLLM proxy")
        specs = [Spec("worker", [sys.executable, "-c", CLI.format("worker")], {"ONCALL_OPENAI_DIRECT": "1"} if args.direct else {}, ready="Worker on task queue"),
                 Spec("listener", [sys.executable, "-c", CLI.format("listen")], {} if real else {"ONCALL_MODEL": "scripted"}, ready="Bolt app is running")]
        print(f"Starting the on-call agent. Model: {model}.\nCtrl-C stops what this command started.\n", flush=True)

        def ready():
            print("\nReady. Temporal UI: http://localhost:8233   Slack channel: the one in ONCALL_CHANNEL\n"
                  "In a second terminal:  uv run launchkit oncall demo provider   (a provider outage the agent fixes)\n"
                  "                       uv run launchkit oncall demo code       (a code bug it can't fix)\n", flush=True)

        why = await supervise(specs, on_ready=ready, quiet=("torch/distributed", "NOTE: Redirects"))
        print(f"\n{why}.")
        return 0 if why == "stopped" else 1
    finally:
        if ours is not None:
            await stop_process(ours)
            print("Temporal stopped.", flush=True)


async def start_temporal(host: str, port: int):
    """Start the Temporal dev server as a child and wait for its port. None (after saying why) if it doesn't come up."""
    from launchkit.oncall import doctor

    (ROOT / "data").mkdir(exist_ok=True)
    proc = await asyncio.create_subprocess_exec("temporal", "server", "start-dev", "--db-filename", str(ROOT / "data" / "temporal.db"), "--log-level", "warn", cwd=ROOT,
                                                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL, start_new_session=True)
    for _ in range(60):
        if doctor.reachable(host, port, 1):
            print(f"Temporal started at {host}:{port} (UI http://localhost:8233).", flush=True)
            return proc
        if proc.returncode is not None:
            break
        await asyncio.sleep(1)
    await stop_process(proc)
    print("Temporal did not start. Run it by hand to see why: temporal server start-dev --db-filename data/temporal.db")
    return None


async def stop_process(proc):
    if proc.returncode is None:
        proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), 8)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
