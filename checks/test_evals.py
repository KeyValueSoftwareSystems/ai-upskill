"""Session 7's checks: the eval system works end to end on the scripted model, with no cost.

    uv run pytest checks/test_evals.py          or: uv run launchkit check evals

The test list loads, the runner saves one line per try, the score counts each check per language and brand, the judge's
answers join the score and are compared with labels, and the compare says when a change is inside the noise.

On -prd the room has not written the code checks yet, so "the code checks are written" fails there and passes on
-solutions. Every other check passes on both.
"""

from launchkit.adapters.fakes import GoodModel
from launchkit.evals import scorers
from launchkit.evals.cases import Answer, load_cases, pick
from launchkit.evals.compare import compare, run_facts, score_run, summarize
from launchkit.evals.judge import agreement, judge_run, parse
from launchkit.evals.runner import TRANSLATION_SKILL, read_run, run_cases


def cases_by_id():
    return {c.id: c for c in load_cases()[1]}


def test_cases_load():
    """The test list loads: every case names a brand, a language, product names and numbers"""
    version, cases = load_cases()
    assert version >= 1 and cases
    for case in cases:
        assert case.brand and case.language and case.names and case.numbers, case.id


def test_english_posters_hold_their_own_facts():
    """Every name and number a case asks to keep is in its English poster, so a check can only fail on the translation"""
    for case in load_cases()[1]:
        text = case.poster.text()
        assert all(name in text for name in case.names), (case.id, case.names)
        assert all(number in text for number in case.numbers), (case.id, case.numbers)


def test_runner_saves_every_try(settings):
    """The runner saves one line per case and attempt, with the poster, tools, steps, tokens and time"""
    harbor = pick(load_cases()[1], "harbor-hindi")
    path = run_cases(harbor, times=2, skill="off", name="check", settings=settings, model=GoodModel())
    records = read_run(path)
    assert [(r["case"], r["attempt"]) for r in records] == [("harbor-hindi", 1), ("harbor-hindi", 2)]
    for r in records:
        assert r["skill"] == "off" and r["error"] is None
        assert r["spec"] and r["spec"]["headline"]
        assert isinstance(r["tools"], list) and r["steps"] == len(r["tools"])
        assert r["seconds"] >= 0


def test_skill_off_is_not_offered(settings):
    """With the skill off, the translation skill is left out of the agent's settings for that run"""
    from dataclasses import replace

    from launchkit.agents import main_agent

    seen = []
    real = main_agent.load_skills
    main_agent.load_skills = lambda: {**real(), TRANSLATION_SKILL: real()[next(iter(real()))]}
    original_catalogue = main_agent.Catalogue

    def spy(entries, skills, trace, approve):
        seen.append(set(skills))
        return original_catalogue(entries, skills, trace, approve)

    main_agent.Catalogue = spy
    try:
        harbor = pick(load_cases()[1], "harbor-hindi")
        run_cases(harbor, times=1, skill="off", name="off", settings=settings, model=GoodModel())
        run_cases(harbor, times=1, skill="on", name="on", settings=replace(settings, skills_off=()), model=GoodModel())
    finally:
        main_agent.load_skills = real
        main_agent.Catalogue = original_catalogue
    assert TRANSLATION_SKILL not in seen[0]
    assert TRANSLATION_SKILL in seen[1]


def record(case, attempt, text, error=None):
    return {"case": case, "attempt": attempt, "spec": {"headline": text, "subheadline": "", "body": ""}, "reply": "", "error": error, "skills": [], "tools": [], "steps": 0, "seconds": 1.0, "cost_usd": 0.001}


def test_score_counts_per_language_and_brand(monkeypatch):
    """The score counts each check for the run, per language and per brand; a failed try fails every check"""
    monkeypatch.setattr(scorers, "CHECKS", [lambda case, answer: "Flask Trail 750" in answer.text])
    scorers.CHECKS[0].__name__ = "names_kept"
    records = [record("harbor-hindi", 1, "Flask Trail 750"), record("harbor-hindi", 2, "फ्लास्क ट्रेल 750"), record("harbor-spanish", 1, "x", error="boom")]
    summary = summarize(score_run(records, cases_by_id()))
    slices = summary["names_kept"]["slices"]
    assert slices["all"] == (1, 3)
    assert slices["language: Hindi"] == (1, 2)
    assert slices["brand: harbor"] == (1, 3)
    assert run_facts(records)["failed"] == 1


def test_unwritten_check_shows_as_not_written():
    """A check that is not written yet shows as not written, never as a fail"""
    rows = score_run([record("harbor-hindi", 1, "Flask Trail 750")], cases_by_id())
    for check in scorers.CHECKS:
        try:
            check(cases_by_id()["harbor-hindi"], Answer.from_record(record("harbor-hindi", 1, "Flask Trail 750")))
        except NotImplementedError:
            assert rows[0]["results"][check.__name__] is None


def test_judge_answers_join_the_score(settings):
    """The judge's yes/no answers are saved, join the score as judge checks, and are compared with labels"""
    questions = [{"id": "same_meaning", "question": "Does it say the same?", "pass_when": "yes"}]
    records = [record("harbor-hindi", 1, "a"), record("harbor-hindi", 2, "b")]
    answers = iter(['{"answer": "yes", "reason": "same"}', '{"answer": "no", "reason": "lost a line"}'])
    path = judge_run("check", records, cases_by_id(), questions, lambda prompt: next(answers), settings=settings)
    judged = read_run(path)
    assert [r["answer"] for r in judged] == ["yes", "no"]
    summary = summarize(score_run(records, cases_by_id(), judged))
    assert summary["judge:same_meaning"]["slices"]["all"] == (1, 2)
    labels = {"harbor-hindi#1": {"same_meaning": "yes"}, "harbor-hindi#2": {"same_meaning": "yes"}}
    assert agreement(judged, labels) == {"same_meaning": (1, 2)}
    assert parse("not json")[0] == "unclear"


def test_compare_marks_noise(monkeypatch):
    """The compare shows each check's change, and calls a change inside the spread between attempts noise"""
    monkeypatch.setattr(scorers, "CHECKS", [lambda case, answer: answer.text == "ok"])
    scorers.CHECKS[0].__name__ = "names_kept"
    a = [record("harbor-hindi", 1, "ok"), record("harbor-hindi", 2, "no"), record("ember-hindi", 1, "ok"), record("ember-hindi", 2, "ok")]
    b = [record("harbor-hindi", 1, "ok"), record("harbor-hindi", 2, "ok"), record("ember-hindi", 1, "ok"), record("ember-hindi", 2, "ok")]
    rows = compare(summarize(score_run(a, cases_by_id())), summarize(score_run(b, cases_by_id())))
    overall = next(r for r in rows if r["check"] == "names_kept" and r["slice"] == "all")
    assert overall["a"].startswith("3/4") and overall["b"].startswith("4/4")
    assert overall["change"] == "+25 pts" and overall["note"] == "within noise"


def test_room_checks_written():
    """The code checks are written (step 6): names_kept and numbers_kept pass the English poster and fail a broken one"""
    case = cases_by_id()["harbor-hindi"]
    good = Answer.from_record({"spec": {"headline": case.poster.headline, "subheadline": case.poster.subheadline, "body": case.poster.body}})
    broken = Answer.from_record({"spec": {"headline": "फ्लास्क ट्रेल", "subheadline": "", "body": ""}})
    assert scorers.names_kept(case, good) and not scorers.names_kept(case, broken)
    assert scorers.numbers_kept(case, good) and not scorers.numbers_kept(case, broken)
