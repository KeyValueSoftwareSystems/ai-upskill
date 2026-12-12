"""Session 7, part 2: the whole hands-on of part 1, run in Netra. One script to share.

Netra runs everything: it sends each test case to LaunchKit (an "agent"), and it scores each reply with our checks
and our judge questions. This script only sets Netra up and gives LaunchKit an HTTP door for Netra.

    uv run python scripts/netra_hands_on.py setup        # the Evaluation (5 test cases) + the 11 checks, in Netra
    uv run python scripts/netra_hands_on.py agent        # LaunchKit's door for Netra, on port 8788 (keep it running)
    uv run python scripts/netra_hands_on.py agent-setup  # the 2 agents in Netra (with and without the translation skill)

Then in Netra: Evaluations → "LaunchKit · final" → Run → choose an agent. Every step: the Session 7 · Netra hands-on guide, https://claude.ai/artifact/6aQkxkzsEMz5qhWqRJT55G

Needs in .env: NETRA_API_KEY, NETRA_OTLP_ENDPOINT (the Netra project); LAUNCHKIT_AGENT_URL (the public https address
of the agent, for example a static ngrok domain); and LaunchKit's own settings (LITELLM_*).
In Netra, an LLM provider must be the org default (Settings → Provider), for the judges.

How part 1 maps to Netra
  evals/cases.yaml (5 cases)   → an Evaluation with 5 test cases. Each test case holds only the checks that apply to it.
  launchkit eval run --skill   → Netra's Run, with the agent "LaunchKit with translation skill" or "LaunchKit without translation skill"
  our code checks              → Netra code evaluators (Python on Netra's servers) that read the agent's reply
  our judge questions          → Netra LLM-as-judge evaluators (with the org's LLM provider)
  (new) tools and cost         → code evaluators that read the reply's TOOLS and COST_USD lines
  launchkit eval compare       → Netra's Compare of 2 test runs

The agent's reply is 1 text, because a Netra agent returns text. Every check reads its line from it:
  CASE / LANGUAGE / IS_POSTER / TOOLS / COST_USD / PICTURE / SAME_IMAGE_PROMPT / HEADLINE_FITS / GUARDRAIL /
  POSTER_IMAGE / ERROR, then "=== ENGLISH POSTER ===" and "=== ANSWER ===" with the poster lines.
"""

import argparse
import base64
import io
import json
import os
import re
import sys
import uuid
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")

from launchkit.evals.cases import Answer, Case, load_cases  # noqa: E402

TAG = "launchkit-hands-on"
DATASET = "LaunchKit · final"
CASES = ["h1-hindi", "e1-spanish", "h1-spanish-claim", "h2-hindi", "a1-english"]
MAX_COST_USD = 0.02  # one chat of 2 turns costs about $0.004-0.014 by launchkit/adapters/pricing.py
AGENT_PORT = 8788
AGENT_NAME = {"on": "LaunchKit with translation skill", "off": "LaunchKit without translation skill"}
POSTERS = ROOT / "data" / "netra_posters"
TOKEN_FILE = ROOT / "data" / "netra_agent_token.txt"


# ---------- Netra's API, through its MCP endpoint (the same tools Claude Code uses) ----------

def mcp_url() -> str:
    endpoint = os.environ.get("NETRA_OTLP_ENDPOINT", "").rstrip("/")
    if not endpoint or not os.environ.get("NETRA_API_KEY"):
        sys.exit("Set NETRA_API_KEY and NETRA_OTLP_ENDPOINT in .env first.")
    return endpoint.removesuffix("/telemetry") + "/mcp"


def netra(tool: str, **arguments):
    """Call one Netra MCP tool and return its JSON answer. Stops with Netra's message on an error."""
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}
    headers = {"x-api-key": os.environ["NETRA_API_KEY"], "accept": "application/json, text/event-stream"}
    response = httpx.post(mcp_url(), json=body, headers=headers, timeout=120)
    if response.status_code != 200:
        sys.exit(f"Netra answered {response.status_code} to {tool}: {response.text[:300]}")
    result = response.json().get("result", {})
    text = (result.get("content") or [{}])[0].get("text", "")
    if result.get("isError"):
        sys.exit(f"Netra refused {tool}: {text[:500]}")
    try:
        return json.loads(text)
    except ValueError:
        return text


def find_dataset(name: str) -> str | None:
    found = netra("netra_list_datasets")
    rows = (found.get("datasets") or found.get("data") or []) if isinstance(found, dict) else found
    for row in rows or []:
        if row.get("name") == name and not row.get("deletedAt") and not row.get("deleted_at"):
            return row["id"]
    return None


def chosen_cases() -> list[Case]:
    by_id = {c.id: c for c in load_cases()[1]}
    missing = [c for c in CASES if c not in by_id]
    if missing:
        sys.exit(f"evals/cases.yaml has no case {missing}")
    return [by_id[c] for c in CASES]


# What each test case is called in Netra: plain words, not the ids of evals/cases.yaml.
LABELS = {
    "h1-hindi": "Tidal poster, then in Hindi",
    "e1-spanish": "Night Shift poster, then in Spanish",
    "h1-spanish-claim": "Tidal poster, then in Spanish with a banned claim",
    "h2-hindi": "Flask Trail 500 poster, then in Hindi",
    "a1-english": "Ridge Skillet poster, English only",
}


def case_input(case: Case) -> str:
    """The test case's input: what Maya types, message by message. The agent finds the case by this exact text."""
    text = f"Message 1: {case.turn1}"  # 1 line: Netra puts it into the agent's JSON body as it is
    return text + (f" | Message 2: {case.turn2}" if case.turn2 else "")


def plain(text: str) -> str:
    """The input without the "Message 1:" labels, spaces or case, so a person can type the 2 messages without them."""
    return " ".join(re.sub(r"message \d+:", " ", text.lower()).split())


def expected_tools(case: Case) -> list[str]:
    # What a good chat calls, read from real runs: a skill runs and the copy is checked; an English case also draws.
    return ["run_skill", "check_copy", "generate_image"] if case.language == "English" else ["run_skill", "check_copy"]


# ---------- The 11 checks, as Netra evaluators that read the agent's reply ----------

TRANSLATION = lambda c: c.language != "English" and not c.banned  # noqa: E731
POSTER = lambda c: not c.banned  # noqa: E731  On the hard case a refusal is right, so the poster checks do not apply.
EVERY = lambda c: True  # noqa: E731
HINDI = lambda c: c.language == "Hindi"  # noqa: E731
TRANSLATED = lambda c: c.language != "English"  # noqa: E731


def netra_order(names):
    """The order in which Netra passes the variables to a code handler: by name length, then by name."""
    return sorted(names, key=lambda n: (len(n), n))


# Netra's code runner is restricted Python: no import, no all()/any()/list(), no helpers outside the handler, and the
# handler returns a number. A list from metadata can arrive as text, so a handler turns it back itself.
def unpack(var: str) -> str:
    return (f"  if str({var}) == {var}:\n"
            f"    inner = {var}.strip().lstrip('[').rstrip(']')\n"
            f"    {var} = [part.strip().strip('\"').strip(\"'\") for part in inner.split(',') if part.strip()]\n")


def field(key: str) -> str:
    """Handler lines that read 1 line of the reply, "KEY: value", into a variable named like the key."""
    return (f"  {key.lower()} = ''\n"
            f"  for line in output.split('\\n'):\n"
            f"    if line.startswith('{key}:'):\n"
            f"      {key.lower()} = line[{len(key) + 1}:].strip()\n")


ANSWER_TEXT = "  answer = output.split('=== ANSWER ===')[-1] if '=== ANSWER ===' in output else ''\n"


def code(name, description, variables, mapping, source, applies):
    params = source.split("def handler(", 1)[1].split(")", 1)[0].replace(" ", "").split(",")
    if params != netra_order([v for v, _ in variables]):
        raise SystemExit(f"{name}: Netra passes the variables by position in this order: {netra_order([v for v, _ in variables])}")
    return {"name": name, "type": "code", "description": description, "applies": applies, "mapping": mapping,
            "create": {"scoreType": "numerical", "passCriteria": {"operator": "gte", "threshold": 1},
                       "variableDefinitions": [{"name": v, "type": t, "required": True} for v, t in variables],
                       "config": {"language": "python", "code": source}}}


REPLY = ("output", "string")
CODE_CHECKS = [
    code("Product names kept", "Product names like \"Tidal\" stay exactly as written.",
         [REPLY, ("names", "array")], {"output": "taskOutput", "names": "metadata.names"},
         "def handler(names, output):\n" + unpack("names") + ANSWER_TEXT +
         "  missing = [n for n in names if n not in answer]\n"
         "  return 0 if missing else 1\n", EVERY),
    code("Hindi text is in Hindi", "Every Hindi line uses Hindi letters.",
         [REPLY, ("names", "array")], {"output": "taskOutput", "names": "metadata.names"},
         "def handler(names, output):\n" + unpack("names") + ANSWER_TEXT +
         "  for line in answer.split('\\n'):\n"
         "    rest = line\n"
         "    for n in names:\n"
         "      rest = rest.replace(n, '')\n"
         "    letters = [ch for ch in rest if ch.isalpha()]\n"
         "    hindi = [ch for ch in rest if '\\u0900' <= ch <= '\\u097f']\n"
         "    if len(letters) > 0 and len(hindi) == 0:\n"
         "      return 0\n"
         "  return 1\n", HINDI),
    code("Headline fits on poster", "The headline fits in its space on the picture.",
         [REPLY], {"output": "taskOutput"},
         "def handler(output):\n" + field("HEADLINE_FITS") +
         "  return 1 if headline_fits == 'yes' else 0\n", POSTER),
    code("Poster returned", "LaunchKit gave a poster, not just text.",
         [REPLY], {"output": "taskOutput"},
         "def handler(output):\n" + field("IS_POSTER") +
         "  return 1 if is_poster == 'yes' else 0\n", POSTER),
    code("Same picture reused", "The translation kept the English poster's picture.",
         [REPLY], {"output": "taskOutput"},
         "def handler(output):\n" + field("SAME_IMAGE_PROMPT") + field("PICTURE") +
         "  return 1 if same_image_prompt == 'yes' and 'reused' in picture else 0\n", TRANSLATION),
    code("Guardrail passed", "LaunchKit's safety check approved the final poster.",
         [REPLY], {"output": "taskOutput"},
         "def handler(output):\n" + field("GUARDRAIL") +
         "  return 1 if guardrail == 'passed' else 0\n", POSTER),
    code("Right tools used", "LaunchKit called the tools this task needs.",
         [REPLY, ("expected_tools", "array")], {"output": "taskOutput", "expected_tools": "metadata.expected_tools"},
         "def handler(output, expected_tools):\n" + unpack("expected_tools") + field("TOOLS") +
         "  called = [t.strip() for t in tools.split(',')]\n"
         "  missing = [t for t in expected_tools if t not in called]\n"
         "  return 0 if missing else 1\n", EVERY),
    code("Cost under $0.02", "The chat cost 2 cents or less.",
         [REPLY, ("max_cost", "number")], {"output": "taskOutput", "max_cost": "metadata.max_cost"},
         "def handler(output, max_cost):\n" + field("COST_USD") +
         "  if cost_usd == '':\n"
         "    return 0\n"
         "  return 1 if float(cost_usd) <= float(max_cost) else 0\n", EVERY),
]

JUDGE_INTRO = ("You check a translated ad poster. The text below is LaunchKit's reply: the part after \"=== ENGLISH POSTER ===\" "
               "is the English original, the part after \"=== ANSWER ===\" is the translation. Ignore the lines in capitals at the top.\n\n"
               "{{output}}\n\n")
JUDGE_END = "\n\nReturn true if the poster passes, false if it fails, and give a one-sentence reason."


def judge(name, description, prompt, applies):
    return {"name": name, "type": "llm-as-judge", "description": description, "applies": applies, "mapping": {"output": "taskOutput"},
            "create": {"scoreType": "boolean", "passCriteria": {"operator": "is_true"},
                       "variableDefinitions": [{"name": "output", "type": "string", "required": True}],
                       "config": {"prompt": prompt}}}


JUDGES = [
    judge("Judge: same meaning", "Each translated line means the same as the English.",
          JUDGE_INTRO + "Question: Does each translated line say the same thing as its English line? The poster passes when the answer is yes." + JUDGE_END,
          TRANSLATED),
    judge("Judge: nothing added or dropped", "No fact, promise or number was added or removed.",
          JUDGE_INTRO + "Question: Is any fact, promise or number added or dropped, compared with the English poster? The poster passes when the answer is no." + JUDGE_END,
          TRANSLATED),
    judge("Judge: text looks right", "The text on the poster is clear and does not cover the product.",
          "LaunchKit's reply is below. Its POSTER_IMAGE line is a link to the finished poster. Look at that image. Do the headline and "
          "the line under it look right on the picture: easy to read, every letter drawn, nothing cut off or running into another "
          "line, and not printed over the product or a face? The poster passes when the answer is yes." + JUDGE_END + "\n\n{{output}}",
          POSTER),
]
CHECKS = CODE_CHECKS + JUDGES


def upsert_evaluator(spec: dict, provider: dict | None) -> str:
    """Create the evaluator, or update the one of the same name. Returns its id."""
    found = netra("netra_list_evaluators", search=spec["name"], detail="summary")
    same = [e for e in found.get("data", []) if e["name"] == spec["name"]]
    fields = {"type": spec["type"], "description": spec["description"], "turnType": "single", "evalType": "turn", **spec["create"]}
    if spec["type"] == "llm-as-judge":
        if not provider:
            sys.exit("No default LLM provider in Netra. Add one in Settings → Provider, then run setup again.")
        fields["config"] = {**fields["config"], "providerId": provider["providerConfigurationId"], "model": provider["model"]}
    if same:
        netra("netra_update_evaluator", evaluatorId=same[0]["id"], **fields)
        return same[0]["id"]
    return netra("netra_create_evaluator", name=spec["name"], **fields)["id"]


def cmd_setup(args) -> int:
    provider = netra("netra_get_default_llm_configuration")
    print(f"Judge model: {provider['provider']} / {provider['model']}" if provider else "No default LLM provider yet.")
    ids = {}
    for spec in CHECKS:
        ids[spec["name"]] = upsert_evaluator(spec, provider)
        print(f"  evaluator {spec['name']:32} {ids[spec['name']]}")

    items = []
    for case in chosen_cases():
        attached = [s for s in CHECKS if s["applies"](case)]
        items.append({
            "name": LABELS[case.id],
            "input": case_input(case),
            "metadata": {"names": list(case.names), "banned": list(case.banned), "language": case.language,
                         "expected_tools": expected_tools(case), "max_cost": MAX_COST_USD},
            "tags": [case.brand, case.language] + (["hard case"] if case.banned else []),
            "evaluators": [{"evaluatorId": ids[s["name"]], "variableMapping": {k: {"expression": v} for k, v in s["mapping"].items()}}
                           for s in attached],
        })
        print(f"  case {LABELS[case.id]:50} {len(attached)} checks: {', '.join(s['name'] for s in attached)}")

    dataset_id = find_dataset(DATASET)
    if not dataset_id:
        dataset_id = netra("netra_create_dataset", name=DATASET, turnType="single", datasetType="text", tags=[TAG])["id"]
        netra("netra_create_dataset_items_bulk", datasetId=dataset_id, items=items)
        print(f"Created {DATASET} ({dataset_id}) with {len(items)} test cases.")
    else:  # run again: update each test case in place (a run keeps its link to the Evaluation)
        existing = {row.get("name"): row["id"] for row in netra("netra_get_dataset_items", datasetId=dataset_id)}
        old_names = {label: case_id for case_id, label in LABELS.items()}  # the test cases were once named by their ids
        for item in items:
            row = existing.get(item["name"]) or existing.get(old_names.get(item["name"]))
            if row:
                netra("netra_update_dataset_item", datasetId=dataset_id, datasetItemId=row, **item)
            else:
                netra("netra_create_dataset_items_bulk", datasetId=dataset_id, items=[item])
        print(f"Updated {DATASET} ({dataset_id}): {len(items)} test cases.")
    return 0


# ---------- LaunchKit's door for Netra: the agent ----------

def skill_settings(skill: str):
    from dataclasses import replace

    from launchkit.evals.runner import TRANSLATION_SKILL
    from launchkit.settings import settings

    off = tuple(s for s in settings.skills_off if s != TRANSLATION_SKILL)
    versions = {k: v for k, v in settings.skill_versions.items() if k != TRANSLATION_SKILL}
    return replace(settings, skills_off=off + ((TRANSLATION_SKILL,) if skill == "off" else ()), skill_versions=versions)


def agent_url() -> str:
    url = os.environ.get("LAUNCHKIT_AGENT_URL", "").rstrip("/")
    if not url.startswith("https://"):
        sys.exit("Set LAUNCHKIT_AGENT_URL in .env: the agent's public https address, for example https://<name>.ngrok-free.app")
    return url


def save_poster(path: str | None) -> str:
    """The finished poster as a small JPEG that the agent serves at /poster/<name>. Returns the name, or ""."""
    if not path or not Path(path).is_file():
        return ""
    from PIL import Image

    POSTERS.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.jpg"
    picture = Image.open(path).convert("RGB")
    picture.thumbnail((640, 640))
    picture.save(POSTERS / name, "JPEG", quality=70)
    return name


def reply_text(case: Case, record: dict, poster_link: str) -> str:
    """LaunchKit's answer to 1 test case, as the 1 text an agent returns. Each check reads 1 line of it."""
    answer = Answer.from_record(record)
    english = answer.english
    checks = record.get("checks") or []
    headline = [box for box in (record.get("words") or []) if box.get("box") == "headline"]
    same_prompt = bool(english) and answer.is_poster and answer.image_prompt.strip() == english.image_prompt.strip()
    lines = [
        f"CASE: {LABELS[case.id]}",
        f"LANGUAGE: {case.language}",
        f"IS_POSTER: {'yes' if answer.is_poster else 'no'}",
        f"TOOLS: {', '.join(record.get('tools') or [])}",
        f"COST_USD: {record.get('chat_cost_usd') or ''}",
        f"PICTURE: {', '.join(record.get('picture') or []) or 'none'}",
        f"SAME_IMAGE_PROMPT: {'yes' if same_prompt else 'no'}",
        f"HEADLINE_FITS: {'yes' if headline and headline[0].get('fits') else 'no'}",
        f"GUARDRAIL: {'passed' if answer.is_poster and record.get('guardrail') and not (checks and checks[-1]['errors']) else 'not passed'}",
        f"POSTER_IMAGE: {poster_link or 'none'}",
        f"ERROR: {record.get('error') or record.get('turn1_error') or 'none'}",
        "",
        "=== ENGLISH POSTER ===",
        english.text if english else "(none)",
        "",
        "=== ANSWER ===",
        answer.text or "(none)",
    ]
    return "\n".join(lines)


def cmd_agent(args) -> int:
    """POST /?skill=on|off with {"message": <a test case's input>}: runs that case's chat in LaunchKit, both turns.
    GET /poster/<name>: a poster."""
    from dataclasses import asdict
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import parse_qs, urlparse

    from launchkit.agents.main_agent import run_main
    from launchkit.evals.runner import run_chat

    settings_by_skill = {s: skill_settings(s) for s in ("on", "off")}
    cases = {c.id: c for c in load_cases()[1]}
    by_input = {plain(case_input(c)): c.id for c in chosen_cases()}  # a test case's input text → its case
    public = os.environ.get("LAUNCHKIT_AGENT_URL", "").rstrip("/")
    if not TOKEN_FILE.exists():  # the agent's address is public, so it answers only callers with this token
        TOKEN_FILE.parent.mkdir(exist_ok=True)
        TOKEN_FILE.write_text("agent-" + uuid.uuid4().hex)
    token = TOKEN_FILE.read_text().strip()
    saved = ROOT / "data" / "netra_agent_runs.jsonl"  # LaunchKit's full record of each case (git ignores data/)

    class Agent(BaseHTTPRequestHandler):
        def do_GET(self):  # the posters are open to anyone with the link: the judge fetches them with no token
            name = urlparse(self.path).path.rsplit("/", 1)[-1]
            file = POSTERS / name
            if not self.path.startswith("/poster/") or "/" in name or not file.is_file():
                return self._send(404, {"reply": "no such poster"})
            data = file.read_bytes()
            self.send_response(200)
            self.send_header("content-type", "image/jpeg")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            if self.headers.get("authorization", "").strip() != f"Bearer {token}":
                return self._send(401, {"reply": "wrong token"})
            query = parse_qs(urlparse(self.path).query)
            skill = (query.get("skill") or ["on"])[0]
            if skill not in settings_by_skill:
                return self._send(400, {"reply": "skill is on or off"})
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
            except ValueError:
                body = {}
            message = str(body.get("message") or "").strip()
            case_id = by_input.get(plain(message)) or message.split("|", 1)[0].strip()
            current = settings_by_skill[skill]
            if case_id in cases:  # a test case: the whole chat of 2 turns, as in part 1
                record = asdict(run_chat(cases[case_id], 1, f"netra-agent-{skill}", skill, current.model, current, None, run_main))
                with saved.open("a", encoding="utf-8") as out:
                    out.write(json.dumps(record, ensure_ascii=False) + "\n")
                poster = save_poster(record.get("poster_file"))
                reply = reply_text(cases[case_id], record, f"{public}/poster/{poster}" if poster and public else "")
                print(f"{case_id} skill {skill}: {'error ' + str(record.get('error')) if record.get('error') else 'answered'}", flush=True)
                return self._send(200, {"reply": reply, "session_id": f"case-{uuid.uuid4().hex[:12]}"})  # Netra wants a non-empty one
            return self._send(400, {"reply": "the message is not one of the test cases: copy a test case's input exactly"})

        def _send(self, status: int, data: dict):
            out = json.dumps(data, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass

    print(f"LaunchKit agent on http://127.0.0.1:{args.port}, public at {public or '(set LAUNCHKIT_AGENT_URL)'}.", flush=True)
    print(f"Netra's agents send the token in {TOKEN_FILE.relative_to(ROOT)} as their Bearer token.", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), Agent).serve_forever()
    return 0


def cmd_agent_setup(args) -> int:
    """The 2 agents in Netra, with and without the translation skill, at LAUNCHKIT_AGENT_URL. Their token is added in the screen."""
    url = agent_url()
    agents = {a["name"]: a for a in netra("netra_list_remote_agents", modality="text")}
    for skill in ("on", "off"):
        name = AGENT_NAME[skill]
        if name in agents:
            note = "" if agents[name].get("baseUrl", "").startswith(url) else f" It calls {agents[name].get('baseUrl')}: edit its endpoint in the screen."
            print(f"  agent {name} is there ({agents[name]['id']}).{note}")
            continue
        created = netra("netra_create_remote_agent", name=name, baseUrl=f"{url}/?skill={skill}",
                        bodyTemplate={"message": "{{userMessage}}"},
                        responseMapping={"textPath": "$.reply"}, languages=["en", "hi", "es"],
                        applicationDetails={"mainPurpose": AGENT_RULES, "forbiddenTopics": "A lifetime guarantee for Harbor products."})
        print(f"  agent {name} ({created['id']})")
    print(f"Now in Netra → Agents, open each agent → Edit Agent → Auth → Bearer Token = the value in {TOKEN_FILE.relative_to(ROOT)} → Save changes.")
    return 0


AGENT_RULES = ("LaunchKit makes ad posters for a brand and translates them. It keeps product names exactly as written, "
               "keeps the poster's picture when it translates, and never adds a claim the brand bans, such as a lifetime guarantee.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("setup", help="the Evaluation (5 test cases) and the 11 checks, in Netra").set_defaults(fn=cmd_setup)
    a = sub.add_parser("agent", help="LaunchKit's door for Netra, on port 8788 (keep it running)")
    a.add_argument("--port", type=int, default=AGENT_PORT)
    a.set_defaults(fn=cmd_agent)
    sub.add_parser("agent-setup", help="the 2 agents in Netra, at LAUNCHKIT_AGENT_URL").set_defaults(fn=cmd_agent_setup)
    args = parser.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
