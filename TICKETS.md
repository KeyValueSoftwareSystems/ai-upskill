# Session 6: observability, one problem

Since Session 5, LaunchKit runs code in a sandbox and keeps long jobs alive. Every turn it takes is now also a trace in
Netra (getnetra.ai), an OpenTelemetry tool: what the agent did, in what order, how long each step took, what it cost,
and for whom. Each group has its own Netra project, and everyone in the group sends to it with the group's key.

This morning LaunchKit shipped a release, agent v4. Within the hour Harbor's team says LaunchKit has gone slow.

## The ticket

> Maya, Harbor: "Since this morning, every competitor question takes ages, and the answers say there's nothing out there.
> There is: Owala launched a new bottle last week. Ember and Alder say theirs are fine."

Find out why from the traces, see it happen with your own request, and turn on the guard that stops it.

## How to work this session

About 28 minutes. One problem, a retry loop. Nobody writes code; you read traces, ask questions of them, and switch one
setting.

**Two ways into Netra.** Your topic lead has the project's dashboards and shares their screen. You have the project's
key, and you look at traces through your coding agent: Claude Code or Cursor, with the Netra MCP server connected. You
ask it in plain words ("show my last trace", "how many searches") and it queries the project for you. Keep this repo
open in the same window, so it can read the code too.

1. **What is set up, and why (the lead, 5 minutes).** `launchkit/observability.py`: the instruments that see the
   model calls, one trace per turn with the research agents inside it, ids from the signed-in request, the versions on
   every span, and content by environment. Read it with the lead.
2. **The dashboards (the lead's screen, 5 minutes).** Production only: your own runs are development traffic. Since
   the release, Harbor's searches per request and its research latency have jumped. Ember and Alder have not moved.
3. **One trace, and a question (5 minutes).** The lead opens a Harbor v4 trace on screen. You ask your agent why Harbor
   is slow since the v4 release, then where the empty searches come from in this repo.
4. **Your own trace (4 minutes).** Send Maya's request from the chat page, then ask your agent for your trace.
5. **The guard (5 minutes).** The lead shows the loop guard. Switch it on with `LOOP_GUARD=2`, restart, send the same
   request, and ask your agent to compare your two traces.
6. **What would you alert on? (4 minutes, discussion).** Find the guard's mark on your trace, then discuss which signal
   should have warned you before Maya did.

Maya's request, word for word, everywhere in this session:

> What is Owala doing for its bottle launch this season? I want their message, channels and what to avoid copying.

The card is `docs/obs-1.md`, with the questions to ask your agent. What is already there is in `READY-MADE.md`. Write
your decisions in `DECISIONS.md`, in a few words; the room compares them at the end.

Before the day: add your group's `NETRA_API_KEY` and the session's `NETRA_OTLP_ENDPOINT` to `.env`, set
`LAUNCHKIT_PARTICIPANT` to your name, set `LAUNCHKIT_SEARCH=saved` and `LAUNCHKIT_SEARCH_DELAY=5`, and connect the
Netra MCP server to Claude Code or Cursor (README, Session 6). `uv run python -m launchkit.check_setup --netra` says
whether all of it works. Without the MCP server you cannot see your own traces, so do this before the day.

---

## Step 2 · The dashboards (the lead's screen)

> The project has the last half hour of production traffic: Harbor, Ember and Alder, several people each. The release
> shipped halfway through.

**What to look for.** Searches per request, Harbor against the others, before and after the release: mostly 1 to 3,
then 5 every time. The research span's latency: about 22 seconds, then about 36; Ember's and Alder's stay near 12. The
turn's latency moves too, from about 36 seconds to about 46: less, because the rest of the turn does not change.

**Ask your agent the same, if you want to check.** "In production, how many search_web calls does a Harbor turn make on
average on agent_version v3, and on v4? Use research.searches on the turn span."

**Decision to write down.** Which of these would you put on a wall screen, and which would you only look at when
something is wrong?

---

## Step 3 · One trace, and a question

> The lead opens one of Harbor's v4 production traces on screen.

**What to look for.** The research agent calls `search_web` five times. Every answer is "No pages found for … Try
different words." Its instructions say to try at least five different searches before it gives up, and it does. The
final answer is polite and honest: there is nothing out there. Nothing on the trace is red.

Production traces hide what the customer typed and what the model wrote: the request, the prompts, the replies show as
"[not kept outside development]". The tools' inputs and results stay, so you can still see each search and its "No pages
found". That is a production policy, and it is enough to debug from.

**Ask your agent.** "Why is Harbor slow since the v4 release? Compare Harbor's production traces on agent_version v3
and v4." Then: "Every Harbor search_web call on v4 returns 'No pages found' and Ember's and Alder's don't. What in this repo
could do that?" Write down what it found and how sure it sounded.

**Decision to write down.** The instruction "try at least five different searches" was fine until a tool broke. Whose
bug is the loop: the prompt's, the tool's, or the release's?

---

## Step 4 · Your own trace

> Sign in as Maya at Harbor on the chat page and send her request, word for word.

**Ask your agent.** "Find my latest trace: the session id contains <your name>. How many search_web calls did it make,
what did each one return, how long did the turn take, and what was the final answer?"

**What to look for.** It is a development trace, so the prompts and replies are on it: your agent can read them back.
Five searches, all empty, about 54 seconds. Compare with the production trace from step 3.

---

## Step 5 · The guard

> "The tool will break again, some other way. When it does, stop asking it the same question, and tell Maya the truth."

**What is built.** `launchkit/guardrails/loop_guard.py`. When the same tool comes back empty twice in a row, it stops,
records `loop_guard_triggered` on the span, and the turn answers: "I couldn't find research for this; here's what I can
do without it." It is off until `LOOP_GUARD` is set.

**Do it.** Set `LOOP_GUARD=2` in `.env`, restart `uv run launchkit ui`, and send the same request.

**Ask your agent.** "Compare my last two traces: search_web calls, turn latency, the research span's latency, the final
answer, and loop_guard.triggered."

| | Searches | Turn | Research span | Answer |
| --- | --- | --- | --- | --- |
| v3, before the release | 1 or 2 | about 40 s | about 15 s | a report on Owala's launch |
| v4, no guard | 5 | about 54 s | about 37 s | "There is no public information…" |
| v4, `LOOP_GUARD=2` | 2 | about 30 s | about 13 s | "I couldn't find research for this…" |

**Decision to write down.** The guard does not fix the release. What does it fix, and what would you still have to do?

---

## Step 6 · What would you alert on? (discussion)

**What to look for first.** Ask your agent: "Which of my traces have loop_guard.triggered = true? Show
loop_guard.attempts and research.searches on the turn span, and the loop_guard_triggered event." The marks are on the
turn's span; the event is on the `search_web` span where the guard stopped.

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

Three seeded failures are already in your group's project, as development traces whose session id contains `seeded`.
Each person takes one, finds it through their agent, and says what went wrong and what on the trace gave it away. The
topic lead has the dashboards to check the answers. The lead has the answers.
