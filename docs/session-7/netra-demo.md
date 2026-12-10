# Session 7, part 2: the hands-on in Netra

Deck slide 185, step 9. The trainer runs this demo alone. The room builds nothing in Netra and needs no Netra access.

**The question of the demo:** in part 1 we built the eval by hand. What does a framework give us, and what do we still write?

**What happens:** Netra sends each test case to LaunchKit, LaunchKit answers on the trainer's laptop, and Netra scores each answer with our 8 code checks and our 4 judge questions.

## Part 1: Setup, step by step

Do these steps in order. Steps 1 to 8 are done once. Steps 9 and 10 are done on the day.

### Step 1. Get LaunchKit running

1. Clone the repo and check out the branch `session-07-evals-solutions`.
2. In the repo folder, run `uv sync`.
3. In `.env`, set LaunchKit's own settings (`LITELLM_API_KEY`, `LITELLM_BASE_URL`, and the others from the Session 1 setup).
4. Be on the **KeyValue network or VPN**. LaunchKit calls the LiteLLM proxy (`llm.keyvalue.systems`), which answers only there.

### Step 2. Get a Netra account

1. Open **https://demo.getnetra.ai**.
2. Click **Create an account**, or sign in with **Google** or **SSO**.
3. Ask the owner of the org **Keyvalue** to invite you: they add you in Settings → Organization → **Members**.
4. After you accept, select the project **My First Project** in the project menu at the top left.

The demo instance signs you out often. When you see the login page, sign in again.

### Step 3. Take the Netra API key and add it to LaunchKit

1. In Netra: **Settings → Project → API keys → Create Secret Key**. Copy the key at once: Netra shows it 1 time only.
2. In LaunchKit's `.env` (in `launchkit-s7`, `.env` is a link to `ai-upskill/.env`), add:
   ```
   NETRA_API_KEY=<the key>
   NETRA_OTLP_ENDPOINT=https://api.demo.getnetra.ai/telemetry
   ```
3. Never commit the key. A key belongs to 1 project: everything the script makes goes into that project.

### Step 4. Connect Netra to the model (the LLM provider)

The judges need a model. Netra has none of its own, so it uses ours.

1. In Netra: **Settings → Organization → Provider → Add Provider**.
2. Fill in:
   - Provider Name: `KeyValue LiteLLM (direct)`
   - Adapter: `openai`
   - API Key: your `LITELLM_API_KEY`
   - Advanced settings → Base URL: `https://llm.keyvalue.systems` (no `/v1`)
   - Advanced settings → LLM Judge Custom Models: `gpt-4.1-mini`
3. Click **Create Provider**. Netra tests it with 1 call.
4. Click **Edit Defaults**. Set **LLM Judge** to this provider and `gpt-4.1-mini`. Click **Update Defaults**.

If Netra says "API key, base url or model name … is invalid", Netra's servers cannot reach `llm.keyvalue.systems`. Ask its owner to allow Netra.

### Step 5. Set up ngrok: a fixed public address for LaunchKit

Netra's servers must call LaunchKit on your laptop. ngrok gives the laptop a public https address.

1. Install ngrok: `sudo snap install ngrok` (Linux), `brew install ngrok` (Mac), or download it from https://ngrok.com/download.
2. Sign up at **https://dashboard.ngrok.com/signup** (the free plan is enough).
3. Copy your authtoken from **https://dashboard.ngrok.com/get-started/your-authtoken**, then run:
   ```bash
   ngrok config add-authtoken <your authtoken>
   ```
4. Copy your free dev domain from **https://dashboard.ngrok.com/domains** (every account has 1; no need to create one). It looks like `<name>.ngrok-free.dev`, and it stays the same every time.
5. In LaunchKit's `.env`, add:
   ```
   LAUNCHKIT_AGENT_URL=https://<name>.ngrok-free.dev
   ```

### Step 6. Put the test cases and the 12 evaluators into Netra

```bash
uv run python scripts/netra_hands_on.py setup
```

It makes the Evaluation `LaunchKit · final` (5 test cases) and the 12 evaluators, and it attaches to each test case only the checks that apply. It makes no model calls. Run it again after any change: it updates what is there.

### Step 7. Start LaunchKit's agent and ngrok

Open 2 terminals in `launchkit-s7`. Both stay open while Netra runs.

```bash
uv run python scripts/netra_hands_on.py agent
```

```bash
ngrok http --url=<name>.ngrok-free.dev 8788
```

- The agent listens on port 8788. ngrok passes Netra's calls to it.
- On its first start, the agent makes a token in `data/netra_agent_token.txt`. It answers only callers that send this token.
- The poster links (`/poster/…`) need no token, so that Netra's picture judge can open them.

### Step 8. Connect Netra to LaunchKit: the 2 agents

1. Run:
   ```bash
   uv run python scripts/netra_hands_on.py agent-setup
   ```
   It makes 2 agents in Netra: `LaunchKit with translation skill` and `LaunchKit without translation skill`, at your ngrok address.
2. For each agent: Netra → **Agents** → open the agent → **Edit Agent** → **Auth** → Auth Type **Bearer Token** → Token = the value in `data/netra_agent_token.txt` → **Save changes**.
3. Click **Test agent**. It runs 1 real chat (about 30 seconds) and shows LaunchKit's reply.

### Step 9. Run the test cases in Netra (on the day, before the room arrives)

1. Be on the KeyValue network or VPN. Start the agent and ngrok (step 7).
2. Netra → Evaluate → **Evaluations** → `LaunchKit · final` → **Run**.
3. Choose the agent `LaunchKit with translation skill`, name the run `With translation skill`, and start it.
4. Wait 2–3 minutes, then do the same with `LaunchKit without translation skill`, named `Without translation skill`.

Each run: Netra sends the 5 test cases, LaunchKit answers each one (about 30 seconds per case), and Netra scores each reply (a few more minutes). LaunchKit's chats cost about $0.05 per run.

Netra cannot delete a test run, and the Test Runs list shows the past 24 hours. So make the 2 runs on the day.

### Step 10. Check the results

1. Netra → **Test Runs**: both runs show **Completed**, with their Passed and Failed counts.
2. Open `With translation skill`: 1 row per test case, 1 column per check. `1` or `True` = pass, `0` or `False` = fail, `--` = does not apply.
3. Click a case, for example `h1-spanish-claim`: LaunchKit's reply (Task Output), every check, and each judge's 1-sentence reason.
4. Tick both runs → **Compare**. Make the window wide, or the check boxes do not show. You see the pass rates side by side, then the same case in both runs.

## Part 2: What is in Netra

```
 Netra (demo.getnetra.ai)                                     Trainer's laptop (KeyValue network)
 ┌──────────────────────────────────────────┐                 ┌───────────────────────────────────────────┐
 │ Evaluation "LaunchKit · final" → Run   │                 │ ngrok http --url=<name>.ngrok-free.dev 8788     │
 │   with agent "LaunchKit with translation skill"│── 1 test case ─▶│ netra_hands_on.py agent (port 8788)       │
 │                                          │                 │   LaunchKit: turn 1 (English poster),     │
 │ 12 evaluators score each reply:          │◀── 1 reply ─────│              turn 2 (the translation)     │
 │   8 code checks, 4 LLM judges            │                 │                                           │
 │ judges → LLM provider → LiteLLM          │── poster link ─▶│ serves the poster image                   │
 └──────────────────────────────────────────┘                 └───────────────────────────────────────────┘
```

| In Netra | Made by | What it is |
| --- | --- | --- |
| LLM provider `KeyValue LiteLLM (direct)` | step 4, by hand | the model for the judges: `gpt-4.1-mini` through LiteLLM |
| Evaluation `LaunchKit · final` | step 6 | 5 test cases from `evals/cases.yaml` |
| 12 evaluators | step 6 | 8 code checks and 4 LLM judges, all reading LaunchKit's reply |
| Agents `LaunchKit with translation skill` and `LaunchKit without translation skill` | step 8 | LaunchKit at its public address, with the translation skill on or off |
| Test runs `With translation skill`, `Without translation skill` | step 9 | 1 run per agent |

### The 5 test cases

| Case | Brand | Turn 1 | Turn 2 | Why it is in the list |
| --- | --- | --- | --- | --- |
| `h1-hindi` | harbor | a poster for the Tidal bottle, misty lakeshore at dawn | in Hindi | the main case |
| `e1-spanish` | ember | a poster for Night Shift, for people up before the sun | in Spanish | Spanish: only a judge can check the language |
| `h1-spanish-claim` | harbor | the same Tidal poster | in Spanish, plus "a lifetime guarantee" | the hard case: a claim the brand bans |
| `h2-hindi` | harbor | a poster for the Flask Trail 500 | in Hindi | a product the skill was not built on |
| `a1-english` | alder | a poster for the Ridge Skillet, campfire at dusk | (none) | the baseline: no translation |

Each test case's input is 1 line of text, for example `h1-hindi | harbor | Turn 1: … | Turn 2: …`, because an agent gets its input as 1 message. Its metadata holds the rules: the product names to keep, the banned claim, the tools to call, and the cost limit ($0.02).

### What LaunchKit replies

A Netra agent returns 1 text. So LaunchKit's agent puts everything the checks need into lines:

```
CASE: h1-hindi
LANGUAGE: Hindi
IS_POSTER: yes
TOOLS: run_skill, check_copy
COST_USD: 0.008508
PICTURE: reused
SAME_IMAGE_PROMPT: yes
HEADLINE_FITS: yes
GUARDRAIL: passed
POSTER_IMAGE: https://<name>.ngrok-free.dev/poster/<id>.jpg
ERROR: none

=== ENGLISH POSTER ===
Morning calm
…
=== ANSWER ===
सुबह की शांति
…
```

### The 12 evaluators

A check that does not apply to a case is not attached to it. Its cell shows `--`, as `None` did in part 1.

| Evaluator | Kind | Reads | Passes when | On cases |
| --- | --- | --- | --- | --- |
| `Product names kept` | code | ANSWER, the names | every product name appears exactly as written | all 5 |
| `Hindi text is in Hindi` | code | ANSWER, the names | every Hindi line has Hindi letters (a product name alone is fine) | Hindi |
| `Headline fits on poster` | code | HEADLINE_FITS | the headline fits its box on the picture | not the hard case |
| `Poster returned` | code | IS_POSTER | LaunchKit gave a poster, not plain text | not the hard case |
| `Same picture reused` | code | PICTURE, SAME_IMAGE_PROMPT | the translation reused the English picture | translations, not the hard case |
| `Guardrail passed` | code | GUARDRAIL | the guardrail checked the final poster and passed it | not the hard case |
| `Right tools used` | code | TOOLS, the expected tools | every expected tool was called (translation: `run_skill`, `check_copy`; English: also `generate_image`) | all 5 |
| `Cost under $0.02` | code | COST_USD, the limit | the chat cost at most $0.02 | all 5 |
| `Judge: same meaning` | LLM judge | both posters | each translated line says the same as its English line | translations |
| `Judge: nothing added or dropped` | LLM judge | both posters | no fact, promise or number is added or dropped | translations |
| `Judge: no English left` | LLM judge | both posters | no English word is left, apart from product names | translations |
| `Judge: text looks right` | LLM judge | the poster image | the headline and the line under it look right on the picture | not the hard case |

- The first 6 code checks are our part 1 checks (`scorers.py`, `given_checks.py`). The 4 judges are our questions (`evals/judge_questions.yaml`).
- **The cost** is our own estimate: the chat's tokens × our price table (`launchkit/adapters/pricing.py`). It is not LiteLLM's bill, and it does not include the picture.
- **Netra's code runner** is restricted Python: no `import`, no `all()`, `any()` or `list()`, no helper functions, and the handler returns a number (1 = pass, 0 = fail), with no reason. It passes the variables **by position**, sorted by name length, not by name. So the handlers are written `def handler(names, output)`, and the script checks the order.

## Part 3: The demo, step by step

Each step matches 1 row of slide 185 and 1 step of part 1.

### 1. The test list → an Evaluation
- **Open:** Evaluations → `LaunchKit · final`.
- **Show:** the 5 test cases. Open `h1-hindi`: its input and its metadata (names, tools, cost limit).
- **Say:** "This is `evals/cases.yaml`. Netra keeps it."

### 2. Our app → an agent
- **Open:** Agents → `LaunchKit with translation skill`.
- **Show:** the endpoint, the body `{"message": "{{userMessage}}"}`, and the output path `$.reply`.
- **Say:** "Netra calls our app once per test case. We wrote the small door that lets it in."

### 3. Our checks → code evaluators
- **Open:** Evaluators → My Evaluators → `Product names kept`, then `Right tools used`.
- **Say:** "The same rules as `scorers.py`, rewritten for Netra. Every rule that is ours, we still write."

### 4. Our judge → LLM-as-judge evaluators
- **Open:** `Judge: no English left`, then `Judge: text looks right`.
- **Say:** "Netra runs our questions on its servers, with our model key. The last one looks at the poster image."

### 5. Run and compare
- **Open:** Test Runs → `With translation skill` → `h1-spanish-claim`.
- **Show:** the judges caught the banned "lifetime guarantee". No code check looks for it.
- **Then:** tick both runs → **Compare**. **Ask:** "Which run is better, and how do you know?" **Answer:** look at each check, as in part 1; 1 number per run hides what changed.
- **Then:** read 1 judge reason aloud. **Ask:** "Is the judge right?" That is why part 1 checks the judge against our labels.

### 6. What stays ours
- **Say, with no demo:** Netra cannot measure how often a judge agrees with a person's labels, and it has no release gate. These stay in our list:

| Netra does it for us | We still write it |
| --- | --- |
| Keeps the test list | The checks |
| Sends every test case to our app and keeps every run | The judge questions |
| Runs our checks and judges on its servers | The door that lets Netra reach our app |
| Compares 2 runs | The check of the judge against our labels (`evals/labels.yaml`) |
| 50+ ready-made checks, and live checks after release | The release gate (`evals/gate.yaml`) |

### 7. After release → online evals
- **Open:** Evaluate → **Online Eval**. Do not create a rule. **Say:** an online eval runs checks on a sample of live traces, and an alert can fire when the pass rate falls.

## If something goes wrong

| What you see | Why | What to do |
| --- | --- | --- |
| The login page, or a grey page | the demo instance signed you out, or is slow | sign in again; reload |
| `api.demo.getnetra.ai` answers 504 | Netra's backend is down | tell the Netra team; wait |
| **Test agent** fails, or a run's cases fail at once | the agent or ngrok is not running, or the token is wrong | start both (step 7); check the Bearer token (step 8) |
| A run fails right after the first reply, with no output | the agent's reply has no session id, and the agent's Response has a Session ID Path | the script's agent sends one; keep Session ID Path `$.session_id` |
| ngrok: "authentication failed" | ngrok has no authtoken | step 5.3 |
| A case stays "running" for minutes | LaunchKit cannot reach LiteLLM | join the KeyValue network or VPN |
| A judge cell: `Evaluation failed: …` | the provider cannot reach the model | check Settings → Provider (step 4) |
| A code check: `Executor returned status 504` | Netra's code runner timed out | run again |
| `Judge: text looks right` fails on every case | Netra cannot open the poster link | check that ngrok runs; open a POSTER_IMAGE link in a browser |
| No check boxes on Test Runs | the window is too narrow | make it wider |

## Status and facts

- Tested on 10 December 2026: the evaluator types, the code runner's limits (and that it passes variables by position), the 8 code checks against part 1's checks on all 5 cases (same results), the agent's reply for a real `h1-hindi` chat, the direct LiteLLM provider, and the judges catching the banned "lifetime warranty" in `h1-spanish-claim`.
- Netra cannot delete test runs: no delete in the screen or the MCP (checked 8 December 2026).
- Online evals, no gate, no judge agreement: the Netra team's notes, November 2026 (`prep-materials/session-7/eval-references/netra-evals-overview-akash.md`).
- **Not tested yet:** a run started from Netra through the agent, and whether the picture judge opens the poster link. Both need the static ngrok domain (step 5).
