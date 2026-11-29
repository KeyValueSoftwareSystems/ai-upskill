# Session 6: observability, one problem

Since Session 5, LaunchKit runs code in a sandbox and keeps long jobs alive. Every turn it takes is now also a trace in
Netra (getnetra.ai), an OpenTelemetry tool: what the agent did, in what order, how long each step took, what it cost,
and for whom. Everyone in the room sends to one shared Netra project.

Yesterday LaunchKit shipped a release, agent v4. This morning Harbor's team says LaunchKit has gone slow.

## The ticket

> Maya, Harbor: "Since yesterday, every competitor question takes ages, and the answers say there's nothing out there.
> There is: Owala launched a new bottle last week. Ember and Alder say theirs are fine."

Find out why from the traces, see it happen with your own request, and turn on the guard that stops it.

## How to work this session

About 28 minutes. One problem, a retry loop. Nobody writes code; you read traces, ask questions of them, and switch one
setting.

1. **What is set up, and why (the lead, 5 minutes).** `launchkit/observability.py`: the instruments that see the
   model calls, one trace per turn with the research agents inside it, ids from the signed-in request, the versions on
   every span, and content by environment. Read it with the lead.
2. **The dashboards (5 minutes).** Filter `environment = production` first: your own runs are development traffic and
   must not mix in. Since the release, Harbor's research searches per request and its latency have jumped. Ember and
   Alder have not moved.
3. **One trace, and a question (5 minutes).** Open a Harbor v4 trace. Count the `search_web` calls: each one answers
   "No pages found", and the final answer has no research in it. Then ask Claude Code or Cursor, through the Netra MCP
   server: "Why is Harbor slow since yesterday?" With the repo open, ask where the empty searches come from.
4. **Your own trace (4 minutes).** Send Maya's request from the chat page and find your trace by your name.
5. **The guard (5 minutes).** The lead shows the loop guard. Switch it on with `LOOP_GUARD=2`, restart, send the same
   request, and put the two traces side by side.
6. **What would you alert on? (4 minutes, discussion).** Find the guard's mark on your trace, then discuss which signal
   should have warned you before Maya did.

Maya's request, word for word, everywhere in this session:

> What is Owala doing for its bottle launch this season? I want their message, channels and what to avoid copying.

The card is `docs/obs-1.md`. What is already there is in `READY-MADE.md`. Write your decisions in `DECISIONS.md`, in a
few words; the room compares them at the end.

Before the day: add the session's `NETRA_API_KEY` and `NETRA_OTLP_ENDPOINT` to `.env`, set `LAUNCHKIT_PARTICIPANT` to
your name, set `LAUNCHKIT_SEARCH=saved` and `LAUNCHKIT_SEARCH_DELAY=5`, and connect the Netra MCP server to Claude Code
or Cursor (README, Session 6). `uv run python -m launchkit.check_setup --netra` says whether all of it works.

---

## Step 2 · The dashboards

> The lead has had production traffic running for an hour: Harbor, Ember and Alder, several people each. The release
> shipped halfway through.

**What to look for.** Searches per request, Harbor against the others, before and after the release: mostly 1 to 3,
then 5 every time. The research span's latency: about 22 seconds, then about 36; Ember's and Alder's stay near 12. The
turn's latency moves too, from about 36 seconds to about 46: less, because the rest of the turn does not change.

**Decision to write down.** Which of these would you put on a wall screen, and which would you only look at when
something is wrong?

---

## Step 3 · One trace, and a question

> Open one of Harbor's v4 traces from production.

**What to look for.** The research agent calls `search_web` five times. Every answer is "No pages found for … Try
different words." Its instructions say to try at least five different searches before it gives up, and it does. The
final answer is polite and honest: there is nothing out there. Nothing on the trace is red.

Production traces carry no prompts or replies: outside development they are redacted. The tool's name, its timing and
the count are all you need.

**Ask through the MCP server.** "Why is Harbor slow since yesterday?" Then, with the repo open in the same window: "Every
Harbor search on v4 comes back empty and the other brands' don't. What in this repo could do that?" Write down what it
found and how sure it sounded.

**Decision to write down.** The instruction "try at least five different searches" was fine until a tool broke. Whose
bug is the loop: the prompt's, the tool's, or the release's?

---

## Step 4 · Your own trace

> Sign in as Maya at Harbor on the chat page and send her request, word for word.

**What to look for.** Your trace in the shared project, found by your name: your conversation id starts with it (filter: session id contains your name). It is
a development trace, so the prompts and replies are on it. Count the searches and the seconds. Compare with a
production trace from step 3.

---

## Step 5 · The guard

> "The tool will break again, some other way. When it does, stop asking it the same question, and tell Maya the truth."

**What is built.** `launchkit/guardrails/loop_guard.py`. When the same tool comes back empty twice in a row, it stops,
records `loop_guard_triggered` on the span, and the turn answers: "I couldn't find research for this; here's what I can
do without it." It is off until `LOOP_GUARD` is set.

**Do it.** Set `LOOP_GUARD=2` in `.env`, restart `uv run launchkit ui`, send the same request, and open the trace next
to your step 4 trace.

| | Searches | Turn | Research span | Answer |
| --- | --- | --- | --- | --- |
| v3, before the release | 1 or 2 | about 40 s | about 15 s | a report on Owala's launch |
| v4, no guard | 5 | about 54 s | about 37 s | "There is no public information…" |
| v4, `LOOP_GUARD=2` | 2 | about 30 s | about 13 s | "I couldn't find research for this…" |

**Decision to write down.** The guard does not fix the release. What does it fix, and what would you still have to do?

---

## Step 6 · What would you alert on? (discussion)

**What to look for first.** On your guarded trace: `loop_guard.triggered = true` and `loop_guard.attempts = 2` on the
turn's span, `research.searches = 2`, and the `loop_guard_triggered` event on the span where the guard stopped. In the
trace list, filter on `loop_guard.triggered` and add `research.searches` as a column.

**Then discuss, as a room.** Nobody sets an alert up today. Use what you saw in steps 2 to 5:

- Maya found this problem, not LaunchKit. Which signal from step 2 would have told you first, and what threshold
  would you pick: Harbor's turn latency, its research span's latency, or its searches per request?
- The release slowed the research span by about 2.4 times and the whole turn by about 1.4. What does that do to an
  alert on the turn's latency?
- Once the guard is on, Harbor's latency looks normal again. What would still tell you the tool is broken?
- Production only, or development too? Everyone in this room sent slow Harbor turns today.

**Decision to write down.** Alert on latency, or on the guard firing? Name what each one catches that the other misses.

---

## After the session: the group exercise

Three seeded failures are already in the shared project, as development traces whose session id contains `seeded`.
Each group takes one, finds it in Netra, and says what went wrong and what on the trace gave it away. The lead has the
answers.
