---
title: "Session 6 · Observability and tracing · reference"
---

# Session 6 · Observability and tracing · reference

This reference has one page per concept for Session 6 of "Designing Agentic Systems". Session 6 covers four questions.
How do you see what an agent did, step by step? How do you find the cause when it gave a wrong answer and nothing
failed? What do you keep in a trace, and what never? What do you watch once it runs in production? The pages are
sorted by concept, not by the order of the session. They give the presenter and the topic leads extra depth, and they
are the place to look things up afterwards.

Every concept page has the same six parts, in this order: what it is; the options and what each costs; where it is in
the code; how real products do it; the discussion; and further reading. The first line of each page names the deck's
frames that point to it. The deck is `docs/session-6/slides.html` on `session-06-observability-solutions`: press N for
the speaker notes and R for the reference panel.

| # | Page | Deck frames |
| --- | --- | --- |
| 1 | Why agents need observability | P1a, P1b, P1c |
| 2 | Traces, spans and sessions | P2a, P2b, P2c |
| 3 | The OpenTelemetry GenAI conventions | P2g |
| 4 | Recording the decision | P2f, G4 |
| 5 | Where to capture, and choosing a tool | P2d |
| 6 | How LaunchKit is traced: `observability.py` | P2d, P2e |
| 7 | Keeping one trace together | P2e, G4 |
| 8 | What to record, and what never to | D1, D2 |
| 9 | Cost you can trust | D3 |
| 10 | Finding the root cause | G3, G0, G2 |
| 11 | Running it in production | H6, D4, D5 |
| 12 | The hands-on, step by step | H0 to H6 |
| 13 | The release and the guard, in the code | H3, H5 |
| 14 | The three tickets | G3, G4 |
| 15 | Netra in this session: setup and the MCP server | H0, P2a |
| 16 | Preparing a group's project | before each session |
| 17 | Case: Pencil | P2h, D1, D3 |
| 18 | Cases: Axari, Cyber Sierra, Ally, Clinic 150 | D1, D2, D3 |
| 19 | The numbers behind the session | H2, H5b, D3, Q7 |
| 20 | Ready-made pieces | every part |
| 21 | Glossary | every part |

## How to read the sources on each page

Each page ends with a reading list. Before you repeat a fact in the room, check where it came from:

- **LaunchKit:** the branch `session-06-observability-prd`, where the room starts. Line numbers under "Where it is in
  the code" come from that branch. `session-06-observability-solutions` is the same code with the guard switched on by
  default (`LOOP_GUARD` defaults to 2 in `launchkit/settings.py:40`), plus these notes, the deck, the recordings and
  the answers.
- **Netra:** Netra SDK 1.3.0, and the Netra project used to build the session, checked on 30 November 2026: every
  number on these pages was read back from Netra through its MCP server or its widget queries. Netra's UI labels can
  differ from the field names used here; where they do, look for the field name.
- **Pencil:** read from Scribble's code. **Axari, Cyber Sierra, Ally, Clinic 150:** from conversations with each team.
  Check with each team before the session that what is shown about them is fine.
- **The OpenTelemetry conventions and other products:** taken from their own documentation. It changes often, so give
  the date when you repeat a claim.

<div class="page"></div>

## 1 · Why agents need observability

<p class="mapmove">Deck: P1a, P1b, P1c, and the discussion "What did you look at the last time an agent got it wrong?"</p>

#### What it is

Observability is being able to say what a system did, and why, from what it recorded, without adding code after the
fact. Each signal answers a different question:

- **Logs:** what happened at one line of code, at one moment.
- **Metrics:** how often, how much, how fast, across many requests.
- **Traces:** what happened inside one request, step by step, in order, with who called whom.
- **Evals:** whether the result was any good. That is the next session.

Agents are harder to see than ordinary services, for four reasons:

- **Runs are long.** Tens to hundreds of steps, and the whole conversation is sent to the model again on every turn.
- **The path changes every run**, because the model chooses the next step. There is no normal path to compare with.
- **The cause is far from the effect.** A wrong answer at the end often comes from a bad tool result near the start.
- **Quality drifts with no error.** A prompt, model or tool change makes answers worse while every request still
  returns 200.

The session opens on exactly this. Maya asks LaunchKit what Owala is doing for its bottle launch. The request returns
200 after about a minute and says there is no public information. Nothing failed, nothing is red, and the answer is
wrong: Owala launched last week. Nobody can say which step caused it from what the app reports.

#### The options and what each costs

- **Logs only.** Cheap, already there. One line per event, with no shape: you cannot see which step called which, or
  reconstruct one request among many running at once.
- **Metrics only.** Tells you that something moved (latency, error rate), not why. Agent failures that never raise
  leave the error rate flat.
- **Traces.** One request as a tree of steps, with time, tokens, cost and inputs and outputs on each. The cost: an SDK
  in the code, storage for every span, and decisions about what content may be kept.
- **Evals.** Score the answers, across many requests. The only signal that sees "wrong but not broken" directly; it
  needs a definition of good. Next session.

Teams end up with all four. Traces are the one that shows a request step by step, and the one the others join on.

#### Where it is in the code

Before this session, LaunchKit had `launchkit/trace.py`: an in-memory list of events per turn (model calls with their
tokens, tool calls with an estimate of their result size) that the chat page prints. It records nothing about order
across agents, sub-agents, who asked or which version ran, and nothing leaves the process. On the Session 6 branch,
`launchkit/observability.py` sends every turn to Netra as a trace (page 6).

On the chat page, `POST /run` answers 200 at once: it only starts the turn as a job. The turn's events stream back on
`GET /jobs/<id>/events`; in the browser's DevTools → Network, that row shows 200 and a time a few seconds longer than
the turn. The side panel's "took N s" is the turn itself.

#### How real products do it

Pencil traces every Scribble turn in Netra and reads how a turn ended in Loki (its logs); the two join on session and
run ids (page 17). Axari uses traces to debug hallucinations: which input and which tool result led to the wrong
answer.

#### Discussion

Ask first: "What did you look at the last time an agent got it wrong?" Take answers, then walk the four signals. Land
on traces: one request, in order.

Then, on Maya's 200: "Which step went wrong? Did anything go wrong?" A good answer is "we can't tell from here". Leave
it open: the hands-on answers it.

#### Read further

- OpenTelemetry, observability primer: opentelemetry.io/docs/concepts/observability-primer/
- Google SRE book, monitoring distributed systems: sre.google/sre-book/monitoring-distributed-systems/

<div class="page"></div>

## 2 · Traces, spans and sessions

<p class="mapmove">Deck: P2a (live, a healthy request), P2b, P2c (live, sessions)</p>

#### What it is

- **Trace:** one request, from start to end. In LaunchKit, one turn: one message and its answer.
- **Span:** one step inside it, with a start, an end, a parent, attributes (key-value pairs) and sometimes events (a
  named moment inside the span).
- **Session:** all the traces of one conversation.

How an agent request maps:

- the agent run is the root span, or sits just under it;
- each model call, tool call, retrieval, memory read and sub-agent is a child span;
- a sub-agent's own steps sit under the sub-agent, so the tree shows who called whom;
- read top to bottom and left to right, and the trace is the request replayed in order.

**Ids.** Each trace carries the session id (the conversation), the user id and the tenant id (the brand or customer).
They are what let you filter to one conversation, one user or one brand. They must come from the signed-in request,
never from anything the model wrote: a model can be talked into naming someone else. Same rule as Session 4's folders.

#### The options and what each costs

- **One trace per turn** (LaunchKit, Pencil). Easy to read, and sessions group the turns. A long conversation is many
  traces, joined only by the session id.
- **One trace per conversation.** Everything in one tree; it grows without end, and very large traces can fail to open.
- **One trace per background job.** Needed when work outlives the request (Session 5's jobs). It has to be linked back
  to the turn that started it, or it is a span with no parent (page 7).

#### Where it is in the code

`observability.turn()` (`launchkit/observability.py:103`) opens the root span, named `turn`, around every turn, and
sets the session, user and tenant ids from the request. `run_main` (`launchkit/agents/main_agent.py:195`) runs the
turn inside it. A LaunchKit turn in Netra looks like this (the healthy Ember request `8fa146f2`):

```
turn                                   29.6 s   the request; ids, versions, research.searches
  agno.agent.run.unknown               29.4 s   the main agent's run
    gpt-4.1-mini        > openai.chat    1.6 s   a model call: plans the next step
    find_tool                            0.0 s   the catalogue: which skill or tool fits
    gpt-4.1-mini        > openai.chat    1.0 s
    run_skill                            0.0 s   loads competitor_research
    gpt-4.1-mini        > openai.chat    1.9 s
    run_tool                            10.4 s   runs research_many
      research                          10.4 s   the research agent (its own span)
        agno.agent.run.unknown          10.4 s
          gpt-4.1-mini  > openai.chat    1.5 s
          search_web                     5.0 s   finds the Kiln Roasters page
          gpt-4.1-mini  > openai.chat    2.1 s
          save_brief                     0.0 s
          gpt-4.1-mini  > openai.chat    1.8 s
    gpt-4.1-mini        > openai.chat    2.5 s   writes the reply
    gpt-5-nano          > openai.chat   12.0 s   the memory step after the reply
```

Real span names differ from the deck's drawing (which uses the convention's names): say so in the room.

`LAUNCHKIT_PARTICIPANT` (`launchkit/settings.py:38`) puts the person's name in front of every session and user id they
send (`observability._named`, line 97), so in a group's shared project `session_id contains maya-name` finds their
traces.

#### How real products do it

Pencil: one Scribble turn is one trace under an agent span; the session id is the conversation id, the tenant id the
workspace id, and the user id is set on every turn. Cyber Sierra records tenant- and user-level spans.

#### Discussion

On the live trace, ask: "Where did the time go?" (the research agent, and inside it the 5-second search). Then, on the
sessions view: "What would you need to ask for everything Harbor did this morning?" A good answer: the tenant id on
every trace, set from the request.

Then the discussion slide: "Which span would you open first for Maya's empty answer?" Most people open the last span.
The cause is usually earlier, in a tool result or the decision before it. Say the hands-on will open this exact
trace.

#### Read further

- OpenTelemetry, traces: opentelemetry.io/docs/concepts/signals/traces/
- Netra, traces: docs.getnetra.ai/Observability/Traces/overview.md

<div class="page"></div>

## 3 · The OpenTelemetry GenAI conventions

<p class="mapmove">Deck: P2g</p>

#### What it is

Shared names for agent spans, so any backend can read them. The main operations: `chat` (one model call),
`invoke_agent` (one agent run, nested for sub-agents), `execute_tool` (one tool call, direct or through MCP),
`retrieval`, memory operations, and `plan`.

Attributes worth knowing:

- `gen_ai.operation.name` and `gen_ai.provider.name` on every model span;
- `gen_ai.request.model` and `gen_ai.response.model`, which can differ (a proxy or alias);
- token usage, including cached and reasoning tokens;
- `gen_ai.request.tools`: the tools offered to the model.

Prompt and response text are opt-in content, not attributes, because they often hold personal data.

**Status in 2026.** In June 2026 the GenAI and MCP conventions moved to their own repository
(semantic-conventions-genai), and they are still marked Development. Names can change between releases.

#### The options and what each costs

- **Follow the convention.** Any backend reads your spans; dashboards and evals work across tools. The cost: names
  change while it is in Development, and you follow.
- **Your own scheme** (Pencil's `scribble.tool.<name>`). Stable and readable for your team. The cost: no tool
  understands it without configuration.
- **Whatever the instrumentation emits.** OpenInference (Arize) and OpenLLMetry (Traceloop) are both common, and one
  trace can mix them. The cost: you inherit their choices, and their changes.

Whichever you pick: pin the instrumentation library's version, and keep attribute names in one place in your code.

#### Where it is in the code

What LaunchKit actually emits, through Netra's instrumentation: model spans named `openai.chat` (the OpenAI library's
call) under a parent named after the model, `gpt-4.1-mini` (Agno's view of the same call). They carry `gen_ai.system`,
`gen_ai.request.model`, `gen_ai.response.model`, `gen_ai.usage.prompt_tokens` and `completion_tokens`,
`gen_ai.request.tools`, and in development `gen_ai.prompt.N.content` and `gen_ai.completion.N.content`: the older
OpenLLMetry style, not the current convention's `gen_ai.operation.name`. Tool spans carry `gen_ai.tool.name` and
`netra.span.type = TOOL`. LaunchKit's own attributes are in one place, `STAMPED` (`launchkit/observability.py:27`) and
`record_turn` (line 122).

#### How real products do it

Pencil names its own tool spans `scribble.tool.<name>`; its model spans come from instrumentation. LaunchKit's span
names in Netra include `find_tool`, `run_skill`, `run_tool`, `research` and `search_web`.

#### Discussion

"Should LaunchKit follow the convention's span names, or its own scheme? What breaks when the convention renames an
attribute?" A good answer: dashboards, alerts and saved views that filter on the old name go quiet without an error.
Keep names in one module, and check dashboards after an upgrade.

#### Read further

- Dash0, the GenAI conventions explained: dash0.com/knowledge/opentelemetry-genai-semantic-conventions-explained
- semantic-conventions-genai: github.com/open-telemetry/semantic-conventions-genai

<div class="page"></div>

## 4 · Recording the decision

<p class="mapmove">Deck: P2f (live, the model span that picks a tool), G4 (ticket 2)</p>

#### What it is

Most traces record what the agent did and what came back. That is enough when something crashes. When a request is
wrong but nothing broke, the bug is usually in why the agent chose a step. Record:

- the tools offered to the model, with their descriptions;
- the tool it picked and its arguments;
- its reasoning, or a reasoning summary, where the provider returns one;
- the prompt and agent version.

#### The options and what each costs

- **Record the action only** (tool name, result). Cheap. A wrong tool choice looks like a mystery.
- **Record the offer and the choice.** The tools offered and the pick with its arguments come free on the model span
  from instrumentation; the cost is that they are content, so production redaction decides what survives.
- **Record reasoning.** Only where the provider returns it. Reasoning text is long and can contain user data, so it
  follows the same capture rules as prompts.
- **Record a decision span of your own**, when the choice happens in your code rather than the model (a router, a
  catalogue lookup): name it, and put the options and the pick on it.

#### Where it is in the code

**On a real trace** (`demo-live`, development): open the first `gpt-4.1-mini` span under the main agent's run, then its
`openai.chat` child.

- `gen_ai.request.tools`: the three doors offered, `find_tool`, `run_skill` and `run_tool`, each with its description
  and parameters.
- `gen_ai.completion.0.content`: the choice, for example
  `{"name": "find_tool", "arguments": "{\"query\": \"…Owala bottle launch…\"}"}`.
- `gen_ai.completion.1.finish_reason = tool_calls`, and the tokens, cost and time.
- The parent `gpt-4.1-mini` span's output shows the same choice as a `tool_calls` list.
- No reasoning: gpt-4.1-mini returns none (`llm.usage.reasoning_tokens = 0`). The why is inferred from the options and
  the choice.

**In production** (`demo-prod`, the same span): the tools offered, `finish_reason`, tokens and cost are kept; the
choice reads `[not kept outside development]`. The next span, the `find_tool` tool span, still shows the tool's name
and its input, so the decision is still readable one span later.

LaunchKit's main agent has three doors; the real choice among the catalogue's tools is in `find_tool`'s output (every
candidate with its "pick me when" note) and the next `run_tool`'s input.

**Ticket 2** (`seeded-1`, page 14) is solved the same way. Its model is scripted, so the choice is recorded on a span
of its own, `choose a tool`: `tools.offered`, `tools.descriptions` (`get_brand_facts: facts`,
`search_web: look up anything: products, warranties, prices, news`) and `tools.picked = search_web`. The right tool
was offered with a vague description; the one picked claimed warranties.

#### How real products do it

Anthropic's and OpenAI's APIs return the tool call with its arguments; reasoning models can return a reasoning summary.
Netra's instrumentation records `gen_ai.request.tools` on every model span.

#### Discussion

"When the agent picks the wrong tool, what would you need in the trace to tell a bad tool description from a bad model
choice?" A good answer: the tools offered with their descriptions, the pick, and the question. If the right tool's
description doesn't match the question's words, it is the description; if it does and the model still chose wrong, it
is the model or the prompt. Credit Shanimol's review comment, which raised this.

#### Read further

- Anthropic, writing tools for agents: anthropic.com/engineering/writing-tools-for-agents

<div class="page"></div>

## 5 · Where to capture, and choosing a tool

<p class="mapmove">Deck: P2d, and the "What about Datadog?" question</p>

#### What it is

Three places to capture agent traces:

- **An SDK in the code.** Sees the whole run, including tools and sub-agents, and knows who asked.
- **A gateway in front of the model** (a proxy such as LiteLLM, or a vendor's gateway). Needs no code change, but sees
  only model calls.
- **The APM you already run.** Puts agent spans next to service spans, in the tool on-call already watches.

What comes free and what you write: auto-instrumentation records what ran (the agent framework's steps, every model
call with its model and tokens, and HTTP and MCP calls where those libraries are instrumented). Only your code knows
who asked, which prompt and agent version ran, what a step meant for the business, and why the model chose a step.

#### The options and what each costs

Netra, Langfuse, LangSmith, Braintrust, Arize Phoenix, Datadog's LLM observability, Opik and Laminar all accept
OpenTelemetry. They differ in how well they show long runs, their eval features, licence and self-hosting, and what
they bill on (per span, per trace, per GB, per seat). Agent runs produce many spans per request, so pricing
differences show up quickly. Instrument with OpenTelemetry and the backend stays swappable.

Some frameworks trace for you: LiveKit now has tracing built in. That is the quickest start, and it sees only what the
framework sees.

**If someone asks about Datadog.** Datadog's LLM observability, Netra and Langfuse can all trace agent runs: model
calls, tool calls, tokens and cost. Choose by fit: what you already run, how deep the agent-specific features go
(evals, prompt versions, conversation views), cost, and data control. This session uses Netra because Pencil and Axari
use it; every skill in it works the same way in the others.

#### Where it is in the code

LaunchKit uses an SDK in the code: `Netra.init` in `observability.setup()` (`launchkit/observability.py:79`), with an
explicit instrument list (page 6). It also passes through a gateway, the LiteLLM proxy, which would see only the model
calls.

#### How real products do it

Pencil and Axari: Netra's SDK. Cyber Sierra: Langfuse, moving to Netra. Ally: LiveKit's built-in tracing.

#### Discussion

On P2d, ask: "Which of the right-hand items (who asked, which version, what a step meant, why it chose) could a
library ever know on its own?" Good answer: none of them. Then: "What would a gateway alone miss for LaunchKit?" The
tools, the research agent, the searches and every id.

#### Read further

- Laminar, agent observability tools compared: laminar.sh/article/top-6-agent-observability-platforms (written by a
  vendor; check pricing on each tool's own site)

<div class="page"></div>

## 6 · How LaunchKit is traced: `observability.py`

<p class="mapmove">Deck: P2d, P2e (live, about 5 minutes on screen)</p>

#### What it is

A production setup is a handful of habits: capture the right library, one trace per request, ids from the request,
versions on every span, content kept only in development, and the numbers you will want later. `launchkit/observability.py`
(about 130 lines) is all six. Walk it top to bottom in the room; stop on three lines (marked ★).

#### Where it is in the code

**`setup()` (line 79).** Starts Netra once, if `NETRA_OTLP_ENDPOINT` is set (without it, nothing is traced at all).

- ★ `instruments={AGNO, OPENAI, THREADING}` (line 88). OPENAI because the code calls the OpenAI library; the LiteLLM
  proxy is only the address, and instrumenting LiteLLM would capture no model calls. AGNO for the agents' runs.
  THREADING because the research agent runs on another thread: without it, its spans would lose their parent. An
  explicit list replaces Netra's defaults, so every instrument needed must be named.
- `environment` comes from `NETRA_ENV` (default `development`); `trace_content` is on only in development.
- Adds `Stamp` to every span, and outside development puts `Redact` just before the exporter (`_before_export`, line
  72).

**`turn()` (line 103).** The root span for one turn.

- ★ `Netra.set_session_id`, `set_user_id` and `set_tenant_id` from the signed-in request, never from the model. With
  `LAUNCHKIT_PARTICIPANT` set, the session and user ids start with the person's name (`_named`, line 97).
- `Netra.set_input(req.text)`: the request on the turn span (redacted outside development).
- The prompt and agent versions go on the turn span, and into OpenTelemetry **baggage**, so they travel with the
  context.

**`Stamp` (line 43).** A span processor: as every span starts, it copies the ids and versions from the baggage onto
the span. So every span, the instrumented model calls included, carries `agent_version`, `prompt_version` and the ids,
and a widget can group any span by version.

**★ `Redact` (line 53) and `_before_export` (line 72).** Outside development, as each span ends and just before Netra
sends it:

- content keys (`gen_ai.prompt.N.content`, `gen_ai.completion.N.content`, `input`, `output`, `*.arguments`,
  `*.result`; `CONTENT`, line 38) become `[not kept outside development]` on every span except tool spans;
- tool spans (`netra.span.type = TOOL`) keep their input and output: a search's query and "No pages found" are what
  you debug from;
- anything shaped like a key (`sk-…`, `Bearer …`; `SECRET`, line 39) becomes `[secret]` everywhere.

Why it runs as each span ends: the first version cleaned each attribute as it was set, from the start of the span. Its
own check passed. In the first dry run a production trace still carried 192 content attributes, because Netra's
processors write some attributes their own way, some only as the span ends. The fix moved the cleaning to the last
step before export, and the check (`checks/test_obs.py`) now sends a production turn through Netra's real pipeline and
reads what the exporter would send.

**`record_turn()` (line 122).** The numbers the hands-on reads, on the turn span: `research.searches` (how many
`search_web` calls), `loop_guard.triggered`, `loop_guard.attempts`, and the reply as the turn's output.

#### The options and what each costs

- **Netra's own privacy switches.** In SDK 1.3.0 they don't do what their names suggest: `trace_content=False` still
  records prompts, and `enable_scrubbing` treats anything named "token" as a secret, so the token counts (and cost)
  go blank. Test a privacy option on a real trace before trusting it.
- **Redaction in the collector** (the OpenTelemetry Collector's redaction processor). Central, but the data has
  already left the service.
- **Redaction in the service** (LaunchKit). Nothing leaves unredacted; the cost is code you own and must test.

#### How real products do it

Pencil starts the Netra SDK once at service start with the Agno, model and HTTP instruments; it captures full content
in every environment, and since September 2026 redacts credentials before export.

#### Discussion

Ask: "Which line would you check first if production traces started showing prompts?" (`_before_export`, and the
environment). Then: "What else would you put on every span with `Stamp`?"

#### Read further

- Netra docs: docs.getnetra.ai/netra
- OpenTelemetry, baggage: opentelemetry.io/docs/concepts/signals/baggage/

<div class="page"></div>

## 7 · Keeping one trace together

<p class="mapmove">Deck: P2e (THREADING), G4 (ticket 3, the missing step)</p>

#### What it is

The current span travels with the code as **trace context**. It is lost when work crosses a boundary: a new thread, an
async task started without the context, a queue or background job, another process, or a remote service such as an MCP
server. Lost context starts a new trace: a sub-agent looks like a separate run, the parent request looks incomplete,
and a span with no parent can disappear from the trace view.

#### The options and what each costs

- **Copy the context into the thread** (OpenTelemetry's threading instrumentation does it for Python threads).
  Automatic, if the instrument is on.
- **Pass it in a header** (W3C `traceparent`) for HTTP and MCP calls. Needs both sides instrumented.
- **Put it in the message or job** (`opentelemetry.propagate.inject` when the job is queued, `extract` in the worker),
  or an environment variable for a subprocess. Explicit; you own it.
- **Link instead of parent**, when the work genuinely belongs to another trace (a nightly batch): a span link keeps
  both traces findable.
- **Trace in the parent only.** Pencil records each subprocess tool as a span in the parent process, because starting
  Netra in every tool process cost about 5 seconds per call. Fast; nothing inside the tool process is traced.

**Parallel calls and guards.** The research agent makes no parallel tool calls (`parallel_tool_calls=False`), so the
loop guard can stop the next search. Calls issued together in one model response all run, even after a guard decides to
stop: in a measurement before this was set, one guarded run made five searches with the guard firing four times.

#### Where it is in the code

- THREADING in the instrument list (`launchkit/observability.py:88`) carries the turn's context into the research
  agent's thread; the `research` span (`launchkit/orchestration/research_team.py:64`) then sits under `run_tool`.
- `parallel_tool_calls=False` for the research model: `research_team.py:36`.
- **Ticket 3** (`seeded-3`, page 14) is the failure on purpose: `scripts/seeded_failures.py`'s worker attaches an empty
  context before it writes the memory, so `save_memory` is a root span in a trace of its own, with no session, user or
  brand.

#### How real products do it

Pencil: tool subprocesses are traced from the parent; sub-agents nest in the same trace. Axari's agents run in
sandboxes and are traced the same way.

#### Discussion

"LaunchKit's research agent runs on its own thread. What carries the context, and who is responsible for it? Should a
tool subprocess start its own tracer?" A good answer: the threading instrument carries it here; for a subprocess, pass
`traceparent` in its environment, or trace it from the parent and accept the blind spot.

#### Read further

- OpenTelemetry, context propagation: opentelemetry.io/docs/concepts/context-propagation/

<div class="page"></div>

## 8 · What to record, and what never to

<p class="mapmove">Deck: D1 (Monday, live: demo-live and demo-prod side by side), the discussion "Full content or
metadata in production?", D2</p>

#### What it is

How personal data and secrets reach traces: prompts and replies, tool arguments, error messages (which often repeat
the user's input), names in user and tenant labels, and HTTP spans that record headers (which can hold keys).

#### The options and what each costs

- **Full content.** Best for debugging, and lets a bad trace be replayed as a test. Every trace is a copy of the user's
  data. Pencil does this in every environment today.
- **Redacted content.** Keep the shape, mask what matches. LaunchKit in production keeps the tools' inputs and results
  and hides the request, prompts and replies. The cost: a redaction rule is code that can miss.
- **Metadata only.** Ids, timings and structure. Safest; you debug from shape alone, and you cannot replay.
- **A reference, not a copy.** For files: a storage URL and a hash instead of the content. Clinic 150 moved to this
  after copies held in memory crashed their servers.

Redact before export: after the data lands, it is already stored, copied and visible to everyone with access. Test it
on a real production trace, not only in a unit test.

**If it has already leaked**, in this order: (1) rotate every exposed credential; (2) stop the source: redact before
export; (3) purge the affected traces, or let retention expire them; (4) prevent: no real names in ids, errors recorded
by type rather than message.

**A trace is not a compliance record.** Traces can be sampled, expire and be redacted. A record for auditors must be
complete and kept by policy: system prompts, model cards. Cyber Sierra keeps those in S3, apart from its traces.

#### Where it is in the code

`Redact` and `_before_export` (`launchkit/observability.py:53, 72`), page 6. The live moment: open `demo-live` and
`demo-prod`, the same Maya request recorded once in each environment.

| On the trace | `demo-live` (development) | `demo-prod` (production) |
| --- | --- | --- |
| The request and the reply (`turn` span) | visible | `[not kept outside development]` |
| Prompts and the model's choice (`openai.chat`) | visible | `[not kept outside development]` |
| Tools offered (`gen_ai.request.tools`) | visible | visible |
| Tool inputs and results (`find_tool`, `search_web`) | visible | visible |
| Tokens, cost, time, ids, versions | visible | visible |

The production redaction check: `checks/test_obs.py` (`uv run launchkit check obs`).

#### How real products do it

Pencil found live credentials in HTTP spans in September 2026, rotated them, and has redacted before export since. It
still captures full prompts and responses everywhere. Cyber Sierra keeps compliance records in S3.

#### Discussion

Ask the question first: "Full content or metadata in production?" Walk the four options. Then: "Pencil captures full
content everywhere; LaunchKit keeps it in development only. What would you lose with metadata only?" Good answer: the
exact prompt and tool output, so you debug from structure, ids and versions. On D2, ask the room for the order of the
leak response before reading it.

Guardrails, which stop personal data reaching the model in the first place, are the security session.

#### Read further

- OWASP, logging cheat sheet: cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html
- OpenTelemetry Collector, redaction processor: github.com/open-telemetry/opentelemetry-collector-contrib (processor/redactionprocessor)

<div class="page"></div>

## 9 · Cost you can trust

<p class="mapmove">Deck: D3 (Wednesday, live: a trace's cost, then Analytics)</p>

#### What it is

What a request costs:

- **tokens:** input, output, cached (cheaper) and reasoning (hidden thinking you still pay for);
- **not tokens:** image generation, sandbox seconds, paid APIs. Tracing tools don't know these; record each as a span
  with a usage record, or the cost per request is under-reported.

**Double counting.** Parent spans often add up their children. Summing every span counts the same tokens twice: read
the lowest-level spans.

**Tracing has a cost of its own:** time (Pencil paid about 5 seconds per tool call starting Netra in each tool
process), memory (Clinic 150 held a copy of every file for the trace and ran servers out of memory), and storage
(every span is stored and paid for). Some blind spots are chosen: know where yours are.

#### The options and what each costs

- **Cost from the tracing tool** (Netra prices each model call from its tokens and the model's price list). Free and
  per request; it misses everything that isn't tokens.
- **Cost from the provider's bill.** Complete, but monthly and not per request, user or brand.
- **Your own usage spans** for images, sandbox seconds and paid APIs. Complete and per request; you write them.

#### Where it is in the code

In LaunchKit's traces, tokens and cost sit on the `openai.chat` span; its parent, `gpt-4.1-mini`, shows $0 and no
tokens, so the trace total counts each call once. The live clicks (`8fa146f2`):

1. Traces → last 6 hours → Environment = production → Session ID = `8fa146f2` → open it.
2. The first `gpt-4.1-mini` span: $0, no tokens.
3. Its `openai.chat` child: about 1,400 prompt and 20 completion tokens, about $0.0006.
4. The trace total: about 12,400 tokens, $0.004.
5. Analytics, the same time range: cost by model. From the recording: gpt-4.1-mini about $0.45, gpt-5-nano about
   $0.06, about $0.52 in all. Its request count for gpt-4.1-mini (about 2,000) is double the real calls: Netra counts
   the `gpt-4.1-mini` span and its `openai.chat` child as two requests. The cost is not doubled.
6. Cost by brand: Harbor about $0.25, Alder about $0.16, Ember about $0.10. Harbor costs the most with fewer requests
   than Alder (53 against 56): nearly all its questions go to research. If the tenant panel isn't in Analytics, show
   an unsaved widget: scope Traces, Total Cost, grouped by tenant, filtered to production.

Non-token costs LaunchKit has: images (Session 1) and sandbox seconds (Session 5). Neither is priced in Netra.

#### How real products do it

Pencil: token usage sits on the model spans; parent totals count tokens twice, so its rollups read the leaf spans.
Axari records cost with a breakdown.

#### Discussion

Ask first: "What's missing from a token-only dashboard?" Good answer: images, sandbox seconds, paid APIs, and tracing
itself. Then: "Which one cost number would you put on LaunchKit's dashboard first, and what would it take to trust it?"

#### Read further

- Dash0, GenAI metrics and token usage: dash0.com/knowledge (GenAI semantic conventions)
- Netra docs, analytics: docs.getnetra.ai/netra

<div class="page"></div>

## 10 · Finding the root cause

<p class="mapmove">Deck: G3 (ticket 1, before any method), G0 (the method), G2 (three traps)</p>

#### What it is

The method:

1. Start from the complaint, or the number that moved.
2. Find the request: by conversation id (session id), not trace id.
3. Read it as a transcript first, then the span tree.
4. Find the first span that went wrong, not the last one that looks wrong.
5. Prove how the request ended, in the logs.
6. Compare with a request that worked.
7. Give one verdict: verified, not verified, or inconclusive.

**The first span, not the last.** In Maya's trace the reply at the end looks wrong, but it is only the symptom. The
cause is the first search, which came back empty; everything after followed from it.

**Three traps.**

- An empty search often means the time window is too narrow, not that the data is missing.
- Error flags miss failures that never raise: a tool that returns "quota exceeded" as text (ticket 1), or a search that
  succeeds and returns nothing (the hands-on). Pencil's error flag misses most Scribble failures for this reason.
- Traces and logs only join on an id both carry.

**With a coding agent.** Through the Netra MCP server, Claude Code or Cursor can query traces by session, open a trace
and read its spans. With the repository open in the same window, it can go from the trace to the line of code. In the
hands-on that is how members find the bug.

#### The options and what each costs

- **Read traces by hand in the UI.** Precise; slow across many traces.
- **Ask a coding agent through the MCP.** Fast, joins traces and code; it can sound sure when it is wrong, so check its
  claim on the trace (step 7's verdict).
- **Dashboards first.** Shows what moved and for whom; never shows why.

#### Where it is in the code

The order in the session: ticket 1 (`seeded-2`) is tried before the method slides; G0 names what the room just did;
G2's middle trap is ticket 1. Tickets 2 and 3 follow (page 14).

#### How real products do it

Pencil joins Netra traces and Loki logs on session and run ids; log lines don't carry the trace id, so the join is a
search, not a click.

#### Discussion

On ticket 1, before any method: "Read what the tool returned, not only its status." On G0: "Which of the seven steps
did you skip in the hands-on?" (usually 5 and 7).

#### Read further

- Google SRE book, effective troubleshooting: sre.google/sre-book/effective-troubleshooting/

<div class="page"></div>

## 11 · Running it in production

<p class="mapmove">Deck: H6 (hands-on step 5), D4 (Friday 2 a.m.), D5 (live: dashboard, guard filter, alert form), and
the discussions "What would your team set alerts on?" and "How much of a trace do you need to replay it as a test?"</p>

#### What it is

**What to watch.** A number earns its place by what it would change. Candidates: tool calls per request (a loop), one
step's latency (a slow or broken tool), guard firings (a tool broke, but users get fast replies), cost per request (a
prompt or cache change), time to first token (what the user feels), and eval scores (quality drift).

**Alert on the part that changed.** In the recording, Harbor's research step went from about 23 s to 37 s (1.6×),
while the whole request went from about 37 s to 50 s (1.35×, 49.5 s measured). In testing, an alert on whole-request
latency at 50 s never fired: the change was diluted in the rest of the request. An alert on the research span above 30
s fired about four and a half minutes into v4 traffic and stayed quiet on v3. Alert on the step that changed, and,
once a guard is in place, on how often it fires: with the guard on, latency looks normal again while the tool is still
broken.

**What to keep, and who sees it.** Keep whole runs. Sample the healthy ones and always keep the failed, slow and
expensive ones. Decide retention per environment. Put the tenant id on every span and decide who may open which
customer's traces.

**What a trace connects to.** Logs: join on an id both carry; put the trace id in every log line. Tests: a bad trace
becomes a test case (Harbor's question on v4 must not loop), re-run after every change; that is the agent evaluation
session.

**Replaying a trace as a test** needs its inputs: the user's message, the brand, the prompt and agent version, and the
tool results or a way to get them again. That pulls against Monday's decision to keep no prompts in production:
`demo-prod` cannot be replayed exactly, `demo-live` can.

#### The options and what each costs

| Alert on | Catches | Misses |
| --- | --- | --- |
| Whole-request latency | big slowdowns everywhere | a slow step diluted by the rest (the hands-on) |
| One step's latency | the broken tool, early | a broken tool the guard has made fast |
| Guard firings | a broken tool behind a guard | slowness with no guard |
| Tool calls per request | loops | a single slow call |
| Error rate | real errors | failures that return as text (ticket 1) |
| Cost per request or brand | prompt or cache regressions | quality; often a daily report, not a page |

For the replay-as-test question: full content (replay exactly; holds user data), inputs only in a restricted store
with short retention, metadata plus a rewritten input (safe, may not reproduce the bug), or full content for a small
consented sample.

#### Where it is in the code

- The mark the guard leaves: `loop_guard.triggered`, `loop_guard.attempts` on the turn span (`record_turn`,
  `launchkit/observability.py:122`), and the `loop_guard_triggered` event on the search span where it stopped
  (`launchkit/guardrails/loop_guard.py:20`).
- Netra's alerts and widgets accept span-attribute filters, so both alerts are possible. The session sets none up.
  Netra's alert latency threshold is in **seconds** (widgets show milliseconds), and the shortest evaluation interval
  is 60 seconds for latency and 15 minutes for request counts.
- The D5 live moment: Dashboards → "Harbor since the release (Session 6)"; Traces → Environment = development →
  metadata `loop_guard.triggered` = `true` (the members' guarded turns from step 4); Alerts → create a rule, show the
  form (the metric, a filter on the research span, the threshold, the window, the contact point), close **without
  saving**.

#### How real products do it

Pencil has no alerts on trace data today. Netra calls looking across many traces "Insights" (themes in what users ask,
drift in cost or latency).

#### Discussion

Ask each team: "What would you actually be woken up for, and what would you do when it fires?" Then: "Which of these
would you not want at 2 a.m.?" Good answer: cost per request belongs in a daily report for most teams. Then: "Pencil has
no alerts on trace data today: which would the room add first?" On replay: "Harbor's bad trace from Friday is
production, so its prompt is not kept. Can you replay it? What is the minimum a test needs?"

#### Read further

- OpenTelemetry, sampling: opentelemetry.io/docs/concepts/sampling/
- Netra, alert rules: docs.getnetra.ai/Alert-rules/Alert-rules.md

<div class="page"></div>

## 12 · The hands-on, step by step

<p class="mapmove">Deck: H0 to H6 · 25 minutes · cards: TICKETS.md and docs/obs-1.md on the -prd branch</p>

#### What it is

One problem, followed the way a production team would: see it on the dashboards, find the cause in a trace, reproduce
it, guard against it, and decide what to alert on. Participants write no code.

**The story.** This morning LaunchKit shipped agent v4. Maya, Harbor: "Since this morning, every competitor question
takes ages, and the answers say there's nothing out there. There is: Owala launched a new bottle last week. Ember and
Alder say theirs are fine."

**How groups work.** Eleven groups, each with its own Netra project. The topic lead shares the dashboards on screen.
Members put the project key in `.env`, send requests from the chat page, and read traces by asking Claude Code or
Cursor through the Netra MCP server, with the repository open in the same window. Maya's request, word for word,
everywhere in the session:

> What is Owala doing for its bottle launch this season? I want their message, channels and what to avoid copying.

#### Step 1 · Dashboards (5 minutes, the lead's screen)

**Lead:** Dashboards → "Harbor since the release (Session 6)", last 6 hours. Harbor's searches per request (v3, then
v4); research latency by brand; Harbor's research, v3 against v4. Ask: what changed, for whom, and when? Point out the
whole request moved less; it comes back in step 5.

**Members, optional:**

> In production, how many search_web calls does a Harbor turn make on average on agent_version v3, and on v4? Use
> research.searches on the turn span (the root span named turn). And Ember's?

**Expect:** Harbor 1 to 5 searches before (mostly 3), 5 every time after; research about 23 s, then 37 s; Ember and
Alder don't jump. Decision to write down: which of these goes on a wall screen?

#### Step 2 · One trace, and a question (5 minutes)

**Lead:** Traces → Session ID = `0570f376` (backup `122e4e01`) → open. Five `search_web` spans, each "No pages found
for … Try different words", then `save_brief` and an honest reply. Nothing is red. It is production: the request,
prompts and replies are hidden; the searches and their results are not.

**Members**, in their coding agent:

> Why is Harbor slow since the v4 release? Compare Harbor's production traces on agent_version v3 and v4.

> Every Harbor search_web call on v4 returns "No pages found" and Ember's and Alder's don't. What in this repo could do
> that?

**Expect:** the agent finds the `own_site` line in `launchkit/tools/search_web.py` and Harbor's `rules.yaml` with no
`own_site` (page 13). If nobody's agent gets there, prompt: "The search is the same code for every brand. What does it
read that is different per brand?" Decision: whose bug is the loop, the prompt's, the tool's or the release's?

#### Step 3 · Your own trace (4 minutes)

**Members:** chat page, sign in as Maya at Harbor, send her request word for word. Then:

> Find my latest trace: the session id contains &lt;your name&gt;. How many search_web calls did it make, what did each one
> return, how long did the turn take, and what was the final answer?

**Expect:** a development trace, so prompts and replies are visible. Five searches, all empty, 50 to 70 seconds
(depending on how busy the model proxy is).

#### Step 4 · The guard (6 minutes)

**Lead:** show `launchkit/guardrails/loop_guard.py` (about 40 lines). Mention the real fix (correct the `own_site`
line) and why we still want a guard: the next tool that breaks. Say in one sentence why the research agent makes one
search at a time (page 7).

**Members:** set `LOOP_GUARD=2` in `.env`, stop and start `uv run launchkit ui`, send the same request in a new
conversation. Then:

> Compare my last two traces: search_web calls, turn latency, the research span's latency, the final answer, and
> loop_guard.triggered.

| | Searches | Turn | Research span | Answer |
| --- | --- | --- | --- | --- |
| v3, before the release | 1 or 2 | about 40 s | about 15 s | a report on Owala's launch |
| v4, no guard | 5 | about 54 s (50 to 70 s) | about 37 s | "There is no public information…" |
| v4, `LOOP_GUARD=2` | 2 | about 30 s (40 s just after a restart) | about 13 s | no research found, and what it can do instead |

The guarded reply is the main agent's own words; the guard's sentence, "I couldn't find research for this; here's
what I can do without it.", is in `run_tool`'s output. On the trace: `loop_guard.triggered = true` and
`loop_guard.attempts = 2` on the turn span, a `loop_guard_triggered` event on the second `search_web` span. That search
span shows red: the guard stops the agent by raising `StopAgentRun`. The trace as a whole is not marked as failed.
`uv run launchkit check obs` checks the guard offline: red until `LOOP_GUARD=2`.

#### Step 5 · What would you alert on? (5 minutes, discussion)

**Members:**

> Which of my traces have loop_guard.triggered = true? Show loop_guard.attempts and research.searches on the turn span,
> and the loop_guard_triggered event.

**Lead:** optional, Traces → Environment = development → metadata `loop_guard.triggered` = `true`. Then the room
discusses (no alert is set up): which signal would have warned you before Maya did; what the 1.6× against 1.35× does to
an alert on the whole request; what still tells you the tool is broken once the guard hides the slowness; production
only, or development too. Answers to steer towards: page 11.

#### If something goes wrong

| What happens | What to do |
| --- | --- |
| A member's LaunchKit won't run | Pair with a neighbour; steps 1, 2 and 5 work without it. |
| The MCP doesn't answer | Check the MCP address (endpoint host + `/mcp`) and the `x-api-key` header (page 15); meanwhile follow on the lead's screen. |
| A member's agent finds no traces, or another group's | Its MCP server uses a different key from `.env`: add it again with the group's key. Ask for "the last hour". |
| A member's Harbor search finds pages | `AGENT_VERSION=v3` in their `.env`: remove it. |
| A member's turn does not research at all | The request is not word for word: the short "What is Owala doing…?" alone skipped research a third of the time in testing. |
| The model proxy is slow | Skip step 3; compare against `demo-live` instead. |
| The dashboards show no jump | Check the filters (Environment = production first) and the time range; fall back on `0570f376` next to a Harbor v3 trace. |

#### Read further

`TICKETS.md`, `docs/obs-1.md`, `READY-MADE.md` and `DECISIONS.md` on `session-06-observability-prd`.

<div class="page"></div>

## 13 · The release and the guard, in the code

<p class="mapmove">Deck: H3 (the cause), H5 (the guard) · answers: keep out of the room until step 2</p>

#### What it is

**The cause.** v4 added one line to `search_web` so research skips the brand's own website:
`found = [text for text in found if own_site not in text]` (`launchkit/tools/search_web.py:65`). Ember and Alder have
an `own_site` in `rules.yaml` (`ember.example`, `alder.example`). Harbor's workspace is older and has none, so its
`own_site` is `""` (`launchkit/agents/main_agent.py:179`), and in Python `"" in text` is true for every string: every
page is dropped, and every Harbor search comes back "No pages found … Try different words."

**The loop.** The research agent is told, unchanged and sensibly: "If a search finds no pages, search again with
different words, and try at least five different searches before you report that there is nothing"
(`launchkit/orchestration/research_team.py:19`). So every Harbor question makes 5 empty searches of about 5 seconds
each, and ends with an honest "there is no public information". Nothing raises, so nothing is red. The existing step
limit (six calls) would only stop it later.

**The guard** (`launchkit/guardrails/loop_guard.py`). One per turn, shared by the main agent and its research agents
(`main_agent.py:167`). It counts empty answers per tool in a row. When a tool comes back empty `LOOP_GUARD` times in a
row, it records `loop_guard_triggered` (tool, attempts) on the span, sets the turn's marks, and stops: the research
agent stops by raising `StopAgentRun` with "I couldn't find research for this; here's what I can do without it."
(`GAVE_UP`, line 8); a call from the main agent gets that sentence as the tool's answer. Off at `LOOP_GUARD=0`
(the `-prd` default); `-solutions` defaults to 2.

**The real fix.** Revert the line, or make it `if own_site and own_site in text`. There is no branch for it; mention
it. The guard does not fix the release; it stops the loop, tells Maya the truth, and leaves a mark to count.

#### The options and what each costs

- **Fix the line only.** Correct, and the next broken tool loops again.
- **A step limit** (LaunchKit's six-call leash). Stops a runaway, but late, silently, and after the slowness.
- **A guard on repeated empty results.** Stops early, says so, and leaves a countable mark. It can stop a search that
  would have found something on the third try; `LOOP_GUARD=2` is a judgement.
- **Change the instruction.** "Try five searches" was fine until a tool broke.

#### Where it is in the code

As above; the checks are `checks/test_obs.py` (seven: the guard stops at 2, v4 without the guard makes 5 searches, v3
finds pages, Ember unaffected, the main agent's search is guarded, one trace with ids and versions, production
redaction). On `-prd` the guard check is red by design.

`READY-MADE.md` on `-prd` does not explain the bug, on purpose: in the dry run a participant's agent quoted it as the
answer.

#### How real products do it

Most agent frameworks ship a step or tool-call limit; few ship a guard on repeated empty results. Session 5's jobs had
Stop for the human; this is the machine's own stop.

#### Discussion

"Whose bug is the loop: the prompt's, the tool's or the release's?" A good answer: the release broke the tool; the
prompt turned a broken tool into a loop; the guard is for the next one. Then: "The guard does not fix the release.
What does it fix, and what would you still have to do?"

#### Read further

`launchkit/guardrails/loop_guard.py`, `launchkit/tools/search_web.py`, `checks/test_obs.py`.

<div class="page"></div>

## 14 · The three tickets

<p class="mapmove">Deck: G3 (ticket 1, before any method), G4 (tickets 2 and 3) · about 3 minutes each</p>

#### What it is

Three broken traces, put into every group's project with the traffic (page 16), all development traces. Netra →
Traces → last 6 hours → Environment = development → Session ID as below. Describe the symptom only, let the room find
the span that gives it away, then confirm. The session ids are the script's numbers, not the ticket numbers.

**Ticket 1 · The quiet error · `seeded-2`**

- *Symptom:* "Anything new from Breeze's competitors this week?" got "Nothing new from Breeze this week". Nothing red.
- *The span that gives it away:* `run_tool` (input `search_web`). Its output is `"status": "success"` with "Search
  quota exceeded for this month. Upgrade your plan to continue." Every span is green.
- *Lesson:* read what tools return, not only their status; make failures real errors.

**Ticket 2 · The wrong tool · `seeded-1`**

- *Symptom:* the Flask Trail 750's warranty came back as two years, "from what the web says". It is five.
- *The span that gives it away:* `choose a tool`. `tools.offered` includes `get_brand_facts`; `tools.descriptions`
  has `get_brand_facts: facts` and `search_web: look up anything: products, warranties, prices, news`;
  `tools.picked = search_web`. Before it, `find_tool`'s output lists the same five tools with their descriptions;
  after it, `run_tool` runs `search_web` and gets web pages with no Harbor warranty.
- *Lesson:* record the decision; write tool descriptions as carefully as prompts, in the words a question uses.

**Ticket 3 · The missing step · `seeded-3`, then Name = `save_memory`**

- *Symptom:* "Remember: Maya prefers navy", and the memory write isn't in the trace.
- *The span that gives it away:* `seeded-3` has one `turn` span, nothing under it. Clear the Session ID filter and
  filter Name = `save_memory`: a root span in a trace of its own, with no session, user or brand.
- *Lesson:* carry context across threads, processes and queues on purpose.

#### The options and what each costs

- Ticket 1: the tool raises, or returns a result both the model and the trace can tell is an error, so the span goes
  red and an error-rate chart or alert sees it.
- Ticket 2: a better description ("this brand's facts that change over time, true today: warranty, prices, launch
  dates", LaunchKit's real one; with it the same question picks `get_brand_facts`), or a decision span that records
  the offer and the pick.
- Ticket 3: `opentelemetry.propagate.inject` into the job and `extract` in the worker, or a span link to the turn.

#### Where it is in the code

`scripts/seeded_failures.py` (internal numbers 1 = wrong tool, 2 = quota, 3 = no parent) with the scripted models
`fake:wrong_tool` and `fake:quota` (`launchkit/adapters/fakes.py`). The model for ticket 2 is scripted, so there is no
real model span for the choice: `choose a tool` stands in for it, recording what a real trace shows across the
`find_tool` output and the next `run_tool` input (part 2's `demo-live` span is the real-model version). For one ticket,
ask your own coding agent live through the MCP: "Open the trace for session seeded-1 and tell me how the tool was
chosen."

#### How real products do it

Pencil's error flag misses most Scribble failures, because they return as text. Pencil traces tool subprocesses from
the parent, a chosen blind spot.

#### Discussion

Ticket 1, before any method: let the room try for 3 minutes; if they stall, "read what the tool returned, not only its
status". Ticket 2: "Was the right tool offered? Then why wasn't it picked?" Ticket 3: "Where did the step go, and why
does no per-brand view count it?"

#### Read further

`docs/session-6/seeded-failures.md` on `-solutions`: the full answers.

<div class="page"></div>

## 15 · Netra in this session: setup and the MCP server

<p class="mapmove">Deck: H0 (check everyone's setup), P2a (switch to Netra) · README, Session 6</p>

#### What it is

Each group has its own Netra project, on Netra's demo host. One API key per group: the topic lead creates it (page 16)
and sends it to each member privately. The endpoint and MCP address are the same for every group:

- endpoint (`NETRA_OTLP_ENDPOINT`): `https://api.demo.getnetra.ai/telemetry`
- MCP server: `https://api.demo.getnetra.ai/mcp`, with the key in an `x-api-key` header

Members need the key and the endpoint in `.env`, and their coding agent connected to the MCP server, before the day.

#### Set up (members and leads)

**1. The branch:** `git checkout session-06-observability-prd` (leads: `-solutions`), `uv sync`. The LiteLLM key and
the VPN as in earlier sessions. No Docker and no `launchkit setup` for this session.

**2. `.env`:**

```
NETRA_API_KEY=<the group's key>
NETRA_OTLP_ENDPOINT=https://api.demo.getnetra.ai/telemetry
NETRA_ENV=development
LAUNCHKIT_PARTICIPANT=<first name, lowercase>
LAUNCHKIT_SEARCH=saved
LAUNCHKIT_SEARCH_DELAY=5
```

`AGENT_VERSION` unset (v4). `LOOP_GUARD` unset or 0 until step 4; **a lead presenting from `-solutions` must set
`LOOP_GUARD=0`** for the live opening, since that branch defaults to 2.

**3. The MCP server.** Its address is the endpoint's host with `/mcp`: `https://api.demo.getnetra.ai/mcp`
(`netra_mcp_url`, `launchkit/check_setup.py:288`). It authenticates with an `x-api-key` header carrying the same
project key.

*Claude Code*, once:

```
claude mcp add netra --transport http https://api.demo.getnetra.ai/mcp --header "x-api-key: <key>"
claude mcp list          # netra: connected
```

*Cursor*: `~/.cursor/mcp.json` (every project, key outside the repository) or `.cursor/mcp.json` in the repository
(git-ignored on this branch; never commit it):

```json
{
  "mcpServers": {
    "netra": {
      "url": "https://api.demo.getnetra.ai/mcp",
      "headers": { "x-api-key": "<key>" }
    }
  }
}
```

Cursor resolves `${env:NAME}` in `url` and `headers`, so `"x-api-key": "${env:NETRA_API_KEY}"` keeps the key out of
the file, with the variable exported in the shell profile (Cursor does not read the repository's `.env`). Restart
Cursor; check the server under **Customize** in the sidebar; if it does not connect, Output panel (Ctrl/Cmd+Shift+U) →
**MCP Logs**. Cursor asks for approval before each MCP tool call by default. Use Agent mode with the repository open.

**4. Check:** `uv run python -m launchkit.check_setup --netra`. It checks the key and endpoint, sends one span and
reads Netra's answer, sends an MCP `initialize`, and looks for the server in `claude mcp list` or in either `mcp.json`
(by its URL). Then `uv run launchkit ui` (`--port 8001` if 8000 is taken), send a message as Maya, and ask the agent
"Using Netra, list my five most recent traces: the session id contains &lt;name&gt;."

#### The Netra UI, as used in the session

- **Traces:** set the time range first (last 6 hours; Sessions view: last 2 days), then filter by Environment, Session
  ID, tenant (brand), user, Name (span name) or metadata (any attribute, for example `loop_guard.triggered` = `true`;
  metadata values are strings).
- **Sessions:** a conversation's traces. Don't read token totals there: Netra shows them as digits glued together.
- **Analytics:** cost, errors, latency, model usage, by model and tenant.
- **Dashboards:** "Harbor since the release (Session 6)" (page 16 for its filters).
- **Alerts:** create a rule; nothing is saved in the session.

#### What the MCP gives a coding agent

Tools to search traces (`netra_query_traces`, with filters on session, tenant, user, environment, span name and
metadata), open one (`netra_get_trace_by_id`), read a session (`netra_get_session_details`), and compute widget
metrics. If an agent gets lost: name the fields (`session_id`, `tenant_id`, `environment`, metadata `agent_version`,
`research.searches`, `loop_guard.triggered`), give a time range ("in the last hour"), or ask for a trace by id.

#### The SDK, in brief

`Netra.init(app_name, environment, instruments)` runs once. `set_session_id`, `set_user_id`, `set_tenant_id` tag the
current trace; `start_span` and decorators add your own spans; `set_input` and `set_output` set a span's input and
output. A short script must call `Netra.shutdown()` before it exits, or its last spans are lost.

#### If something breaks

| What you see | What to do |
| --- | --- |
| `Netra refused the span` | Wrong key, or the endpoint isn't the project's. |
| `Netra MCP in Claude Code or Cursor ... FAIL` | Add the server; for Cursor check `mcp.json` is valid JSON and the `url` matches exactly. |
| The agent sees no traces, or another group's | The MCP key differs from `.env`: add it again. Widen the time range. |
| The chat page answers, no trace appears | `NETRA_OTLP_ENDPOINT` missing from `.env`: add it, restart the UI. |
| `Address already in use` | `uv run launchkit ui --port 8001`. |

#### Read further

- Netra docs: docs.getnetra.ai/netra · traces · comparing traces · alert rules
- Cursor, MCP: cursor.com/docs/context/mcp
- Claude Code, MCP: docs.claude.com (Claude Code → MCP)

<div class="page"></div>

## 16 · Preparing a group's project

<p class="mapmove">For topic leads: once after the handover, and before each session (the mock and the real one)</p>

#### What it is

Each lead prepares their own group's project from `session-06-observability-solutions`, with their own group's key in
`.env`. Every script prints the last four characters of the key it uses: check they are your group's.

**Once:**

1. **Create the group's API key.** In Netra, open your group's project (if another project shows, click the project
   name at the top of the left navigation and pick yours). Settings → Project → API keys → **Create Secret Key**, name
   it after the group, and **copy it at once: Netra shows it only once.** Keep it private. Send it, with the endpoint
   `https://api.demo.getnetra.ai/telemetry`, the branch `session-06-observability-prd` and the pre-read, to each member
   by direct message. If you can't see Create Secret Key, your project role may not allow it: ask the session owner.
   If a key leaks, delete it in the same list, create a new one and send it again.
2. `.env` with the key, the MCP server and `check_setup --netra`, as on page 15.
3. `uv run python scripts/dashboards.py` makes "Harbor since the release (Session 6)" with six widgets and their
   groupings. Netra's MCP server drops widget filters, so add them in the UI: Dashboards → the dashboard → each widget
   → edit → filters → save. **Environment = production on every widget**, then the filters below.

| Widget | Filters after Environment = production | Grouped by |
| --- | --- | --- |
| Harbor: searches per request, v3 | metadata `netra.tenant_id` = harbor; metadata `agent_version` = v3 | `research.searches` |
| Harbor: searches per request, v4 | metadata `netra.tenant_id` = harbor; metadata `agent_version` = v4 | `research.searches` |
| Research latency by brand | metadata `netra.agent.name` = research; metadata `netra.span.type` = AGENT | tenant |
| Harbor research latency, v3 vs v4 | as above, and metadata `netra.tenant_id` = harbor | `agent_version` |
| Harbor research latency over time | as above, and metadata `netra.tenant_id` = harbor | time |
| Turn latency by brand | none besides the environment | tenant |

Saving a widget in the UI can drop its grouping: if a bar chart shows one bar, set Group by again and save.

4. Alerts → create a rule: check your role can open the form; close without saving.

**30 to 60 minutes before each session:**

```
uv run python scripts/replay.py --session
```

It sends the three recordings in `docs/session-6/recordings/` to your project as if LaunchKit had just made them: new
trace and span ids, the same session ids, times moved so the recording ends now, every gap and duration kept. No model
calls; about a minute. Then Traces, last 6 hours: find `8fa146f2` and `demo-live`.

| Recording | What it holds | Made by |
| --- | --- | --- |
| `traffic-spans.jsonl` | 30 minutes of production traffic: Harbor, Ember and Alder, 142 turns, the v4 release halfway, about 3% model timeouts; already redacted | `scripts/traffic.py --record` (real model, about $0.50) |
| `demo-spans.jsonl` | `demo-live`, `demo-prod`, `demo-maya` (three messages, the third a day earlier) | `scripts/demo_traces.py` (real model, about $0.03) |
| `seeded-spans.jsonl` | the three tickets | `scripts/seeded_failures.py --console --record` (scripted, free) |

**Old copies.** A replay adds; it never removes. Earlier copies slide back in time: the 6-hour views never see them,
but the Sessions view looks back 2 days, so a replay in the 2 days before a session shows `demo-maya` twice. Replay once,
on the morning.

**The session ids** (the same in every project):

| Session id | What | Env | Used in |
| --- | --- | --- | --- |
| `demo-live` | Maya's Owala request, v4: 5 empty searches, 54 s | development | P1 backup, P2f, D1 |
| `demo-prod` | the same request: 49 s | production | D1 |
| `demo-maya` | Owala request, three headlines, a shorter one the next day | development | P2c |
| `8fa146f2` | Ember (Li), before the release, healthy; backup `be77cce7` | production | P2a, D3 |
| `0570f376` | Harbor (Maya), v4, 5 empty searches; backup `122e4e01` | production | H3, G0 (the first span) |
| `seeded-2`, `seeded-1`, `seeded-3` | tickets 1, 2, 3 | development | G3, G4 |

**The live opening** (P1a): `.env` with `LOOP_GUARD=0`, `uv run launchkit ui`, and send one request before the session
to warm it up (the first request after starting the page takes about 15 seconds longer). The reply's "took N s" will
be 50 to 70 seconds; quote the number on screen.

#### Read further

`docs/session-6/facilitator-guide.md`: every click for every live moment.

<div class="page"></div>

## 17 · Case: Pencil

<p class="mapmove">Deck: P2h (how Pencil maps a Scribble turn), D1, D2, D3 · from Scribble's code</p>

#### What it is

- **Setup.** The Netra SDK (OpenTelemetry underneath) starts once when the service starts, with the Agno, model and
  HTTP instruments. A separate Netra project per environment: prod, UAT, Hydra, evals.
- **A turn's trace.** One request is one trace under an agent span. Agno and model spans come from instrumentation.
  Each subprocess tool is a `scribble.tool.<name>` span recorded in the parent process. Sub-agents nest in the same
  trace.
- **Ids.** Session id = conversation id, tenant id = workspace id; the user id is set on every turn.
- **Content.** Full prompts and responses in every environment.
- **Redaction.** Credentials redacted before export since September 2026, after live credentials were found in HTTP
  spans.
- **Cost.** Token usage on the model spans; parent rollups count tokens twice, so cost comes from leaf spans.
- **Logs.** Loki shows how a request ended. Traces and logs share session and run ids, not the trace id.
- **Known gaps.** Starting Netra in every tool process cost about 5 seconds per tool call, so the span moved to the
  parent and nothing inside a tool subprocess is traced. The error flag misses most failures; searches depend on the
  time window; very large traces can fail to open.

#### Against LaunchKit

| | Pencil | LaunchKit (Session 6) |
| --- | --- | --- |
| Content in production | full | redacted: tools kept, prompts and replies hidden |
| Tool spans | `scribble.tool.<name>`, in the parent | instrumented Agno tool spans |
| Ids | conversation, workspace, user | conversation, brand, user (with the participant's name) |
| Versions on spans | not mentioned | `prompt_version`, `agent_version` on every span |
| Alerts on trace data | none | none set up; discussed |

#### Discussion

Don't open real Scribble traces in the room: they hold customer content. Ask: "Which of Pencil's known gaps would hit
LaunchKit first?"

<div class="page"></div>

## 18 · Cases: Axari, Cyber Sierra, Ally, Clinic 150

<p class="mapmove">Deck: mentioned where the stories come up (D1, D2, D3) · from conversations with each team</p>

**Axari · Netra.** User and session ids, tool calls and user inputs, cost with a breakdown. Uses traces to debug
hallucinations: which input and which tool result led to the wrong answer. Its agents run in sandboxes; the tracing
works the same way.

**Cyber Sierra · Langfuse, moving to Netra.** Tenant- and user-level spans and prompt versions. For compliance, system
prompts and model cards are logged to S3, apart from traces. Its new version plans to use Netra for tracing and evals.

**Ally · LiveKit.** Voice pipelines built on LiveKit, with no tracing when they were built. LiveKit has since added
tracing and evaluation of its own.

**Clinic 150.** A chatbot: cost and latency, custom evals and some red teaming. Its tracing held a copy of every file in
memory so a trace survived a crash; large files caused out-of-memory crashes, so it now records the file's storage URL
instead.

Confirm with each team before the session that what is shown about them is fine.

<div class="page"></div>

## 19 · The numbers behind the session

<p class="mapmove">Deck: H2, H5b, D3, Q7 · read back from Netra on 30 November 2026</p>

**The recorded traffic** (30 minutes, 142 turns, production, the release halfway), as the dashboard shows it with the
production filter:

| Measure | v3 (before) | v4 (after) |
| --- | --- | --- |
| Harbor searches per request | 1×7, 2×1, 3×11, 4×5, 5×2 | 5×22, 6×4 (5×23 with `demo-prod`) |
| Harbor research span | 22.8 s | 36.6 s (1.6×) |
| Harbor whole turn | 36.7 s | 49.5 s (1.35×) |

Research span over the whole window: Harbor about 30 s, Ember about 20 s (one 132 s model timeout; about 15 s without
it), Alder about 12 s. Turn: Harbor 43 s, Ember 28 s, Alder 22 s. Cost: about $0.52 in all; Harbor $0.25, Alder $0.16,
Ember $0.10; gpt-4.1-mini $0.45, gpt-5-nano $0.06. The demo traces add one Harbor v4 production request (`demo-prod`),
so a group's project shows 23 Harbor v4 requests with 5 searches.

**Maya's request, one at a time** (gpt-4.1-mini through the proxy, 5 seconds a search):

| | Searches | Turn | Research span |
| --- | --- | --- | --- |
| v3 | 1 or 2 | 30 to 44 s (median 40) | 11 to 25 s (median 15) |
| v4, no guard | 5 (5 of 5 runs) | 53 to 57 s (median 54); 66 to 69 s when the proxy is busy | 37 to 38 s |
| v4, `LOOP_GUARD=2` | 2 (5 of 5, guard recorded 5 of 5) | 28 to 33 s (median 30) | about 13 s |

A turn costs $0.003 to $0.010. Cost is not part of the story: v4 is slightly cheaper (no pages to read).

**The alerts tried in testing:** whole-request latency above 50 s for Harbor never fired; research-span latency above
30 s fired about four and a half minutes into v4 traffic and stayed quiet on v3.

<div class="page"></div>

## 20 · Ready-made pieces

<p class="mapmove">Everything on session-06-observability-prd; nothing is built in the room</p>

| File | What it is | Part |
| --- | --- | --- |
| `launchkit/observability.py` | Netra setup, the turn span, ids, versions on every span (`Stamp`), redaction outside development (`Redact`), the turn's numbers (`record_turn`). | P2e, all |
| `launchkit/agents/main_agent.py` | `run_main` opens the turn's trace; `build_catalogue` makes one loop guard per turn on every `search_web` call, the main agent's own included. | all |
| `launchkit/orchestration/research_team.py` | The research agent: its own `research` span, one search per model message, "try at least five different searches". | hands-on |
| `launchkit/tools/search_web.py` | The search: saved pages, `LAUNCHKIT_SEARCH_DELAY` seconds each; v4's `own_site` line. | hands-on |
| `launchkit/guardrails/loop_guard.py` | The guard: off at `LOOP_GUARD=0`. | step 4 |
| `launchkit/skills/competitor_research/skill.md` | "Always use research_many for competitor questions": the research agent searches, never the main agent. | hands-on |
| `launchkit/settings.py` | `AGENT_VERSION` (v4), `PROMPT_VERSION` (v12), `LAUNCHKIT_PARTICIPANT`, `LOOP_GUARD`. | all |
| `workspaces/*/rules.yaml` | Ember's and Alder's `own_site`; Harbor has none. | step 2 |
| `samples/pages/` | The saved pages search reads: bottle brands for Harbor, made-up coffee and cookware competitors for Ember and Alder. Test data. | all |
| `launchkit/check_setup.py` | `--netra`: key, endpoint, a span reaching the project, the MCP server, Claude Code or Cursor. | before the day |
| `checks/test_obs.py` | Seven checks; `uv run launchkit check obs`. The guard's is red on `-prd`. | step 4 |
| `scripts/traffic.py` | Production traffic on the real model, with the release at `--release-at`; `--record` keeps the spans. | preparation |
| `scripts/demo_traces.py` | Records `demo-live`, `demo-prod`, `demo-maya`. | preparation |
| `scripts/seeded_failures.py` | The three tickets; scripted models `fake:wrong_tool`, `fake:quota`. | part 4 |
| `scripts/replay.py` | Sends recordings to a project as if just made; `--session` sends all three. | before each session |
| `scripts/dashboards.py` | The step-1 dashboard in the `.env` project, through the MCP. | preparation |
| `TICKETS.md`, `docs/obs-1.md`, `READY-MADE.md`, `DECISIONS.md` | The hands-on, the card with copy-paste questions, what is built, the decisions to write down. | hands-on |

On `session-06-observability-solutions`, in `docs/session-6/`: `slides.html` (the deck), `facilitator-guide.md`,
`seeded-failures.md`, `alerts.md`, `recordings/`, and this reference.

<div class="page"></div>

## 21 · Glossary

| Term | Meaning |
| --- | --- |
| Alert rule | A condition on a metric (with filters, a threshold and a window) that notifies a contact point when it holds. |
| Attribute | A key-value pair on a span, such as `agent_version = v4`. Netra shows them as metadata. |
| Baggage | Key-value pairs that travel with the trace context; LaunchKit uses it to carry the versions to every span. |
| Contact point | Where an alert goes: an email address or a channel. |
| Development / production | Netra's environment for a trace (`NETRA_ENV`). LaunchKit keeps content in development and redacts it in production. |
| Event (span event) | A named moment inside a span, such as `loop_guard_triggered`. |
| Exporter | The part of the SDK that sends finished spans to the backend (OTLP over HTTP here). |
| Instrumentation | Code that records spans for a library without changes to your code (Agno, OpenAI, threading). |
| Leaf span | A span with no children; for cost, the lowest model span (`openai.chat`). |
| Loop guard | LaunchKit's stop after `LOOP_GUARD` empty answers in a row from the same tool. |
| MCP server (Netra) | The service a coding agent uses to query Netra: `https://api.demo.getnetra.ai/mcp`, header `x-api-key`. |
| OTLP | The OpenTelemetry protocol for sending telemetry; Netra's endpoint ends in `/telemetry`. |
| Redaction | Replacing content before export; LaunchKit writes `[not kept outside development]`. |
| Replay | Sending recorded spans to a project with new ids and current times (`scripts/replay.py`). |
| Root span | The span with no parent: LaunchKit's `turn`. |
| Sampling | Keeping only some traces; keep whole runs, and always the failed, slow and expensive ones. |
| Seeded failure | A broken trace made on purpose for the tickets. |
| Session | All the traces of one conversation, joined by the session id. |
| Span | One step in a trace, with a start, an end, a parent and attributes. |
| Span processor | Code that sees every span as it starts and ends (`Stamp`, `Redact`). |
| Step limit (leash) | LaunchKit's cap of six tool calls for a research agent. |
| Tenant | The customer or brand a trace belongs to; in LaunchKit, the workspace (harbor, ember, alder). |
| Trace | One request, start to end: in LaunchKit, one turn. |
| Trace context | The current trace and span, carried with the code; lost across threads, processes and queues unless carried on purpose. |
| `traceparent` | The W3C header that carries trace context between services. |
| Widget | One chart on a Netra dashboard: a scope, a metric, a grouping and filters. |
