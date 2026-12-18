"""Session 8: the on-call agent's read-only view of LaunchKit's source.

Two tools, `search_code` and `read_source`, so the agent can open the file and line a stack trace names, and the brand
data that code reads, instead of guessing from the exception text. It can read; nothing here writes, and nothing the agent
reads is ever applied: a fix to the code is a person's change.

One fence, Session 4's `resolve_in_workspace`, applied with the repo as the root (it resolves symlinks and `..` before
comparing). Then three more rules: only `launchkit/` and `workspaces/`, only text source, never a secret or runtime data.
A refused read is returned to the model as text and shows on the timeline.
"""

from pathlib import Path

from launchkit.files.paths import OutsideWorkspace, resolve_in_workspace
from launchkit.oncall.tracing import spanned
from launchkit.settings import ROOT

ALLOWED = ("launchkit", "workspaces")
SUFFIXES = {".py", ".yaml", ".yml", ".md", ".toml", ".txt"}
NEVER = {"data", "__pycache__", ".git", ".venv"}
MAX_LINES = 80  # one read; the agent asks again for the next range
MAX_MATCHES = 30
MAX_BYTES = 200_000


class Refused(Exception):
    pass


def resolve(path: str) -> Path:
    """The real file for `path` (relative to the repo root), or Refused with the reason."""
    try:
        real = resolve_in_workspace(ROOT, path)
    except OutsideWorkspace as error:
        raise Refused(error.reason) from error
    parts = real.relative_to(ROOT.resolve()).parts
    if not parts or parts[0] not in ALLOWED:
        raise Refused(f"only {' and '.join(ALLOWED)} can be read")
    if any(part in NEVER or part.startswith(".env") for part in parts):
        raise Refused("that is runtime data or a secret, not source")
    if real.suffix not in SUFFIXES:
        raise Refused(f"only {', '.join(sorted(SUFFIXES))} files can be read")
    return real


def short(real: Path) -> str:
    return real.relative_to(ROOT.resolve()).as_posix()


@spanned("code.read_source")
def read_source(path: str, start: int = 1, end: int = 0, reads: list | None = None) -> str:
    """Numbered lines `start` to `end` of a file (at most MAX_LINES; end 0 means as far as that allows). Each call is added to `reads`."""
    try:
        real = resolve(path)
    except Refused as error:
        _note(reads, f"refused {path}: {error}")
        return f"Refused: {error}."
    if not real.is_file():
        _note(reads, f"no file {path}")
        return f"No file at {path}."
    lines = real.read_text(encoding="utf-8", errors="replace").splitlines()
    first = max(start, 1)
    last = min(end or first + MAX_LINES - 1, first + MAX_LINES - 1, len(lines))
    _note(reads, f"read {short(real)}:{first}-{last}")
    return "\n".join([f"{short(real)} lines {first}-{last} of {len(lines)}"] + [f"{n:>4}  {lines[n - 1]}" for n in range(first, last + 1)])


@spanned("code.search_code")
def search_code(pattern: str, folder: str = "launchkit", reads: list | None = None) -> str:
    """Which lines of the source mention a word or phrase (case-insensitive, not a regex): `file:line: text`."""
    try:
        root = resolve(folder) if Path(folder).suffix else resolve_in_workspace(ROOT, folder)
        if not root.relative_to(ROOT.resolve()).parts or root.relative_to(ROOT.resolve()).parts[0] not in ALLOWED:
            raise Refused(f"only {' and '.join(ALLOWED)} can be searched")
    except (Refused, OutsideWorkspace) as error:
        reason = error.reason if isinstance(error, OutsideWorkspace) else str(error)
        _note(reads, f"refused search in {folder}: {reason}")
        return f"Refused: {reason}."
    wanted, matches = pattern.lower(), []
    for file in sorted(root.rglob("*")) if root.is_dir() else [root]:
        try:
            resolve(short(file))
        except Refused:
            continue
        if not file.is_file() or file.stat().st_size > MAX_BYTES:
            continue
        for number, line in enumerate(file.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if wanted in line.lower():
                matches.append(f"{short(file)}:{number}: {line.strip()[:160]}")
    _note(reads, f"searched {folder} for {pattern!r}: {len(matches)} hits")
    return "\n".join(matches[:MAX_MATCHES] + ([f"... {len(matches) - MAX_MATCHES} more, narrow the search"] if len(matches) > MAX_MATCHES else [])) or "No matches."


def _note(reads: list | None, text: str):
    if reads is not None:
        reads.append(text)
