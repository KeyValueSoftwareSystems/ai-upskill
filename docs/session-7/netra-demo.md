# Session 7, part 2: the demo in Netra

Deck slide 185, step 9. The trainer runs this demo alone. The room builds nothing in Netra and needs no Netra access.

**The question of the demo:** we built the eval by hand in part 1. What does a framework give us, and what do we still write?

The room leaves with 2 lists:

| Netra does it for us | We still write it |
| --- | --- |
| Keeps the test list as a dataset | The checks (`launchkit/evals/scorers.py`) |
| Runs the list and keeps every run | The judge's questions (`evals/judge_questions.yaml`) |
| Shows each case, its output and each check's result | The check of the judge against our own labels (`evals/labels.yaml`) |
| Compares 2 runs side by side | The gate (`evals/gate.yaml`) |
| Gives 59 ready-made checks | |
| Scores a sample of live traces (online evals) | |

## Before the session (once)

1. Sign in to `demo.getnetra.ai`. Use the project that holds the demo data.
2. In that project, go to **Settings → Project → API keys → Create Secret Key**. Copy the key at once, because Netra shows it 1 time only.
3. In `.env`, set these 2 lines. Never commit the key.

   ```
   NETRA_API_KEY=<the key>
   NETRA_OTLP_ENDPOINT=https://api.demo.getnetra.ai/telemetry
   ```

4. Send the test list and the 2 recorded runs. The script makes no model calls and takes about 20 seconds.

   ```bash
   uv run python scripts/netra_evals_demo.py dataset
   uv run python scripts/netra_evals_demo.py run skill
   uv run python scripts/netra_evals_demo.py run no-skill
   ```

5. Open **Test Runs**, tick `skill · try 1` and `no-skill · try 1`, and click **Compare**. Keep this tab open for step 4 of the demo.

Netra cannot delete a test run, and every run of the script adds 1 more. The Test Runs list shows the past 24 hours by default. So on the day of the session, send the 2 runs again (step 4 without `dataset`), at least 1 day after any earlier test. Then only these 2 runs show in the list.

The script replays `evals/runs/skill.jsonl` and `evals/runs/no-skill.jsonl` (try 1 of each). It shows the same result every time. `--attempt 2` or `--attempt 3` sends another try as its own test run.

## The demo, step by step

Each step matches 1 row of slide 185.

### 1. The list of test requests → a dataset

- **Open:** Evaluate → **Evaluations** → "LaunchKit · translated posters".
- **Show:** 9 cases. Each case is the brand, the language, and the 2 requests of the chat.
- **Say:** "This is `evals/cases.yaml`. In part 1 it was a file in the repo. Here Netra keeps it. A case can also come from a CSV file, from AI generation, or from the SDK."

### 2. A check in code → an evaluator

- **Open:** Test Runs → `skill · try 1`.
- **Show:** 1 column for each check. `names_kept`, `in_language` and `words_fit` are our own code from part 1. `judge_same_meaning` and the other `judge_` columns are our judge's recorded answers.
- **Click** 1 row, for example `h1-hindi`. Show the input, the task output (the English poster and the Hindi answer) and the result of each check.
- **Say:** "Netra ran nothing new here. Our code ran the checks on our machine, and Netra stored the results next to each case. A blank cell means that the check does not apply, for example `in_language` on a Spanish case. It is not a pass."

### 3. The judge → an LLM-as-judge evaluator

- **Open:** Library → **Evaluators** → **Add Custom** → **LLM as Judge**.
- **Show:** the prompt box. A `{{variable}}` in the prompt becomes an input. You map it to the dataset input or to the task output, for example `taskOutput.english_poster` and `taskOutput.answer`.
- **Say:** "This is where our judge question goes. Netra runs the judge on its servers with a model key that we add under Settings → Provider. The question is still ours to write."
- Do not save it in the session unless a provider is set up. Without a provider, each judge result is stored as a fail.

### 4. Three runs and the compare → test runs

- **Open:** the Compare tab from "Before the session".
- **Show the summary first:**

  | | skill · try 1 | no-skill · try 1 |
  | --- | --- | --- |
  | Pass rate | 22.2% | 22.2% |
  | Cases passed | 2 / 9 | 2 / 9 |
  | Avg score | 0.84 | 0.70 |

- **Ask the room:** "The pass rate is the same. Did the skill change nothing?"
- **Answer:** a case passes only when every check on it passes. Most translated cases fail at least 1 check in both runs, so the pass rate hides the change. "Avg score" is the share of all checks that passed, and it goes up with the skill. Open 1 case to show which checks flipped, for example `names_kept` (7 of 9 with the skill, 3 of 9 without it).
- **Say:** "1 number for a whole run hides what changed. Look at each check, as we did in part 1."
- **Warning:** "Total cost", "Total duration" and "Average latency" are the times of the replay, not of LaunchKit. The cost is $0 because the replay calls no model. Part 1's own compare has the real cost and time:

  ```bash
  uv run launchkit eval compare no-skill skill
  ```

### 5. A ready-made check

- **Open:** Library → **Evaluators** → **Library**.
- **Show:** 59 ready-made checks in 13 groups, for example Answer Relevance, Faithfulness, Tool Correctness, Toxicity, and image checks such as Image-Text Coherence.
- **Say:** "A ready-made check is a good start, but it does not know our rules. None of these checks knows that a product name must stay in English. We still write that check."

### 6. The judge against our own notes, and the gate

- **Say, with no demo:** Netra has no way to measure how often a judge agrees with a person's labels. A person can add a thumbs up or down and a note to a result, but the note does not change pass or fail. Netra also has no release gate. A script of ours must read the result of a run and decide. These 2 stay in our list.

### 7. After release → online evals

- **Open:** Evaluate → **Online Eval**. Do not create a rule.
- **Say:** "An online eval runs checks on a sample of live traces, for example 10%. It checks 1 turn at a time, not a whole conversation. An alert can fire when the pass rate falls. It looks every 15 minutes at the shortest and sends the alert to a contact point." Then open **Alerts** to show where the alerts appear.
- LaunchKit sends live traces to Netra since Session 6 (`launchkit/observability.py`). Nobody has set up an online eval for LaunchKit.

## If something goes wrong

| What you see | Why | What to do |
| --- | --- | --- |
| `Set NETRA_API_KEY and NETRA_OTLP_ENDPOINT in .env first` | `.env` has no key | Do step 3 of "Before the session" |
| A test run with empty check columns | Netra refused the results. The SDK prints the reason but does not stop | Read the lines that start with `netra.evaluation: Failed to submit`. Netra takes only a number as a result and a text as the reason |
| A page stays grey | The demo instance loads slowly | Wait 5 seconds, or reload |
| No check boxes on Test Runs | The browser window is too narrow | Make the window wider |
| "Avg score" is above 1 | The run was sent with `--with-time-and-cost`, so the seconds count in the average | Send the run again without that flag |

## Facts and their sources

- The SDK calls and the shape of a result: `netra-sdk` 1.3.0, the `netra.evaluation` module, read on 4 December 2026.
- The 59 ready-made checks in 13 groups: the Library page on `demo.getnetra.ai` and on `app.getnetra.ai`, counted on 4 December 2026. The deck says 49 in 12. That number is from an older page of Netra's docs.
- Online evals, alerts, judge providers, no gate, no judge agreement: the Netra team's notes of November 2026 (`prep-materials/session-7/eval-references/netra-evals-overview-akash.md`) and Netra's docs (`docs.getnetra.ai/Simulation/online-evaluation`).
- Not tested: an LLM-as-judge evaluator run in Netra, and an online eval rule on LaunchKit traces. Both need a judge provider in the demo org.
