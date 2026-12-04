# Recorded runs

The runs the room scores in the session, recorded once on the real model (gpt-4.1-mini, 4 December 2026), so nobody
waits for the model. Each is the 9 cases of the ready list (3 chats × Hindi, Spanish and English), 3 times: 27 chats.

| Run | Translation skill | For step | Cost |
| --- | --- | --- | --- |
| `no-skill.jsonl` | off | 3, 4, 5, 6: what goes wrong, the checks, the judge, the baseline | 0.19 USD |
| `skill.jsonl` | on (version 3, `skills/translate_poster/skill.md`) | 7: what the skill changed | 0.22 USD |
| `shorter.jsonl` | version 3 plus the shorter-line rule (`versions/shorter.md`) | 7 fix 2, and 8: the change the gate stops | see below |
| `skill-v2.jsonl` | Ajay's version 2 (`versions/v2.md`) | kept for reference: it no longer breaks on today's LaunchKit | 0.21 USD |

`<run>-judge.jsonl` holds the judge's answers for a run, so the score and the gate work with no model calls.
`posters/` holds each translated poster as the marketer saw it, with its words on the picture, small. The judge's
picture question reads them.

Score a run with `uv run launchkit eval score no-skill`, compare two with `uv run launchkit eval compare no-skill skill`.
To record one again:

    uv run launchkit eval run --skill off --times 3 --name no-skill

then copy it from `data/evals/` to this folder, with its posters made small, as the existing ones are.
