# LaunchKit

A marketing assistant built in steps across the session. A marketer asks for a poster. LaunchKit answers with the poster's words (the copy) and its picture, following that brand's rules. Brands are workspaces: a folder of plain files, no code.

| Branch | What it holds |
| --- | --- |
| `session-01-00-setup` | shared code and the setup check |
| `session-01-llm-call` | one LLM call, `approach_llm/app.py`; hands-on sheet in the trainer notes |
| `session-01-langgraph` | a LangGraph pipeline, `approach_graph/graph.py` |
| `session-01-harness` | the agent harness on Agno, built in four steps; the opener's code stays in the repo |
| `session-01-harness-step1` … `step4` | each step's answer |
| `session-01-rag-step1` … `step4` | retrieval (CP1.2): one `get_brand_details` tool, rebuilt four times |
| `session-02-tools` | tools, skills, lookup, MCP and permissions (Session 2, part 1): the main agent and Maya's "every size" |
| `session-02-tools-step1` … `step5` | each step's answer |
| `session-02-orchestration` | agents and orchestration (Session 2, part 2): the main agent, the Tidal launch brief, saved competitor pages |
| `session-02-orchestration-step1`, `step2` | each step's answer |
| `session-03-memory-step1`, `step2` | agent memory (Session 3): the morning the support queue filled; the room builds the memory fixes here |
| `session-03-memory-solutions` | every Session 3 memory fix built: the answer |
| `session-04-filesystem-prd` | agent file systems (Session 4): Harbor's feature request, built in three stages |
| `session-04-filesystem-stage1`, `stage2` | the answer to stage 1, and to stages 1 and 2: check one out if you are stuck |
| `session-04-filesystem-solutions` | every Session 4 stage built: the answer |
| `session-05-runtime-prd` | agent runtime and sandboxing (Session 5): Maya's four conditions, one hands-on, the rest ready-made |
| `session-05-runtime-solutions` | the hands-on built: the answer, in one commit |
| `session-06-observability-prd` | observability (Session 6): tracing set up for production in Netra, Harbor's slow release, the loop guard off |
| **`session-06-observability-solutions`** (you are here) | the loop guard switched on, and the facilitator's notes in `docs/session-6/` |

Each branch contains the previous branch's solution. Fall behind, check out the next one.

*PS: For sessions 4 to 6 each commit in the solution branch represents the solution*

## Session 6

Every turn is a trace in Netra (getnetra.ai), an OpenTelemetry tool. Each group has its own Netra project, already
loaded with the session's recorded traffic. Everyone in the group sends to it with the group's key. The topic lead drives in
the Netra UI; members have no UI access and look at traces through the Netra MCP server in Claude Code. Harbor says LaunchKit has been slow
since the v4 release; the group works it out as five requirements and two tickets. Requirement 1 is code: two TODOs, in
`launchkit/observability.py` and `launchkit/tools/search_web.py`, checked by `uv run launchkit check obs-enrich`. The
card is `docs/obs-1.md`; see what is already built in `READY-MADE.md`.

Add these to `.env` (your topic lead sends you your group's key privately; never commit it):

```
NETRA_API_KEY=...
NETRA_OTLP_ENDPOINT=https://api.demo.getnetra.ai/telemetry   # the same for every group
NETRA_ENV=development
LAUNCHKIT_PARTICIPANT=yourname                             # every id you send starts with it
LAUNCHKIT_SEARCH=saved
LAUNCHKIT_SEARCH_DELAY=5
```

Then:

```
uv sync
uv run python -m launchkit.check_setup --netra   # the key, one span reaching the project, the MCP server
uv run launchkit ui                              # sign in as Maya at Harbor
uv run launchkit check obs                       # the guard's check, offline. Red until LOOP_GUARD=2
```

### The Netra MCP server

**Needed before the day:** members have no Netra UI access, so this is how you look at traces yourself. Use your group's key, and the MCP URL on
the same host as your endpoint: `https://api.demo.getnetra.ai/mcp`. `check_setup --netra` prints the exact URL.

Claude Code, once, in a terminal:

```
claude mcp add netra --transport http https://api.demo.getnetra.ai/mcp --header "x-api-key: <NETRA_API_KEY>"
claude mcp list                                  # netra: connected
```

If Claude Code asks to read a saved tool result, allow it: a whole trace is too large to show inline, so Claude Code
saves it to a file and reads it from there. Don't change `MAX_MCP_OUTPUT_TOKENS`; it does not help. Claude Code is the
recommended client for Session 6.

Cursor (untested for large traces; use Claude Code if you can): add this to `~/.cursor/mcp.json` (every project) or `.cursor/mcp.json` in this repo, then restart Cursor and
check Settings → MCP shows netra with its tools:

```json
{
  "mcpServers": {
    "netra": {
      "url": "https://api.demo.getnetra.ai/mcp",
      "headers": { "x-api-key": "<NETRA_API_KEY>" }
    }
  }
}
```

A `.cursor/mcp.json` inside the repo holds your key: keep it out of git.

### If something breaks

| What you see | What to do |
| --- | --- |
| `Netra key and endpoint ... FAIL` | Add `NETRA_API_KEY` and `NETRA_OTLP_ENDPOINT` to `.env`. |
| `Netra refused the span` | The key is wrong, or the endpoint's region (US or EU) is not the project's. |
| Your agent cannot find your traces | Check `NETRA_OTLP_ENDPOINT` and your group's `NETRA_API_KEY` are in the `.env` the chat page reads, restart `uv run launchkit ui`, and ask for session id contains your name, in development, in the last hour. |
| Your agent sees another group's traces, or none at all | The MCP server was added with a different key from the one in `.env`. Add it again with your group's key. |
| Harbor's first search finds pages | `AGENT_VERSION` is v3. The session runs v4: remove the line, or set `AGENT_VERSION=v4`. |
| Searches go to the web, or say "Search is not set up" | Set `LAUNCHKIT_SEARCH=saved`. |
| The MCP server is not listed in Claude Code or Cursor | Run the `claude mcp add` line again, or check `mcp.json` is valid JSON, and restart the editor. |

## Session 5

The agent works things out and makes things in bulk itself: it runs code it writes, walled off, within limits, as a
job that survives a reload and a restart. The room builds one part, the sandbox: the agent's code moves from a process
on the server into an OpenSandbox sandbox (github.com/opensandbox-group/OpenSandbox), with limits. The code tool,
jobs, Stop and resume are ready-made, and the lead runs them live. Read `TICKETS.md`, write your decisions in
`DECISIONS.md`, and see what is already built in `READY-MADE.md`.

Docker is needed. Install Docker Desktop (Mac, Windows) or Docker Engine (Linux) before the day, then:

```
uv sync
uv run python -m launchkit.check_setup   # says whether Docker and the sandbox server are running
uv run launchkit setup      # puts data/ back the way Breeze's first week left it, builds the sandbox image, fetches OpenSandbox's images
uv run launchkit sandbox    # in a second terminal: the OpenSandbox server the agent's code runs in; leave it running
uv run launchkit ui         # in a third: the chat page; sign in as Maya at Harbor and open her Breeze conversation
uv run pytest checks/test_run.py -m sandbox   # the hands-on's criteria, as code. Red until you build it. Or: launchkit check sandbox
```

The hands-on's card is `docs/run-1.md`: what to break first, the prompt for your coding agent, and what the prompt
must not build. The live demos of the ready-made parts are in `docs/run-demos.md`. The scripted models for the failure
moments are `fake:peek`, `fake:runaway` and `fake:slow_sizes`: type one into **Model**.

### If something breaks

| What you see | What to do |
| --- | --- |
| `Docker is not installed` (setup, or a check that says SKIP) | Install Docker Desktop or Docker Engine, start it, and run `uv run launchkit setup` again. Without it, the hands-on becomes a discussion. |
| `Docker is installed but not running` | Start Docker Desktop, or the Docker service. |
| `A sandbox image is not ready` | The first build downloads Python's libraries and OpenSandbox's images: check the internet connection and run setup again. |
| `The code did not run: the sandbox is not available` in the chat | run_code fails closed: start the sandbox server with `uv run launchkit sandbox`, and keep it running. |
| `uv run launchkit sandbox` says the port is in use | Another program has 127.0.0.1:8090. Stop it, or set `LAUNCHKIT_SANDBOX_HOST=127.0.0.1:<port>` for both `sandbox` and `ui`. |
| A run fails with a message about a host path not allowed | The server mounts only the folders in `data/sandbox.toml`. Restart `uv run launchkit sandbox`, which writes that file again. |

## Session 4

This branch is one feature request, built in three stages, not a queue. Read `TICKETS.md`, write your decisions in
`DECISIONS.md`, and see what is already built in `READY-MADE.md`. Do the Setup section below first (install and
`.env`), then run:

```
uv run launchkit setup      # puts data/ back the way Breeze week left it
uv run launchkit ui         # the chat page; sign in as Maya at Harbor and press Files
uv run pytest checks/test_files.py -m stage1    # one stage's criteria, as code. Red until you build it. Or: launchkit check stage1
```

`uv run launchkit setup` replaces only the folders the seed owns. Conversations, the brand index and Session 3's
memory database live under `data/` too and are left alone.

One card per stage: `docs/files-1.md` to `docs/files-3.md`. Each card says what to break first,
holds the stage's prompt for your coding agent, and ends with what the prompt must not build, so the next failure stays
real. Read a stage's card after the room has written that stage's criteria, in order, on one working copy of this branch.

## Setup

Needs Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```
git clone <this repo> && cd ai-upskill
uv sync
cp .env.example .env        # add your LITELLM_API_KEY (KeyValue's proxy)
uv run launchkit run harbor "Poster for the Tidal bottle on a misty lakeshore at dawn."   # prints a trace and a spec
uv run launchkit ui         # the harness chat page on http://127.0.0.1:8000
```

Keys go through KeyValue's LiteLLM proxy: `LITELLM_API_KEY` and `LITELLM_BASE_URL`. Connect to the KeyValue VPN first, or the proxy cannot be reached. Everyone runs the real model and real pictures. `LAUNCHKIT_IMAGE_PROVIDER` picks who makes the pictures: `gpu` (our GPU, a few seconds each, the default), `litellm` (the image model through the proxy, 30 to 60 seconds each; only when the trainer says the GPU is down) or `placeholder` (a stand-in picture drawn by code).

The opener's code is on this branch too (`approach_llm/`, `approach_graph/`, `launchkit/opener/ui.py`, `launchkit/opener/scoreboard.py`), but its LangGraph parts need the opener branches' dependencies; run them from `session-01-langgraph`.

## Commands

| Command | What it does |
| --- | --- |
| `uv run launchkit run harbor "Poster for the Tidal bottle on a misty lakeshore at dawn."` | One request in the terminal: trace, spec, picture path |
| `uv run launchkit ui` | The chat page: sign in as a person, chat with the main agent, live trace, context view, the files it made, Allow and Deny before a write |
| `uv run launchkit main harbor "How are Hydro Flask, Stanley, Yeti, Owala and Klean Kanteen launching bottles this season?"` | Talk to the main agent: trace, reply, how much its view holds, how long it took |
| `uv run launchkit check orch1` | Prove a step with fake models. `check orch` is the gate for both steps |
| `uv run launchkit explain` | What the model saw on the last Session 1 poster run, in what order, at what cost |
| `uv run launchkit check 1` | Prove step 1 with fake models. `check all` is the CP1.1 gate |
| `uv run launchkit run harbor "..." --model fake:echo` | Force a fake model for one run |
| `uv run launchkit run harbor "..." --facts workspaces/harbor/brand-book.md` | Load a file into the facts section |
| `uv run launchkit onboard samples/moss-and-fern-brand-pack.pdf` | Draft a new brand's workspace from its brand pack PDF. See `docs/onboarding.md` |

## Session 1 · The harness, in four steps

Each step fills one TODO slot. That code now sits in the folders under `launchkit/`: see Layout. Each step has a check. The answer to each step is on its own branch, and each branch contains the previous one's answer.

| Step | Slot | Check | Branch with the answer |
| --- | --- | --- | --- |
| 1 · The agent reads its rules from files | `brands/workspace.py` `load_workspace`, `agents/copy_and_picture_agents.py` rules section | `check 1` | `session-01-harness-step1` |
| 2 · Check the form, fix it once, then stop | `guardrails/poster_check.py` `validate_spec`, `agents/poster_flow.py` repair | `check 2` | `session-01-harness-step2` |
| 3 · A tool and a leash | `tools/generate_image.py`, `guardrails/limits.py`, `agents/copy_and_picture_agents.py` picture agent | `check 3` | `session-01-harness-step3` |
| 4 · The request says who you are | `brands/request.py` `resolve_workspace_id` | `check 4` | `session-01-harness-step4` |

Prompt cards for each step are in `docs/`.

## Session 1 · Hand-over to retrieval (CP1.2)

Branch from `session-01-harness-step4`. It is the full CP1.1 harness: `uv run launchkit check all` passes every check.

Where retrieval plugs in:

- `launchkit/agents/copy_and_picture_agents.py` · `build_copy_agent`: add your `get_brand_details` tool to `tools=[...]` on the copy agent. The copy agent already carries the leash hook, so every tool call goes through the trace with its result size in tokens and counts against the step cap.
- `launchkit/agents/prompt.py` · `ContextBuilder`: `ctx.set("facts", text)` fills the facts section. Budgets live in `launchkit/settings.py` (`budgets`). A trimmed section says so inside the prompt.
- `uv run launchkit explain` prints what the model saw on the last Session 1 poster run, section by section, with tool results as a row. Session 2 runs show their trace on the chat page and in the terminal instead.
- `workspaces/harbor/brand-book.md` and `facts.md` hold Harbor's text with clear headings; Ember's are in `workspaces/ember/`.
- `launchkit/brands/request.py`: the workspace id is already resolved from the trusted request. Your tool takes no workspace argument.

## Session 1 · Retrieval (CP1.2), in four steps

One tool, `get_brand_details`, rebuilt each time it fails. Each step has a check and a page in `docs/`.

| Step | Version | Check | Branch with the answer |
| --- | --- | --- | --- |
| 1 · A tool to fetch brand details | `get_brand_details()`: the whole brand file | `check rag1` | `session-01-rag-step1` |
| 2 · Return only what matches | `get_brand_details(query)`: top 5 chunks by keywords (BM25) | `check rag2` | `session-01-rag-step2` |
| 3 · Match what the words mean | `get_brand_details(query)`: top 5 by meaning, local `bge-small-en-v1.5`, LanceDB vector database | `check rag3` | `session-01-rag-step3` |
| 4 · Keep each brand to its own chunks | `get_brand_details(query)`: the same search, filtered to the request's workspace inside the query | `check rag4` | `session-01-rag-step4` |

From step 3 on, brand documents live in a vector database under `data/brand-store/`. Uploading a brand file indexes it; for the brands in this repo run `uv run launchkit index` once. `uv run launchkit check rag` runs every retrieval check on the branch.

## Session 2: before you start

Session 2 starts on the branch `session-02-tools`. Do this before the day; it takes about fifteen minutes.

| You need | Why | How |
| --- | --- | --- |
| KeyValue's proxy key | the model and the pictures | the trainer gives you one; `LITELLM_API_KEY` in `.env` |
| KeyValue's VPN | the proxy and our picture GPU are reached through it | connect before you start |
| Your own Tavily key | from step 3, `search_web` reads the live web | free at https://app.tavily.com: 1,000 searches a month, no card; `TAVILY_API_KEY` in `.env` |
| A Notion account | steps 4 and 5 read and write a card in your own Notion | a free personal account is enough; you connect it from the chat page in step 4 |

```
git checkout session-02-tools
uv sync
cp .env.example .env        # already have a .env? copy in the Session 2 lines: LAUNCHKIT_BOARD, LAUNCHKIT_SEARCH, TAVILY_API_KEY
uv run launchkit index      # once on a fresh clone: puts the brand books in the vector database get_brand_details searches
uv run launchkit ui         # the chat page on http://127.0.0.1:8000
```

How each step runs:

1. Start on the step's branch (the step tables below). Restart `uv run launchkit ui` after each checkout.
2. Break it first: on the chat page, sign in as Maya at Harbor, press **New conversation** and send the ask on the step's card in `docs/`. Leave **Model** empty for the real model. `fake:tools` (steps 1 to 5) or `fake:brief` (orchestration steps 1 and 2) is a scripted model built into LaunchKit: it makes the same mistake every time.
3. Build: hand the card's prompt to your coding agent, then prove it with the card's check, for example `uv run launchkit check tools1`.
4. Run it again on the chat page. The **Trace** tab shows every tool call, the **Context** tab shows how many tokens the main agent holds, and a write asks **Allow** or **Deny** in the chat.
5. Behind? Check out the step's answer branch and carry on.

The pictures come from the conversation, never from a hidden file. Maya's approved poster is in the repo at `samples/approved/tidal-poster.jpg`, and her shoot photo (step 3) at `samples/shoot/tidal-shoot.jpg`: attach them with 📎 next to the message box, or with `--attach` in the terminal. Or ask for a new poster first, in the same conversation. The picture tools work on the newest picture in the conversation.

Before step 4, make Maya's Tidal launch brief in your own Notion by hand: a new page named "Tidal launch: campaign brief", with the text of `samples/board/tidal-card-to-paste.txt` pasted in (Cmd+Shift+V pastes it as plain text). Then press **Connect Notion** on the chat page and log in. Connecting only logs in; the agent reads and writes the card only when an ask needs it. To run a step again, edit the card back by hand.

Offline, or without a key: `LAUNCHKIT_SEARCH=saved` uses the saved pages, `LAUNCHKIT_BOARD=local` uses the board server in this repo, and the fake models need no key. The checks always run offline.

## Session 2 · Tools, skills and MCP, five steps

Run each step on the chat page, as in "Session 2: before you start". In the terminal, `uv run launchkit main harbor "Love the poster. Now all the sizes, please."` does the same. Each step fills one slot, has a check, a card in `docs/` and a branch with the answer.

| Step | Slot | Check | Branch with the answer |
| --- | --- | --- | --- |
| 1 · Tools: one tool, then a toolbox | `tools/resize_poster.py` `PictureDesk` | `check tools1` | `session-02-tools-step1` |
| 2 · Skills: write the know-how down | `launchkit/skills/resize_image/skill.md`, `tools/resize_poster.py` `window_around` | `check tools2` | `session-02-tools-step2` |
| 3 · Lookup: find the right skill | `tools/catalogue.py` `make_run_tool` | `check tools3` | `session-02-tools-step3` |
| 4 · MCP: plug in Maya's board | `mcp/client.py` `connect` | `check tools4` | `session-02-tools-step4` |
| 5 · Permissions: read freely, ask before you write | `tools/catalogue.py` `run_tool` | `check tools5` | `session-02-tools-step5` |

Cards: `docs/tools-1.md` … `docs/tools-5.md`.

## Session 2 · Agents and orchestration, two steps

| Step | Slot | Check | Branch with the answer |
| --- | --- | --- | --- |
| 1 · One agent and a skill | `launchkit/skills/competitor_research/skill.md` | `check orch1` | `session-02-orchestration-step1` |
| 2 · Hand the digging to subagents | `orchestration/research_team.py` `build_research_agent`, `orchestration/research_team.py`, the skill | `check orch2` | `session-02-orchestration-step2` |

Cards: `docs/orch-1.md`, `docs/orch-2.md`.

## Session 3 · Agent memory, six tickets

Memory went on six months earlier in one line, and the support queue filled. The room works the tickets in two checkpoints on `session-3-memory-start`; every answer is on `session-3-memory`. The story and the queue: `docs/sessions/session-3/problem.md`. Measured outcomes from prep: `docs/sessions/session-3/ledger.md`.

```
git checkout session-3-memory-start
uv sync
uv run launchkit index          # once: Alder is a new brand
uv run launchkit memory reset   # the checked-in snapshot: the memory database the morning the queue filled
uv run launchkit ui             # restart it after every reset
```

Prompts go on the chat page with the real model (Model empty). The **Memory** tab shows what is stored for the person signed in; the Trace's `memory` line shows what a turn loaded and saved. The terminal is for the reset, the scripts and the checks.

| Checkpoint | Ticket | Slot | Check | Card |
| --- | --- | --- | --- | --- |
| A · what one fact holds | 1 · what one row may hold | `memory/long_term.py` `CAPTURE`, `memory_manager` | `check mem1` | `docs/mem-1.md` |
| | 2 · a fact carries when it was true | `knowledge/brand_facts.py` `load_brand_facts`, `get_brand_facts`, `set_brand_fact`; the `on_brand_copy` skill | `check mem2` | `docs/mem-2.md` |
| | 3 · a brand is a namespace | `memory/scope.py` `brand_fact`; the main agent's namespace | `check mem3` | `docs/mem-3.md` |
| B · who writes, reads, how long | 4 · who may write | `tools/catalogue.py` `run_tool`; the research helper; the main agent's writers | `check mem4` | `docs/mem-4.md` |
| | 5 · how much is read, for how long | `memory/retention.py` `retain`; history runs and the session summary | `check mem5` | `docs/mem-5.md` |
| | 6 · personal data, and forgetting | `memory/scope.py` `personal_data`; `memory/forget.py` `delete_user` | `check mem6` | `docs/mem-6.md` |

`uv run launchkit check mem` runs all six. Ticket 7, "prove it's better now", is a discussion: the store choice, tested on tickets 1 to 6.

## Layout

```
launchkit/
  agents/                                who thinks: the agent Maya talks to, and what it sees
    copy_and_picture_agents.py           Session 1's copy and picture agents
    main_agent.py                        the agent Maya talks to; build_catalogue lists its tools
    poster_flow.py                       Session 1's fixed order: copy, then picture
    prompt.py                            what the model sees: rules, task, facts
  tools/                                 what the agent can do: one file per tool, named after the tool
    catalogue.py                         the catalogue and the three doors: find_tool, run_skill, run_tool
    check_copy.py                        checks a poster's words against the brand's limits
    describe_image.py                    looks at a photo the marketer gave
    generate_image.py                    draws a new picture with the paid image model
    get_brand_details.py                 looks up the brand's guide and product facts
    resize_poster.py                     cuts the poster you already have: detect_focal_point, crop, expand_canvas, scale
    search_web.py                        searches the web (Tavily), or the saved pages offline
    text_to_speech.py                    turns a script into a voice-over
  skills/                                how-tos: one folder per skill, with skill.md
    competitor_research, ingest_image, market_research, on_brand_copy, post_to_board, resize_image, voice_over
  mcp/                                   outside services over MCP: one common client, one file per server
    client.py                            the common MCP adapter: connects a server, turns its tools into catalogue entries
    servers/                             add a file here to connect a new MCP server
      local_board.py                     the offline board, the same every run
      local_board_server.py              the offline board's own MCP server
      notion.py                          Maya's real board: Notion's MCP server
  guardrails/                            what the harness stops or checks
    limits.py                            step cap and image budget
    poster_check.py                      checks the poster and asks the model to repair it
  memory/                                what one conversation keeps
    attached_pictures.py                 pictures attached or made in this conversation
    chat_history.py                      past turns of this conversation
  knowledge/                             brand facts the agent looks up (RAG)
    brand_index.py                       puts the brand books in the vector database (launchkit index)
    brand_library.py                     reads a brand's files
    brand_search.py                      finds the brand lines that match a question
  brands/                                a brand's workspace: rules, users, onboarding
    onboard.py                           makes a workspace from a brand pack
    request.py                           works out which brand a request is for
    users.py                             who can sign in
    workspace.py                         loads a brand's SOUL, AGENTS and rules
  orchestration/                         helper agents the main agent hands work to
    research_team.py                     the research helper agent, and research / research_many that run it
  adapters/                              plumbing: models, fakes, image providers, prices
    fakes.py                             scripted models for the checks and offline runs
    gpu_images.py                        our GPU picture service
    image_providers.py                   picks who makes the pictures
    llm.py                               one plain model call, used for vision
    models.py                            which model a run uses
    pricing.py                           token prices
  web/                                   the chat page
    app.py                               the chat page's server
    index.html                           the chat page
  opener/                                the opener's demo: one LLM call vs LangGraph
    ask.py
    images.py
    poster.py
    scoreboard.py
    ui.py
  check_setup.py                         checks your machine before the session
  cli.py                                 the launchkit command
  settings.py                            .env, paths, limits
  trace.py                               what the Trace tab shows
approach_llm/, approach_graph/   the opener's two approaches
workspaces/   one folder per brand: SOUL.md, AGENTS.md, rules.yaml, facts.md, brand_facts.yaml (dated facts, Session 3), users.yaml, assets/
samples/      pictures, photos and brand packs to try
checks/       one pytest file per step; `launchkit check` wraps them
docs/         setup, glossary, one card per step
```

### Where a change goes

| The ask | Where |
| --- | --- |
| The agent needs a new ability | a new file in `tools/`, named after the tool, and one `Entry` line in `build_catalogue` (`agents/main_agent.py`) |
| A how-to for a kind of job | a new folder in `skills/` with a `skill.md` |
| A new outside service over MCP | a new file in `mcp/servers/` with `on()` and `entries()` |
| Stop, cap or check something | `guardrails/` |
| Change what the model sees | `agents/prompt.py`, and the task text in `agents/main_agent.py` |
| Hand work to a helper agent | `orchestration/` |
| A new brand | `uv run launchkit onboard` writes `workspaces/<brand>/` (`brands/onboard.py`) |
| New brand facts to look up | `workspaces/<brand>/facts.md`, then `uv run launchkit index` (`knowledge/`) |
