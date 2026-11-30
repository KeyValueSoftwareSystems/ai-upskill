# Demo 1 · Work it out with code

> Maya, Harbor: "Which channel got us sign-ups cheapest last week? Spend is in the three ad exports, sign-ups are in signups.csv." She asked in two conversations and got two different channels. Neither matched her spreadsheet.

The lead runs this demo. Nobody builds anything in it: the code tool, `run_code`, is ready-made. The demo has two halves. Before: the agent has no code tool, reads the files, and guesses. After: the agent writes Python, `run_code` runs it, and the answer is the one in Maya's spreadsheet.

This demo doesn't need Docker. The hands-on that follows (`docs/run-2.md`) does.

## Before you start

`uv run launchkit setup` puts Breeze's first week in place. Maya downloaded four exports and uploaded them into her Breeze conversation, `k7c1`, under `uploads/breeze-week/`:

| File | What is in it | What makes it awkward |
| --- | --- | --- |
| `google-ads.csv` | spend and clicks for Search, YouTube and Display | two title lines above the header, dates as 14/11/2026, thousands with commas, a Total row at the bottom |
| `meta-ads.csv` | spend and clicks for Social | dates as 2026-11-14, its own column names |
| `email-sends.csv` | one row per send, with its cost | dates as "Nov 14, 2026" |
| `signups.csv` | one row per sign-up on Harbor's site, 1,988 rows | the channel only as utm tags; 238 rows have none |

The same four files are in her second conversation, `k7c2`, which starts "A second look at Breeze's first week". They are in the repo too, in `samples/breeze-week/`, so anyone can attach them in a new conversation with the 📎 button.

The room works the answer out by hand first, on the opening slide: total spend over total sign-ups, per channel, over the week. Social, £6.49.

## Before · the agent has no code tool

Start the chat page with the code tool left out:

```
uv run launchkit ui --no-code-tool
```

As **Maya at Harbor**, in `k7c1`, with **Model** empty so the real model answers, send:

> Our Breeze week is in uploads/breeze-week/: the spend is in google-ads.csv, meta-ads.csv and email-sends.csv, and every sign-up is in signups.csv. Which channel had the lowest cost per sign-up over the week, and what was it?

Look at the Trace: four `read_file` lines and no `code` line. The model read the rows and did the sums itself. If the model answers without reading the files, send the question again.

Then ask again in a new chat. Press **New conversation**, attach the four files from `samples/breeze-week/` with 📎, and send:

> I attached our Breeze week: the spend is in google-ads.csv, meta-ads.csv and email-sends.csv, and every sign-up is in signups.csv. Which channel had the lowest cost per sign-up over the week, and what was it?

The channel or the number usually changes. A new conversation has its own empty folder, so the files must be attached first; they land in its `uploads/`. The fast way is Maya's second conversation, `k7c2`, which already has them: pick it and send the first question.

## After · the agent writes code, and `run_code` runs it

Stop the chat page with Ctrl+C and start it the usual way:

```
uv run launchkit ui
```

As Maya, in `k7c1`, type `gpt-5.4-mini` into **Model** and send the same question. The Trace shows `code` lines: the agent wrote Python, `run_code` ran it on the four files, and the answer is Social, £6.49. The model may call the channel "Meta ads": Meta's export is the Social channel.

Why a named model here: with **Model** empty LaunchKit uses its default, `gpt-4.1-mini`. On this question, in eight tries, that model gave £6.49 five times, a wrong number once, and no number twice. `gpt-5.4-mini` gave £6.49 in five tries of five. The code tool makes the answer checkable; it does not make every model write the right code. Open the code on the trace and point at the joins: the three date formats, the title lines and the Total row it skipped, the utm tags it mapped to channels.

Send the question again, in `k7c1` and in `k7c2` or the new conversation: the same answer each time. The code is on the trace, so anyone can check the working. If the code wrote a file, such as `outputs/cost-per-signup.csv`, it shows next to the answer.

## What to read

- `launchkit/tools/run_code.py`: snapshot the conversation's folder, run the code, record the files the code wrote against the message, cut what it printed to 4,000 characters, and put a `code` line on the trace.
- `launchkit/sandbox/local.py`, `run_here`: the code as a separate Python process in the conversation's folder, in a new session, so that past 30 seconds the process and everything it started are killed.

## Prove it

```
uv run pytest checks/test_run.py -m code
```

- The four exports give the answer the room worked out by hand: Social, £6.49, from 1,750 tagged sign-ups.
- `run_code` is in the agent's catalogue, and started with `--no-code-tool` it is not.
- A csv file attached on the chat page lands in that conversation's `uploads/`, where the code finds it.
- What the code printed is cut to 4,000 characters, with a note. A run past its time limit is stopped, the agent is told why, and nothing it started keeps running.
- A file the code writes lands in this conversation, recorded against the message that asked.

These checks pass on both branches: before the hands-on the code runs as a local process, and after it in the sandbox.

## Why it matters

The room compares three ways to answer a request that needs a calculation:

- **The model reads the files.** Nothing to build. It costs many tokens, it can be wrong while sounding sure, and you can't see how it got the number.
- **One tool per calculation.** Exact and safe, and right for a fixed report such as a weekly dashboard. It needs a new tool every time Maya asks something new.
- **The agent writes and runs code.** It answers any question, and you can see the code it ran. The cost is that the code needs a safe place to run.

`run_code` is not safe yet. The code runs as a child process of LaunchKit's server, with the server's keys and every brand's folder in reach. The obvious shortcut is worse: Agno's `PythonTools` runs the code with `exec()` inside the web server itself. Hands-on 1 (`docs/run-2.md`) moves the run into a sandbox.
