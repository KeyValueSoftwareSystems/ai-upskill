# What is already built

Nothing is built in the room in Session 6. Tracing is set up the way production needs it, this morning's release (agent
v4) is in the code, and the guard is there, off. The room reads, asks and switches. This table says what each piece
is and what it serves.

| File | What it is | Serves |
| --- | --- | --- |
| `launchkit/observability.py` | **What the lead walks through.** `setup()` starts Netra once: the AGNO, OPENAI and THREADING instruments, content by environment. `turn()` opens one span per turn and puts the conversation, user and brand on it from the signed-in request, and the prompt and agent versions. `Stamp` copies those onto every span, the model calls' included. `Redact` cleans each span as it ends, just before Netra sends it: outside development it hides the request, the prompts and the model's replies, keeps the tools' inputs and results, and masks anything shaped like a key everywhere. The turn's span carries the request and the reply (redacted outside development); `record_turn` adds `research.searches` and the guard's mark. | part 2 of the session, all |
| `launchkit/agents/main_agent.py` | `run_main` opens the turn's trace around the turn. `build_catalogue` makes one loop guard per turn and puts it on every `search_web` call, the main agent's own included. | all |
| `launchkit/orchestration/research_team.py` | The research agent: its own `research` span inside the turn's trace, one search per model message (`parallel_tool_calls=False`), and the instruction "try at least five different searches before you report that there is nothing". | steps 1 to 4 |
| `launchkit/tools/search_web.py` | The search tool. In this session it reads the saved pages, and each search waits `LAUNCHKIT_SEARCH_DELAY` seconds, as long as a real one. An empty search answers "No pages found for … Try different words." | steps 1 to 3 |
| `launchkit/guardrails/loop_guard.py` | **The guard.** When the same tool comes back empty `LOOP_GUARD` times in a row, it records `loop_guard_triggered` with the tool and the attempts, sets `loop_guard.triggered` and `loop_guard.attempts`, and answers "I couldn't find research for this; here's what I can do without it." A research agent stops there (its last search span shows the stop as an error); the main agent gets that answer and tells Maya in its own words. Off when `LOOP_GUARD=0`. | step 4 |
| `launchkit/skills/competitor_research/skill.md` | "Always use research_many for competitor questions": the research agent searches, never the main agent. | all |
| `launchkit/settings.py` | `AGENT_VERSION` (v4), `PROMPT_VERSION`, `LAUNCHKIT_PARTICIPANT`, `LOOP_GUARD`. | all |
| `samples/pages/` | The saved pages search reads: the bottle brands' launches for Harbor, and four made-up competitors for Ember (coffee) and Alder (cookware). Test data. | all |
| `scripts/traffic.py` | An hour of production traffic on the real model: Harbor, Ember and Alder, several people each, about 3% of turns failing on a model timeout, every brand moving from v3 to v4 halfway. `--harbor-v4-live N` sends N of Harbor's v4 turns now, for fresh traces. | steps 1, 2 |
| `scripts/replay.py` | Sends recorded traces to a Netra project as if LaunchKit had just made them: new ids, times moved to end now, no model calls. `--session` sends the three recordings a session needs (on the -solutions branch) to the project in `.env`; the topic lead runs it before each session. | before each session |
| `scripts/dashboards.py` | Makes the step-1 dashboard and its six widgets in the project in `.env`, through the Netra MCP server. The lead adds the widgets' filters in the UI. | before the first session |
| `scripts/demo_traces.py` | The presenter's demo traces, Maya at Harbor on v4, found by session id: `demo-live` (development, her Stanley request), `demo-guard` (development, the same request with `LOOP_GUARD=2`), `demo-prod` (production, the same request) and `demo-maya` (development, three messages in one conversation, the third a day earlier). Recorded once on the real model, replayed with `replay.py`. | parts 1, 2 and 5 of the session |
| `scripts/seeded_failures.py` | Part 4's three tickets: an error returned as normal text, a vague tool description that picks the wrong tool, and a span with no parent. | part 4 |
| `launchkit/adapters/fakes.py` | `fake:retry` plays Maya's question offline, retrying as the real research agent does. `fake:wrong_tool` and `fake:quota` play two of the seeded failures. | checks, part 4 |
| `launchkit/check_setup.py` | `--netra`: the key and endpoint, one span reaching the session project, the MCP server answering, and whether Claude Code or Cursor has it. | before the day |
| `checks/test_obs.py` | The guard's check: with `LOOP_GUARD=2`, Harbor on v4 stops after two searches, records `loop_guard_triggered` and answers honestly. Red on `-prd`, where the guard is off; green on `-solutions`. The others say what the tracing promises: v4 loops five times without the guard, v3 finds pages, Ember is unaffected, one trace per turn with the ids and versions on every span, and redaction outside development. | all |

## Why production is redacted, and how

Outside development, what the customer typed and what the model wrote are a customer's. What went into and came out of
the tools (a search's query, "No pages found") stays: it is what you debug from, and a production trace with nothing but
names and timings is too thin to follow. Netra's SDK (1.3.0) has two switches for redaction,
and neither is enough: `trace_content=False` still records the prompts, and `enable_scrubbing` treats anything named
"token" as a secret, so the token counts go blank and so does cost.

`Redact` is a span processor of our own. It cleans each span **as the span ends**, as the last step before Netra's
exporter: it hides the content attributes by name on every span that is not a tool's, masks anything shaped like a key
everywhere, tool spans included, and leaves counts and timings alone. A trade-off to name: `run_tool`'s result for
`research_many` is the research agent's report, written by a model, and it stays. The first version cleaned attributes as they were set, from the moment a span started. It
passed its own check and leaked in the session project: Netra's processors write the prompts, replies and tool inputs
their own way, some only when the span ends, so they never went through it. `checks/test_obs.py` now runs a production
turn through Netra's real pipeline and reads what the exporter would send, with a fake key, `sk-test…`, planted in it.

## Why the numbers are what they are

Measured on the real model through the proxy, one turn at a time, with each search taking five seconds:

| | Searches | Turn | Research span |
| --- | --- | --- | --- |
| v3 | 1 or 2 | 30 to 44 s | 11 to 25 s |
| v4, no guard | 5 | 53 to 57 s | 37 to 38 s |
| v4, `LOOP_GUARD=2` | 2 | 28 to 33 s | about 13 s |

The turn slows by about 1.4 times, the research span by about 2.4: most of a turn is the main agent's own work, which
the release does not touch. That is why the dashboards lead with searches per request and the research span.
