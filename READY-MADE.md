# What is already built

Nothing is built in the room in Session 6. Tracing is set up the way production needs it, the release that broke
Harbor is in the code, and the guard is there, off. The room reads, asks and switches. This table says what each piece
is and what it serves.

| File | What it is | Serves |
| --- | --- | --- |
| `launchkit/observability.py` | **What the lead walks through.** `setup()` starts Netra once: the AGNO, OPENAI and THREADING instruments, content by environment. `turn()` opens one span per turn and puts the conversation, user and brand on it from the signed-in request, and the prompt and agent versions. `Stamp` copies those onto every span, the model calls' included. `Redact` cleans each span as it ends, just before Netra sends it: outside development it hides prompts, replies and tool inputs, and masks anything shaped like a key. `record_research` puts `research.searches` and the guard's mark on the turn's span. | step 1, all |
| `launchkit/agents/main_agent.py` | `run_main` opens the turn's trace around the turn. `build_catalogue` makes one loop guard per turn and puts it on every `search_web` call, the main agent's own included. | all |
| `launchkit/orchestration/research_team.py` | The research agent: its own `research` span inside the turn's trace, one search per model message (`parallel_tool_calls=False`), and the instruction "try at least five different searches before you report that there is nothing". | steps 2 to 5 |
| `launchkit/tools/search_web.py` | **The release.** v4 adds one line: research skips the brand's own pages, `found = [text for text in found if own_site not in text]`. Ember and Alder have an `own_site` in `rules.yaml`; Harbor's workspace is older and has none, so it is `""`, and `"" in text` is true for every page. An empty search answers "No pages found for … Try different words." Each search waits `LAUNCHKIT_SEARCH_DELAY` seconds, as long as a real one. | steps 2 to 4 |
| `launchkit/guardrails/loop_guard.py` | **The guard.** When the same tool comes back empty `LOOP_GUARD` times in a row, it records `loop_guard_triggered` with the tool and the attempts, sets `loop_guard.triggered` and `loop_guard.attempts`, and answers "I couldn't find research for this; here's what I can do without it." A research agent stops there; the main agent gets that answer. Off when `LOOP_GUARD=0`. | step 5 |
| `launchkit/skills/competitor_research/skill.md` | "Always use research_many for competitor questions": the research agent searches, never the main agent. | all |
| `launchkit/settings.py` | `AGENT_VERSION` (v4), `PROMPT_VERSION`, `LAUNCHKIT_PARTICIPANT`, `LOOP_GUARD`. | all |
| `samples/pages/` | The saved pages search reads: the bottle brands' launches for Harbor, and four made-up competitors for Ember (coffee) and Alder (cookware). Test data. | all |
| `scripts/traffic.py` | An hour of production traffic on the real model: Harbor, Ember and Alder, several people each, about 3% of turns failing on a model timeout, every brand moving from v3 to v4 halfway. `--harbor-v4-live N` sends N of Harbor's v4 turns now, for the research-latency alert. | steps 2, 3, 6 |
| `scripts/seeded_failures.py` | The group exercise: a vague tool description that picks the wrong tool, an error returned as normal text, and a span with no parent. | group exercise |
| `launchkit/adapters/fakes.py` | `fake:retry` plays Maya's question offline, retrying as the real research agent does. `fake:wrong_tool` and `fake:quota` play two of the seeded failures. | checks, group exercise |
| `launchkit/check_setup.py` | `--netra`: the key and endpoint, one span reaching the session project, the MCP server answering, and whether Claude Code or Cursor has it. | before the day |
| `checks/test_obs.py` | The guard's check: with `LOOP_GUARD=2`, Harbor on v4 stops after two searches, records `loop_guard_triggered` and answers honestly. Red on `-prd`, where the guard is off; green on `-solutions`. The others say what the tracing promises: v4 loops five times without the guard, v3 finds pages, Ember is unaffected, one trace per turn with the ids and versions on every span, and redaction outside development. | all |

## Why production is redacted, and how

Outside development, prompts, replies and tool inputs are a customer's. Netra's SDK (1.3.0) has two switches for this,
and neither is enough: `trace_content=False` still records the prompts, and `enable_scrubbing` treats anything named
"token" as a secret, so the token counts go blank and so does cost.

`Redact` is a span processor of our own. It cleans each span **as the span ends**, as the last step before Netra's
exporter: it hides the content attributes by name, masks anything shaped like a key wherever it appears, and leaves
counts and timings alone. The first version cleaned attributes as they were set, from the moment a span started. It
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

## Why the alert watches the research span, not the turn

The first alert was Harbor's average turn latency above 50 seconds, from the one-at-a-time numbers above. It never fired.
With three brands' traffic running at once, Harbor's v4 turns averaged 45 to 49 seconds, not 54; and even while Harbor
alone sent v4 turns at 50 to 54 seconds, the 10-minute average held at 49, because the window still held the slower
traffic before it. A threshold low enough to fire (about 43 seconds) sat within a few seconds of v3's own peaks. The
research span moves from about 22 seconds to about 36 whatever else is running, because the release changes nothing
else: 30 seconds sits clear of both. Alert on the part that changed, not on the total it is diluted in.
