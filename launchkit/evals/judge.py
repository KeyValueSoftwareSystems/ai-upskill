"""The judge: a model answers your yes/no questions (evals/judge_questions.yaml) about every try in a run.

    uv run launchkit eval judge no-skill            answers every question for every try, and saves them
    uv run launchkit eval judge no-skill --cases hindi

A question with `sees_picture: true` is asked with the translated poster's image too: the picture with its headline and
the line under it on it, as the marketer sees it. Only those questions send the image, so the others cost the same.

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


def prompt_for(case: Case, answer: Answer, question: str, picture: bool = False) -> str:
    seen = "\n\nThe image is the translated poster as the marketer sees it: the headline and the line under it are printed on the picture." if picture else ""
    return (
        f"Target language: {case.language}\n\n"
        f"English poster:\n{answer.english.text if answer.english else ''}\n\n"
        f"Translated answer:\n{answer.text}{seen}\n\n"
        f"Question: {question}"
    )


def poster_image(record: dict) -> Path | None:
    """The translated poster with its words on the picture: where the run saved it, or, for a recorded run, its copy
    in evals/runs/posters/. None when the run has no poster picture (a text answer, or a run made before place_words)."""
    saved = record.get("poster_file")
    if not saved:
        return None
    for path in (Path(saved), RECORDED_DIR / "posters" / Path(saved).name, RECORDED_DIR / "posters" / Path(saved).with_suffix(".jpg").name):
        if path.is_file():
            return path
    return None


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

    def ask(prompt: str, image: Path | None = None) -> str:
        from agno.media import Image

        agent = Agent(model=model, system_message=JUDGE_TASK, telemetry=False)
        return (agent.run(prompt, images=[Image(filepath=image)]) if image else agent.run(prompt)).content or ""

    return ask


def judge_run(run: str, records: list[dict], cases: dict[str, Case], questions: list[dict], ask, settings=default_settings, on_answer=None) -> Path:
    """Asks every question about every try. A failed try (no answer at all) is not sent: it fails every question.
    A picture question needs the poster's image: a try with none (a text answer, or a run made before place_words)
    is left out of that question and reported through on_answer with the answer "no picture", never as a fail."""
    path = judge_file(run, settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as out:
        for record in records:
            case = cases.get(record["case"])
            if case is None or record.get("turn1_error") or not case.turn2:  # no translation (turn 1 failed, or an English case): nothing to judge
                continue
            answer = Answer.from_record(record)
            for q in questions:
                image = poster_image(record) if q.get("sees_picture") else None
                if q.get("sees_picture") and not answer.failed and image is None:
                    if on_answer:
                        on_answer({"case": record["case"], "attempt": record["attempt"], "question": q["id"], "answer": "no picture", "reason": "no poster image to look at", "passed": None})
                    continue
                if answer.failed:
                    said, reason = "no answer", "the try failed or gave no words"
                elif image is not None:
                    said, reason = parse(ask(prompt_for(case, answer, q["question"], picture=True), image=image))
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
