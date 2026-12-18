"""Session 8: settings the on-call agent changes while LaunchKit runs, in data/runtime/flags.json.

LaunchKit reads the file on every image call, so a change needs no restart. Written atomically (temp file + rename, as
launchkit/jobs/record.py does). `changes` is the change log: each change carries the key that makes applying it twice a
no-op.
"""

import fcntl
import json
import os
import time
from contextlib import contextmanager
from pathlib import Path

from launchkit.settings import settings


def path() -> Path:
    return settings.data_dir / "runtime" / "flags.json"


def read() -> dict:
    try:
        return json.loads(path().read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


@contextmanager
def _locked():
    """Read-modify-write under a lock: the traffic process, the worker and the CLI all touch this file."""
    path().parent.mkdir(parents=True, exist_ok=True)
    with open(path().with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        flags = read()
        yield flags
        fresh = path().with_suffix(".tmp")
        fresh.write_text(json.dumps(flags, indent=2), encoding="utf-8")
        os.replace(fresh, path())


def apply_change(key: str, field: str, to: str, by: str, approved_by: str) -> dict:
    """Check first: a key already in the change log, or a field already holding the target, changes nothing.
    Returns the change entry, with "already" set when nothing was written."""
    with _locked() as flags:
        for change in flags.get("changes", []):
            if change["key"] == key:
                return {**change, "already": True}
        if flags.get(field) == to:
            return {"key": key, "field": field, "from": to, "to": to, "already": True}
        change = {"key": key, "field": field, "from": flags.get(field), "to": to, "by": by, "approved_by": approved_by,
                  "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        flags[field] = to
        flags.setdefault("changes", []).append(change)
        return change


def set_fault(provider: str, rate: float):
    with _locked() as flags:
        flags.setdefault("fault", {})["image"] = {"provider": provider, "fail_rate": rate}


def set_code_fault(kind: str = "accent_colour"):
    """A bug in LaunchKit's own code, not a provider outage: see image_providers.accent_colour."""
    with _locked() as flags:
        flags.setdefault("fault", {})["code"] = kind


def clear_fault():
    """Fault off, and back to the first provider, so the demo can be run again."""
    with _locked() as flags:
        flags.pop("fault", None)
        flags["image_provider"] = "gpu"
        flags["changes"] = []
