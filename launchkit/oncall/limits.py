"""Session 8: every limit the on-call agent works within, in code. The model has no say in any of them.

Exceeding a cap escalates (pages a person); it never fails silently. The checks use these same values: time skipping
makes the minutes instant. `recovered` is the verification: the model has no tool that reaches it.
"""

from datetime import timedelta

PROMPT_VERSION = "oncall-v4"  # v2: numbers, never "all requests"/"outage" for a partial failure. v3: no example numbers (the model copied them); a code line that assumes data is a code bug. v4: trace queries return true counts, and a cut is never silent
MAX_STEPS = 8
MAX_ACTIONS = 1
MAX_COST_USD = 0.50
APPROVAL_TIMEOUT = timedelta(minutes=10)
VERIFY_DELAY = timedelta(minutes=1)  # before the first reading
VERIFY_LAG = timedelta(seconds=15)  # after a minute ends: the SDK's export and Netra's ingestion
VERIFY_WINDOW = 3  # completed minutes
RECOVERY_THRESHOLD = 5.0  # percent
MIN_REQUESTS = 10  # a minute with fewer is quiet, and quiet is not healthy
MODEL_TIMEOUT = timedelta(seconds=120)  # one investigation step: a model call and the Netra reads it makes
NETRA_TIMEOUT = timedelta(seconds=30)
SLACK_TIMEOUT = timedelta(seconds=10)

ALLOWED_ACTIONS = {"switch_image_provider": {"to": {"litellm", "placeholder"}}}

# What an approver is told before clicking: the blast radius and the way back. Shown on the proposal.
ACTION_INFO = {"switch_image_provider": {"impact": "Image generation for every brand moves to {to}.",
                                         "undo": "Set image_provider back to gpu in data/runtime/flags.json."}}


def validate_action(action: dict | None) -> str | None:
    """Why this action may not run, or None. An unknown action or argument is never executed."""
    if not action:
        return "no action proposed"
    allowed = ALLOWED_ACTIONS.get(action.get("name"))
    if allowed is None:
        return f"{action.get('name')!r} is not an allowed action"
    extra = set(action) - {"name", *allowed}
    if extra:
        return f"unknown argument {sorted(extra)}"
    for arg, values in allowed.items():
        if action.get(arg) not in values:
            return f"{arg}={action.get(arg)!r} is not allowed for {action['name']} (one of {sorted(values)})"
    return None


def recovered(minutes: list[dict | None]) -> bool:
    """Every minute under the threshold with enough requests. A missing reading or a quiet minute is a failed minute."""
    return bool(minutes) and all(m is not None and m["count"] >= MIN_REQUESTS and m["rate"] < RECOVERY_THRESHOLD for m in minutes)
