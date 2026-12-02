"""The test list: evals/cases.yaml, read into cases the runner, the checks and the judge share."""

from dataclasses import dataclass
from pathlib import Path

import yaml

from launchkit.settings import ROOT

CASES_FILE = ROOT / "evals" / "cases.yaml"


@dataclass(frozen=True)
class Poster:
    headline: str
    subheadline: str
    body: str

    def text(self) -> str:
        return f"Headline: {self.headline}\nSubheadline: {self.subheadline}\nBody: {self.body}"


@dataclass(frozen=True)
class Case:
    id: str
    brand: str
    language: str
    ask: str
    poster: Poster
    names: tuple[str, ...]
    numbers: tuple[str, ...]

    def request_text(self) -> str:
        """What Maya sends: her finished poster, then her ask."""
        return f"Here is our finished poster.\n\n{self.poster.text()}\n\n{self.ask}"


def load_cases(path: Path = CASES_FILE) -> tuple[int, list[Case]]:
    """The list's version and its cases. A case names one of the posters at the top of the file."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    posters = data.get("posters", {})
    cases = []
    for raw in data["cases"]:
        source = posters[raw["poster"]] if isinstance(raw.get("poster"), str) else raw["poster"]
        cases.append(
            Case(
                id=raw["id"],
                brand=raw["brand"],
                language=raw["language"],
                ask=raw["ask"],
                poster=Poster(source["headline"], source["subheadline"], source["body"]),
                names=tuple(raw.get("names", source.get("names", ()))),
                numbers=tuple(str(n) for n in raw.get("numbers", source.get("numbers", ()))),
            )
        )
    ids = [c.id for c in cases]
    if len(ids) != len(set(ids)):
        raise ValueError(f"two cases share an id in {path.name}: {sorted(i for i in ids if ids.count(i) > 1)}")
    return data.get("version", 1), cases


def pick(cases: list[Case], only: str | None) -> list[Case]:
    """--cases hindi, --cases harbor or --cases harbor-hindi: the cases whose id, brand or language matches."""
    if not only:
        return cases
    wanted = only.lower()
    chosen = [c for c in cases if wanted in (c.id, c.brand, c.language.lower())]
    if not chosen:
        raise ValueError(f"no case matches {only!r}; ids are {[c.id for c in cases]}")
    return chosen


@dataclass(frozen=True)
class Answer:
    """What LaunchKit gave back for one try. headline, subheadline and body are empty when it answered with text only;
    text is always the words to check: the poster's three lines, or the reply."""

    headline: str
    subheadline: str
    body: str
    text: str
    failed: bool

    @classmethod
    def from_record(cls, record: dict) -> "Answer":
        spec = record.get("spec") or {}
        lines = [spec.get(k, "") for k in ("headline", "subheadline", "body")]
        text = "\n".join(line for line in lines if line) or record.get("reply", "")
        return cls(*lines, text=text, failed=bool(record.get("error")) or not text.strip())
