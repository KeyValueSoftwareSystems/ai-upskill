"""The code checks. Each one takes a case and LaunchKit's answer, and returns True (pass) or False (fail).

Step 6 of the hands-on: write the two checks below. Each failure type from your notes that code can decide becomes
one function here. A check you have not written yet shows as "not written" in the score, not as a fail.

    case.names     the product names that must stay as they are, for example ("Flask Trail 750", "Tidal")
    case.numbers   the numbers that must stay, for example ("750", "24", "12", "5")
    answer.text    every word LaunchKit gave back: the poster's headline, subheadline and body, or its reply

Try them on the recorded run with:   uv run launchkit eval score no-skill
"""

from launchkit.evals.cases import Answer, Case


def names_kept(case: Case, answer: Answer) -> bool:
    """Every product name in case.names appears in answer.text exactly as written, in Latin letters."""
    raise NotImplementedError


def numbers_kept(case: Case, answer: Answer) -> bool:
    """Every number in case.numbers appears in answer.text."""
    raise NotImplementedError


# Every check the score runs. Add a new check to this list when you write one.
CHECKS = [names_kept, numbers_kept]
