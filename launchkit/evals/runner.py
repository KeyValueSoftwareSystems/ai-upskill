"""Runs the test list through LaunchKit's main agent and saves every answer, one JSON line per try.

    uv run launchkit eval run --skill off --times 3
    uv run launchkit eval run --skill on --cases hindi --times 1 --name hindi-check

A run is only a record of what the agent did: the poster it gave back, the tools it called, the tokens, the cost and the
time. Nothing is scored here. Scoring reads the file afterwards (compare.py), so the same run can be scored again when
a check or a judge question changes, without paying for the model again.

Every try is a fresh conversation (its own session id), so one try never sees another.
"""

import json
import time
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from pathlib import Path

from launchkit.adapters.pricing import cost_usd
from launchkit.brands.request import Request
from launchkit.evals.cases import Case
from launchkit.settings import ROOT, settings as default_settings
from launchkit.trace import Trace

# The skill the eval switches off and on. Change it here if the skill folder has another name.
TRANSLATION_SKILL = "translate_poster"

RECORDED_DIR = ROOT / "evals" / "runs"


@dataclass
class Record:
    run: str
    case: str
    brand: str
    language: str
    attempt: int
    skill: str
    model: str
    reply: str = ""
    spec: dict | None = None
    tools: list[str] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    steps: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None
    seconds: float = 0.0
    error: str | None = None


def runs_dir(settings=default_settings) -> Path:
    return settings.data_dir / "evals"


def find_run(name: str, settings=default_settings) -> Path:
    """A run by file path, by name in evals/runs/ (the recorded runs), or by name in data/evals/ (your own runs)."""
    for path in (Path(name), RECORDED_DIR / f"{name}.jsonl", runs_dir(settings) / f"{name}.jsonl"):
        if path.is_file():
            return path
    raise FileNotFoundError(f"no run called {name!r} in {RECORDED_DIR.relative_to(ROOT)} or {runs_dir(settings)}")


def read_run(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def record_from(case: Case, attempt: int, run: str, skill: str, model: str, result, trace: Trace, seconds: float) -> Record:
    models = [e.detail for e in trace.events if e.kind == "model"]
    costs = [cost_usd(m["model"], m["input_tokens"], m["cached_tokens"], m["output_tokens"]) for m in models]
    tools = [e.detail["name"] for e in trace.tool_calls()]
    spec = None
    if result is not None and result.spec is not None:
        spec = {k: v for k, v in result.spec.model_dump().items() if k in ("headline", "subheadline", "body", "image_prompt")}
    return Record(
        run=run,
        case=case.id,
        brand=case.brand,
        language=case.language,
        attempt=attempt,
        skill=skill,
        model=model,
        reply=result.reply if result is not None else "",
        spec=spec,
        tools=tools,
        skills=[str(e.detail["arguments"].get("name")) for e in trace.tool_calls("run_skill")],
        steps=len(tools),
        input_tokens=sum(m["input_tokens"] for m in models),
        output_tokens=sum(m["output_tokens"] for m in models),
        cost_usd=None if not costs or None in costs else round(sum(costs), 6),
        seconds=round(seconds, 1),
    )


def run_cases(cases: list[Case], *, times: int, skill: str, name: str | None = None, settings=default_settings, model=None, on_record=None) -> Path:
    """Every case, `times` times. skill is "off" or "on". Returns the run file; each try is appended as it finishes."""
    from launchkit.agents.main_agent import run_main

    if skill not in ("off", "on"):
        raise ValueError("skill is 'off' or 'on'")
    off = tuple(s for s in settings.skills_off if s != TRANSLATION_SKILL)
    current = replace(settings, skills_off=off + ((TRANSLATION_SKILL,) if skill == "off" else ()))
    name = name or f"{datetime.now():%Y%m%d-%H%M%S}-skill-{skill}"
    path = runs_dir(current) / f"{name}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    model_label = model.id if model is not None and hasattr(model, "id") else current.model
    with path.open("a", encoding="utf-8") as out:
        for case in cases:
            for attempt in range(1, times + 1):
                trace = Trace()
                req = Request(workspace_id=case.brand, user_id="eval", session_id=f"eval-{name}-{case.id}-{attempt}", text=case.request_text())
                started = time.perf_counter()
                result, error = None, None
                try:
                    result = run_main(req, settings=current, model=model, trace=trace, approve=lambda *a: True)
                except Exception as exc:  # a failed try is a result too: it is saved, and it counts as failed
                    error = f"{type(exc).__name__}: {exc}"
                record = record_from(case, attempt, name, skill, model_label, result, trace, time.perf_counter() - started)
                record.error = error
                out.write(json.dumps(asdict(record), ensure_ascii=False) + "\n")
                out.flush()
                if on_record:
                    on_record(record)
    return path
