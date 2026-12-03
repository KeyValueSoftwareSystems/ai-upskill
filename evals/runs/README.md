# Recorded runs

The runs the room scores in the session, recorded once on the real model (gpt-4.1-mini, 3 December 2026), so nobody
waits for the model:

- `no-skill.jsonl`: the 6 chats in `evals/cases.yaml`, 3 times each, with the translation skill off (18 chats, $0.17)
- `skill.jsonl`: the same chats, 3 times each, with the skill on (18 chats, $0.17)

Score them with `uv run launchkit eval score no-skill`, or compare them with `uv run launchkit eval compare no-skill skill`.
To record them again:

    uv run launchkit eval run --skill off --times 3 --name no-skill
    uv run launchkit eval run --skill on --times 3 --name skill

then copy the two files from `data/evals/` to this folder.
