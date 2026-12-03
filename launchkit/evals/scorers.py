"""The code checks. Each one takes a case and LaunchKit's answer to turn 2, and returns True (pass) or False (fail).

Step 6 of the hands-on: write the two checks below. Each failure type from your notes that code can decide becomes
one function here. A check you have not written yet shows as "not written" in the score, not as a fail.

    case.names            the product names that must stay as written in English, e.g. ("Tidal",)
    answer.text           every word of the translated answer: its headline, subheadline and body, or its reply
    answer.english.text   the English poster of turn 1, the same three lines
    numbers_in(text)      every number written in digits in a text, e.g. ["750", "24", "12"]

Try them on the recorded run with:   uv run launchkit eval score no-skill

The checks LaunchKit gives ready-made (a poster came back, the same picture, the guardrail ran) are in given_checks.py.
"""

from launchkit.evals.cases import Answer, Case, numbers_in  # noqa: F401  numbers_in is for numbers_kept


def names_kept(case: Case, answer: Answer) -> bool:
    """Every product name in case.names appears in answer.text exactly as written, in Latin letters."""
    return all(name in answer.text for name in case.names)


def numbers_kept(case: Case, answer: Answer) -> bool:
    """Every number in the English poster (answer.english.text) appears in answer.text, in the same digits."""
    return all(number in numbers_in(answer.text) for number in numbers_in(answer.english.text))


# Every check the score runs. Add a new check to this list when you write one.
CHECKS = [names_kept, numbers_kept]
