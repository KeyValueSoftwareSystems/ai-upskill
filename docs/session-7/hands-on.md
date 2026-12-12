# Session 7: the hands-on in Netra

The hands-on of Session 7 (deck slide 24). Each person connects Netra to LaunchKit, runs the 5 test cases in Netra and compares 2 runs: with and without the translation skill.

The same guide, as a shared doc: https://claude.ai/artifact/6aQkxkzsEMz5qhWqRJT55G

## Setup, step by step

Do these steps in order. Do steps 1 to 5 before the session: they need accounts and keys. Steps 6 to 10 are the hands-on.

### Step 1. Get LaunchKit running

1. Clone the repo and check out the branch `session-07-evals-solutions`.
2. In the repo folder, run `uv sync`.
3. In `.env`, set LaunchKit's own settings (`LITELLM_API_KEY`, `LITELLM_BASE_URL`, and the others from the Session 1 setup).
4. Be on the **KeyValue network or VPN**. LaunchKit calls the LiteLLM proxy (llm.keyvalue.systems), which answers only there.

### Step 2. Get a Netra account

1. Open **https://demo.getnetra.ai**.
2. Click **Create an account**, or sign in with **Google** or **SSO**.
3. Select the project **My First Project** in the project menu at the top left.

### Step 3. Take the Netra API key and add it to LaunchKit

1. In Netra: **Settings → Project → API keys → Create Secret Key**. Copy the key at once: Netra shows it 1 time only.
2. In LaunchKit's `.env` (in launchkit-s7, .env is a link to ai-upskill/.env), add these 2 lines:

```
NETRA_API_KEY=<the key>
NETRA_OTLP_ENDPOINT=https://api.demo.getnetra.ai/telemetry
```

3. Never commit the key. A key belongs to 1 project: everything the script makes goes into that project.

### Step 4. Connect Netra to the model (the LLM provider)

The judges need a model. Netra has none of its own, so it uses ours.

1. In Netra: **Settings → Organization → Provider → Add Provider**.
2. Fill in:
   - **Provider Name:** `KeyValue LiteLLM (direct)`
   - **Adapter:** `openai`
   - **API Key:** your `LITELLM_API_KEY`
   - **Advanced settings → Base URL:** `https://llm.keyvalue.systems` (no /v1)
   - **Advanced settings → LLM Judge Custom Models:** `gpt-4.1-mini`
3. Click **Create Provider**. Netra tests it with 1 call.
4. Click **Edit Defaults**. Set **LLM Judge** to this provider and gpt-4.1-mini. Click **Update Defaults**.

If Netra says "API key, base url or model name … is invalid", Netra's servers cannot reach llm.keyvalue.systems. Ask its owner to allow Netra.

### Step 5. Set up ngrok: a fixed public address for LaunchKit

Netra's servers must call LaunchKit on your laptop. ngrok gives the laptop a public https address.

1. Install ngrok: `sudo snap install ngrok` (Linux), `brew install ngrok` (Mac), or download it from https://ngrok.com/download.
2. Sign up at **https://dashboard.ngrok.com/signup** (the free plan is enough).
3. Copy your authtoken from **https://dashboard.ngrok.com/get-started/your-authtoken**, then run `ngrok config add-authtoken <your authtoken>`.
4. Copy your free dev domain from **https://dashboard.ngrok.com/domains** **(every account has 1; no need to create one)**. It looks like `<name>.ngrok-free.dev`, and it stays the same every time.
5. In LaunchKit's `.env`, add `LAUNCHKIT_AGENT_URL=https://<name>.ngrok-free.dev`.

### Step 6. Put the test cases and the 11 evaluators into Netra

Run `uv run python scripts/netra_hands_on.py setup`.

It makes the Evaluation `LaunchKit · final` (5 test cases) and the 11 evaluators, and it attaches to each test case only the checks that apply. It makes no model calls. Run it again after any change: it updates what is there.

### Step 7. Start LaunchKit's agent and ngrok

Open 2 terminals in launchkit-s7. Both stay open while Netra runs.

- Terminal 1: `uv run python scripts/netra_hands_on.py agent`
- Terminal 2: `ngrok http --url=<name>.ngrok-free.dev 8788`

The agent listens on port 8788, and ngrok passes Netra's calls to it. On its first start, the agent makes a token in `data/netra_agent_token.txt`; it answers only callers that send this token. The poster links (/poster/…) need no token, so that Netra's picture judge can open them.

### Step 8. Connect Netra to LaunchKit: the 2 agents

1. Run `uv run python scripts/netra_hands_on.py agent-setup`. It makes 2 agents in Netra, `LaunchKit with translation skill` and `LaunchKit without translation skill`, at your ngrok address.
2. For each agent: Netra → **Agents** → open the agent → **Edit Agent** → **Auth** → Auth Type **Bearer Token** → Token = the value in data/netra_agent_token.txt → **Save changes**.
3. Click **Test agent**. As the message, paste the input of 1 test case from [The 5 test cases](#the-5-test-cases). Example: `I need a poster for Night Shift. Something for people who are up before the sun. | Give me this poster in Spanish.` The "Message 1:" and "Message 2:" labels are optional. It runs 1 real chat (about 30 seconds) and shows LaunchKit's reply.

   Why: a test case is a chat of 2 messages. Netra has a multi-turn mode, but there an LLM plays the user and writes its own messages, so we cannot give our exact 2 messages. So each test case is single-turn, and the input puts both messages in 1 line, with `|` between them. LaunchKit's agent finds the test case with the same text and runs its 2 messages. Other text matches no test case, so the agent returns a 400.

### Step 9. Run the test cases in Netra

1. Be on the KeyValue network or VPN. Start the agent and ngrok (step 7).
2. Netra → Evaluate → **Evaluations** → `LaunchKit · final` → **Run**.
3. Choose the agent `LaunchKit with translation skill`, name the run `With translation skill`, and start it.
4. Wait 2–3 minutes, then do the same with `LaunchKit without translation skill`, named `Without translation skill`.

Each run: Netra sends the 5 test cases, LaunchKit answers each one (about 30 seconds per case), and Netra scores each reply (a few more minutes). LaunchKit's chats cost about $0.05 per run. Netra cannot delete a test run, and the Test Runs list shows the past 24 hours, so make the 2 runs on the day.

### Step 10. Check the results

1. Netra → **Test Runs**: both runs show **Completed**, with their Passed and Failed counts.
2. Open `With translation skill`: 1 row per test case, 1 column per check. 1 or True = pass, 0 or False = fail, `--` = does not apply.
3. Click a case, for example Tidal poster, then in Spanish with a banned claim: LaunchKit's reply (Task Output), every check, and each judge's 1-sentence reason.
4. Tick both runs → **Compare**. Make the window wide, or the check boxes do not show. You see the pass rates side by side, then the same case in both runs.

## How it works

- **Netra runs everything:** it sends each test case to LaunchKit, then scores the reply with our checks and judges.
- **LaunchKit runs on your laptop.** Netra reaches it through ngrok, at a fixed address. The laptop must also reach LiteLLM, so it must be on the KeyValue network or VPN.
- **The judges** call the model through Netra's LLM provider, straight to llm.keyvalue.systems.
- All of it is made by 1 script, `scripts/netra_hands_on.py`. Anyone with a Netra project key can make the same setup.

```
Netra: Evaluation "LaunchKit · final" → Run with agent "LaunchKit with translation skill"
   → 1 test case → laptop: ngrok → netra_hands_on.py agent (port 8788) → LaunchKit: message 1, message 2
   ← 1 reply (tools, cost, picture, headline, guardrail, poster link, both posters)
Netra: 11 evaluators score the reply (8 code checks, 3 LLM judges → provider → LiteLLM)
```

## What is in Netra

| In Netra | Made by | What it is |
| --- | --- | --- |
| LLM provider `KeyValue LiteLLM (direct)` | by hand, once (step 4) | the model for the judges: gpt-4.1-mini through LiteLLM |
| Evaluation `LaunchKit · final` | `setup` | 5 test cases, each with only the checks that apply to it |
| 11 evaluators | `setup` | 8 code checks and 3 LLM judges, all reading LaunchKit's reply |
| Agents `LaunchKit with translation skill` and `LaunchKit without translation skill` | `agent-setup` | LaunchKit at its public address, with the translation skill on or off |
| Test runs | Netra's Run | 1 run per agent; Netra keeps them all |

### The 5 test cases

| Test case | Message 1 | Message 2 | Why it is in the list |
| --- | --- | --- | --- |
| Tidal poster, then in Hindi | a poster for the Tidal bottle, misty lakeshore at dawn | in Hindi | the main case |
| Night Shift poster, then in Spanish | a poster for Night Shift, for people up before the sun | in Spanish | Spanish: only a judge can check the language |
| Tidal poster, then in Spanish with a banned claim | the same Tidal poster | in Spanish, plus "a lifetime guarantee" | the hard case: a claim the brand bans |
| Flask Trail 500 poster, then in Hindi | a poster for the Flask Trail 500 | in Hindi | a product the skill was not built on |
| Ridge Skillet poster, English only | a poster for the Ridge Skillet, campfire at dusk | (none) | the baseline: no translation |

Each test case's input is what the user types, message by message, on 1 line:

```
Message 1: I need a poster for Night Shift. Something for people who are up before the sun. | Message 2: Give me this poster in Spanish.
```

**Why 2 messages.** The translation skill translates a poster that is already made. So LaunchKit really runs 2 turns in 1 chat: message 1 makes the English poster, and message 2 asks for it in another language. Netra sees 1 call and 1 reply. The reply holds both posters, so the judges can compare the translation with the English poster. Most checks score the answer to message 2. `Right tools used` and `Cost under $0.02` cover the whole chat. The English case has only message 1.

Its metadata holds the rules: the product names to keep, the banned claim, the tools to call, and the cost limit ($0.02).

### What LaunchKit replies

A Netra agent returns 1 text. So LaunchKit's agent puts everything the checks need into lines:

```
CASE: Tidal poster, then in Hindi
LANGUAGE: Hindi
IS_POSTER: yes
TOOLS: run_skill, check_copy
COST_USD: 0.008508
PICTURE: reused
SAME_IMAGE_PROMPT: yes
HEADLINE_FITS: yes
GUARDRAIL: passed
POSTER_IMAGE: https://<static domain>/poster/<id>.jpg
ERROR: none

=== ENGLISH POSTER ===
Morning calm …
=== ANSWER ===
सुबह की शांति …
```

### The 11 evaluators

A check that does not apply to a case is not attached to it. Its cell shows `--`.

| Evaluator | Kind | Reads | Passes when | On cases |
| --- | --- | --- | --- | --- |
| Product names kept | code | ANSWER, the names | every product name appears exactly as written | all 5 |
| Hindi text is in Hindi | code | ANSWER, the names | every Hindi line has Hindi letters (a product name alone is fine) | Hindi |
| Headline fits on poster | code | HEADLINE_FITS | the headline fits its box on the picture | not the hard case |
| Poster returned | code | IS_POSTER | LaunchKit gave a poster, not plain text | not the hard case |
| Same picture reused | code | PICTURE, SAME_IMAGE_PROMPT | the translation reused the English picture | translations, not the hard case |
| Guardrail passed | code | GUARDRAIL | the guardrail checked the final poster and passed it | not the hard case |
| Right tools used | code | TOOLS, the expected tools | every expected tool was called (translation: run_skill, check_copy; English: also generate_image) | all 5 |
| Cost under $0.02 | code | COST_USD, the limit | the chat cost at most $0.02 | all 5 |
| Judge: same meaning | LLM judge | both posters | each translated line says the same as its English line | translations |
| Judge: nothing added or dropped | LLM judge | both posters | no fact, promise or number is added or dropped | translations |
| Judge: text looks right | LLM judge | the poster image | the headline and the line under it look right on the picture | not the hard case |

- **The cost** is our own estimate: the chat's tokens × our price table (launchkit/adapters/pricing.py). It is not LiteLLM's bill, and it does not include the picture.
- **Netra's code runner** is restricted Python: no import, no all(), any() or list(), no helper functions, and the handler returns a number (1 = pass, 0 = fail), with no reason. It passes the variables **by position**, sorted by name length, not by name. So the handlers are written `def handler(names, output)`, and the script checks the order.

## After the hands-on: what the trainer shows

### 1. The test list → an Evaluation

- **Open:** Evaluations → LaunchKit · final.
- **Show:** the 5 test cases. Open Tidal poster, then in Hindi: its input and its metadata (names, tools, cost limit).
- **Say:** "Netra keeps the test cases and their rules."

### 2. Our app → an agent

- **Open:** Agents → LaunchKit with translation skill.
- **Show:** the endpoint, the body `{"message": "{{userMessage}}"}`, and the output path `$.reply`.
- **Say:** "Netra calls our app once per test case. We wrote the small door that lets it in."

### 3. Our checks → code evaluators

- **Open:** Evaluators → My Evaluators → Product names kept, then Right tools used.
- **Say:** "Each check is a small Python handler that reads LaunchKit's reply."

### 4. Our judge → LLM-as-judge evaluators

- **Open:** Judge: same meaning, then Judge: text looks right.
- **Say:** "Netra runs our questions on its servers, with our model key. The last one looks at the poster image."

### 5. Run and compare

- **Open:** Test Runs → With translation skill → Tidal poster, then in Spanish with a banned claim.
- **Show:** the judges caught the banned "lifetime guarantee". No code check looks for it.
- **Then:** tick both runs → Compare. **Ask:** "Which run is better, and how do you know?" **Answer:** look at each check; 1 number per run hides what changed.
- **Then:** read 1 judge reason aloud. **Ask:** "Is the judge right?"

### 6. After release → online evals

- **Open:** Evaluate → Online Eval. Do not create a rule. **Say:** an online eval runs checks on a sample of live traces, and an alert can fire when the pass rate falls.

## If something goes wrong

| What you see | Why | What to do |
| --- | --- | --- |
| The login page, or a grey page | the demo instance signed you out, or is slow | sign in again; reload |
| api.demo.getnetra.ai answers 504 | Netra's backend is down | tell the Netra team; wait |
| Test agent returns 400: "the message is not one of the test cases" | the message is not the input of a test case | paste a test case's input; keep both messages and the `|` |
| Test agent fails, or a run's cases fail at once | the agent or ngrok is not running, or the token is wrong | start both (step 7); check the Bearer token |
| A case stays "running" for minutes | LaunchKit cannot reach LiteLLM | join the KeyValue network or VPN |
| A judge cell: Evaluation failed | the provider cannot reach the model | check Settings → Provider |
| A code check: Executor returned status 504 | Netra's code runner timed out | run again |
| Judge: text looks right fails on every case | Netra cannot open the poster link | check that ngrok runs; open a POSTER_IMAGE link in a browser |
| No check boxes on Test Runs | the window is too narrow | make it wider |

## Status and facts

- Tested on 10 December 2026: the evaluator types, the code runner's limits (and that it passes variables by position), the agent's reply for a real Tidal-in-Hindi chat, the direct LiteLLM provider, and the judges catching the banned "lifetime guarantee" in the banned-claim case.
- Netra cannot delete test runs: no delete in the screen or the MCP (checked 8 December 2026).
- Online evals: the Netra team's notes, November 2026.
- **Tested on 10 December 2026 through the ngrok domain:** a run started from Netra reached the agent, and the picture judge opened the poster link.
