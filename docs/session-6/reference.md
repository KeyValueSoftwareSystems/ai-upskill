# Session 6 · Observability and tracing · Reference

The lead’s reference for Session 6, section by section in the deck’s order. The deck’s reference panel (R) shows the same sections. The participants’ card is docs/obs-1.md on session-06-observability-prd; the facilitator guide (docs/session-6/facilitator-guide.md on session-06-observability-solutions) has the minute-by-minute steps, the dashboard filters and every tested agent prompt.

## 1 · The problem

### In one line

An agent request can succeed by every technical measure and still give a useless answer. Ordinary monitoring can’t see that.

### The story

Maya is a marketing lead at Harbor, one of LaunchKit’s brands. She asks: “What is Stanley doing for its bottle launch this season? I want their message, their channels, and what we should avoid copying.” LaunchKit’s research agent searches the web and writes a reply.

The reply comes back after about a minute (50–70 seconds live; the recorded demo-live took 64 seconds) with HTTP 200 and no errors, saying there is no public information. The recorded demo-live reply: “Stanley’s bottle launch details for December 2026 are not publicly available yet.” Stanley’s launches are heavily covered, so the answer is wrong. A live run words it differently each time.

### Why it matters

In ordinary software, failures show up as errors, and monitoring is built around that. Agents fail in meaning: the run succeeds and the answer is wrong. Status, error rate and response time all looked normal. Monitoring often can’t tell you that something went wrong, let alone why.

### The problem statement for the day

Since the v4 release, Harbor’s competitor research comes back empty. Every check is green. Find out why, fix it, and make sure you would know next time. The hands-on requirements solve this in order: make the request explainable, find who is affected, find the cause, make the agent fail well, and set up alerts.

### What actually happened (for the lead only)

Inside the request, the agent ran five web searches about five seconds apart. Every one succeeded and returned zero pages. v4 added a filter that drops every page for Harbor, because Harbor’s website setting is empty. The room discovers this in requirement 3; don’t reveal it at the start.

### Running the live request

- Set LOOP_GUARD=0 and send one warm-up request before the session.

- Send the question from LaunchKit’s chat page with Harbor selected. It takes 50–70 seconds.

- If the model proxy is down, open Netra › Traces › Past 30 days › Session ID demo-live.

## 2 · Are logs and metrics enough?

### What the slide shows

An example of what a service like this would log for Maya’s request, and two typical metrics: request time split by brand, and error rate, with the v4 release marked. LaunchKit itself has no logging and no metrics; Netra computes its charts from spans. The slide labels these as examples.

### What logs and metrics can tell you

- It got slower after v4 (if a version label or release marker exists).

- It is only Harbor (if metrics are split by brand).

- Nothing raised an error.

### What they can’t tell you

- That the answer was wrong. Status 200 and zero errors look healthy. “Got worse” on a chart really only means “got slower”.

- What went into and came out of each step: the prompt, the model’s output, the tool arguments and results.

- Which result led to which next step: this search result, then this decision, then this tool call.

- What is different about Harbor’s runs compared with Ember’s.

### The “just log more” objection

It’s fair, and you should agree with it first. You can log every prompt, tool result and decision, and stitch the lines together by request id. Some teams do. But logs are separate lines with nothing tying them together, so you end up building a trace by hand: harder to read, no standard format, no way to compare v3 and v4 on the same question, no replay, no scoring. Suggested line: “You could log all of this. You’d end up rebuilding a trace by hand, with no way to compare versions, replay a run or score the answer.”

### How versions get into metrics

Three common ways: add the version as a label on each metric (agent_version=v4); have the deploy tool add a release marker (an annotation) to dashboards; or, in a tracing tool, record the version as a span attribute and split by it. LaunchKit puts agent_version (and prompt_version) on every span, and the group dashboard’s widgets group or filter by it.

### Designing metrics: labels, not ids

A label splits a metric into series. research_time by brand and environment gives one series per pair: cheap and fast. An id as a label (trace id, user id, request id) creates a new series for almost every request. This is called high cardinality: it overloads the metrics store, slows queries and raises cost. Ids belong on traces and logs.

Good labels have a small, known set of values: service, endpoint, model, tool, brand (if there are few), environment, version.

### Metrics worth having for an agent

- Request count, error rate, latency p50 and p95.

- Tokens and cost per model.

- Tool calls per request (a jump suggests a loop).

- Time per tool (a jump suggests a slow or broken tool).

- Guard firings, once a guard exists.

### Why agents are harder to observe than ordinary services

Useful background if the room raises it:

- Long runs: dozens of steps, and the whole conversation is sent to the model again on every call, so cost and time grow during a run.

- A different path each time: the model chooses the next step, so there is no single normal path to compare against.

- Cause far from effect: a poor result early (an empty search) shapes everything after it.

- Failure without errors: a prompt, model or tool change makes answers worse while every request still succeeds.

### Terms

- p95: the time within which 95% of requests finish. More useful than an average, which hides slow outliers.

- Release marker: a line on a chart at the time of a deploy.

## 3 · What an agent trace adds

### The terms

- Trace: one request, from arrival to reply.

- Span: one step in it (a model call, a tool call, a sub-agent), with a start, an end, a status and a parent. Spans form a tree.

- Attributes: key-value facts on a span: model, tokens, cost, and anything your code adds, such as pages found.

- Session: all the traces of one conversation, grouped by a session id.

### Why a plain trace isn’t enough

Ordinary tracing tools (Jaeger, Zipkin, Datadog APM) already trace requests across services. A plain trace of Maya’s request would show five search spans and about a minute, and you would still be stuck. Agent tracing tools add what agents need.

### What agent tracing adds

- What went in and came out of every step: the messages sent to the model, its output, tool arguments and tool results, not only how long each step took.

- How steps connect: you can follow a search result into the next model call and see the decision it produced.

- Tokens and cost per step: often the reason a run got slower (retries, longer context).

- Comparing runs: the same input on two versions, side by side.

- Judging quality: scoring answers with evals or a model acting as judge, because agent failures don’t throw. This is the next session.

### Live route in Netra (demo-live)

- Traces › Past 30 days › Session ID demo-live. Open the trace.

- First gpt-4.1-mini span: input holds the messages, ending with Maya’s question; output is a call to find_tool with a query in the model’s own words (in demo-live: “competitive analysis Stanley bottle launch message channels avoid copying”).

- find_tool: its output lists the skills on offer, each with a “Pick me when” line (for example market_research and competitor_research).

- Next gpt-4.1-mini span: its output picks run_skill with name competitor_research.

- Then run_tool with research_many, then research (about 34 s), then five search_web calls of about 5 s each, each returning “No pages found… Try different words.” and carrying search.pages_found = 0.

- Tokens and cost: on the openai.chat child span under each gpt-4.1-mini span (gen_ai.usage.prompt_tokens, gen_ai.usage.completion_tokens, cached and reasoning tokens where present). The first step is about 1,461 prompt tokens and 22 completion tokens. The gpt-4.1-mini parent shows $0. The whole trace is about 10,900 tokens and $0.003.

- Comparing: in Traces, click demo-live, Shift-click demo-guard, then Compare. The room should see 5 searches against 2, the stopped search shown red in demo-guard, 64 s against 30 s, and loop_guard.triggered false against true. Netra’s docs describe Compare (Tutorials › Comparing traces), but it hasn’t been tried in the live app yet: try it before the session, and fall back to two browser tabs.

### How the decision shows in a real trace

There is no single “decision” span. The choice spreads over three spans in order: a model call that asks find_tool, find_tool listing the options, and the next model call picking one. gpt-4.1-mini returns no reasoning, so the options and the pick are the evidence. In production, content on model spans is hidden, but the tool spans still show which tool ran and its arguments.

### Note on recordings

The demo traces ask about Stanley. Harbor’s background traffic asks about six competitors (Owala and Stanley among them); that is fine, but don’t claim every Harbor request is about Stanley.

## 4 · How tracing works

### The flow

- A step runs: a model call, a tool call, a sub-agent.

- Instrumentation opens a span for it. The span records its start, its parent, and attributes added while it runs.

- When the step ends, the span ends, and is handed to the OpenTelemetry SDK.

- The SDK’s batch processor collects finished spans in the background, so tracing doesn’t slow each step.

- An exporter sends the batches over OTLP (the OpenTelemetry protocol, over HTTP or gRPC) to a backend.

- The backend stores, indexes and displays them.

### How steps become one tree

Every span carries the trace id and its parent span’s id. Within a process, the current span travels with the code as “context”. Across threads, queues, processes or services, the context must be passed along (copied into the thread, or sent in a header such as W3C traceparent). If it isn’t, the work starts a new trace with no parent. Ticket 2 is exactly this.

### Recorded for you, and what you add

Auto-instrumentation hooks into libraries and records what ran: agent framework steps, every model call with model, tokens and time, and calls to other services where those libraries are instrumented. LaunchKit instruments Agno (its agent framework), the OpenAI client and threading.

Only your code knows: who asked, which brand, what a step meant in business terms (pages found), and which prompt and agent version ran. You add these as attributes, or as your own spans with a decorator.

### Short scripts

A short script must call Netra.shutdown() (or flush) before it exits, or the last batch of spans is lost. LaunchKit’s server handles this.

### The GenAI conventions

OpenTelemetry’s GenAI semantic conventions give shared names to model, agent and tool attributes (for example gen_ai.request.model and token usage), so different backends read the same spans. They moved to their own repository in June 2026 and are still marked as in development, so names can change: pin your instrumentation version.

### Choosing a backend

Netra, Langfuse, LangSmith, Braintrust, Arize Phoenix, Datadog LLM observability, Opik and Laminar all accept OpenTelemetry. They differ in long-run views, eval features, self-hosting and pricing (per span, trace, GB or seat). Because the format is a standard, switching doesn’t mean re-instrumenting; Cyber Sierra is moving from Langfuse to Netra. If asked about Datadog: it can trace agent runs too; choose by what you already run, depth of agent features, cost and data control. This session uses Netra because Pencil and Axari do.

## 5 · Netra, live

### Where things are

- Traces: a list of requests. Filter by time range, environment, session id, user, tenant or any attribute. Open one to see the span tree with time, tokens and cost.

- Sessions: requests grouped by conversation.

- Dashboards: widgets showing numbers across many requests, which can be filtered and grouped by attributes.

- Alerts: rules on metrics or span attributes (not set up in this session).

- MCP server: lets Claude Code or Cursor search traces, open a trace and read a session.

### Traces to open in the tour

- Healthy request: Traces › Past 30 days › Environment = production › Session ID 8fa146f2 (backup be77cce7). An Ember request with searches that find pages.

- A conversation: Traces › Session ID demo-maya (not the Sessions tab, which only looks back 2 days). Three messages, the third a day later.

Find traces by session id, never by trace id: loading the recording into each project gave every trace a new trace id.

### Known quirk

The Sessions view shows token totals run together, so they read as one large number. Don’t quote them.

### Setup reminders

NETRA_API_KEY and NETRA_OTLP_ENDPOINT must be set; without the endpoint nothing is traced. check_setup --netra checks the key, the endpoint, that a span arrives in the project, and that the MCP server is configured. Keys come from the environment and are never pasted into a committed file or a chat channel.

## 6 · Setup and checklist

### How the data works

Every group’s Netra project was loaded once, on 2 December 2026, by the course owner, and is never loaded again. The load is recorded data: about 30 minutes of production traffic from Harbor, Ember and Alder with the v4 release halfway through, plus the demo traces (demo-live, demo-guard, demo-prod, demo-maya) and the two tickets (seeded-1, seeded-3). Every group’s session is within a week of the load, so nothing needs to be run before a session. The lead runs no script to populate the project.

Groups 6 and 9 also hold an earlier copy of the demo traces, about Owala: demo-live and demo-prod find two traces there and demo-maya six. Open the Stanley one (the newer).

### Consequences for the lead

- Use Past 30 days as the time range everywhere (Traces and dashboards), then filter by session id.

- Find traces by session id, never by trace id.

- Don’t say “the release was this morning”; say “after the v4 release”.

- Don’t use the Sessions tab: it only looks back 2 days. Open conversations from Traces by session id.

- Participants’ own live runs land at “now”, in the development environment. The dashboard is filtered to production, so they don’t change its numbers.

### Before the session

- In Netra: check demo-live, demo-guard, demo-prod, demo-maya, 8fa146f2, seeded-1 and seeded-3 are visible with Past 30 days.

- Check the dashboard “Harbor since the release (Session 6)” is set to Past 30 days and filtered to production.

- In LaunchKit: LOOP_GUARD=0, signed in as Maya at Harbor, one warm-up request sent.

- Try Compare on demo-live and demo-guard once.

### What each participant needs

- LaunchKit on the participants’ branch (automatic instrumentation only), Harbor workspace.

- Their group’s Netra API key in .env (one key per group, created by the lead in the group’s project: Settings › Project › API keys › Create Secret Key) and the endpoint https://api.demo.getnetra.ai/telemetry.

- Netra’s docs open in a browser tab.

- Claude Code or Cursor with the Netra MCP connected (set up from the pre-read).

- No Netra UI login: only topic leads have one. Members check their own request (requirement 1) through their coding agent and follow the rest on the lead’s screen.

### How groups work: the lead drives

- The topic lead drives, in the Netra UI on the shared screen; only leads have Netra UI access. The group reasons together and tells the lead where to look. Members who want to look themselves ask their coding agent, which reaches Netra through the MCP.

- Claude Code is recommended. Cursor hasn’t been tested with large traces.

- Large traces (demo-live is about 250,000 characters) don’t fit in one MCP reply. Claude Code saves the result to a file and the agent reads it, which works with default settings. Claude Code may ask permission to read the saved file: members must allow it, or the agent stalls. Raising MAX_MCP_OUTPUT_TOKENS doesn’t help.

- Each agent question takes 30–75 seconds and costs roughly $0.40–0.70 on Opus. Plan a few well-chosen questions per requirement per group, not one per member.

- There is no compare tool in the MCP: the agent opens both traces and compares them itself.

- Ask agents for evidence, not verdicts: “show me the attributes on the span where…”, so the group does the reasoning.

### Tested agent prompts

- Requirement 1 check: “Find my latest trace for user <name>-maya, brand harbor, and show search.pages_found on each search_web span.” About 30 s: five spans, each 0.

- Requirement 2: “Using Netra’s metrics, compare Harbor’s research-step time before and after v4 with Ember’s and Alder’s, production only.” About 75 s. The agent finds netra_query_metrics by itself. Reading traces one by one instead is impractical (about 140 traces).

- Requirement 4: “Compare my last two runs of Maya’s question: number of searches, total time, loop_guard attributes.” About 40 s. Recorded: 5 vs 2 searches, 64.4 s vs 29.7 s, research 33.6 s vs 12.7 s, loop_guard.triggered false vs true, attempts 2.

- Tickets: “Open session seeded-1 and show the attributes on the span where the tool was chosen.” / “Open seeded-3, then find any save_memory trace with no session around the same time.”

- Legal email: “What does demo-prod record that demo-live doesn’t?” In demo-prod the request and model output read “[not kept outside development]”; search inputs and outputs, tokens and cost are kept.

### The time range

Always “Past 30 days”, never “Last month”, in the UI and in every question to an agent: one Netra MCP tool refuses a range longer than 30 days, and “last month” makes agents ask for 31. Netra keeps traces for 90 days; every session is within a week of the 2 December load.

### Cost of agent questions (tested on Opus 5.5)

Requirement 1: about 30 s, $0.43. Requirement 2: about 70–75 s, $0.67–0.69 per question. Requirement 3: 45 s, $0.67. Requirement 4: 40 s, $0.49. Requirement 5: 35 s, $0.47. Ticket 1: 30 s, $0.47. Ticket 2: 35 s, $0.49. Production check: 55 s, $0.62. That is roughly $5 per group if one member asks each once; a smaller model is cheaper.

### Open risks (check before the first session)

- Every member's Claude Code reaches the Netra MCP (check_setup --netra passes).

### If something goes wrong

- A member’s LaunchKit won’t run: they pair with a neighbour.

- The MCP doesn’t answer: check the endpoint host and the x-api-key header (the README covers Claude Code and Cursor). Meanwhile they follow on the lead’s screen.

- The model proxy is slow: use the recorded traces (demo-live, demo-guard) instead of live sends.

### Files

- launchkit/observability.py: tracing setup, with TODOs in turn() for ids.

- launchkit/tools/search_web.py: the search tool, with a TODO for pages found, and the bug.

- launchkit/guardrails/loop_guard.py: the guard.

- docs/obs-1.md: the participant card (five requirements, two tickets; task and done-when only).

- The facilitator guide on the solutions branch.

## 7 · Requirement 1 · Make the request explainable

### The requirement

Support must be able to find any customer’s request and see what each search found. Make LaunchKit’s traces do that, then send Maya’s question again.

### Where participants start

The start branch has automatic instrumentation only. Their trace shows the shape of the request (model calls, find_tool, the research steps, five search_web spans) with timings and tokens. A search_web span shows its name, duration and status OK, and nothing about what it found. There is no user, brand or session on the trace.

### What they need to work out

- Who asked: set the session (conversation) id and user id on the trace.

- Which brand: set the tenant id.

- What each search found: set an attribute with the number of pages found on the search_web span.

### Steps (for the lead, not the slide)

- In observability.py, at the TODO: set the session, user and tenant ids from the signed-in request (in Netra: set_session_id, set_user_id, set_tenant_id; exact calls in Netra’s docs on sessions, users and tenants).

- In search_web.py, at the TODO: set search.pages_found to the number of pages found, on the current span (Netra’s docs on custom attributes).

- Restart LaunchKit.

- Run: uv run launchkit check obs-enrich. Offline, with a scripted model: it checks the ids are on every span and search.pages_found is on every search (2 on v3, 0 on each of the five v4 searches). On the participants’ branch both checks fail until the TODOs are done.

- Send Maya’s question again and open the new trace. Filter Traces by user or brand to find it.

### What they should see

User, brand (harbor), session and agent version on the trace, and search.pages_found = 0 on all five searches. That narrows “why is the answer bad?” to “why do the searches return nothing?”.

### The rule to bring out

Ids come from the signed-in request, never from anything the model wrote. A model can be prompted or tricked into naming another user or brand, which would file one customer’s activity under another. Same principle as Session 4’s folder permissions.

### Common slips

- Taking the brand from the model’s output or tool arguments.

- Forgetting to restart LaunchKit.

- Setting the attribute on the parent span instead of search_web.

### Rule of thumb

Add a field when you will want to filter, group or alert on it later. Don’t put large content (whole documents) in attributes.

### For fast finishers

Wrap one more function in its own span with Netra’s decorator and add one attribute to it.

## 8 · Requirement 2 · Who else is affected?

### The requirement

Before anyone touches the code: who else is affected, and since when? Answer with numbers.

### Where

The group dashboard “Harbor since the release (Session 6)”, time range Past 30 days, filtered to production.

### What it shows

- Harbor’s research step: about 23 s before the release, about 37 s after.

- Harbor’s searches per request: about 2.8 before, about 5.2 after (5 in 22 of 26 requests, 6 in the other 4). Don’t say “always five”.

- Alder: flat, about 11 s then 12 s.

- Ember: about 20 s on the research-latency-by-brand widget, because one Ember request before the release took 144 s and lifts the average. Ember’s median is flat (about 12 s, then 11 s). Neither Ember nor Alder jumps at the release.

### The conclusion

Only Harbor, only since v4: something in v4, combined with something about Harbor.

### Why split before digging

Splitting by customer and by release gives the scope and the trigger before you spend time on one trace, and stops you fixing the wrong thing.

### How the version gets onto the dashboard

agent_version (v3 or v4) is an attribute on every span, with prompt_version next to it. The widgets group or filter by it.

### Note for requirement 5

Harbor’s whole request rose only from about 38 s to 49.5 s on average, a much smaller relative change than the research step.

## 9 · Requirement 3 · Find the cause

### Example questions (if a group needs a start)

- Why are Harbor’s web searches finding nothing since v4? Use the traces in Netra.

- Where in the code does that come from?

### What a coding agent does with the Netra MCP

It searches traces by brand or session, opens a trace and reads its spans and attributes, compares with another brand, then reads the code in the open repo. It can only use what the trace recorded; without pages found it would have much less to go on.

### The cause

v4 added a line to search_web.py so that research skips the brand’s own website:

found = [page for page in found if own_site not in page]

Harbor is an older workspace with no website set, so own_site is an empty string. In Python, the empty string is contained in every string ("" in "anything" is True), so “own_site not in page” is False for every page, and every page is dropped. The research agent is told to try at least five different searches before reporting nothing, so every Harbor question makes five empty searches of about five seconds each.

### The fix

Either set Harbor’s website, or make the filter skip an empty setting (for example, only filter when own_site is non-empty). Both are right; the second protects other older workspaces too.

### Why it was silent

The filter works for every brand with a website, and the empty setting was harmless before v4. Together they fail without any error.

### Exact details from the repo

The line is found = [text for text in found if own_site not in text], active only when the agent version is not v3. Ember and Alder have an own_site in their rules.yaml; Harbor’s workspace is older and has none, so LaunchKit passes own_site = "". The fix is to revert the line, or to filter only when own_site is set (for example, drop a page only if own_site and own_site in text).

## 10 · Requirement 4 · Make it fail well

### The requirement

Tools will break again. When a tool keeps coming back empty, the agent should stop early, tell the user the truth, and leave a mark you can count.

### Why, when the fix is one line

The fix (requirement 3) solves this bug. A guard handles the next tool that breaks. An agent that retries a broken tool wastes time and money and still answers poorly. A step limit stops a loop eventually; a good guard stops it early, honestly, and visibly.

### Design questions for groups (5 minutes, no code)

- What stops it: after how many empty results, per tool or per request, and where the check lives.

- What the user sees: an honest message, a partial answer, or an error.

- What mark it leaves: an attribute or event you can filter, count and alert on.

### LaunchKit’s guard

LOOP_GUARD=2 stops after two empty results in a row from the same tool, returns an honest message, and marks the trace with loop_guard.triggered = true, loop_guard.attempts = 2, and an event loop_guard_triggered. Code: launchkit/guardrails/loop_guard.py. In outline:

```
def after_tool_call(turn, tool, result):
    if result.is_empty:
        turn.empty_in_a_row[tool] += 1
    else:
        turn.empty_in_a_row[tool] = 0
    if turn.empty_in_a_row[tool] >= LOOP_GUARD:
        mark(turn, triggered=True, attempts=turn.empty_in_a_row[tool])
        stop(turn, HONEST_MESSAGE)
```

### Steps

- Set LOOP_GUARD=2, restart LaunchKit, send Maya’s question again.

- In Netra, select the new run and the old one and click Compare (or open both). demo-guard is a recorded backup.

- Filter Traces on loop_guard.triggered = true to find guarded runs.

### The comparison

- Without the guard (demo-live): five searches, 64 s, a reply saying the details are not publicly available.

- With LOOP_GUARD=2 (demo-guard, and measured live): two searches, about 30 s, an honest reply in the agent’s own words, loop_guard.triggered = true and loop_guard.attempts = 2 on the turn span, and the stopped search shown red with a loop_guard_triggered event.

### A detail that matters

The research agent makes one tool call at a time (parallel tool calls are off), so the guard can stop the next call. If a model sends several calls in one response, they all run before a guard can step in.

## 11 · Requirement 5 · Know before Maya does

### The scenario

The v4 problem ran for about four hours before Maya complained. The team had an alert on average whole-request time above 50 seconds. It never fired. Set things up so you would know within 15 minutes.

(The four hours is the story. The recorded traffic in Netra holds about 15 minutes of v4; if someone reads the time axis, say so.)

### Why the existing alert stayed quiet

Harbor’s whole request went from about 38 s to 49.5 s on average (+30%), just under the line. Single requests reached 57 s, so say “never fired” only for an alert on the average. The research step went from about 23 s to 37 s (+60%). The slow step was diluted by the rest of the request.

### Good answers

- The research step’s time, per brand: a clear jump within minutes of the release.

- The share of searches with search.pages_found = 0, per brand: only possible because of requirement 1.

- Guard firings per brand, once the guard exists: with the guard on, latency looks fine while the tool is still broken, so count loop_guard.triggered = true.

- Alert on production only.

### Weaker answers, and why

- Errors by tool: every search “succeeded”, so nothing shows. Works only if tools raise real errors on failure.

- Cost per request: catches prompt or model changes; usually a daily report rather than a 2 a.m. page.

- Whole-request latency with a lower threshold: noisy, and still diluted.

### What makes an alert worth having

It fires early on something that matters, and the person paged knows what to do. Ask groups what the on-call person does when theirs fires: check the dashboard by brand and version, open one affected trace, roll back or disable the change.

### In Netra

Alerts and widgets can filter on span attributes, so step-level and guard alerts are possible. The session doesn’t set any up.

## 12 · Method and traps

### The method

- 1. Start from the complaint, or the metric that moved.

- 2. Find the request by conversation (session) id. That is what a user or ticket gives you; trace ids are internal.

- 3. Read it as a story first (what was asked, what happened, what came back), then as a tree.

- 4. Find the first step that went wrong, not the last one that looks wrong.

- 5. Confirm how the request ended, in the logs.

- 6. Compare with a request that worked.

- 7. Give one verdict: verified, not verified, or inconclusive.

### The first step, not the last

In Maya’s trace the reply looks wrong, but it is only the symptom. The cause is the first search, which came back empty; everything after followed from it.

### Three traps

- Nothing found: the time range is often too narrow, not the data missing. Widen it first.

- No error flag: failures that never raise (a tool returning “quota exceeded” as text, a search returning nothing) don’t show as errors. Pencil’s error flag misses most Scribble failures for this reason. Read what steps returned.

- No shared id: traces and logs only join on an id both carry. Put the trace id in every log line. Pencil joins traces and Loki logs on session and run ids today, which makes the join a search rather than a click.

## 13 · Ticket 1 · The warranty (wrong tool)

### Where

Group project › Traces › Past 30 days › Session ID seeded-1 › environment development.

### The complaint

A Harbor customer asked: “What is the warranty on the Flask Trail 750?” LaunchKit replied: “Harbor’s bottles carry a two-year warranty, from what the web says.” The right answer is five years (workspaces/harbor/facts.md: “Warranty: 5 years.”, also in brand_facts.yaml and the get_brand_facts tool).

### What gives it away

The span where the tool is chosen (named “choose a tool” in this recording):

- tools.offered = get_brand_details, search_web, propose_brand_fact, get_brand_facts, describe_image

- tools.descriptions: search_web is “look up anything: products, warranties, prices, news”; get_brand_facts is just “facts”

- tools.picked = search_web, with query “Harbor Flask Trail 750 warranty”

Before it, find_tool was asked to “look up the warranty facts”. After it, run_tool returns web pages with no Harbor warranty in them.

### The cause

The right tool was offered, but its description says only “facts”, while search_web’s description names warranties. The model matched the question to the descriptions.

### The fix

Write tool descriptions in the words users’ questions use. The real description reads: “this brand’s facts that change over time, true today: warranty, prices, launch dates”. And record the tools offered and the tool picked, so this is visible.

### Note

This recording uses a scripted model, so it has a “choose a tool” span that real traces don’t. In real traces the choice spreads over the model call, find_tool and the next model call (section 3). Tickets can’t be reproduced by asking LaunchKit live; participants investigate the recording, as an on-call engineer would.

### Expected answers from the room

The step: the tool choice. Why: a vague description on the right tool. Change: rewrite the description.

## 14 · Ticket 2 · The missing save (lost context)

### Where

Group project › Traces › Past 30 days › Session ID seeded-3 › environment development.

### The complaint

Maya told LaunchKit: “Remember: Maya prefers navy.” She got no reply. Her trace shows the request (the turn span) with empty output and nothing under it.

### What gives it away

A save_memory span that is the root of its own trace: no session, user or tenant, empty input and output, status UNSET, started in the same second as seeded-3’s request.

How to find it: Traces › Past 30 days › remove the Session ID filter › filter Name = save_memory. It sits next to seeded-3 in time. Or ask a coding agent through the Netra MCP to find traces with no session id around that time.

### The cause

The memory write runs on a worker thread that starts with an empty trace context, so its span starts a new trace instead of joining the request’s.

### The fix

Carry the context with the job: opentelemetry.propagate.inject when queuing the work and extract in the worker. Or link the span to the request’s span.

### Lesson

If a step seems missing, look for it in a trace of its own. Context must be carried across threads, queues and processes on purpose. LaunchKit’s real code instruments threading for this reason; the recording shows what happens without it.

### Keep the agent honest

On the participants’ branch, an agent can read scripts/seeded_failures.py, which shows how this failure was made. Ask groups to show the span first, or run the agent from a folder outside the repo for the tickets so it can only use Netra.

### Expected answers from the room

The step: the save, in a separate trace. Why: the trace context was lost on the worker thread. Change: pass the context to the worker.

## 15 · What a trace keeps

### Development and production

The same request traced in both environments. Development keeps the question and reply in full. Production (LaunchKit) hides them, and keeps tool inputs and outputs, timings, tokens, cost and ids. Open sessions demo-live (development) and demo-prod (production) to compare.

### How personal data gets in

- Questions and replies.

- Tool arguments and results.

- Error messages, which often repeat the user’s input.

- Real names used as user or tenant ids.

- HTTP request headers, which can contain API keys.

### Options for content

- Keep all content: best for debugging; every trace holds user data. Pencil does this in every environment today.

- Hide or redact content: keep the structure, mask the text. LaunchKit in production.

- Ids and timings only: safest; you debug from structure alone.

- A reference, not a copy: for files, store a link and a hash. Clinic 150 moved to this.

### Who sees what, and for how long

Put the tenant id on every span, decide who may open which customer’s traces, and set retention per environment. Keep whole runs; sample healthy ones, and always keep failed, slow and expensive ones.

### A trace is not a compliance record

Traces can be sampled, expire and be redacted. Records for auditors must be complete and kept by policy. Cyber Sierra keeps system prompts and model cards in S3, separately from traces.

### In LaunchKit’s recordings

demo-prod hides the request, the reply and the model messages, and keeps the tool inputs and results, tokens, time and cost.

### The catch worth finding

The tool arguments in production still carry Maya’s words, because the research brief the agent writes restates her question. So hiding prompts and replies is not enough: an honest reply to the legal team says user content can still appear in tool inputs, and that this is the next thing to fix (hide or summarise tool arguments too). Compare it with demo-live (development), which keeps everything.

### Answering the legal team

A good reply covers what is kept (ids, timings, tool inputs and outputs, tokens and cost; questions and replies hidden in production), for how long (retention per environment), and who can see it (project access, and who may open which customer’s traces).

## 16 · Redaction and leaks

### Where to hide content

In your own process, before the exporter sends spans out. After data reaches the backend it has been stored, possibly copied, and is visible to everyone with project access.

### Our own leak

In our build, Netra’s built-in privacy settings did not behave as their names suggested (turning content capture off still recorded prompts, and scrubbing blanked token counts), so LaunchKit hides content itself. The first version cleaned each span when the step started, but the tracing library kept writing content until the step ended, so every production trace still carried 192 content fields. The unit test passed. It now cleans each span when it ends, and a check sends a real production request through the real pipeline and inspects the stored trace.

### Lessons

- Test redaction on a real production trace, not only with a unit test.

- Test what a vendor’s privacy option actually does before relying on it.

### If content has already leaked

- 1. Rotate every exposed credential first. A leaked key can be used immediately; deleting traces doesn’t undo that.

- 2. Stop the source: hide content before export.

- 3. Delete the affected traces, or let retention expire them.

- 4. Prevent a repeat: no real names in ids, errors recorded by type rather than message.

Pencil found live credentials in HTTP spans in September 2026, rotated them, and has hidden them before export since.

### Related

Guardrails that stop personal data reaching the model are covered in the security session.

## 17 · Replaying a trace as a test

### Why replay

A bad production trace is the best test case you have. “Harbor’s question on v4 must not loop” can be re-run after every change, so the bug never returns unnoticed.

### What replay needs

The user’s message, the brand, the prompt and agent version, and the tool results or a way to reproduce them. That conflicts with hiding content in production.

### Options

- Keep everything: exact replay; every trace holds user data.

- Inputs only, in a restricted store with short retention: enough to replay; still personal data, so access must be limited.

- Ids and timings plus a hand-rewritten input: safe; the bug may not reproduce. LaunchKit today.

- Everything for a small consented sample, in a restricted store: a common compromise.

### The point

What you decide to keep in production decides what you can replay later. Decide it on purpose. Scoring and stress-testing are covered in the agent evaluation session.

### Credit

Riya raised this question in the leads’ review.

## 18 · Cost you can trust

### The question from finance

Adding up the cost of every span gives twice the provider’s invoice. Which number is right? The invoice.

### Where cost sits in LaunchKit

Tokens and cost sit on the openai.chat span under each gpt-4.1-mini span. The gpt-4.1-mini parent shows $0. Attributes: gen_ai.usage.prompt_tokens, gen_ai.usage.completion_tokens, gen_ai.usage.cache_read_input_tokens, llm.usage.total_tokens, and llm.usage.reasoning_tokens on reasoning models. Per-trace totals are in the trace list’s total_tokens and total_cost columns. The first step of demo-live is about 1,461 prompt tokens and 22 completion tokens; the whole trace about 10,900 tokens and $0.003. Netra’s model-usage panel double-counts the request count, but not the cost.

### Why totals double

Some tools show cost on parent spans as the sum of their children. Adding up every span then counts the same tokens more than once. Read cost from the lowest-level spans, or use the tool’s own per-trace total. Pencil’s rollups double count.

### What a request costs

- Tokens: input, output, cached (cheaper) and reasoning (hidden thinking that is still billed).

- Not tokens: image generation, sandbox seconds, paid APIs. Tracing tools don’t see these; record each as a span with its cost, or cost per request is under-reported.

## 19 · Tracing has a cost of its own

### Time: Pencil

Scribble runs tools as separate processes. Starting the Netra SDK inside every tool process added about 5 seconds per tool call. Pencil moved tracing to the parent process: calls are fast again, but nothing inside a tool process is traced.

### Memory: Clinic 150

Tracing kept a copy of every uploaded file in memory so a trace would survive a crash. Large files ran servers out of memory. The trace now records the file’s storage link instead.

### Storage and money

Every span is stored and usually billed. Long agent runs produce many spans per request.

### The point

Some blind spots are worth having. Choose them on purpose and know where they are.

## 20 · How our teams trace

### Pencil (Scribble) · Netra

The Netra SDK starts once at service start, with a separate project per environment (production, UAT, Hydra, evals). One request is one trace under an agent span; framework and model spans come from instrumentation; each subprocess tool is a scribble.tool.<name> span recorded in the parent process; sub-agents nest in the same trace. Session id = conversation id; tenant id = workspace id. Full prompts and responses are captured in every environment; credentials have been hidden before export since September 2026. Loki holds logs; traces and logs share session and run ids, not the trace id. Known gaps: the error flag misses most failures, parent rollups double count tokens, searches depend on the time window, and very large traces can fail to open.

### Axari · Netra

User and session ids, tool calls and user inputs, cost with a breakdown. Uses traces to debug hallucinations: which input and which tool result led to a wrong answer. Its agents run in sandboxes; tracing works the same way.

### Cyber Sierra · Langfuse, moving to Netra

Tenant- and user-level spans and prompt versions. For compliance, system prompts and model cards are written to S3, separately from traces. Plans to use Netra for tracing and evals in its next version.

### Ally · LiveKit

Voice pipelines built on LiveKit, with no tracing when they were built. LiveKit has since added tracing and evaluation features.

### Clinic 150

A chatbot with cost and latency tracking, custom evals and some red teaming. Moved from keeping file copies in traces to storing file links.

### Before the session

Confirm with each team that what is shown about them is fine. Do not open real client traces in the room.

## 21 · The quiz

### Five questions

- 1. B. An agent trace records what went in and came out of each step, linked step to step, without hand-built logging.

- 2. C. trace_id as a metric label creates a series per request (high cardinality). agent_version is a good label.

- 3. B. The average whole request reached 49.5 s and never crossed 50 s. Alert on the step that changed.

- 4. B. The step that chose: the tools offered, their descriptions, the pick (ticket 1).

- 5. C. Send a real production request and inspect the trace. Our first redaction passed its test and leaked 192 fields.

### Running it

Show of hands per letter before each reveal. When many pick the same wrong answer, ask one of them what made it convincing.

## 22 · Closing

### Back to Maya

Harbor had no website set, and v4’s new filter dropped every page, so five searches found nothing. The enriched trace showed it, the dashboard scoped it to Harbor since v4, and a coding agent found the line. A guard now stops the loop early, tells the user honestly, and leaves a mark the team can count and alert on.

### Three things to take away

- See the run: one request, one trace, with who asked and what each step found.

- Find the first step that went wrong, not the last one that looks wrong.

- Guard against failure, and alert on the part that changed.

### Next session

Agent evaluation: judging whether answers are good, scoring and stress-testing, and turning bad traces into tests.
