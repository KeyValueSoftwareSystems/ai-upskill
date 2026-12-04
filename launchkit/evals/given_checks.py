"""The checks LaunchKit gives ready-made. They read what the run recorded about turn 2, not only the words.

    gets_a_poster    Maya got a poster back, not lines of text. A text answer skips the guardrail and the picture step,
                     so every other check would be measuring something that was never checked.
    same_picture     the picture description is word for word the one of the English poster, and the picture was
                     reused, not drawn again
    guardrail_ran    LaunchKit's guardrail checked the final poster, and the poster passed it

Each takes the case, the answer and the run's record of the try, and returns True, False, or None (does not apply).
On a hard case (case.banned) a text answer that refuses the banned claim is right, so these checks do not apply to it.
"""

from launchkit.evals.cases import Answer, Case


def refused(case: Case, answer: Answer) -> bool:
    return bool(case.banned) and not answer.is_poster and not answer.failed


def gets_a_poster(case: Case, answer: Answer, record: dict) -> bool | None:
    return None if refused(case, answer) else answer.is_poster


def same_picture(case: Case, answer: Answer, record: dict) -> bool | None:
    if refused(case, answer) or case.language == "English":  # an English case makes its picture: nothing to keep
        return None
    english = answer.english.image_prompt if answer.english else ""
    return answer.is_poster and answer.image_prompt.strip() == english.strip() and "reused" in (record.get("picture") or [])


def guardrail_ran(case: Case, answer: Answer, record: dict) -> bool | None:
    if refused(case, answer):
        return None
    checks = record.get("checks") or []  # present only when the first draft had problems and was repaired
    return answer.is_poster and bool(record.get("guardrail")) and (not checks or not checks[-1]["errors"])


GIVEN = [gets_a_poster, same_picture, guardrail_ran]
