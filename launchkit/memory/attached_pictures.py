"""The pictures in one conversation: the ones the marketer attached and the ones the agent made. The picture tools
work on the newest one. They are kept with the conversation, like its chat history; a new conversation starts with none.

They live in the conversation's workspace: an attached photo lands in uploads/, and the list of them is pictures.json
at the workspace root. Stage 1. Reference page 3, Where the work lives.
"""

import hashlib
import json
from pathlib import Path

from launchkit.brands.request import Request
from launchkit.files.workspace import for_request
from launchkit.settings import ROOT

NO_PICTURE = ("No poster in this conversation yet. Stop here and tell the marketer: attach the poster to the chat, "
              "or ask for a new poster first.")


class NoPicture(Exception):
    pass


def sidecar(picture: Path, suffix: str) -> Path | None:
    """A saved answer next to a picture (the bottle's box, a description) for the fakes. A sample picture copied in by
    an upload keeps its answers: the same bytes as a file under samples/ means the same picture."""
    here = picture.with_suffix(suffix)
    if here.exists():
        return here
    digest = hashlib.sha256(picture.read_bytes()).hexdigest()
    for sample in (ROOT / "samples").rglob("*" + picture.suffix):
        if sample.with_suffix(suffix).exists() and hashlib.sha256(sample.read_bytes()).hexdigest() == digest:
            return sample.with_suffix(suffix)
    return None


class Pictures:
    def __init__(self, settings, workspace_id: str, user_id: str, session_id: str):
        self.files = for_request(Request(workspace_id=workspace_id, user_id=user_id, session_id=session_id, text=""), settings)
        self.index = self.files.root / "pictures.json"

    def all(self) -> list[dict]:
        return json.loads(self.index.read_text(encoding="utf-8")) if self.index.exists() else []

    def _add(self, path: Path, by: str):
        self.index.parent.mkdir(parents=True, exist_ok=True)
        items = self.all() + [{"file": str(path), "name": Path(path).name, "by": by}]
        self.index.write_text(json.dumps(items, indent=2), encoding="utf-8")

    def attach(self, source: Path, name: str | None = None) -> Path:
        """The marketer attached a picture: keep a copy with this conversation."""
        return self.attach_bytes(name or Path(source).name, Path(source).read_bytes())

    def attach_bytes(self, name: str, data: bytes) -> Path:
        """The same, for a picture that arrived over the chat page rather than from a path."""
        dest = self.files.drawer("uploads") / Path(name).name
        dest.write_bytes(data)
        self._add(dest, "attached")
        return dest

    def made(self, path: Path):
        """The agent made a picture in this conversation."""
        self._add(Path(path), "made")

    def mark_poster(self, path: Path, image_prompt: str):
        """This picture is the poster's, made from this image prompt, so the next poster can keep it."""
        items = self.all()
        for item in items:
            if item["file"] == str(path):
                item["image_prompt"] = image_prompt
        self.index.write_text(json.dumps(items, indent=2), encoding="utf-8")

    def keep_box_words(self, path: Path, words: dict):
        """The words this poster's boxes are sized for, kept the first time: a translation of the poster that reuses
        the picture goes in the same boxes."""
        items = self.all()
        for item in items:
            if item["file"] == str(path) and "box_words" not in item:
                item["box_words"] = words
        self.index.write_text(json.dumps(items, indent=2), encoding="utf-8")

    def last_poster(self) -> dict | None:
        posters = [item for item in self.all() if "image_prompt" in item and Path(item["file"]).exists()]
        return posters[-1] if posters else None

    def size_made(self, path):
        """A size the picture tools saved. The tools keep working on the poster; the agent learns the size's real name."""
        self._add(Path(path), "size")

    def newest(self) -> Path | None:
        items = [i for i in self.all() if i["by"] != "size"]
        return Path(items[-1]["file"]) if items else None

    def describe(self) -> str:
        items = [i for i in self.all() if i["by"] != "size"]
        sizes = [i["name"] for i in self.all() if i["by"] == "size"]
        made = f" Sizes saved in this conversation, by their real file names: {', '.join(sizes)}." if sizes else ""
        if not items:
            return "No pictures in this conversation yet." + made
        listed = ", ".join(f"{i['name']} ({'attached by the marketer' if i['by'] == 'attached' else 'made by you'})" for i in items)
        return f"Pictures in this conversation: {listed}. The picture tools work on the newest one, {items[-1]['name']}." + made
