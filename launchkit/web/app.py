import asyncio
import json
import re
import threading
import time
import uuid
from dataclasses import asdict, replace
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from queue import Queue

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi import Path as UrlPart
from fastapi import Request as HttpRequest
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from launchkit.agents.main_agent import run_main
from launchkit.brands.onboard import onboard_workspace
from launchkit.brands.request import Request, UnknownWorkspace, resolve_workspace_id
from launchkit.brands.users import list_logins
from launchkit.files.paths import OutsideWorkspace, resolve_in_workspace
from launchkit.files.record import entries
from launchkit.files.workspace import for_request
from launchkit.guardrails.poster_check import SpecError
from launchkit.jobs.record import current as current_job, events_after
from launchkit.jobs.runner import start_job, stop_job
from launchkit.jobs.steps import resume_jobs
from launchkit.knowledge.brand_library import asset_path, read_library, workspace_root
from launchkit.mcp.servers.notion import NotionServer, connected, log_in
from launchkit.memory.attached_pictures import Pictures
from launchkit.memory.memory_view import memory_view
from launchkit.settings import settings
from launchkit.tools.catalogue import built
from launchkit.trace import Trace

app = FastAPI(title="LaunchKit")
HERE = Path(__file__).parent
RUNS: dict[str, Queue] = {}
ASKS: dict[str, tuple[threading.Event, dict]] = {}
DONE = object()
LOGINS_OPEN: dict[str, tuple[asyncio.AbstractEventLoop, asyncio.Future]] = {}
CONNECTING: dict[str, str] = {}
ASK_WAIT = 300
MEDIA = {".png", ".jpg", ".jpeg", ".webp", ".mp3", ".wav"}
CSV_LIMIT = 5 * 1024 * 1024  # a csv file attached on the chat page (Session 5)
SESSION_ID = re.compile(r"[A-Za-z0-9_-]{1,32}")  # a conversation id: the seeded ones (k7c1, t3a9) are not six hex characters
USER_ID = r"^[a-z0-9-]{1,32}$"  # a login name; it becomes a folder name under data/, so nothing else is accepted
JOB_ID = r"^j[0-9]{1,6}$"


class RunBody(BaseModel):
    workspace_id: str
    user_id: str = Field(pattern=USER_ID)
    text: str
    model: str | None = None
    session_id: str | None = None
    attached: list[str] = []
    job_id: str | None = None  # set when the turn runs as a job (Session 5)


class Answer(BaseModel):
    allow: bool


class Person(BaseModel):
    workspace_id: str
    user_id: str = Field(pattern=USER_ID)


BOOT = uuid.uuid4().hex  # new each time the server starts, so the page can tell it restarted


@app.get("/boot")
def boot():
    """What the page polls to reload itself: changes when the server restarts after a code change, or index.html changes."""
    return {"id": f"{BOOT}-{(HERE / 'index.html').stat().st_mtime_ns}"}


@app.get("/", response_class=HTMLResponse)
def index():
    return (HERE / "index.html").read_text(encoding="utf-8")


@app.get("/workspaces")
def workspaces():
    return sorted(p.name for p in settings.workspaces_dir.iterdir() if p.is_dir())


@app.get("/logins")
def logins():
    return list_logins(settings)


def _conversation_dir(workspace_id: str, user_id: str) -> Path:
    safe = Path(workspace_id).name, Path(user_id).name
    folder = settings.data_dir / "conversations" / safe[0] / safe[1]
    older = folder.with_suffix(".json")
    if older.is_file():
        data = json.loads(older.read_text(encoding="utf-8"))
        folder.mkdir(parents=True, exist_ok=True)
        older.rename(folder / f"{data['session_id']}.json")
    return folder


def _conversations(workspace_id: str, user_id: str) -> list[Path]:
    folder = _conversation_dir(workspace_id, user_id)
    return sorted(folder.glob("*.json"), key=lambda path: path.stat().st_mtime, reverse=True) if folder.is_dir() else []


def _load_conversation(workspace_id: str, user_id: str, session_id: str | None = None) -> dict:
    saved = _conversations(workspace_id, user_id)
    if session_id and SESSION_ID.fullmatch(session_id):
        saved = [path for path in saved if path.stem == session_id]
    if saved:
        return json.loads(saved[0].read_text(encoding="utf-8"))
    return {"session_id": uuid.uuid4().hex[:6], "turns": []}


def _save_conversation(workspace_id: str, user_id: str, data: dict):
    folder = _conversation_dir(workspace_id, user_id)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{data['session_id']}.json").write_text(json.dumps(data, indent=2), encoding="utf-8")


def _with_list(workspace_id: str, user_id: str, data: dict) -> dict:
    """The conversation plus every saved one for this person at this brand, newest first, for the picker."""
    listed = []
    for path in _conversations(workspace_id, user_id):
        turns = json.loads(path.read_text(encoding="utf-8"))["turns"]
        first = next((t["text"] for t in turns if t.get("role") == "user"), "")
        listed.append({"session_id": path.stem, "first": first[:60], "updated": path.stat().st_mtime})
    return {**data, "conversations": listed}


@app.get("/conversations/{workspace_id}/{user_id}")
def conversation(workspace_id: str, user_id: str, session_id: str | None = None):
    data = _load_conversation(workspace_id, user_id, session_id)
    _save_conversation(workspace_id, user_id, data)
    return _with_list(workspace_id, user_id, data)


@app.post("/conversations/{workspace_id}/{user_id}/new")
def new_conversation(workspace_id: str, user_id: str):
    data = {"session_id": uuid.uuid4().hex[:6], "turns": []}
    _save_conversation(workspace_id, user_id, data)
    return _with_list(workspace_id, user_id, data)


@app.post("/run")
def start_run(body: RunBody):
    """Start a turn. The turn is a job (launchkit/jobs, ready-made): it runs apart from this request, and a message to a
    conversation that already has a job running waits for it."""
    if built(start_job):
        return start_job(settings, body.model_dump(), run_turn)
    run_id = uuid.uuid4().hex[:8]
    queue: Queue = Queue()
    RUNS[run_id] = queue
    threading.Thread(target=_worker, args=(body, queue), daemon=True).start()
    return {"run_id": run_id}


def ask_on_page(emit):
    """The page's version of ask_in_terminal: the run stops, the chat shows Allow and Deny, and the answer comes back
    through /answer. No answer in five minutes counts as no. `emit` is where the question goes: the page's queue
    when there are no jobs, a job's log when there are."""
    emit = getattr(emit, "put", emit)

    def approve(name: str, inputs: dict) -> bool:
        ask_id = uuid.uuid4().hex[:8]
        answered, answer = threading.Event(), {"allow": False}
        ASKS[ask_id] = (answered, answer)
        emit({"type": "ask", "id": ask_id, "name": name, "inputs": inputs})
        answered.wait(ASK_WAIT)
        ASKS.pop(ask_id, None)
        return answer["allow"]

    return approve


@app.post("/answer/{ask_id}")
def answer(ask_id: str, body: Answer):
    if ask_id not in ASKS:
        raise HTTPException(404, "that question is no longer open")
    answered, answer = ASKS[ask_id]
    answer["allow"] = body.allow
    answered.set()
    return {"ok": True}


def new_files(current, since: float) -> list[str]:
    """Pictures and sounds the run wrote under data/, as page addresses."""
    found = [p for p in current.data_dir.rglob("*") if p.suffix.lower() in MEDIA and p.stat().st_mtime >= since]
    return [f"/files/{p.relative_to(current.data_dir).as_posix()}" for p in sorted(found)]


def listed_files(current, req: Request, message: str, kept=(), since: float = 0.0) -> list[str]:
    """What this turn produced, as page addresses.

    Before the workspace exists (for_request is not built yet) there is no record, so the page lists the old way: every
    picture and sound written under data/ since the turn began. Once it exists the list is read from the record:
    the artifact entries for this message, drafts in work/ left out, plus a poster the run kept from an earlier turn.
    Every address goes through the conversation's own download route.
    """
    if not built(for_request):
        return new_files(current, since) + [f"/files/{p.relative_to(current.data_dir).as_posix()}" for p in kept]
    ws = for_request(req, current)
    root = ws.root.resolve()
    paths = [e.path for e in entries(ws.root) if e.message == message and not e.path.startswith("work/")]
    for path in kept:
        real = Path(path).resolve()
        if real.is_relative_to(root) and real.exists():
            paths.append(real.relative_to(root).as_posix())
    return list(dict.fromkeys(f"/workspace/{ws.brand}/{ws.conversation}/{path}" for path in paths))


def _made_before_failing(current, req: Request, message: str) -> list[str]:
    """What a turn that died partway had already produced. The record is written as each file is written, so it is
    there when a list assembled after a successful run would not be."""
    if not built(for_request):
        return []
    try:
        return listed_files(current, req, message)
    except Exception:
        return []


def refuse_bad_workspace(body: RunBody, current) -> str | None:
    """Step 4's check, run before any conversation file is opened, so a bad id never reads or rewrites another brand's history."""
    try:
        resolve_workspace_id(Request(workspace_id=body.workspace_id, user_id=body.user_id, session_id="check", text=body.text), current)
    except UnknownWorkspace as error:
        return str(error)
    return None


def _echo(trace: Trace, heading: str):
    """Print the trace in the terminal that runs `launchkit ui`, line by line as it happens, the same lines as the Trace tab."""
    print(f"\n{heading}", flush=True)
    trace.listeners.append(lambda event: print("  " + trace.line(event), flush=True))


def _worker(body: RunBody, queue: Queue):
    """A turn as it ran before Session 5's jobs: inside the request that started it, reporting only to that page."""
    try:
        run_turn(body.model_dump(), queue.put)
    finally:
        queue.put(DONE)


def run_turn(body: dict, emit, hooks=()):
    """One turn, start to end: the message goes into the conversation, the main agent runs, and the reply or the error
    goes into the conversation too. Every event, trace lines included, goes to emit.

    Without jobs, emit puts events on the page's queue. A job's runner calls this with emit writing to the job's event
    log, and hooks, Agno tool hooks the main agent adds to its own: the job's Stop and its steps. A job's message is the job's id, so a job that starts again after a restart records its files against the
    same message, and its message is not added to the conversation twice.
    """
    body = RunBody(**body)
    trace = Trace()
    trace.listeners.append(lambda event: emit({"type": "trace", "kind": event.kind, "detail": event.detail, "line": trace.line(event)}))
    _echo(trace, f'run · {body.workspace_id} · {body.user_id} · "{body.text}"' + (f" · job {body.job_id}" if body.job_id else ""))
    current = replace(settings, model=body.model) if body.model else settings
    refusal = refuse_bad_workspace(body, current)
    if refusal:
        emit({"type": "error", "kind": "UnknownWorkspace", "message": refusal})
        return
    conversation = _load_conversation(body.workspace_id, body.user_id, body.session_id)
    req = Request(workspace_id=body.workspace_id, user_id=body.user_id, session_id=conversation["session_id"], text=body.text)
    last = conversation["turns"][-1] if conversation["turns"] else {}
    if not (body.job_id and last.get("job") == body.job_id):
        conversation["turns"].append({"role": "user", "text": body.text, "files": body.attached, **({"job": body.job_id} if body.job_id else {})})
        _save_conversation(body.workspace_id, body.user_id, conversation)
    started = time.time()
    message = trace.message = body.job_id or uuid.uuid4().hex[:8]
    try:
        result = run_main(req, settings=current, trace=trace, approve=ask_on_page(emit), **({"hooks": hooks} if hooks else {}))
        answer = {
            "type": "result",
            "reply": result.reply,
            "files": listed_files(current, req, message, result.kept, since=started),
            "view": {"tool_tokens": result.view_tokens, "history_tokens": result.history_tokens, "seconds": round(result.seconds, 1)},
            "memory": {"tokens": result.memory_tokens},
        }
        conversation["turns"].append({"role": "assistant", "reply": answer["reply"], "files": answer["files"]})
        emit(answer)
    except (UnknownWorkspace, SpecError) as error:
        conversation["turns"].append({"role": "error", "kind": type(error).__name__, "message": str(error)})
        emit({"type": "error", "kind": type(error).__name__, "message": str(error), "errors": getattr(error, "errors", None)})
    except Exception as error:
        made = _made_before_failing(current, req, message)
        conversation["turns"].append({"role": "error", "kind": type(error).__name__, "message": str(error), "files": made})
        emit({"type": "error", "kind": type(error).__name__, "message": str(error), "files": made})
    finally:
        _save_conversation(body.workspace_id, body.user_id, conversation)


@app.post("/attach")
async def attach_picture(workspace_id: str = Form(...), user_id: str = Form(..., pattern=USER_ID), session_id: str = Form(...), picture: UploadFile = File(...)):
    """The marketer attached a picture or a csv file to this conversation. The picture tools work on the newest picture.

    A csv file (Session 5) goes into the conversation's uploads/ as it is, where the file tools and the agent's code find
    it by name. It is not a picture, so the picture tools never see it."""
    try:
        resolve_workspace_id(Request(workspace_id=workspace_id, user_id=user_id, session_id=session_id, text="attach"), settings)
    except UnknownWorkspace as error:
        raise HTTPException(404, str(error))
    kind = Path(picture.filename or "").suffix.lower()
    if not SESSION_ID.fullmatch(session_id) or kind not in {".png", ".jpg", ".jpeg", ".webp", ".csv"}:
        raise HTTPException(400, "attach a .png, .jpg or .webp picture, or a .csv file, to a conversation")
    if kind == ".csv":
        data = await picture.read()
        if len(data) > CSV_LIMIT:
            raise HTTPException(400, f"that csv file is over {CSV_LIMIT // (1024 * 1024)} MB")
        ws = for_request(Request(workspace_id=workspace_id, user_id=user_id, session_id=session_id, text="attach"), settings)
        kept = ws.drawer("uploads") / Path(picture.filename).name
        kept.write_bytes(data)
        return {"name": kept.name, "url": f"/workspace/{ws.brand}/{ws.conversation}/{kept.relative_to(ws.root).as_posix()}"}
    pictures = Pictures(settings, workspace_id, user_id, session_id)
    kept = pictures.attach_bytes(Path(picture.filename).name, await picture.read())
    return {"name": kept.name, "url": f"/workspace/{pictures.files.brand}/{pictures.files.conversation}/{kept.relative_to(pictures.files.root).as_posix()}"}


@app.post("/onboard")
async def start_onboard(model: str = Form(""), workspace_id: str = Form(""), pdf: UploadFile = File(...)):
    workspace_id = workspace_id.strip() or None
    if workspace_id is not None:
        try:
            workspace_root(workspace_id, settings)
        except UnknownWorkspace as error:
            raise HTTPException(404, str(error))
    run_id = uuid.uuid4().hex[:8]
    queue: Queue = Queue()
    RUNS[run_id] = queue
    uploads = settings.data_dir / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    path = uploads / Path(pdf.filename or "brand-pack.pdf").name
    path.write_bytes(await pdf.read())
    threading.Thread(target=_onboard_worker, args=(path, workspace_id, model.strip() or None, queue), daemon=True).start()
    return {"run_id": run_id}


def _onboard_worker(path: Path, workspace_id: str | None, model: str | None, queue: Queue):
    trace = Trace()
    trace.listeners.append(lambda event: queue.put({"type": "trace", "kind": event.kind, "detail": event.detail, "line": trace.line(event)}))
    _echo(trace, f"onboard · {workspace_id or 'new brand'} · {path.name}")
    current = replace(settings, model=model) if model else settings
    try:
        written = onboard_workspace(path, workspace_id=workspace_id, settings=current, trace=trace)
        files = {p.name: p.read_text(encoding="utf-8") for p in written if p.name != "brand-book.md"}
        queue.put({"type": "onboarded", "workspace_id": written[0].parent.name, "files": files})
    except (UnknownWorkspace, ValueError) as error:
        queue.put({"type": "error", "kind": type(error).__name__, "message": str(error)})
    except Exception as error:
        queue.put({"type": "error", "kind": type(error).__name__, "message": str(error)})
    finally:
        queue.put(DONE)


@app.get("/library/{workspace_id}")
def library(workspace_id: str):
    try:
        return read_library(workspace_id, settings)
    except UnknownWorkspace as error:
        raise HTTPException(404, str(error))


@app.get("/library/{workspace_id}/assets/{name}")
def library_asset(workspace_id: str, name: str):
    try:
        return FileResponse(asset_path(workspace_id, name, settings))
    except (UnknownWorkspace, FileNotFoundError):
        raise HTTPException(404)


@app.get("/events/{run_id}")
async def events(run_id: str):
    queue = RUNS.get(run_id)
    if queue is None:
        raise HTTPException(404, "unknown run")

    async def stream():
        loop = asyncio.get_running_loop()
        while True:
            item = await loop.run_in_executor(None, queue.get)
            if item is DONE:
                RUNS.pop(run_id, None)
                yield "event: done\ndata: {}\n\n"
                return
            yield f"data: {json.dumps(item, default=str)}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.get("/jobs/now/{workspace_id}/{session_id}")
def job_now(workspace_id: str, session_id: str):
    """The job running in this conversation, if any, so a page that was reloaded can pick it up again."""
    if not built(current_job):
        raise HTTPException(404, "jobs are not available")
    job = current_job(settings, workspace_id, session_id)
    return {"job": asdict(job) if job else None}


@app.post("/jobs/{job_id}/stop")
def job_stop(job_id: str = UrlPart(pattern=JOB_ID)):
    if not built(stop_job):
        raise HTTPException(404, "jobs are not available")
    return {"status": stop_job(settings, job_id).status}


@app.get("/jobs/{job_id}/events")
async def job_events(request: HttpRequest, job_id: str = UrlPart(pattern=JOB_ID), after: int = 0):
    """A job's events from number `after` on, then each new one as it happens. A page that reconnects says where it got
    to, in the after= address or in the Last-Event-ID header the browser sends by itself, and misses nothing."""
    if not built(events_after):
        raise HTTPException(404, "jobs are not available")
    last = request.headers.get("last-event-id", "")
    seen = max(after, int(last)) if last.isdigit() else after

    async def stream():
        seq = seen
        while True:
            for event in events_after(settings, job_id, seq):
                seq = event["seq"]
                yield f"id: {seq}\ndata: {json.dumps(event, default=str)}\n\n"
                if event.get("type") == "end":
                    yield "event: done\ndata: {}\n\n"
                    return
            await asyncio.sleep(0.3)

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.on_event("startup")
def resume_on_start():
    """A job the last server left running starts again, from where its steps had got to."""
    if built(resume_jobs):
        for job_id in resume_jobs(settings, run_turn):
            print(f"resumed job {job_id}", flush=True)


@app.get("/outputs/{name}")
def output(name: str):
    if built(for_request):  # with a workspace every file is served through its conversation's own route
        raise HTTPException(404)
    path = settings.data_dir / "outputs" / Path(name).name
    if not path.exists():
        raise HTTPException(404)
    return FileResponse(path)


@app.get("/files/{name:path}")
def data_file(name: str):
    if built(for_request):
        raise HTTPException(404)
    root = settings.data_dir.resolve()
    path = (root / name).resolve()
    if not path.is_relative_to(root) or path.suffix.lower() not in MEDIA or not path.exists():
        raise HTTPException(404)
    return FileResponse(path)


@app.get("/workspace/{brand}/{session_id}/{name:path}")
def workspace_file(brand: str, session_id: str, name: str):
    """Download one file a conversation owns."""
    if not built(for_request):
        raise HTTPException(404)
    try:
        ws = for_request(Request(workspace_id=brand, session_id=session_id, text="download"), settings)
        path = resolve_in_workspace(ws.root, name)
    except (UnknownWorkspace, ValueError, OutsideWorkspace):
        raise HTTPException(404)
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path)


@app.get("/connections/{workspace_id}/{user_id}")
def connections(workspace_id: str, user_id: str = UrlPart(pattern=USER_ID)):
    """What this person has connected, for the header button."""
    return {"board": settings.board, "notion": connected(settings, user_id), "status": CONNECTING.get(user_id, "")}


@app.post("/connect/notion")
def connect_notion(body: Person, request: HttpRequest):
    """Start this person's Notion login: the page opens the address this returns, Notion sends the browser back to
    /connect/notion/callback, and the login is done. Connecting writes nothing to their Notion."""
    redirect_uri = f"{str(request.base_url).rstrip('/')}/connect/notion/callback"
    ready, box = threading.Event(), {}

    async def send_to_notion(url: str):
        state = parse_qs(urlparse(url).query).get("state", [""])[0]
        LOGINS_OPEN[state] = (asyncio.get_running_loop(), asyncio.get_running_loop().create_future())
        box["url"], box["state"] = url, state
        ready.set()

    async def back_from_notion():
        loop, future = LOGINS_OPEN[box["state"]]
        return await asyncio.wait_for(future, timeout=300), box["state"]

    def run_login():
        CONNECTING[body.user_id] = "waiting for Notion"
        try:
            server = NotionServer(settings, body.user_id, redirect_uri, send_to_notion, back_from_notion)
            CONNECTING[body.user_id] = log_in(settings, body.user_id, server)
        except Exception as error:
            CONNECTING[body.user_id] = f"Not connected: {error or type(error).__name__}"
        finally:
            LOGINS_OPEN.pop(box.get("state", ""), None)
            ready.set()

    threading.Thread(target=run_login, daemon=True).start()
    ready.wait(60)
    if "url" in box:
        return {"url": box["url"]}
    return {"url": None, "status": CONNECTING.get(body.user_id, "")}


@app.get("/connect/notion/callback", response_class=HTMLResponse)
def notion_callback(code: str = "", state: str = "", error: str = ""):
    waiting = LOGINS_OPEN.get(state)
    if waiting is None:
        return "<p>This Notion login has ended. Go back to LaunchKit and press Connect Notion again.</p>"
    loop, future = waiting
    if code:
        loop.call_soon_threadsafe(future.set_result, code)
    else:
        loop.call_soon_threadsafe(future.set_exception, PermissionError(error or "Notion said no"))
    return "<p>Notion is connected. Go back to LaunchKit; you can close this tab.</p>"


@app.get("/memory/{workspace_id}/{user_id}")
def memory(workspace_id: str, user_id: str = UrlPart(pattern=USER_ID)):
    """The Memory tab: what is stored for this person, and what is shared with everyone, straight from the store."""
    return {"workspace_id": workspace_id, "user_id": user_id, **memory_view(settings, user_id, workspace_id)}


@app.get("/explain")
def explain():
    path = settings.data_dir / "last_run.json"
    if not path.exists():
        return JSONResponse({"error": "no run yet"}, status_code=404)
    return json.loads(path.read_text(encoding="utf-8"))
