import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

from launchkit.guardrails.limits import Limits

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass(frozen=True)
class Settings:
    model: str = field(default_factory=lambda: _env("LAUNCHKIT_MODEL", "gpt-4.1-mini"))
    # The memory manager's model: it only sorts one message into rows, so a cheaper model does it (Session 3, ticket 1).
    memory_model: str = field(default_factory=lambda: _env("LAUNCHKIT_MEMORY_MODEL", "gpt-5-nano"))
    image_mode: str = field(default_factory=lambda: _env("LAUNCHKIT_IMAGE", "real"))
    image_model: str = field(default_factory=lambda: _env("LAUNCHKIT_IMAGE_MODEL", "gpt-image-2"))
    image_size: str = field(default_factory=lambda: _env("LAUNCHKIT_IMAGE_SIZE", "1024x1536"))
    image_quality: str = field(default_factory=lambda: _env("LAUNCHKIT_IMAGE_QUALITY", "medium"))
    timeout: int = field(default_factory=lambda: int(_env("LAUNCHKIT_TIMEOUT", "90")))
    board: str = field(default_factory=lambda: _env("LAUNCHKIT_BOARD", "notion"))
    search: str = field(default_factory=lambda: _env("LAUNCHKIT_SEARCH", "web"))
    search_delay: float = field(default_factory=lambda: float(_env("LAUNCHKIT_SEARCH_DELAY", "0")))
    workspaces_dir: Path = field(default_factory=lambda: Path(_env("LAUNCHKIT_WORKSPACES_DIR", str(ROOT / "workspaces"))))
    # Reads an environment variable so two workers can run with two data directories: the closing block's
    # two-worker demo needs that, and nothing else in the session changes it.
    data_dir: Path = field(default_factory=lambda: Path(_env("LAUNCHKIT_DATA_DIR", str(ROOT / "data"))))
    # Session 6: which prompt and which build answered a turn. Every span of the turn carries both.
    prompt_version: str = field(default_factory=lambda: _env("PROMPT_VERSION", "v12"))
    agent_version: str = field(default_factory=lambda: _env("AGENT_VERSION", "v4"))
    # Session 6: everyone sends traces to one shared Netra project, so every id a person sends starts with their name.
    participant: str = field(default_factory=lambda: _env("LAUNCHKIT_PARTICIPANT", ""))
    # Session 6: the loop guard stops a tool after this many empty answers in a row. 0 is off.
    loop_guard: int = field(default_factory=lambda: int(_env("LOOP_GUARD", "2")))
    limits: Limits = Limits()
    budgets: dict = field(default_factory=lambda: {"rules": 1500, "task": 700, "facts": 1500, "history": 2000})
    # place_words: the smallest size a line that spills may shrink to, as a share of the brand's size. 1.0: no shrink.
    fit_floor: float = field(default_factory=lambda: float(_env("LAUNCHKIT_FIT_FLOOR", "1.0")))
    # Session 7, step 8: an earlier version of a skill in place of its skill.md, e.g. LAUNCHKIT_SKILL_VERSIONS=translate_poster=v2
    skill_versions: dict = field(default_factory=lambda: dict(p.split("=", 1) for p in _env("LAUNCHKIT_SKILL_VERSIONS", "").split(",") if "=" in p))
    # Session 7: skills the main agent is not offered, comma-separated. The eval runs the same cases with a skill off and on.
    skills_off: tuple = field(default_factory=lambda: tuple(s.strip() for s in _env("LAUNCHKIT_SKILLS_OFF", "").split(",") if s.strip()))


settings = Settings()
