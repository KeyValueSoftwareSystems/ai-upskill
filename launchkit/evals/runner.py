"""Runs the test list through LaunchKit's main agent and saves every answer, one JSON line per try.

    uv run launchkit eval run --skill off --times 3
    uv run launchkit eval run --skill on --cases hindi --times 1 --name hindi-check

Each try is one chat of two turns, the real flow: turn 1 asks for the English poster, turn 2 asks for it in another
language. Both turns run in the same conversation, so turn 2 sees the finished poster and its picture. Every try is a
fresh conversation (its own session id), so one try never sees another.

A run is only a record: turn 1's English poster, and for turn 2 the answer, the tools and skills, what the guardrail
said, what happened to the picture, the tokens, the cost and the time. Nothing is scored here. Scoring reads the file
afterwards (compare.py), so a run can be scored again when a check or a judge question changes, at no cost.
"""

import json
import time
import uuid
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from pathlib import Path

from launchkit.adapters.pricing import cost_usd
from launchkit.brands.request import Request
from launchkit.evals.cases import Case
from launchkit.settings import ROOT, settings as default_settings
from launchkit.tools.catalogue import SKILLS_DIR
from launchkit.trace import Trace

# The skill the eval switches off and on. Change it here if the skill folder has another name.
TRANSLATION_SKILL = "translate_poster"

RECORDED_DIR = ROOT / "evals" / "runs"


@dataclass
class Record:
    run: str
    case: str
    chat: str
    brand: str
    language: str
    attempt: int
    skill: str
    model: str
    session: str = ""
    english: dict | None = None  # turn 1's poster
    turn1_error: str | None = None
    reply: str = ""  # turn 2 from here on
    spec: dict | None = None
    tools: list[str] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    guardrail: bool = False  # the guardrail checked a draft of the poster
    checks: list[dict] = field(default_factory=list)  # only when the guardrail found problems: one entry per attempt
    picture: list[str] = field(default_factory=list)  # reused, rework, kept: what happened to the picture
    words: list[dict] = field(default_factory=list)  # place_words' report: per box, does the line fit on the picture
    poster_file: str | None = None  # the poster with its words on the picture
    steps: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None
    chat_cost_usd: float | None = None  # both turns
    seconds: float = 0.0
    error: str | None = None


def runs_dir(settings=default_settings) -> Path:
    return settings.data_dir / "evals"


def find_run(name: str, settings=default_settings) -> Path:
    """A run by file path, by name in data/evals/ (your own runs), or by name in evals/runs/ (the recorded runs).
    Your own run comes first, so a live run named like a recorded one (no-skill, skill, shorter) is the one used."""
    for path in (Path(name), runs_dir(settings) / f"{name}.jsonl", RECORDED_DIR / f"{name}.jsonl"):
        if path.is_file():
            return path
    raise FileNotFoundError(f"no run called {name!r} in {runs_dir(settings)} or {RECORDED_DIR.relative_to(ROOT)}")


def read_run(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def spec_of(result) -> dict | None:
    if result is None or result.spec is None:
        return None
    return {k: v for k, v in result.spec.model_dump().items() if k in ("headline", "subheadline", "body", "image_prompt")}


def cost_of(trace: Trace) -> float | None:
    models = [e.detail for e in trace.events if e.kind == "model"]
    costs = [cost_usd(m["model"], m["input_tokens"], m["cached_tokens"], m["output_tokens"]) for m in models]
    return None if not costs or None in costs else round(sum(costs), 6)


def fill_turn2(record: Record, result, trace: Trace, seconds: float):
    models = [e.detail for e in trace.events if e.kind == "model"]
    record.reply = result.reply if result is not None else ""
    record.spec = spec_of(result)
    record.tools = [e.detail["name"] for e in trace.tool_calls()]
    record.skills = [str(e.detail["arguments"].get("name")) for e in trace.tool_calls("run_skill")]
    record.guardrail = any(e.kind == "draft" for e in trace.events)
    record.checks = [{"attempt": e.detail["attempt"], "errors": e.detail["errors"]} for e in trace.events if e.kind == "validation"]
    record.picture = [e.detail["status"] for e in trace.events if e.kind == "picture"]
    placed = [e.detail for e in trace.events if e.kind == "words"]
    record.words = placed[-1]["report"] if placed else []
    record.poster_file = placed[-1]["file"] if placed else None
    record.steps = len(record.tools)
    record.input_tokens = sum(m["input_tokens"] for m in models)
    record.output_tokens = sum(m["output_tokens"] for m in models)
    record.cost_usd = cost_of(trace)
    record.seconds = round(seconds, 1)


def run_chat(case: Case, attempt: int, run: str, skill: str, model_label: str, settings, model, run_main) -> Record:
    record = Record(run=run, case=case.id, chat=case.chat, brand=case.brand, language=case.language, attempt=attempt, skill=skill, model=model_label)
    # A fresh id every time: a run recorded again under the same name must never see the old run's conversations.
    # LaunchKit allows at most 32 characters, so the run's name stays in the record, not in the id.
    session = f"ev-{case.id[:16]}-{attempt}-{uuid.uuid4().hex[:6]}"
    record.session = session
    first, second = Trace(), Trace()
    began = time.perf_counter()
    try:  # turn 1: the English poster
        english = run_main(Request(workspace_id=case.brand, user_id=case.user, session_id=session, text=case.turn1), settings=settings, model=model, trace=first, approve=lambda *a: True)
        record.english = spec_of(english)
        if record.english is None:
            record.turn1_error = "turn 1 gave no poster: " + (english.reply or "")[:200]
    except Exception as exc:
        record.turn1_error = f"{type(exc).__name__}: {exc}"
    if record.turn1_error:
        record.error = "no English poster to translate"
        return record
    if not case.turn2:  # an English case: turn 1 is the answer
        fill_turn2(record, english, first, time.perf_counter() - began)
        record.chat_cost_usd = record.cost_usd
        return record
    started = time.perf_counter()
    result = None
    try:  # turn 2: the translation, in the same chat
        result = run_main(Request(workspace_id=case.brand, user_id=case.user, session_id=session, text=case.turn2), settings=settings, model=model, trace=second, approve=lambda *a: True)
    except Exception as exc:  # a failed try is a result too: it is saved, and it counts as failed
        record.error = f"{type(exc).__name__}: {exc}"
    fill_turn2(record, result, second, time.perf_counter() - started)
    costs = [cost_of(first), record.cost_usd]
    record.chat_cost_usd = None if None in costs else round(sum(costs), 6)
    return record


def run_cases(cases: list[Case], *, times: int, skill: str, name: str | None = None, settings=default_settings, model=None, on_record=None) -> Path:
    """Every case, `times` times. skill is "off", "on" (version 3), or an earlier version kept in
    skills/translate_poster/versions/, e.g. "shorter". Returns the run file; each try is appended as it finishes."""
    from launchkit.agents.main_agent import run_main

    if skill not in ("off", "on") and not (SKILLS_DIR / TRANSLATION_SKILL / "versions" / f"{skill}.md").is_file():
        raise ValueError(f"skill is 'off', 'on' or a version in skills/{TRANSLATION_SKILL}/versions/, not {skill!r}")
    off = tuple(s for s in settings.skills_off if s != TRANSLATION_SKILL)
    versions = {k: v for k, v in settings.skill_versions.items() if k != TRANSLATION_SKILL}
    if skill not in ("off", "on"):  # another version, e.g. shorter: skills/translate_poster/versions/shorter.md
        versions[TRANSLATION_SKILL] = skill
    current = replace(settings, skills_off=off + ((TRANSLATION_SKILL,) if skill == "off" else ()), skill_versions=versions)
    name = name or f"{datetime.now():%Y%m%d-%H%M%S}-skill-{skill}"
    path = runs_dir(current) / f"{name}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    model_label = model.id if model is not None and hasattr(model, "id") else current.model
    with path.open("a", encoding="utf-8") as out:
        for case in cases:
            for attempt in range(1, times + 1):
                record = run_chat(case, attempt, name, skill, model_label, current, model, run_main)
                out.write(json.dumps(asdict(record), ensure_ascii=False) + "\n")
                out.flush()
                if on_record:
                    on_record(record)
    return path
