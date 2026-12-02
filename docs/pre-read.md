---
title: "Session 6 · Observability and tracing · pre-read"
---

# Session 6 · Observability and tracing · pre-read

This session is about seeing what an agent did, and why: how to trace a run, how to read the trace, and how a team uses
traces in production to spot a problem, find its cause and prove the fix. An agent can finish with no error, normal
latency and a wrong answer. Without a trace, nobody can say which step caused it.

Please read this before the session, and do the setup at the end: **the hands-on needs it working on your machine
before the day**. In the session your group works one production problem end to end on LaunchKit, in its own Netra
project, as five requirements: make the request explainable, find who else is affected, find the cause, make the agent
fail well, and decide what to alert on. Then two tickets, a few production problems (what to keep, redaction, replay,
cost), and a short quiz. For each topic below, read the links at the end of
the section and come with a view and a reason.

<div class="toc">

**What this pre-read covers**

1. Why agents need observability
2. Traces, spans and sessions
3. The OpenTelemetry GenAI conventions
4. Recording the decision, not just the action
5. Where to capture
6. Keeping one trace together
7. What to record, and what never to
8. Cost you can trust
9. Finding the root cause
10. Running it in production
11. How our teams trace
12. Know how Netra traces
13. The session at a glance
14. **Before the session: set up** (about 20 minutes)
15. Explore before the session

</div>

## 1 · Why agents need observability

Each signal answers a different question:

- **Logs:** what happened at this line of code, at this moment.
- **Metrics:** how often, how much, how fast, across many requests.
- **Traces:** what happened in this one request, step by step, in order, with who called whom.
- **Evals:** whether the result was any good. That is the next session.

Agents break the assumptions most monitoring was built on:

- runs are long, with tens to hundreds of steps, and the whole conversation is sent to the model again on every turn;
- the path changes every run, because the model chooses the next step, so there is no "normal path" to compare with;
- causes are far from effects: a wrong answer at step 40 can come from a bad tool result at step 3;
- quality drifts with no error: a prompt, model or tool change makes answers worse while every request still returns
  200.

Until this session LaunchKit had only `launchkit/trace.py`. It records tokens per model call and an estimate per tool
result. It says nothing about the order of steps, the tools called, the sub-agents, who asked, or which version ran.

**Come with a view on.** Maya asks what Stanley is doing this season. After about a minute she gets "no public
information", with a 200. What would you look at first today, and what would be missing?

**Read:** [OpenTelemetry, observability primer](https://opentelemetry.io/docs/concepts/observability-primer/)

## 2 · Traces, spans and sessions

A **trace** is one request from start to end. A **span** is one step inside it, with a start, an end, attributes and a
parent. A **session** groups the traces of one conversation. For an agent:

- one turn (one message and its answer) is one trace, and one conversation is one session;
- the agent run is the root span, or sits just under it;
- each model call, tool call, retrieval, memory read and sub-agent is a child span;
- a sub-agent's own steps sit under the sub-agent, so the tree shows who called whom.

Read a trace top to bottom and left to right, and it is the request replayed in order.

Each trace also carries **ids**: the session (the conversation), the user and the tenant (the brand or customer). They
let you ask for everything of Maya's, or everything of Harbor's. They must come from the signed-in request, never from
anything the model wrote.

Every earlier session shows up as spans: tool calls, MCP calls and sub-agents (Session 2); memory written and read back
(Session 3); file reads, search hits and bytes read into the context (Session 4); code runs with their exit, stop
reason and duration (Session 5).

Some spans come free. Instrumentation for the agent framework and the model SDKs records them without code changes,
and HTTP and MCP calls too where those libraries are instrumented (LaunchKit instruments only Agno, OpenAI and
threading, so it has no HTTP or MCP spans). The agent's own steps, your tools' meaning, who asked and which version ran
are written by hand.

**Come with a view on.** Which span would you open first to find why Maya's answer came back empty? What should one
span for a LaunchKit tool call record?

**Read:** [OpenTelemetry, traces](https://opentelemetry.io/docs/concepts/signals/traces/)

## 3 · The OpenTelemetry GenAI conventions

The conventions give agent spans shared names, so any backend can read them. The main operations are:

- `chat`: one model call;
- `invoke_agent`: one agent run, nested for sub-agents;
- `execute_tool`: one tool call, direct or through MCP;
- `retrieval`, and memory operations (create, search, upsert);
- `plan`: the reasoning or planning step.

Every model span should carry `gen_ai.operation.name` and `gen_ai.provider.name`, the requested and the actual model
(`gen_ai.request.model`, `gen_ai.response.model`), token usage including cached and reasoning tokens, and
`gen_ai.request.tools`, the tools offered. Prompt and response text are opt-in content, because they often hold
personal data.

**Where the standard is.** In June 2026 the GenAI and MCP conventions moved to their own repository, and they are still
marked Development. Names can change between releases, so pin the instrumentation library's version and keep attribute
names in one place in your code. Two other naming schemes are common, OpenInference (Arize) and OpenLLMetry
(Traceloop), and one trace can mix them. LaunchKit's model spans, as Netra records them, use the older OpenLLMetry
style: spans named `openai.chat`, with `gen_ai.system`, `gen_ai.usage.*` and `gen_ai.prompt.N.content`.

**Come with a view on.** Should LaunchKit follow the convention's span names, or its own scheme, as Pencil does with
`scribble.tool.<name>`? What breaks when the convention renames an attribute?

**Read:** [Dash0, the GenAI conventions explained](https://www.dash0.com/knowledge/opentelemetry-genai-semantic-conventions-explained)
· [semantic-conventions-genai repository](https://github.com/open-telemetry/semantic-conventions-genai)

## 4 · Recording the decision, not just the action

Most traces record what the agent did and what came back. That is enough when something crashes. When a turn is wrong
but not broken, the bug is usually in why it chose that step. To see the why, record:

- the plan step, where the agent has one;
- the model's reasoning, or the reasoning summary, where the provider returns it;
- which tools were offered (with their descriptions), which one was picked, and its arguments;
- the prompt version and agent version, so a change can be traced to a release.

Reasoning text is long and can contain user data, so it follows the same capture rules as prompts. Some models return
no reasoning at all (LaunchKit's gpt-4.1-mini does not): then the why is read from the options and the choice.

**Come with a view on.** When the agent picks the wrong tool, what would you need in the trace to tell a bad tool
description from a bad model choice?

**Read:** [Anthropic, writing tools for agents](https://www.anthropic.com/engineering/writing-tools-for-agents)

## 5 · Where to capture

Traces can be captured in three places:

- **An SDK in the code.** Sees the whole run, including tools and sub-agents.
- **A gateway in front of the model.** Needs no code change, but sees only model calls.
- **The APM you already run.** Puts agent spans next to service spans.

Most tools now accept OpenTelemetry: Netra (which Pencil uses), Langfuse, LangSmith, Braintrust, Arize Phoenix,
Datadog, Opik and Laminar. They differ in how well they show long runs, their eval features, licence and
self-hosting, and what they bill on (per span, per trace, per GB, per seat). Instrumenting with OpenTelemetry keeps the
backend swappable, and switching does happen: Cyber Sierra is moving from Langfuse to Netra.

Some frameworks trace for you. LiveKit, which Ally's voice pipelines are built on, now has tracing built in. That is
the quickest start, and it sees only what the framework sees.

**What about Datadog?** Datadog's LLM observability, Netra and Langfuse can all trace agent runs: model calls, tool
calls, tokens and cost. Choose by fit: what you already run, how deep the agent-specific features go (evals, prompt
versions, conversation views), cost, and data control. Instrument with OpenTelemetry and the choice stays reversible.
This session uses Netra because Pencil and Axari use it; every skill in it works the same way in the others.

**Come with a view on.** What would a gateway alone miss for LaunchKit? When would a second tool earn its place?

**Read:** [Laminar, agent observability tools compared](https://laminar.sh/article/top-6-agent-observability-platforms)
(written by a vendor; check pricing on each tool's own site)

## 6 · Keeping one trace together

The current span travels with the code as **trace context**. It is lost when work crosses a boundary:

- a new thread, or an async task started without the context;
- a queue or background job;
- another process, such as a tool subprocess or a sandbox;
- a remote service, such as an MCP server.

When context is lost, the work starts a new trace. A sub-agent looks like a separate run, the parent turn looks
incomplete, and a span with no parent can disappear from the trace view. The fix is to carry the context across on
purpose: copy it into the thread, or pass it in a header (W3C `traceparent`), a message, or an environment variable.

Instrumentation also has to watch the library your code actually calls. LaunchKit reaches its models through a LiteLLM
proxy, but the code calls the OpenAI library, so instrumenting LiteLLM would capture nothing. And if you list
instruments explicitly, you lose the defaults, including the one that carries context into threads.

**Come with a view on.** LaunchKit's research agent runs on its own thread. What should carry the context, and who is
responsible for it? Should a tool subprocess start its own tracer?

**Read:** [OpenTelemetry, context propagation](https://opentelemetry.io/docs/concepts/context-propagation/)

## 7 · What to record, and what never to

A trace can hold full prompts and responses, or only metadata. Personal data and secrets reach traces through prompts
and responses, tool arguments, error messages, user and tenant labels, and HTTP spans that capture headers. The usual
rules:

- set capture per environment: full content in development, metadata or redacted content in production;
- redact before the data leaves the service, not after it lands;
- keep real names out of user and tenant ids;
- record errors by type, not by message, because messages can echo user input;
- for files, record a reference (the storage URL and a hash) rather than a copy of the content;
- decide who may see whose traces, and how long they are kept;
- when something leaks: rotate the exposed credentials first, stop the source, purge the affected traces, then
  prevent it happening again.

A trace is not a compliance record. Traces are sampled, expire and exist for debugging; a record kept for compliance
has to be complete and kept by policy. Cyber Sierra keeps system prompts and model cards in S3 for this, apart from its
traces.

**Test redaction in the real pipeline, on a real production trace.** Our first version for this session cleaned each
span as it started, but the tracing library kept writing content until the span ended, so a production trace still
carried 192 content attributes. It now cleans each span as it ends, and a check sends a production turn through the
real pipeline. Guardrails, which stop personal data reaching the model in the first place, are covered in the security
session.

**Come with a view on.** Should LaunchKit capture prompts in production? Who should be able to see one tenant's
traces? Is a trace enough to show an auditor what the agent was told?

**Read:** [OWASP, logging cheat sheet](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html) ·
[OpenTelemetry Collector, redaction processor](https://github.com/open-telemetry/opentelemetry-collector-contrib/tree/main/processor/redactionprocessor)

## 8 · Cost you can trust

A turn's cost comes from:

- tokens: input, output, cached (cheaper) and reasoning (hidden thinking you still pay for);
- costs that aren't tokens: image generation, sandbox seconds, paid APIs. A tracing tool doesn't know these: record
  each as a span with its usage, or the cost per request is under-reported.

Cost is only useful per turn, per user and per tenant. Parent spans often add up their children, so summing every
span counts the same tokens twice: read the lowest-level (leaf) spans. Tracing has a cost of its own too: latency in
the request, storage for every span, and memory. Holding a copy of every file for the trace has crashed servers.

**Come with a view on.** Which one cost number would you put on LaunchKit's dashboard first? What would it take to
trust it?

## 9 · Finding the root cause

A method that works:

1. start from the complaint, or the number that moved;
2. find the request by conversation (session) id, not trace id;
3. read the run as a transcript first, then drop to the span tree;
4. find the first span that went wrong, not the last one that looks wrong;
5. prove how the turn ended, in the logs;
6. compare with a turn that worked;
7. give one verdict: verified, not verified, or inconclusive.

Common traps: a search that comes back empty may just have too narrow a time window; error flags miss failures that
never raise, such as a tool that returns an error as normal text, or a search that succeeds and finds nothing; and
traces and logs can only be joined if they share an id.

With a coding agent connected to the tracing tool (an MCP server), steps 2 to 6 become questions in plain words, and
with the repository open in the same window the agent can go from a trace to the line of code.

**Come with a view on.** A tool returns "quota exceeded" as ordinary text and the agent carries on. How would you spot
it in a trace?

**Read:** [Google SRE book, effective troubleshooting](https://sre.google/sre-book/effective-troubleshooting/)

## 10 · Running it in production

The operations questions:

- **sampling:** keep whole runs; sample the healthy ones and always keep the failed, slow and expensive ones;
- **alerts:** on the part that changed, not just the whole request (a slow step can disappear in the average of a
  long turn); tool calls per run as a sign of a loop; how often a guard fires; a drop in eval scores;
- **versions:** prompt and agent version on every trace, to compare before and after a change;
- **blind spots:** what you choose not to trace, and why;
- **patterns:** looking across many traces, such as the themes in what users ask, rather than one at a time;
- **from a bad trace to a test case:** the hand-off to the agent evaluation session.

**Alert on the part that changed.** In the hands-on, Harbor's research step goes from about 23 to 37 seconds after a
release, but the whole request only from about 38 to 49.5 on average, so an alert on the average whole request at 50
seconds never fired. Alert on the step, and on the guard once one exists.

**Replaying a trace as a test.** Turning a bad production trace into a test needs its inputs: the message, the brand,
the versions and the tool results. That pulls against keeping no prompts in production. Full content, inputs only in a
restricted store, metadata plus a rewritten input, or full content for a small consented sample: each trades
replayability against privacy.

**Come with a view on.** What would your team set alerts on, and what would you do when one fires? Which would you not
want at 2 a.m.? How much of a trace would you need to keep to replay it as a test?

**Read:** [OpenTelemetry, sampling](https://opentelemetry.io/docs/concepts/sampling/)

## 11 · How our teams trace

What the product teams told us, to compare against what we build for LaunchKit. Pencil's summary comes from Scribble's
code; the others come from conversations with each team.

**Pencil (Scribble) · Netra**

- **Setup.** The Netra SDK (OpenTelemetry underneath) starts once when the service starts, with the Agno, model and
  HTTP instruments. Each environment has its own Netra project: prod, UAT, Hydra and evals.
- **A turn's trace.** One turn is one trace under an agent span. Agno and model spans come from instrumentation. Each
  subprocess tool is a `scribble.tool.<name>` span, recorded in the parent process. Sub-agents nest in the same trace.
- **Ids.** The session id is the conversation id, the tenant id is the workspace id, and the user id is set on every
  turn.
- **Content.** Full prompts and responses are captured in every environment today.
- **Redaction.** In September 2026, live credentials were found in HTTP spans. The fix redacts them before export.
- **Cost.** Token usage sits on the model spans. Parent totals count tokens twice, so cost comes from leaf spans.
- **Logs.** Loki shows how a turn ended. Traces and logs share session and run ids, but log lines don't carry the trace
  id.
- **Trade-offs and known gaps.** Starting Netra inside every tool process cost about 5 seconds per tool call, so the
  span moved to the parent, and work inside tool subprocesses isn't traced. The error flag misses most Scribble
  failures, searches depend on the time window, and very large traces can fail to open.

**Axari · Netra.** Its agents run in sandboxes, and the tracing works the same way. It records user and session ids,
tool calls and user inputs, and cost with a breakdown, and uses traces to debug hallucinations: which input and which
tool result led to the wrong answer.

**Cyber Sierra · Langfuse, moving to Netra.** Tenant- and user-level spans and prompt versions. For compliance it logs
system prompts and model cards to S3, separate from its traces. Its new version plans to use Netra for tracing and
evals.

**Ally · LiveKit.** Voice pipelines built on LiveKit, with no tracing when they were built. LiveKit has since added
tracing and evaluation of its own.

**Clinic 150.** A chatbot that tracks cost and latency, with custom evals and some red teaming. Its tracing kept a copy
of every file in memory so a trace survived a crash; on large files that caused out-of-memory crashes, so it now
records the file's storage URL instead.

## 12 · Know how Netra traces

The hands-on uses Netra, the tool Pencil and Axari use. Everything below has an equivalent in any OpenTelemetry-based
tool. Please arrive already knowing the following.

- **Two settings:** `NETRA_API_KEY` and `NETRA_OTLP_ENDPOINT`. Without the endpoint, nothing is traced at all.
- **`Netra.init(app_name=..., environment=..., instruments=...)`** runs once at startup. Without `instruments` it
  instruments a default set of AI libraries; with an explicit list it instruments only that list. Options worth
  knowing: `trace_content`, `enable_scrubbing` and `resource_attributes`. Test what a privacy option does before
  trusting it: in our build, turning content capture off still recorded prompts, and scrubbing blanked the token
  counts, so LaunchKit redacts content itself.
- **`set_session_id`, `set_user_id` and `set_tenant_id`** tag the current trace. Decorators and `start_span` add your
  own spans. A short script must call `Netra.shutdown()` before it exits, or its last spans are lost.
- **The UI** has Analytics (cost, errors, latency, by model and tenant), a Traces page with sessions, users and tenants,
  side-by-side trace comparison, custom dashboards, and alert rules that post to Slack or email. Find traces by
  **session id** and set the **time range** first: an empty search is usually a window that is too narrow.
- **Cost and tokens sit on the lowest model span.** In LaunchKit's traces that is `openai.chat`; its parent span,
  named after the model, shows $0, so nothing is counted twice.
- **The Netra MCP server** lets a coding agent query traces: search them, open one, read a session. The hands-on uses
  it from Claude Code (recommended and tested; Cursor is untested for large traces): members have no Netra UI access,
  so the MCP is how you look at traces yourself. Evaluations, simulation and red teaming are outside this session.

**Read:** [Netra docs](https://docs.getnetra.ai/netra) · [traces](https://docs.getnetra.ai/Observability/Traces/overview.md)
· [comparing traces](https://docs.getnetra.ai/Tutorials/comparing-traces) ·
[alert rules](https://docs.getnetra.ai/Alert-rules/Alert-rules.md)

## 13 · The session at a glance

About two hours. The slides set problems; your group works them out live in Netra.

| Part | What happens | You need |
| --- | --- | --- |
| The problem (7 min) | A live request that returns 200 with a wrong answer. | nothing |
| Logs, metrics and traces (21 min) | What logs and metrics can't tell you, what an agent trace adds, how tracing works. | nothing |
| Netra, live (5 min) | A healthy request, a conversation, the group dashboard, the MCP. | nothing |
| Hands-on: five requirements (about 45 min) | Your group works Maya's problem end to end (below). | everything in section 14 |
| Two tickets (12 min) | Two broken traces, investigated in your group's project. | Netra or your coding agent |
| In production (about 20 min) | What a trace keeps, redaction, replaying a trace, cost, the cost of tracing. | Netra or your coding agent |
| Quiz (5 min) | Five questions. | nothing |

**The five requirements.** Since the v4 release, Harbor's competitor research comes back empty and slow; Ember and
Alder say theirs are fine.

1. **Make the request explainable** (12 min): add who asked, the brand, and what each search found to LaunchKit's
   traces (two TODOs, a few lines of code), then send Maya's question again.
2. **Who else is affected?** Numbers before and after v4, for every brand.
3. **Find the cause:** from the traces to the line in the repository.
4. **Make it fail well:** design a guard, switch on LaunchKit's (`LOOP_GUARD=2`), and compare the two runs.
5. **Know before Maya does:** what would you alert on? A discussion.

**How groups work.** Your topic lead drives, in the Netra UI on the shared screen, and the group reasons together.
Members have no Netra UI access: to look at traces yourself, for example your own request in requirement 1, ask your
coding agent through the Netra MCP server, with **this repository open in the same window**. Claude Code is
recommended; Cursor is untested with large traces. An agent question takes 30 to 75 seconds.
The card is `docs/obs-1.md` on the branch: each requirement's task and "done when", no steps.

## 14 · Before the session: set up

About 20 minutes. Do it before the day: without it you can follow on the lead's screen, but you cannot see your own
traces. Your topic lead sends you **your group's Netra API key** privately. Keep it out of chat channels and out of
git. The endpoint is the same for every group: `https://api.demo.getnetra.ai/telemetry`.

### 1. The branch

```
git fetch
git checkout session-06-observability-prd
uv sync
```

You also need what earlier sessions needed: your LiteLLM key in `.env` and the VPN on, for the model proxy. Docker
is not needed for this session.

### 2. `.env`

Add these lines (the keys from earlier sessions stay):

```
NETRA_API_KEY=<your group's key>
NETRA_OTLP_ENDPOINT=https://api.demo.getnetra.ai/telemetry
NETRA_ENV=development
LAUNCHKIT_PARTICIPANT=<your first name, lowercase>
LAUNCHKIT_SEARCH=saved
LAUNCHKIT_SEARCH_DELAY=5
```

- `LAUNCHKIT_PARTICIPANT` puts your name at the start of every conversation and user id you send, so you can find your
  own traces in a project the whole group shares.
- `NETRA_ENV=development` keeps prompts and replies on your traces. Production traces in the project hide them.
- `LAUNCHKIT_SEARCH=saved` and `LAUNCHKIT_SEARCH_DELAY=5` make the search read saved pages and take as long as a real
  search, so everyone gets the same results.
- Leave `AGENT_VERSION` unset (v4, the release) and `LOOP_GUARD` unset or `0` until requirement 4.

### 3. Connect your coding agent to the Netra MCP server

The MCP server is on the same host as the endpoint: `https://api.demo.getnetra.ai/mcp`. It takes the same key, in an
`x-api-key` header. The setup check in step 4 prints the address too.

**Claude Code**, once, in a terminal:

```
claude mcp add netra --transport http https://api.demo.getnetra.ai/mcp --header "x-api-key: <your group's key>"
claude mcp list          # netra: connected
```

This stores the key in your own Claude Code settings, not in the repository. Start a new Claude Code session in the
repository afterwards.

**If Claude Code asks to read a saved tool result, allow it.** A whole trace is larger than Claude Code shows inline,
so it saves the answer to a file and reads it from there (with Read, or Bash and `jq`). Refuse and the agent cannot see
the spans. No setting changes this: leave `MAX_MCP_OUTPUT_TOKENS` alone. Claude Code is the recommended client: the
session's questions were tested in it.

**Cursor** (untested for large traces: how Cursor handles a whole trace, about 250,000 characters, has not been
checked; use Claude Code if you can): create or edit `~/.cursor/mcp.json` in your home folder (it then works in every project, and the key stays
out of the repository):

```json
{
  "mcpServers": {
    "netra": {
      "url": "https://api.demo.getnetra.ai/mcp",
      "headers": { "x-api-key": "<your group's key>" }
    }
  }
}
```

If the file already has other servers, add `netra` inside the existing `mcpServers`. Then restart Cursor, open
**Customize** in the sidebar and check `netra` is listed and switched on, with its tools. If it does not connect, open
the Output panel (Ctrl+Shift+U, or Cmd+Shift+U on a Mac) and pick **MCP Logs**.

To keep the key out of the file altogether, Cursor reads environment variables in `headers`:
`"x-api-key": "${env:NETRA_API_KEY}"`, with `NETRA_API_KEY` exported in your shell profile (Cursor does not read the
repository's `.env`). A `.cursor/mcp.json` inside the repository also works, but it holds your key: it is git-ignored
on this branch; never commit it.

Cursor asks for your approval before each MCP tool call; approve the Netra ones. Use the chat in **Agent** mode, with
the repository open as the workspace.

### 4. Check it

```
uv run python -m launchkit.check_setup --netra
```

Every line should say `ok`, among them:

```
Netra key and endpoint (Session 6) ... ok
A span reaches Netra ................. ok
Netra MCP server answers ............. ok
Netra MCP in Claude Code or Cursor ... ok
```

Then start the chat page:

```
uv run launchkit ui          # add --port 8001 if port 8000 is taken
```

Open the address it prints, sign in as **Maya at Harbor**, and send any short message. In your coding agent, ask:

> Using Netra, list my five most recent traces: the session id contains &lt;your name&gt;.

If it lists them, you are ready.

### If something breaks

| What you see | What to do |
| --- | --- |
| `Netra key and endpoint ... FAIL` | Add `NETRA_API_KEY` and `NETRA_OTLP_ENDPOINT` to `.env`. |
| `Netra refused the span` | The key is wrong, or the endpoint is not the one your topic lead gave. |
| `Netra MCP in Claude Code or Cursor ... FAIL` | Add the server as in step 3. For Cursor, check `mcp.json` is valid JSON and the `url` is exactly the MCP address. |
| `claude mcp list` shows netra as failed | The header is missing or the key is wrong: `claude mcp remove netra`, then add it again. |
| Your agent finds no traces, or another group's | The MCP server uses a different key from your `.env`. Add it again with your group's key. Then ask for the past 30 days: an empty answer is often a time window that is too narrow. |
| The chat page answers, but no trace appears | `NETRA_OTLP_ENDPOINT` is missing from the `.env` the chat page reads: add it and restart `uv run launchkit ui`. |
| `Address already in use` | Another program has the port: `uv run launchkit ui --port 8001`. |
| The chat page cannot reach the model | VPN off, or your LiteLLM key is missing or out of budget. |
| Searches go to the web, or say "Search is not set up" | Set `LAUNCHKIT_SEARCH=saved`. |

## 15 · Explore before the session

Send one of Maya's requests from the chat page, for example the one the session uses, word for word:

> What is Stanley doing for its bottle launch this season? I want their message, their channels, and what we should avoid copying.

It takes about a minute. Then ask your coding agent, through the Netra MCP, for the latest development trace in the
past hour. On this branch your traces don't carry your name, user or brand yet (that is requirement 1), so in a shared
project pick yours by its time. Answer three questions: how many model calls did it make, which step took longest, and what did it cost? Note what you couldn't
answer, and why.

Then read `launchkit/observability.py` (about 130 lines) and section 11, and pick the line you think matters most.
