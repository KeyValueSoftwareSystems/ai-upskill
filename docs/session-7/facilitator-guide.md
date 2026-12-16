# Session 7 · Agent evals: how to run it

8 December 2026

Session 7 asks one question: is LaunchKit's new work good enough to release? Maya, Harbor's marketer, wants her finished
posters in Hindi and Spanish. LaunchKit answers with no error, but the answers can still be wrong. In part 1, the deck shows how
to build an eval for this: a test list, code checks, a judge with a rubric, the judge checked against people, and a
compare of the agent with and without its translation skill. In the hands-on, the room runs that eval in Netra. This
guide walks through the opening, each part of the deck, the hands-on, what the trainer shows after it, and what to do
when something goes wrong.

The deck is `docs/session-7/slides.html`. Open it in a browser. Shift+N shows the speaker notes and the reference panel,
and N opens the presenter view. The hands-on uses the branch `session-07-evals-solutions` and the script
`scripts/netra_hands_on.py`. Every step of it is in one guide: the Netra hands-on guide (https://claude.ai/artifact/6aQkxkzsEMz5qhWqRJT55G).

## How the session is told: an answer with no error can still be wrong

Every part starts from Maya's posters. The slides show real LaunchKit answers, so the room sees each fault before it
gets a name. Real cases from our own products and from public write-ups come after the room has met the idea on Maya's
posters: they show that the same thing happens at scale. The room builds every part of the eval on one hands-on slide
(slide 18), after the deck has shown each part. The two fixes and the release gate come after the hands-on, and the
trainer shows them.

## The four beats of each part

1. **Maya's problem.** A real LaunchKit answer that looks fine and is not.
2. **The idea that catches it.** One part of an eval: error analysis, a code check, a rubric, a judge, a test list, a
   compare or a gate.
3. **What it still misses.** Each part leaves a gap, and the next part closes it.
4. **Discussion.** The room applies the idea to its own agents.

## Rules for this part

- **Read before you check.** Every check in the session comes from a fault that someone saw in a real answer.
- **Cheapest check first.** Code decides what code can decide. The judge answers only what code cannot decide, such as
  the meaning.
- **A judge is a model.** It is trusted only as far as it agrees with people who read the language.
- **Recorded runs, real model.** The slides show recorded runs of the real model, so every group sees the same posters.
  In the hands-on, each group records its own runs, and its counts differ a little from the slides. The slides show
  example numbers.

## Before the session

**The trainer, once:**

1. Clone the repo and check out `session-07-evals-solutions`. Run `uv sync`.
2. Copy `.env.example` to `.env` and set the model key. The runs and the judge call the model and cost a little money.
3. Check the model connection: `uv run launchkit eval run --skill off --times 1 --cases h1-hindi --name smoke`. One chat
   comes back, saved to `data/evals/smoke.jsonl`. Delete that file after the check.
4. For the opening, check that the chat page starts with the translation skill off:
   `LAUNCHKIT_SKILLS_OFF=translate_poster uv run launchkit ui`.
5. For the hands-on, do all steps of the Netra hands-on guide (https://claude.ai/artifact/6aQkxkzsEMz5qhWqRJT55G) once, and check that both test runs complete.

**Each person, before the session:**

1. Do steps 1, 2, 3 and 5 of the Netra hands-on guide (https://claude.ai/artifact/6aQkxkzsEMz5qhWqRJT55G): LaunchKit, a Netra account, the Netra API key and ngrok.
2. Check that `uv run python scripts/netra_hands_on.py setup` ends with no error.

## The opening

| Beat | Slide | What it says |
| --- | --- | --- |
| A pass and a fail | 1 | One Hindi poster gets a PASS stamp and then a FAIL stamp. Do not say which is right: the session finds out. |
| Where we are | 2 | Six sessions built LaunchKit's harness. Session 7 adds a way to tell if its work is good enough to release. |
| A real case | 3 | Pencil's photo-real bus ads finished with no error and looked fake. No check caught it. Ask the room if it would ship the image, before the next click. |
| Maya's ask, live | 4 | Run `LAUNCHKIT_SKILLS_OFF=translate_poster uv run launchkit ui`, sign in as Maya at Harbor, ask "Can you do me a poster for the Tidal bottle? I'm thinking a misty lakeshore at dawn.", then "Give me this poster in Hindi." and "Give me this poster in Spanish." Take a show of hands: can it go out? Note the count for slide 17. |
| What LaunchKit checks today | 5 | Tests mock the model, the guardrail checks the form, a trace shows one request. None says if the Hindi is right. Run the tests, open the guardrail's banned-claim lines, and open the trace of a Hindi request in Netra. |
| What is missing | 6 | The room says what would tell us if the Hindi is right. Each answer is one part of an eval, named on the last click. |
| Which tool answers which question | 7 | Groups sort six questions into a test, a trace, a benchmark and an eval. Only the eval says if the agent's new work is good. |
| The plan | 8 | Part 1 builds the eval in plain code. Part 2 shows the same work in Netra. Use it as the map of the session. |

**What the live ask may show (slide 4).** The real model gives a different answer on each run. The Hindi poster may
keep "Tidal" in Latin letters, or write it in Hindi letters (टाइडल). The Spanish headline often runs into the line under
it, and sometimes it fits. LaunchKit answers each time with no error, because nothing tells it that the translation is
wrong. If the live run shows no fault, say so, and move on: slide 9 shows recorded posters that do.

## Part 1, step by step

### Error analysis (slides 9 and 10)

**Maya's problem.** Slide 9 shows recorded Hindi and Spanish posters with no translation skill. Ask the room what it
sees on each poster before the click marks the fault. Some faults need a reader of Hindi, such as a product name in Hindi
letters. Anyone can see a Spanish headline that runs into the line under it.

**The idea.** Read real outputs before you write any check. Write one note per fault, group the notes, count them, and
start with the largest group. Before the last click, ask what else could go wrong that this run did not show.

**Discussion (slide 10).** For your own agent, where would you find real answers to read, and who can tell a good answer
from a bad one? Let each group answer for its own project before the yellow notes show.

### Code checks and a rubric (slides 11 and 12)

**The idea.** Each fault goes to the cheapest check that can decide it. Code checks three things: the product name kept
as written (`names_kept`), Hindi letters in a Hindi line (`in_language`), and a headline that does not run into the line
under it (`words_fit`). An LLM judge answers written yes-or-no questions for what code cannot decide, such as the
meaning. Those questions are the rubric.

**What it still misses.** A judge is a model, so it can be wrong. Slide 13 deals with that.

**A real case (slide 12).** Pencil's first judge scored 1 to 10, and a 6 did not say what was missed. Now each
requirement is pass or fail, and code decides 87 of the 119 checks. Let the room answer the question before the first
click. End on two rules: yes or no, not a score, and code decides what code can.

The room builds the checks and the rubric on the hands-on slide, not here.

### The LLM judge (slides 13 and 14)

**The idea.** Compare the judge's verdicts with people who read the language. Where they disagree, change the question
and run the judge again. The four boxes show agreement and disagreement, and the counts on the slide are an example.
Shopify raised its judge's agreement with people from 0.02 to 0.61 this way, and people agree with each other at 0.69.
The reference of slide 13 explains these numbers.

**A real case (slide 14).** Ask 150's judge failed a correct refusal, so the team now checks that line in code. Make
sure the room sees that the refusal is correct before the stamps show. Then ask how many labels the room needs before
it trusts a judge, and who labels them.

### The dataset (slides 15 and 16)

**The idea.** The test list is a fixed set of cases, and each version of the agent runs on the same list. The same case
can pass on one try and fail on the next, so each case runs more than once.

**Discussion (slide 16).** Do you write the eval before you build the agent? Three public views disagree, and the
session takes no side. Ask each group for one rule of its product that could get a check today.

### The baseline compare (slide 17)

**The idea.** Switch on the translation skill and compare it with the run with no skill, check by check and per
language. One total number hides what got worse. The slide shows a recorded compare: three checks get better, and the
Hindi meaning gets worse. The English rows show that the skill did not break ordinary posters. Look back at the show of
hands from slide 4.

**Discussion.** Do you ship it, and who decides? The eval shows what a change did, and a person decides.

## The hands-on (slide 18)

Each person runs the eval in Netra. Every step is in the Netra hands-on guide (https://claude.ai/artifact/6aQkxkzsEMz5qhWqRJT55G). Walk the room. At the end, ask one person to read out
the compare of the 2 runs.

1. **Add the provider.** In Netra, add our LiteLLM as the LLM provider. The judges use its model.
2. **Connect the agents.** Run `uv run python scripts/netra_hands_on.py agent-setup`, then give each agent the Bearer token.
3. **Run setup.** Run `uv run python scripts/netra_hands_on.py setup`: the 5 test cases and 11 evaluators go into Netra.
4. **Run agent + evaluation.** Start the agent and ngrok, then run the Evaluation `LaunchKit · final` with each agent.
5. **Compare.** Open both test runs. Read which checks and judges fail, and why.

**Discussion.** Which run is better, and how do you know? Is the judge right on the banned-claim case?

## After the hands-on: the trainer shows

### Two fixes (slide 19)

Some Spanish words still do not fit with the skill on. Show both fixes on this branch:

- **Fix 1** shrinks the words, never below 85% of the brand's size:
  `LAUNCHKIT_FIT_FLOOR=0.85 uv run launchkit eval run --skill on --times 3 --cases spanish --name shrink`.
  The slide shows that it makes 11 of the 16 spilling posters fit.
- **Fix 2** writes a shorter line. The recorded run is `evals/runs/shorter.jsonl`, so no model call is needed:
  `uv run launchkit eval compare skill shorter`. The words fit more often, and the judge says the meaning holds less
  often.

**The point.** A fix that changes the words must run the text checks and the judge again.

### The release gate (slide 20)

Run `uv run launchkit eval compare skill shorter` on this branch. It ends with GATE FAILED, because the Spanish meaning
falls below the worst try of today's version. The limits are in `evals/gate.yaml`, and the gate is in
`launchkit/evals/compare.py`. On `-prd` the gate is not built, so show it here.

**Discussion.** Which checks block a release, and which only report? Who may overrule a failed gate? A check for harm,
such as the wrong language, blocks. A check for taste reports. One named person may overrule, with a written reason.

### Online evals (slide 21)

After release, a sample of live runs is checked, and each bad run becomes a new case on the list. Ask which of the
room's checks could run on live traces: a check that needs the expected answer cannot. Netra can alert a contact point
when the pass rate of its live checks falls.

### What we built (slide 22)

Ask each group to name the six pieces before the clicks show them. Then discuss the upkeep: someone stores each run,
someone makes the results readable, and each new check is more code.

## Part 2 · What Netra does for us (slide 23)

Follow "After the hands-on: what the trainer shows" in the Netra hands-on guide (https://claude.ai/artifact/6aQkxkzsEMz5qhWqRJT55G). The room leaves with two lists: what Netra does for
us, and what we still write (the checks, the judge's questions, the check of the judge, and the gate).

## After: our products, pictures, voice, and the close (slides 24 to 28)

| Slide | What it says | What to ask |
| --- | --- | --- |
| 24 · our own products | Five agents at Cyber Sierra, Ask 150 and Pencil run evals in five ways. | Each group names one practice its project does not have yet. |
| 25 · pictures and video | Judge the final file. Code measures what it can, and a model that can see answers the rest. | Which check on a poster picture can code do? The hands-on has one of each: `words_fit` is code, and `words_look_right` looks at the picture. |
| 26 · voice | Hearing, thinking and speaking each need checks, and the conversation has a clock. | Does a call pass when the right words come two seconds late? |
| 27 · extra, a real case | A loop raised a skill's score from 5% to 49%, but the judge was too loose. | What could be wrong with the 49%? |
| 28 · take-home | An eval is a loop: a bad live run goes back to error analysis and into the dataset. | Each person names one eval for a service they own, and the first five requests on its list. |

## What the session builds

The answer key on this branch:

| Piece | File | Step |
| --- | --- | --- |
| The test list, 13 cases with the hard case `h1-spanish-claim` | `evals/cases.yaml` | 1 |
| Error analysis notes | `evals/failures.yaml` | 2 |
| Code checks `names_kept`, `in_language`, `words_fit` | `launchkit/evals/scorers.py` | 3 |
| The rubric, 3 questions | `evals/judge_questions.yaml` | 3 |
| Labels for 7 Hindi posters of the recorded `no-skill` run | `evals/labels.yaml` | 4 |
| The compare | `launchkit/evals/compare.py` | 5 |
| The gate and its limits | `launchkit/evals/compare.py`, `evals/gate.yaml` | shown after the hands-on |
| Recorded runs and their judge answers: `no-skill`, `skill`, `shorter` | `evals/runs/` | slides and backup |

Ready-made, on both branches: the runner (`launchkit/evals/runner.py`), the judge (`launchkit/evals/judge.py`), the
ready-made checks `gets_a_poster`, `same_picture` and `guardrail_ran` (`launchkit/evals/given_checks.py`), the `eval`
commands (`launchkit/evals/commands.py`) and the evals dashboard (`evals_app/`).

## Hands-on map

| Step | The room does | Check |
| --- | --- | --- |
| 1 · Add the provider | LiteLLM as the LLM provider, and the judge default | Netra's test call passes |
| 2 · Connect the agents | `netra_hands_on.py agent-setup`, and the Bearer token | Test agent shows LaunchKit's reply |
| 3 · Run setup | `netra_hands_on.py setup` | Evaluations shows `LaunchKit · final` with 5 test cases |
| 4 · Run agent + evaluation | `netra_hands_on.py agent` and ngrok, then Run with each agent | Test Runs shows 2 runs as Completed |
| 5 · Compare | tick both runs → Compare | the pass rate of each check, side by side |

## If something goes wrong

| What happens | What to do |
| --- | --- |
| Netra, ngrok or the agent fails | See "If something goes wrong" in the Netra hands-on guide (https://claude.ai/artifact/6aQkxkzsEMz5qhWqRJT55G). |
| A run or the judge does not finish, or the judge answers "unclear" | The model connection is down or slow. Use the recorded runs: delete the group's file in `data/evals/`, and the recorded run with the same name shows again. An "unclear" answer counts as a fail, so judge again when the connection works. |
| The counts differ from the slides | This is expected. The slides show recorded runs, and each run of the real model is different. |

## Sources

- The deck: `docs/session-7/slides.html`, with the reference panel of each slide (Shift+N) for every real case and its
  source.
- The hands-on: the Netra hands-on guide (https://claude.ai/artifact/6aQkxkzsEMz5qhWqRJT55G).
- The recorded runs: `evals/runs/README.md`.
