# Recorded runs

The runs the room scores in the session, recorded once on the real model, so nobody waits for it:

- `no-skill.jsonl`: every case in `evals/cases.yaml`, 3 times, with the translation skill off
- `skill.jsonl`: the same cases, 3 times, with the skill on

Not recorded yet. Record them with:

    uv run launchkit eval run --skill off --times 3 --name no-skill
    uv run launchkit eval run --skill on --times 3 --name skill

then copy the two files from `data/evals/` to this folder.
