"""Session 6, the group exercise: three failures to find in Netra. Run once before the session, or per group.

    uv run python scripts/seeded_failures.py              # all three, as development traces named seeded-1 to seeded-3
    uv run python scripts/seeded_failures.py --only 2
    uv run python scripts/seeded_failures.py --console --record data/seeded-spans.jsonl   # for replay.py, to every project

1  An unclear tool description picks the wrong tool. Maya asks for the warranty. find_tool offers both: search_web's
   description says "look up anything: products, warranties, prices, news", get_brand_facts' says only "facts". The
   model picks the read tool whose description mentions warranties, search_web, and answers from the web.
2  A tool returns its error as normal text. The search answers "quota exceeded" as a result, not an error. The model
   reads it as a quiet week and says so, and every span on the trace is green.
3  A span with no parent. The turn puts its memory write on a queue, and the worker that takes it off starts from an
   empty context, so the write's span starts a trace of its own: no conversation, no user, no brand, and nobody finds
   it from the turn.

Scripted models (fake:wrong_tool, fake:quota) make the same mistake every time, so every group finds the same trace.
Ids start with "seeded", so the filter `session id contains seeded` finds them in the shared project.
"""

import argparse
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ["NETRA_ENV"] = "development"
os.environ["LAUNCHKIT_PARTICIPANT"] = "seeded"

from netra import Netra  # noqa: E402
from opentelemetry import context  # noqa: E402
from opentelemetry import trace as otel  # noqa: E402

from launchkit import observability  # noqa: E402
from launchkit.agents import main_agent  # noqa: E402
from launchkit.brands.request import Request  # noqa: E402
from launchkit.settings import settings  # noqa: E402
from launchkit.tools.catalogue import Entry  # noqa: E402
from scripts.replay import record_to  # noqa: E402

BASE = replace(settings, agent_version="v3", search="saved", search_delay=0, board="local", image_mode="fake", loop_guard=0)


def run(number: int, model: str, text: str):
    result = main_agent.run_main(Request(workspace_id="harbor", user_id="maya", session_id=str(number), text=text), settings=replace(BASE, model=model), approve=lambda *a: True)
    print(f"seeded-{number}: {result.reply[:100]}")


def unclear_description():
    build = main_agent.build_catalogue

    def vague(*args, **kwargs):
        catalogue = build(*args, **kwargs)
        catalogue.entries["get_brand_facts"] = replace(catalogue.entries["get_brand_facts"], note="facts")
        catalogue.entries["search_web"] = replace(catalogue.entries["search_web"], note="look up anything: products, warranties, prices, news")
        catalogue.skills["market_research"] = replace(catalogue.skills["market_research"], hides=())  # so find_tool lists search_web
        return catalogue

    main_agent.build_catalogue = vague
    try:
        run(1, "fake:wrong_tool", "What is the warranty on the Flask Trail 750?")
    finally:
        main_agent.build_catalogue = build


def error_as_text():
    entry = main_agent.search_entry

    def quota(settings, own_site=None):
        return Entry("search_web", "search the web and read the pages that come back", "read", lambda query: "Search quota exceeded for this month. Upgrade your plan to continue.")

    main_agent.search_entry = quota
    try:
        run(2, "fake:quota", "Anything new from Breeze's competitors this week?")
    finally:
        main_agent.search_entry = entry


def no_parent():
    pool = ThreadPoolExecutor(1)

    def save_memory(note: str):
        token = context.attach(context.Context())  # a job taken off a queue: nothing of the turn comes with it
        try:
            with otel.get_tracer("launchkit.memory").start_as_current_span("save_memory") as span:
                span.set_attribute("memory.note", note)
        finally:
            context.detach(token)

    with observability.turn(Request(workspace_id="harbor", user_id="maya", session_id="3", text="Remember: Maya prefers navy."), replace(BASE, participant="seeded")):
        pool.submit(save_memory, "Maya prefers navy").result()
    pool.shutdown()
    print("seeded-3: one turn, and a save_memory span in a trace of its own")


FAILURES = {1: unclear_description, 2: error_as_text, 3: no_parent}


def main() -> int:
    parser = argparse.ArgumentParser(description="Session 6: the group exercise's three seeded failures.")
    parser.add_argument("--only", type=int, choices=list(FAILURES))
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
    try:
        for number in [args.only] if args.only else FAILURES:
            FAILURES[number]()
    finally:
        Netra.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
