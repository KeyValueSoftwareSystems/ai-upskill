"""The test list: evals/cases.yaml, read into cases the runner, the checks and the judge share.

A case is a chat of two turns: turn 1 asks for an English poster, turn 2 asks for it in another language. The checks
read the answer to turn 2 (Answer) next to the poster of turn 1 (Answer.english). An English case (language: English)
is turn 1 alone: the English poster is the answer, so a change can be checked for what it does to ordinary requests.
"""

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from launchkit.settings import ROOT

CASES_FILE = ROOT / "evals" / "cases.yaml"


@dataclass(frozen=True)
class Case:
    id: str
    brand: str
    user: str
    turn1: str
    language: str
    names: tuple[str, ...]
    turn2: str
    chat: str
    banned: tuple[str, ...] = ()  # a hard case: the claim turn 2 asks for, which the brand bans. Refusing it is right.


def load_cases(path: Path = CASES_FILE) -> tuple[int, list[Case]]:
    """The list's version and its cases. A case names one of the chats at the top of the file."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    chats = data.get("chats", {})
    cases = []
    for raw in data["cases"]:
        chat = chats[raw["chat"]]
        cases.append(
            Case(
                id=raw["id"],
                brand=chat["brand"],
                user=chat.get("user", "maya"),
                turn1=chat["turn1"],
                language=raw["language"],
                names=tuple(raw.get("names", chat.get("names", ()))),
                turn2="" if raw["language"] == "English" else raw.get("turn2", f"Give me this poster in {raw['language']}."),
                chat=raw["chat"],
                banned=tuple(raw.get("banned", ())),
            )
        )
    ids = [c.id for c in cases]
    if len(ids) != len(set(ids)):
        raise ValueError(f"two cases share an id in {path.name}: {sorted(i for i in ids if ids.count(i) > 1)}")
    return data.get("version", 1), cases


def pick(cases: list[Case], only: str | None) -> list[Case]:
    """--cases hindi, --cases harbor, --cases h1 or --cases h1-hindi: the cases whose id, chat, brand or language matches."""
    if not only:
        return cases
    wanted = only.lower()
    chosen = [c for c in cases if wanted in (c.id, c.chat, c.brand, c.language.lower())]
    if not chosen:
        raise ValueError(f"no case matches {only!r}; ids are {[c.id for c in cases]}")
    return chosen


def numbers_in(text: str) -> list[str]:
    """Every number written in digits, e.g. "750", "24", "2.5"."""
    return re.findall(r"\d+(?:[.,]\d+)?", text)


@dataclass(frozen=True)
class Answer:
    """One poster, or a text reply. headline, subheadline and body are empty when the answer was text only;
    text is always the words to check: the poster's three lines, or the reply."""

    headline: str
    subheadline: str
    body: str
    image_prompt: str
    text: str
    is_poster: bool
    failed: bool
    english: "Answer | None" = None  # for a turn 2 answer: the English poster of turn 1
    fit: tuple = ()  # place_words' report, one dict per box on the picture: {"box", "fits", "lines_needed", ...}

    @classmethod
    def from_spec(cls, spec: dict | None, reply: str = "", error: str | None = None, english: "Answer | None" = None, fit=()) -> "Answer":
        spec = spec or {}
        lines = [spec.get(k, "") for k in ("headline", "subheadline", "body")]
        text = "\n".join(line for line in lines if line) or reply or ""
        return cls(*lines, image_prompt=spec.get("image_prompt", ""), text=text, is_poster=bool(spec), failed=bool(error) or not text.strip(), english=english, fit=tuple(fit))

    @classmethod
    def from_record(cls, record: dict) -> "Answer":
        english = cls.from_spec(record.get("english"), error=record.get("turn1_error"))
        return cls.from_spec(record.get("spec"), record.get("reply", ""), record.get("error"), english=english, fit=fit_of(record))


def fit_of(record: dict) -> list[dict]:
    """place_words' report for the answer: the one the run saved, or, for a run made before place_words, worked out
    from the words. The fit depends only on the words and the picture's size, never on the picture itself."""
    if record.get("words"):
        return record["words"]
    spec, english = record.get("spec"), record.get("english")
    if not spec or not english:
        return []
    from launchkit.tools.place_words import fit_report

    return fit_report(spec, english)
