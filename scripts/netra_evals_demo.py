"""Session 7, part 2: the eval of part 1, sent to Netra, for the trainer's demo. No model calls, no proxy cost.

    uv run python scripts/netra_evals_demo.py dataset             # the test list as a Netra dataset (once)
    uv run python scripts/netra_evals_demo.py run skill           # one test run: the recorded skill run, try 1
    uv run python scripts/netra_evals_demo.py run no-skill        # the same for no-skill, so the two can be compared
    uv run python scripts/netra_evals_demo.py run skill --attempt 2

It replays the runs recorded in evals/runs/ (<run>.jsonl and <run>-judge.jsonl). The task of each test run returns
the recorded answer, so a test run takes seconds and shows the same result every time.

What goes to Netra:
  dataset     one item per case of the recorded runs. The input is the case: its brand, language and both requests.
  test run    one per (run, try). Each item's output is the English poster and the answer to turn 2.
  evaluators  run here, in this process, and Netra stores their results beside the run:
                names_kept, in_language, words_fit       our code checks (launchkit/evals/scorers.py)
                gets_a_poster, same_picture, guardrail_ran   the ready-made checks (given_checks.py)
                judge_<question>                         our judge's recorded answer, from <run>-judge.jsonl
                seconds, cost_usd                        only with --with-time-and-cost: what the recorded chat took.
                                                         Off by default, because Netra's "Avg score" averages them in.
A check that does not apply to a case (None in part 1) sends no result for that case, so it never counts as a pass.
Netra's server takes only numbers as results and a text as the reason, so a pass is sent as 1 and a fail as 0.

The project is the one whose NETRA_API_KEY and NETRA_OTLP_ENDPOINT are in .env. Eval traffic goes under its own app
name, launchkit-evals, and the SDK marks its spans as evaluation, so Netra keeps them out of online evals.
"""

import argparse
import json
import os
import sys
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")

from netra import Netra  # noqa: E402
from netra.evaluation import BaseEvaluator, DatasetItem, EvaluatorConfig, EvaluatorContext, EvaluatorOutput, ScoreType  # noqa: E402

from launchkit.evals.cases import CASES_FILE, Answer, Case  # noqa: E402
from launchkit.evals.given_checks import GIVEN  # noqa: E402
from launchkit.evals.scorers import CHECKS  # noqa: E402

RUNS = ROOT / "evals" / "runs"
DATASET_NAME = "LaunchKit · translated posters"
TAG = "launchkit-evals"


class NotApplicable(Exception):
    """The check does not apply to this case. The SDK drops an evaluator that raises, so no result is sent."""


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def chats() -> dict:
    return yaml.safe_load(CASES_FILE.read_text(encoding="utf-8")).get("chats", {})


def case_of(record: dict, all_chats: dict) -> Case:
    """The case a record answers, rebuilt from its chat, so a case the record has and cases.yaml no longer lists still works."""
    chat = all_chats[record["chat"]]
    language = record["language"]
    return Case(
        id=record["case"],
        brand=chat["brand"],
        user=chat.get("user", "maya"),
        turn1=chat["turn1"],
        language=language,
        names=tuple(chat.get("names", ())),
        turn2="" if language == "English" else f"Give me this poster in {language}.",
        chat=record["chat"],
    )


def item_input(case: Case) -> dict:
    """What a dataset item shows in Netra, and what the task gets back to find the recorded answer."""
    return {"case": case.id, "brand": case.brand, "language": case.language, "turn1": case.turn1, "turn2": case.turn2}


def poster_text(answer: Answer | None) -> str:
    return answer.text if answer else ""


class Check(BaseEvaluator):
    """One check of part 1, run on the recorded try. fn(case, answer, record) returns True, False or None."""

    def __init__(self, name: str, label: str, fn, lookup):
        super().__init__(EvaluatorConfig(name=name, label=label, score_type=ScoreType.BOOLEAN))
        self.fn, self.lookup = fn, lookup

    def evaluate(self, context: EvaluatorContext) -> EvaluatorOutput:
        case, answer, record = self.lookup(context.input["case"])
        result = self.fn(case, answer, record)
        if result is None:
            raise NotApplicable(self.config.name)
        passed = bool(result)
        return EvaluatorOutput(evaluator_name=self.config.name, result=int(passed), is_passed=passed, reason="pass" if passed else "fail")


class Recorded(BaseEvaluator):
    """A number the recorded chat carries, such as its time. Shown beside the checks; it never fails a case."""

    def __init__(self, name: str, label: str, key: str, lookup):
        super().__init__(EvaluatorConfig(name=name, label=label, score_type=ScoreType.NUMERICAL))
        self.key, self.lookup = key, lookup

    def evaluate(self, context: EvaluatorContext) -> EvaluatorOutput:
        value = self.lookup(context.input["case"])[2].get(self.key)
        if value is None:
            raise NotApplicable(self.config.name)
        return EvaluatorOutput(evaluator_name=self.config.name, result=round(float(value), 4), is_passed=True, reason="recorded, not a check")


class Judged(BaseEvaluator):
    """Our judge's recorded answer to one question, with its reason."""

    def __init__(self, question: str, answers: dict):
        super().__init__(EvaluatorConfig(name=f"judge_{question}", label=f"Our judge: {question}", score_type=ScoreType.BOOLEAN))
        self.answers = answers

    def evaluate(self, context: EvaluatorContext) -> EvaluatorOutput:
        judged = self.answers.get(context.input["case"])
        if judged is None:
            raise NotApplicable(self.config.name)
        passed = bool(judged["passed"])
        reason = f"answered {judged.get('answer', '?')}: {judged.get('reason') or ''}".strip()
        return EvaluatorOutput(evaluator_name=self.config.name, result=int(passed), is_passed=passed, reason=reason)


def start():
    if not os.environ.get("NETRA_API_KEY") or not os.environ.get("NETRA_OTLP_ENDPOINT"):
        sys.exit("Set NETRA_API_KEY and NETRA_OTLP_ENDPOINT in .env first (the demo project's key and endpoint).")
    Netra.init(app_name="launchkit-evals", environment=os.environ.get("NETRA_ENV", "development"), trace_content=True)


def find_dataset() -> str | None:
    found = Netra.evaluation.get_all_datasets(tag=TAG)
    for dataset in (found.datasets if found else []):
        if dataset.name == DATASET_NAME and not dataset.deleted_at:
            return dataset.id
    return None


def cmd_dataset(args) -> int:
    """The cases of the recorded run, once each, as one Netra dataset. Run it again and it says the dataset is there."""
    start()
    existing = find_dataset()
    if existing:
        print(f"The dataset is already in Netra: {DATASET_NAME} ({existing})")
        return 0
    all_chats = chats()
    seen, cases = set(), []
    for record in read_jsonl(RUNS / f"{args.from_run}.jsonl"):
        if record["case"] not in seen:
            seen.add(record["case"])
            cases.append(case_of(record, all_chats))
    created = Netra.evaluation.create_dataset(name=DATASET_NAME, tags=[TAG])
    if not created:
        sys.exit("Netra did not create the dataset. Check the key and the endpoint in .env.")
    for case in cases:
        Netra.evaluation.add_dataset_item(created.id, DatasetItem(input=item_input(case), tags=[case.brand, case.language]))
    print(f"Created {DATASET_NAME} ({created.id}) with {len(cases)} cases: {', '.join(c.id for c in cases)}")
    return 0


def cmd_run(args) -> int:
    """One test run: the recorded try of every case, scored by the checks of part 1."""
    start()
    dataset_id = find_dataset()
    if not dataset_id:
        sys.exit("No dataset in Netra yet. Run:  uv run python scripts/netra_evals_demo.py dataset")
    all_chats = chats()
    records = {r["case"]: r for r in read_jsonl(RUNS / f"{args.run}.jsonl") if r["attempt"] == args.attempt}
    if not records:
        sys.exit(f"evals/runs/{args.run}.jsonl has no try {args.attempt}.")

    def lookup(case_id: str):
        record = records[case_id]
        return case_of(record, all_chats), Answer.from_record(record), record

    def task(given: dict) -> dict:
        if given["case"] not in records:
            raise KeyError(f"{args.run} has no try {args.attempt} of {given['case']}")
        _, answer, record = lookup(given["case"])
        return {
            "english_poster": poster_text(answer.english),
            "answer": answer.text,
            "is_poster": answer.is_poster,
            "skill": record.get("skill"),
            "model": record.get("model"),
        }

    evaluators = [Check(fn.__name__, fn.__name__.replace("_", " "), lambda c, a, r, fn=fn: fn(c, a), lookup) for fn in CHECKS]
    evaluators += [Check(fn.__name__, fn.__name__.replace("_", " "), fn, lookup) for fn in GIVEN]
    judge_file = RUNS / f"{args.run}-judge.jsonl"
    if judge_file.exists():
        judged: dict[str, dict] = {}
        for row in read_jsonl(judge_file):
            if row["attempt"] == args.attempt:
                judged.setdefault(row["question"], {})[row["case"]] = row
        evaluators += [Judged(question, answers) for question, answers in judged.items()]
    if args.with_time_and_cost:  # off by default: Netra averages every result into one "Avg score", seconds included
        evaluators += [Recorded("seconds", "seconds (recorded)", "seconds", lookup), Recorded("cost_usd", "cost in USD (recorded)", "chat_cost_usd", lookup)]

    dataset = Netra.evaluation.get_dataset(dataset_id)
    name = args.name or f"{args.run} · try {args.attempt}"
    result = Netra.evaluation.run_test_suite(name=name, data=dataset, task=task, evaluators=evaluators, max_concurrency=5)
    if not result:
        sys.exit("Netra did not start the test run.")
    failed = [i for i in result["items"] if i["status"] != "completed"]
    print(f"Test run '{name}' ({result['runId']}): {len(result['items'])} cases, {len(failed)} not replayed.")
    print("Open Netra → Test Runs. Tick this run and the other one, then Compare.")
    Netra.shutdown()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    d = sub.add_parser("dataset", help="send the test list to Netra as a dataset")
    d.add_argument("--from-run", default="skill", help="the recorded run whose cases make the list (default: skill)")
    d.set_defaults(fn=cmd_dataset)
    r = sub.add_parser("run", help="replay one recorded run as a Netra test run")
    r.add_argument("run", help="the recorded run in evals/runs/, e.g. skill or no-skill")
    r.add_argument("--attempt", type=int, default=1, help="which of the recorded tries (default: 1)")
    r.add_argument("--name", help="the test run's name in Netra (default: '<run> · try <n>')")
    r.add_argument("--with-time-and-cost", action="store_true", help="also send each chat's recorded seconds and cost as results")
    r.set_defaults(fn=cmd_run)
    args = parser.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
