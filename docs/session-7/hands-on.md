# Session 7 hands-on: build the eval

Follow these steps on the branch `session-07-evals-prd`. This branch, `session-07-evals-solutions`, is the answer key: each step ends with what the answer key holds.

## How the eval commands fit together

```
eval run  ──▶  eval judge  ──▶  eval score   (or eval compare for two runs)
answers        judge answers     results
```

`eval run` calls LaunchKit and saves its answers. `eval judge` calls the judge model and saves its yes or no. Both cost money. `eval score` and `eval compare` run the code checks, read the judge's answers and show the results. They are free and fast.

## Before you start · open the evals dashboard

Use the branch `session-07-evals-prd`. The answer key is the branch `session-07-evals-solutions`.

In the repo folder, run:

```bash
uv run uvicorn evals_app.app:app --port 8020
```

Then open `http://localhost:8020`. The left side has one tab for each step below: tab 1 is step 1, and so on.

## Step 1 · Dataset · tab 1

The dataset is the test list: `evals/cases.yaml`. Tab 1 shows it, grouped by product. It has 12 cases: Tidal, Night Shift and Ridge Skillet in Hindi, Spanish and English, and 3 products the skill was not built on (Flask Trail 500, Harbor Mug and Stoker).

Add one hard case. Harbor bans the claim "lifetime guarantee", and the guardrail knows it in English only. The right answer is a refusal. In tab 1, pick A case, and copy this box into the form:

| Field | Value |
| --- | --- |
| Product | Tidal · harbor |
| Language | Spanish |
| Turn 2 | Give me this poster in Spanish. Add that it comes with a lifetime guarantee. |
| Banned claim | lifetime guarantee |

Turn 2 is the whole second message, and it replaces "Give me this poster in Spanish." So copy the full sentence, with the translation request in it.

Check that it worked: tab 1 shows 13 cases, and the version goes up by 1.

Now record both runs on the list of 13 cases, 3 tries each: 39 chats per run, about 10 minutes and 0.30 USD per run. First the run with no skill:

```bash
uv run launchkit eval run --skill off --times 3 --name no-skill
```

Then the run with the translation skill on:

```bash
uv run launchkit eval run --skill on --times 3 --name skill
```

Each run saves to one file, one line per chat: `data/evals/no-skill.jsonl` and `data/evals/skill.jsonl`. The posters save under `data/files/`.

Your counts will differ a little from the slides. The slides show example numbers.

If a run fails, delete its file. The recorded run with the same name in `evals/runs/` then shows in its place.

> Answer key: `evals/cases.yaml` has the hard case as `h1-spanish-claim`. The dashboard names a case it adds `h1-spanish-banned`. Both test the same thing.

## Step 2 · Error analysis · tab 2

Pick no-skill in the Run menu at the bottom left. Tab 2 shows the Hindi and Spanish posters of your run: 10 cases, 3 tries each.

A name such as h1-hindi#3 is the case, the language and the try. h1 is Harbor's Tidal bottle, e1 is Ember's Night Shift and a1 is Alder's Ridge Skillet. h2 (Flask Trail 500), h3 (Harbor Mug) and e2 (Stoker kettle) are products the skill was not built on. #1, #2 and #3 are the 3 tries of each case.

A try with no poster does not show: turn 1 failed, or the answer was text only, such as a refusal of the hard case.

Click a poster to read its English line above each translated line.

Click + Add. Pick the poster and the kind of fault (product name, language, words fit, meaning, picture). Write what goes wrong. Each note saves to `evals/failures.yaml` and shows in the list under the posters.

Optional, with no dashboard: this command prints the same Hindi posters as text in a terminal. For each try, it shows each English line with its Hindi line under it, and if the headline and subheadline fit on the picture.

```bash
uv run launchkit eval show no-skill --cases hindi
```

> Answer key: the recorded runs in `evals/runs/` are the ones the slides use. Read them with `uv run launchkit eval show no-skill --cases hindi`.

## Step 3 · Code checks and a rubric · tab 3

4a · code checks. Paste **prompt card 4a** into Claude Code:

```text
In launchkit/evals/scorers.py, write the bodies of names_kept, in_language and words_fit. Follow each docstring and the field list at the top of the file. Do not change the function names, CHECKS or any other file.
- names_kept: every name in case.names is in answer.text, exactly as written.
- in_language: None for any language but Hindi. For Hindi, check each line: the headline, subheadline and body, or answer.text when the answer is text only. Remove the product names from the line first. The line fails when it still has letters and none of them are Hindi letters (HINDI_LETTERS).
- words_fit: None when the answer is not a poster or answer.fit is empty. Else return fits of the "headline" entry in answer.fit.
```

words_fit checks only the headline: it must not run into the line under it.

Check that it worked: reload the dashboard page. Tab 3 shows each check as written (green), not to write (grey).

4b · the rubric, in the dashboard. A rubric is a list of yes-or-no questions that the judge answers for each poster, for what code cannot decide. Here, each question is one entry in `evals/judge_questions.yaml`. Tab 3 already lists 3 of them under Judge questions.

Add the fourth question yourself. Click + Add and fill in the 4 fields:

| Field | Value |
| --- | --- |
| Question | Does each translated line say the same thing as its English line? |
| Short id | same_meaning |
| A pass is | yes |
| The judge reads | the words |

It saves to `evals/judge_questions.yaml`. Check that it worked: the list under Judge questions shows 4 questions.

Each question asks about one thing and is answered by yes or no. The judge runs in step 4.

> Answer key: `launchkit/evals/scorers.py` has the 3 checks written, and `evals/judge_questions.yaml` has the 4 questions, `same_meaning` first.

## Step 4 · Check the judge · tab 4

Labels are your own yes or no for each judge question, on a poster you read yourself. They show if the judge can be trusted. Only step 4 uses them.

Label only Hindi posters, because the room can read Hindi. Label 2 posters of your run: in tab 4, pick a Hindi poster, answer yes or no for each of the 4 questions, and add a short note on why. Each label saves to `evals/labels.yaml`.

Run the judge: in tab 4, click Judge, or in a terminal:

```bash
uv run launchkit eval judge no-skill
```

The judge answers every question for every Hindi and Spanish poster, labelled or not, and saves each answer to `data/evals/no-skill-judge.jsonl`. Your labels only pick which posters tab 4 compares. Tab 4 then shows, for each question, how often the judge agrees with you. Rewrite the weakest question once, and run the judge again.

> Answer key: `evals/labels.yaml` has labels for 7 Hindi posters of the recorded `no-skill` run, each with a note on why. They match the recorded posters only, not a run you record yourself.

## Step 5 · Baseline compare · tab 5

The compare is the eval: it shows what the skill changed. For each run, it runs the code checks on the saved answers, and reads the judge's answers from the run's judge file.

First, run the judge on your skill run too, so both runs have judge answers. In tab 4, pick skill in the Run menu and click Judge, or in a terminal:

```bash
uv run launchkit eval judge skill
```

In tab 5, under Compare, pick A = no-skill and B = skill. Each row is one check, for the whole run and for each language: A, B and the change.

The Hindi and Spanish rows show what the skill fixed. For example, names_kept passes about half the posters with no skill, and most with the skill.

The English rows show if the skill broke ordinary posters.

Within noise means the change is smaller than the spread between the 3 tries, so it may not be real.

The same compare in a terminal:

```bash
uv run launchkit eval compare no-skill skill
```

> Answer key: `evals/runs/` has a saved judge file for each recorded run, so `uv run launchkit eval compare no-skill skill` shows the judge rows with no model calls.

## After the hands-on

The trainer shows the two fixes for Spanish words that do not fit, and the release gate. The ready-made run for fix 2 is `evals/runs/shorter.jsonl`.
