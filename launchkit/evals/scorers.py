"""The code checks. Each one takes a case and LaunchKit's answer to turn 2, and returns True (pass), False (fail) or
None (the check does not apply to this case).

Step 3 of the hands-on: write the three checks below. Each fault from step 2 that code can decide, with no reader,
becomes one function here. A check you have not written yet shows as "not written" in the score, not as a fail.

    case.names            the product names that must stay as written in English, e.g. ("Tidal",)
    case.language         "Hindi" or "Spanish"
    answer.text           every word of the translated answer: its headline, subheadline and body, or its reply
    answer.headline, answer.subheadline, answer.body    the poster's three lines, one by one
    answer.is_poster      True when the answer is a poster, False when it is only text
    answer.fit            place_words' report, one entry per box on the picture, e.g.
                          {"box": "subheadline", "fits": False, "lines_needed": 2, "lines_in_box": 1, ...}

Try them on the recorded run with:   uv run launchkit eval score no-skill

The checks LaunchKit gives ready-made (a poster came back, the same picture, the guardrail ran) are in given_checks.py.
"""

import re

from launchkit.evals.cases import Answer, Case

HINDI_LETTERS = re.compile("[ऀ-ॿ]")


def names_kept(case: Case, answer: Answer) -> bool:
    """Every product name in case.names appears in answer.text exactly as written, in Latin letters."""
    raise NotImplementedError


def in_language(case: Case, answer: Answer) -> bool | None:
    """Hindi only: every line has Hindi letters. A line that is only a product name is right as it is. Spanish uses the
    same letters as English, so code cannot tell them apart: Spanish is not checked (None here)."""
    raise NotImplementedError


def words_fit(case: Case, answer: Answer) -> bool | None:
    """The headline does not run into the line under it: in answer.fit, the "headline" box has fits true.
    A line under it that wraps one line lower is fine. No poster, no picture: None."""
    raise NotImplementedError


# Every check the score runs. Add a new check to this list when you write one.
CHECKS = [names_kept, in_language, words_fit]
