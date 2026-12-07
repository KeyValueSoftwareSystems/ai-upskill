"""Session 7: one simple page for the hands-on. Five parts, in the hands-on order. In each part you add what the
hands-on asks for, and it shows on the page at once:

  1 Error analysis      read the posters, add what goes wrong            evals/failures.yaml
  2 Code checks, rubric  see which code checks are written; add questions  launchkit/evals/scorers.py, evals/judge_questions.yaml
  3 LLM judge           add your own labels (the golden set), judge a run  evals/labels.yaml
  4 Dataset             add test cases and products                       evals/cases.yaml
  5 Baseline compare    compare two runs, or record a new run

It writes the same files as the CLI, so `uv run launchkit eval ...` sees every change. Judge and Run call the model.

Run it from the repo root:  uv run uvicorn evals_app.app:app --port 8020
"""

import importlib
import inspect
import re
import threading
import uuid
from dataclasses import replace
from pathlib import Path

import yaml
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from launchkit.evals import scorers
from launchkit.evals.cases import CASES_FILE, load_cases
from launchkit.evals.compare import compare, run_facts, score_run, summarize
from launchkit.evals.judge import LABELS_FILE, QUESTIONS_FILE, agreement, find_judge, judge_run, load_labels, load_questions, model_asker
from launchkit.evals.runner import RECORDED_DIR, find_run, read_run, run_cases, runs_dir
from launchkit.settings import ROOT, settings

HERE = Path(__file__).resolve().parent
FAILURES_FILE = ROOT / "evals" / "failures.yaml"
app = FastAPI(title="LaunchKit evals")
ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")
WRITE = threading.Lock()


def _cases() -> dict:
    return {c.id: c for c in load_cases()[1]}


def _records(run: str) -> list[dict]:
    try:
        return read_run(find_run(run))
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))


def _judged(run: str) -> list[dict]:
    path = find_judge(run)
    return read_run(path) if path else []


def _header(path: Path) -> str:
    """The comment lines at the top of a file, kept when the page writes it again."""
    if not path.exists():
        return ""
    lines = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("#"):
            break
        lines.append(line)
    return "\n".join(lines) + "\n" if lines else ""


def _quote(text: str) -> str:
    return yaml.safe_dump(text, allow_unicode=True, width=10_000, default_style='"').strip()


@app.get("/", response_class=HTMLResponse)
def index():
    return (HERE / "index.html").read_text(encoding="utf-8")


@app.get("/api/runs")
def runs():
    names = []
    for folder in (runs_dir(), RECORDED_DIR):
        if folder.is_dir():
            for path in sorted(folder.glob("*.jsonl")):
                if not path.stem.endswith("-judge") and path.stem not in names:
                    names.append(path.stem)
    return {"runs": names, "model": settings.model}


@app.get("/poster")
def poster(path: str):
    file = (ROOT / path).resolve()
    if not any(file.is_relative_to(b) for b in (ROOT.resolve(), settings.data_dir.resolve())) or file.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
        raise HTTPException(403, "not a poster")
    if not file.is_file():
        raise HTTPException(404, "no such poster")
    return FileResponse(file)


# ---------- 1 error analysis ----------

@app.get("/api/posters")
def posters(run: str):
    """The translated posters of a run (text-only answers left out: there is no poster to read)."""
    out = []
    for r in _records(run):
        spec = r.get("spec") or {}
        if r["language"] == "English" or r.get("turn1_error") or spec.get("headline") is None:
            continue
        out.append({"key": f"{r['case']}#{r['attempt']}", "language": r["language"], "brand": r["brand"],
                    "english": r.get("english") or {}, "answer": spec, "words": r.get("words") or [],
                    "poster": f"/poster?path={r['poster_file']}" if r.get("poster_file") else None})
    return {"run": run, "posters": out}


def _failures() -> list[dict]:
    if not FAILURES_FILE.exists():
        return []
    return (yaml.safe_load(FAILURES_FILE.read_text(encoding="utf-8")) or {}).get("failures") or []


def _save_failures(items: list[dict]):
    head = _header(FAILURES_FILE) or ("# Step 2, error analysis: what goes wrong in the translated posters, one line each.\n"
                                      "# Each failure later gets a check: code for what code can decide, a judge question for the rest.\n")
    FAILURES_FILE.write_text(head + yaml.safe_dump({"failures": items}, allow_unicode=True, sort_keys=False, width=10_000), encoding="utf-8")


class Failure(BaseModel):
    poster: str
    what: str
    kind: str = ""


@app.get("/api/failures")
def failures():
    return {"failures": _failures()}


@app.post("/api/failures")
def add_failure(f: Failure):
    if not f.what.strip():
        raise HTTPException(400, "write what goes wrong")
    with WRITE:
        items = _failures()
        items.append({"poster": f.poster, "what": f.what.strip(), "kind": f.kind.strip()})
        _save_failures(items)
    return failures()


@app.delete("/api/failures/{index}")
def remove_failure(index: int):
    with WRITE:
        items = _failures()
        if not 0 <= index < len(items):
            raise HTTPException(404, "no such failure")
        items.pop(index)
        _save_failures(items)
    return failures()


# ---------- 2 code checks and a rubric ----------

def _checks():
    importlib.reload(scorers)  # the room edits scorers.py while the page runs
    out = []
    for fn in scorers.CHECKS:
        try:
            written = "raise NotImplementedError" not in inspect.getsource(fn)
        except OSError:
            written = True
        out.append({"name": fn.__name__, "doc": (fn.__doc__ or "").strip().split("\n")[0], "written": written})
    return out


@app.get("/api/rubric")
def rubric():
    return {"questions": load_questions(), "checks": _checks()}


class Question(BaseModel):
    id: str
    question: str
    pass_when: str
    sees_picture: bool = False


def _write_questions(rows: list[dict]):
    body = yaml.safe_dump({"questions": rows}, allow_unicode=True, sort_keys=False, width=10_000) if rows else "questions: []\n"
    QUESTIONS_FILE.write_text(_header(QUESTIONS_FILE) + body, encoding="utf-8")


@app.post("/api/questions")
def add_question(q: Question):
    if not re.match(r"^[a-z][a-z0-9_]*$", q.id):
        raise HTTPException(400, "the id is lower case letters, digits and _, for example same_meaning")
    if q.pass_when not in ("yes", "no"):
        raise HTTPException(400, "a pass is yes or no")
    if not q.question.strip():
        raise HTTPException(400, "write the question")
    with WRITE:
        rows = load_questions()
        if any(r["id"] == q.id for r in rows):
            raise HTTPException(400, f"a question called {q.id} exists")
        row = {"id": q.id, "question": q.question.strip(), "pass_when": q.pass_when}
        if q.sees_picture:
            row["sees_picture"] = True
        _write_questions(rows + [row])
    return rubric()


@app.delete("/api/questions/{qid}")
def remove_question(qid: str):
    with WRITE:
        rows = load_questions()
        if not any(r["id"] == qid for r in rows):
            raise HTTPException(404, f"no question {qid}")
        _write_questions([r for r in rows if r["id"] != qid])
    return rubric()


# ---------- 3 llm judge: the golden set ----------

def _label_notes() -> dict:
    notes, last = {}, None
    if not LABELS_FILE.exists():
        return notes
    for line in LABELS_FILE.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if line.startswith("  #"):
            last = s.lstrip("# ").strip()
        elif line.startswith("  ") and ":" in s:
            if last:
                notes[s.split(":")[0].strip().strip('"')] = last
            last = None
    return notes


def _write_labels(run: str, labels: dict, notes: dict):
    lines = [_header(LABELS_FILE).rstrip("\n"), f"run: {run}", "labels:" if labels else "labels: {}"]
    for key, answers in labels.items():
        if notes.get(key):
            lines.append(f"  # {notes[key]}")
        lines.append(f"  {_quote(key)}: {{{', '.join(f'{q}: {_quote(str(a))}' for q, a in answers.items())}}}")
    LABELS_FILE.write_text("\n".join(line for line in lines if line != "") + "\n", encoding="utf-8")


@app.get("/api/labels")
def labels():
    run, marks = load_labels()
    return {"run": run, "labels": marks, "notes": _label_notes()}


class Label(BaseModel):
    run: str
    poster: str
    answers: dict[str, str]
    note: str = ""
    replace_other_run: bool = False


@app.post("/api/labels")
def add_label(body: Label):
    answers = {q: a for q, a in body.answers.items() if a in ("yes", "no")}
    if not answers:
        raise HTTPException(400, "answer at least one question")
    with WRITE:
        run, marks = load_labels()
        notes = _label_notes()
        if marks and run != body.run:
            if not body.replace_other_run:
                raise HTTPException(409, f"The golden set holds {len(marks)} labels for the run {run}. Labels for {body.run} replace them.")
            marks, notes = {}, {}
        marks[body.poster] = answers
        if body.note.strip():
            notes[body.poster] = body.note.strip().replace("\n", " ")
        _write_labels(body.run, marks, notes)
    return labels()


@app.delete("/api/labels/{key}")
def remove_label(key: str):
    with WRITE:
        run, marks = load_labels()
        notes = _label_notes()
        if key not in marks:
            raise HTTPException(404, f"no label for {key}")
        marks.pop(key)
        notes.pop(key, None)
        _write_labels(run, marks, notes)
    return labels()


@app.get("/api/agreement")
def judge_vs_labels(run: str):
    labelled_run, marks = load_labels()
    judged = _judged(run)
    out = {"run": run, "judged": len(judged), "labelled_run": labelled_run, "labelled": len(marks), "agreement": {}, "differ": []}
    if not marks or labelled_run != run or not judged:
        return out
    out["agreement"] = {q: {"same": a, "total": n} for q, (a, n) in agreement(judged, marks).items()}
    for row in judged:
        mine = (marks.get(f"{row['case']}#{row['attempt']}") or {}).get(row["question"])
        if mine is not None and row["answer"] != str(mine).lower():
            out["differ"].append({"poster": f"{row['case']}#{row['attempt']}", "question": row["question"],
                                  "judge": row["answer"], "label": str(mine).lower(), "reason": row.get("reason", "")})
    return out


# ---------- 4 dataset ----------

@app.get("/api/cases")
def cases():
    version, listed = load_cases()
    chats = (yaml.safe_load(CASES_FILE.read_text(encoding="utf-8")) or {}).get("chats", {})
    return {"version": version, "chats": chats, "cases": [
        {"id": c.id, "chat": c.chat, "brand": c.brand, "language": c.language, "turn2": c.turn2,
         "names": list(c.names), "banned": list(c.banned)} for c in listed]}


def _save_cases(text: str, raise_version: bool = True):
    old = CASES_FILE.read_text(encoding="utf-8")
    if raise_version:
        text = re.sub(r"^version:\s*(\d+)", lambda m: f"version: {int(m.group(1)) + 1}", text, count=1, flags=re.M)
    CASES_FILE.write_text(text, encoding="utf-8")
    try:
        load_cases()
    except Exception as e:
        CASES_FILE.write_text(old, encoding="utf-8")
        raise HTTPException(400, f"the test list would not load: {e}")


class NewChat(BaseModel):
    id: str
    brand: str
    turn1: str
    names: list[str]


class NewCase(BaseModel):
    chat: str
    language: str
    turn2: str = ""
    banned: list[str] = []


@app.post("/api/chats")
def add_chat(chat: NewChat):
    if not ID.match(chat.id):
        raise HTTPException(400, "the chat id is lower case letters, digits and dashes, for example f1")
    if not chat.turn1.strip() or not [n for n in chat.names if n.strip()]:
        raise HTTPException(400, "write the request and the product name")
    with WRITE:
        if chat.id in cases()["chats"]:
            raise HTTPException(400, f"a chat called {chat.id} exists")
        text = CASES_FILE.read_text(encoding="utf-8")
        brand = chat.brand.strip().lower()
        user = {"harbor": "maya", "ember": "jonas", "alder": "agency-manager"}.get(brand, "maya")  # as in the chats above
        block = (f"  {chat.id}:\n    brand: {brand}\n    user: {user}\n    turn1: {_quote(chat.turn1.strip())}\n"
                 f"    names: [{', '.join(_quote(n.strip()) for n in chat.names if n.strip())}]\n")
        at = text.index("\ncases:")
        _save_cases(text[:at].rstrip("\n") + "\n" + block + text[at:], raise_version=False)
    return cases()


@app.post("/api/cases")
def add_case(case: NewCase):
    with WRITE:
        data = cases()
        if case.chat not in data["chats"]:
            raise HTTPException(400, f"no chat called {case.chat}")
        language = case.language.strip().capitalize()
        if not language:
            raise HTTPException(400, "write the language")
        base = f"{case.chat}-{language.lower()}" + ("-banned" if [b for b in case.banned if b.strip()] else "")
        new_id, n = base, 2
        while any(c["id"] == new_id for c in data["cases"]):
            new_id, n = f"{base}-{n}", n + 1
        parts = [f"id: {new_id}", f"chat: {case.chat}", f"language: {language}"]
        if case.turn2.strip():
            parts.append(f"turn2: {_quote(case.turn2.strip())}")
        banned = [b.strip() for b in case.banned if b.strip()]
        if banned:
            parts.append(f"banned: [{', '.join(_quote(b) for b in banned)}]")
        _save_cases(CASES_FILE.read_text(encoding="utf-8").rstrip("\n") + "\n  - {" + ", ".join(parts) + "}\n")
    return cases()


@app.delete("/api/cases/{case_id}")
def remove_case(case_id: str):
    with WRITE:
        text = CASES_FILE.read_text(encoding="utf-8")
        new = re.sub(r"^  - \{id: " + re.escape(case_id) + r",.*\}\n", "", text, count=1, flags=re.M)
        if new == text:
            raise HTTPException(404, f"no case {case_id}")
        _save_cases(new)
    return cases()


# ---------- scores, and 5 baseline compare ----------

def _score(run: str, keep: set[str] | None = None):
    importlib.reload(scorers)
    records, judged = _records(run), _judged(run)
    if keep is not None:
        records = [r for r in records if r["case"] in keep]
        judged = [r for r in judged if r["case"] in keep]
    return records, summarize(score_run(records, _cases(), judged))


@app.get("/api/score")
def score(run: str):
    records, summary = _score(run)
    return {"run": run, "facts": run_facts(records), "summary": summary, "judged": bool(find_judge(run))}


@app.get("/api/compare")
def compare_runs(a: str, b: str):
    shared = {r["case"] for r in _records(a)} & {r["case"] for r in _records(b)}
    if not shared:
        raise HTTPException(400, f"{a} and {b} have no case in common")
    rec_a, sum_a = _score(a, shared)
    rec_b, sum_b = _score(b, shared)
    return {"a": a, "b": b, "cases": len(shared), "rows": compare(sum_a, sum_b)}


# ---------- jobs that call the model: judge a run, record a run ----------

JOBS: dict[str, dict] = {}


def _job(work) -> str:
    job = {"id": uuid.uuid4().hex[:8], "lines": [], "done": False, "error": None, "result": None}
    JOBS[job["id"]] = job

    def go():
        try:
            job["result"] = work(job["lines"].append)
        except Exception as e:
            job["error"] = f"{type(e).__name__}: {e}"
        finally:
            job["done"] = True

    threading.Thread(target=go, daemon=True).start()
    return job["id"]


class JudgeBody(BaseModel):
    run: str
    model: str = ""


@app.post("/api/judge")
def start_judge(body: JudgeBody):
    questions = load_questions()
    if not questions:
        raise HTTPException(400, "add a judge question in step 3 first")
    records = _records(body.run)
    current = replace(settings, model=body.model.strip()) if body.model.strip() else settings

    def work(log):
        log(f"judging {body.run}: {len(questions)} questions for each poster. The first answer can take a minute.")
        judge_run(body.run, records, _cases(), questions, model_asker(current), settings=current,
                  on_answer=lambda row: log(f"{row['case']}#{row['attempt']}  {row['question']}: {row['answer']}"))
        log("done")
        return body.run

    return {"job": _job(work)}


class RunBody(BaseModel):
    skill: str = "off"
    times: int = 3
    name: str
    model: str = ""


@app.post("/api/record")
def start_run(body: RunBody):
    if not ID.match(body.name.strip()):
        raise HTTPException(400, "name the run: lower case letters, digits and dashes, for example baseline")
    if not 1 <= body.times <= 5:
        raise HTTPException(400, "tries is 1 to 5")
    chosen = list(_cases().values())
    current = replace(settings, model=body.model.strip()) if body.model.strip() else settings

    def work(log):
        log(f"{len(chosen)} cases x {body.times}, skill {body.skill}, model {current.model}. The first chat can take a minute.")
        path = run_cases(chosen, times=body.times, skill=body.skill, name=body.name.strip(), settings=current,
                         on_record=lambda r: log(f"{r.case}#{r.attempt}  {'failed' if r.error else 'poster' if r.spec else 'text only'}"))
        log(f"saved as the run {path.stem}")
        return path.stem

    return {"job": _job(work)}


@app.get("/api/jobs/{job_id}")
def job(job_id: str, since: int = 0):
    j = JOBS.get(job_id)
    if j is None:
        raise HTTPException(404, "no such job")
    return {"done": j["done"], "error": j["error"], "result": j["result"], "lines": j["lines"][since:], "total": len(j["lines"])}
