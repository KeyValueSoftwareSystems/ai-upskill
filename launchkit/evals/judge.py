"""The judge: a model answers your yes/no questions (evals/judge_questions.yaml) about every try in a run.

    uv run launchkit eval judge no-skill            answers every question for every try, and saves them
    uv run launchkit eval judge no-skill --cases hindi

When evals/labels.yaml holds your own answers for the same run, it prints how often the judge agrees with you, per
question. Change a question, run the judge again, and see whether the agreement went up.

The answers are saved to data/evals/<run>-judge.jsonl, and the score and the compare read them from there.
"""

import json
import re
from pathlib import Path

import yaml

from launchkit.evals.cases import Answer, Case
from launchkit.evals.runner import RECORDED_DIR, runs_dir
from launchkit.settings import ROOT, settings as default_settings

QUESTIONS_FILE = ROOT / "evals" / "judge_questions.yaml"
LABELS_FILE = ROOT / "evals" / "labels.yaml"

JUDGE_TASK = """You check a translated marketing poster against the English original.
Answer the one question you are given with yes or no, and one short sentence of reason.
Reply with JSON only: {"answer": "yes" or "no", "reason": "..."}"""


def load_questions(path: Path = QUESTIONS_FILE) -> list[dict]:
    questions = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("questions") or []
    for q in questions:
        if not {"id", "question", "pass_when"} <= set(q):
            raise ValueError(f"a judge question needs id, question and pass_when: {q}")
    return questions


def load_labels(path: Path = LABELS_FILE) -> tuple[str, dict]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return data.get("run", ""), data.get("labels") or {}


def judge_file(run: str, settings=default_settings) -> Path:
    return runs_dir(settings) / f"{run}-judge.jsonl"


def find_judge(run: str, settings=default_settings) -> Path | None:
    for path in (judge_file(run, settings), RECORDED_DIR / f"{run}-judge.jsonl"):
        if path.is_file():
            return path
    return None


def prompt_for(case: Case, answer: Answer, question: str) -> str:
    return (
        f"Target language: {case.language}\n\n"
        f"English poster:\n{answer.english.text if answer.english else ''}\n\n"
        f"Translated answer:\n{answer.text}\n\n"
        f"Question: {question}"
    )


def parse(content: str) -> tuple[str, str]:
    match = re.search(r"\{.*\}", content or "", re.S)
    if not match:
        return "unclear", f"no JSON in the judge's reply: {content[:120]!r}"
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return "unclear", f"bad JSON in the judge's reply: {content[:120]!r}"
    answer = str(data.get("answer", "")).strip().lower()
    return (answer if answer in ("yes", "no") else "unclear"), str(data.get("reason", ""))


def model_asker(settings=default_settings):
    """The real judge: one call to the judge model per question. LAUNCHKIT_JUDGE_MODEL picks it; default LAUNCHKIT_MODEL."""
    import os
    from dataclasses import replace

    from agno.agent import Agent

    from launchkit.adapters.models import resolve_model
    from launchkit.trace import Trace

    model = resolve_model(replace(settings, model=os.environ.get("LAUNCHKIT_JUDGE_MODEL", settings.model)), Trace())

    def ask(prompt: str) -> str:
        return Agent(model=model, system_message=JUDGE_TASK, telemetry=False).run(prompt).content or ""

    return ask


def judge_run(run: str, records: list[dict], cases: dict[str, Case], questions: list[dict], ask, settings=default_settings, on_answer=None) -> Path:
    """Asks every question about every try. A failed try (no answer at all) is not sent: it fails every question."""
    path = judge_file(run, settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as out:
        for record in records:
            case = cases.get(record["case"])
            if case is None or record.get("turn1_error"):  # no English poster: nothing was translated, nothing to judge
                continue
            answer = Answer.from_record(record)
            for q in questions:
                if answer.failed:
                    said, reason = "no answer", "the try failed or gave no words"
                else:
                    said, reason = parse(ask(prompt_for(case, answer, q["question"])))
                row = {"case": record["case"], "attempt": record["attempt"], "question": q["id"], "answer": said, "reason": reason, "passed": said == str(q["pass_when"]).lower()}
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
                if on_answer:
                    on_answer(row)
    return path


def agreement(judged: list[dict], labels: dict) -> dict[str, tuple[int, int]]:
    """Per question: (tries where the judge said what you said, tries you labelled)."""
    out: dict[str, list[int]] = {}
    for row in judged:
        mine = (labels.get(f"{row['case']}#{row['attempt']}") or {}).get(row["question"])
        if mine is None:
            continue
        counts = out.setdefault(row["question"], [0, 0])
        counts[1] += 1
        counts[0] += int(row["answer"] == str(mine).lower())
    return {q: (a, b) for q, (a, b) in out.items()}
