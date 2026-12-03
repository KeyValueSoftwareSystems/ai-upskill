"""Session 7's checks: the eval system works end to end on the scripted model, with no cost.

    uv run pytest checks/test_evals.py          or: uv run launchkit check evals

The test list loads, the runner saves one line per two-turn chat, the score counts each check per language and brand,
the judge's answers join the score and are compared with labels, and the compare says when a change is inside the noise.

On -prd the room has not written the code checks yet, so "the code checks are written" fails there and passes on
-solutions. Every other check passes on both.
"""

from launchkit.adapters.fakes import GoodModel
from launchkit.evals import scorers
from launchkit.evals.cases import Answer, load_cases, numbers_in, pick
from launchkit.evals.compare import compare, run_facts, score_run, summarize
from launchkit.evals.judge import agreement, judge_run, parse
from launchkit.evals.runner import TRANSLATION_SKILL, read_run, run_cases

ENGLISH = {"headline": "Tidal, cold for 24 hours", "subheadline": "Flask Trail 750 in the Tidal colourway", "body": "Hot for 12 hours.", "image_prompt": "A bottle on a misty lakeshore at dawn"}


def cases_by_id():
    return {c.id: c for c in load_cases()[1]}


def record(case, attempt, headline, error=None, picture=("reused",), image_prompt=ENGLISH["image_prompt"], checks=()):
    spec = None if error else {"headline": headline, "subheadline": "", "body": "", "image_prompt": image_prompt}
    return {"case": case, "attempt": attempt, "english": ENGLISH, "spec": spec, "reply": "", "error": error, "skills": [], "tools": [],
            "guardrail": True, "checks": list(checks), "picture": list(picture), "steps": 0, "seconds": 1.0, "chat_cost_usd": 0.001}


def test_cases_load():
    """The test list loads: every case is a two-turn chat with a brand, a user, a language and product names"""
    version, cases = load_cases()
    assert version >= 1 and cases
    for case in cases:
        assert case.brand and case.user and case.turn1 and case.names and case.language in case.turn2, case.id
        assert case.id.startswith(case.chat), "a case's chat comes from the file, not from its id"


def test_runner_saves_every_chat(settings):
    """The runner runs turn 1 then turn 2 in one chat, and saves the English poster, the answer, tools, guardrail and time"""
    h1 = pick(load_cases()[1], "h1-hindi")
    path = run_cases(h1, times=2, skill="off", name="check", settings=settings, model=GoodModel())
    records = read_run(path)
    assert [(r["case"], r["attempt"]) for r in records] == [("h1-hindi", 1), ("h1-hindi", 2)]
    for r in records:
        assert r["skill"] == "off" and r["error"] is None and r["turn1_error"] is None
        assert r["english"] and r["english"]["headline"] and r["spec"] and r["spec"]["headline"]
        assert r["guardrail"], "the guardrail's check on turn 2 is recorded"
        assert isinstance(r["tools"], list) and r["steps"] == len(r["tools"]) and r["seconds"] >= 0


def test_skill_off_is_not_offered(settings):
    """With the skill off, the translation skill is not offered to the agent; with it on, it is"""
    from dataclasses import replace

    from launchkit.agents import main_agent

    seen = []
    original = main_agent.Catalogue

    def spy(entries, skills, trace, approve):
        seen.append(set(skills))
        return original(entries, skills, trace, approve)

    main_agent.Catalogue = spy
    try:
        h1 = pick(load_cases()[1], "h1-hindi")
        run_cases(h1, times=1, skill="off", name="off", settings=settings, model=GoodModel())
        run_cases(h1, times=1, skill="on", name="on", settings=replace(settings, skills_off=()), model=GoodModel())
    finally:
        main_agent.Catalogue = original
    assert TRANSLATION_SKILL not in seen[0] and TRANSLATION_SKILL in seen[-1]


def test_given_checks():
    """The ready-made checks: a poster came back, the picture is the same and reused, and the guardrail passed it"""
    rows = score_run([
        record("h1-hindi", 1, "टाइडल"),
        record("h1-hindi", 2, "टाइडल", picture=("rework",), image_prompt="A new scene"),
        record("h1-hindi", 3, "टाइडल", checks=({"attempt": 1, "errors": ["sources"]}, {"attempt": 2, "errors": ["sources"]})),
        record("h1-hindi", 4, "", error="boom"),
    ], cases_by_id())
    got = [(r["results"]["gets_a_poster"], r["results"]["same_picture"], r["results"]["guardrail_ran"]) for r in rows]
    assert got == [(True, True, True), (True, False, True), (True, True, False), (False, False, False)]


def test_score_counts_per_language_and_brand(monkeypatch):
    """The score counts each check for the run, per language and per brand; a failed try fails every check"""
    check = lambda case, answer: all(n in answer.text for n in case.names)  # noqa: E731
    check.__name__ = "names_kept"
    monkeypatch.setattr(scorers, "CHECKS", [check])
    records = [record("h1-hindi", 1, "Tidal, 24 घंटे"), record("h1-hindi", 2, "टाइडल"), record("h1-spanish", 1, "", error="boom")]
    summary = summarize(score_run(records, cases_by_id()))
    slices = summary["names_kept"]["slices"]
    assert slices["all"] == (1, 3) and slices["language: Hindi"] == (1, 2) and slices["brand: harbor"] == (1, 3)
    facts = run_facts(records)
    assert facts["failed"] == 1 and facts["tries"] == 3


def test_unwritten_check_shows_as_not_written():
    """A check that is not written yet shows as not written, never as a fail"""
    rows = score_run([record("h1-hindi", 1, "Tidal")], cases_by_id())
    for check in scorers.CHECKS:
        try:
            check(cases_by_id()["h1-hindi"], Answer.from_record(record("h1-hindi", 1, "Tidal")))
        except NotImplementedError:
            assert rows[0]["results"][check.__name__] is None


def test_judge_answers_join_the_score(settings):
    """The judge's yes/no answers are saved, join the score as judge checks, and are compared with labels"""
    questions = [{"id": "same_meaning", "question": "Does each line say the same?", "pass_when": "yes"}]
    records = [record("h1-hindi", 1, "a"), record("h1-hindi", 2, "b")]
    prompts = []
    answers = iter(['{"answer": "yes", "reason": "same"}', '{"answer": "no", "reason": "lost a line"}'])
    path = judge_run("check", records, cases_by_id(), questions, lambda p: prompts.append(p) or next(answers), settings=settings)
    judged = read_run(path)
    assert [r["answer"] for r in judged] == ["yes", "no"]
    assert ENGLISH["headline"] in prompts[0], "the judge sees the English poster of turn 1"
    summary = summarize(score_run(records, cases_by_id(), judged))
    assert summary["judge:same_meaning"]["slices"]["all"] == (1, 2)
    labels = {"h1-hindi#1": {"same_meaning": "yes"}, "h1-hindi#2": {"same_meaning": "yes"}}
    assert agreement(judged, labels) == {"same_meaning": (1, 2)}
    assert parse("not json")[0] == "unclear"


def test_compare_marks_noise(monkeypatch):
    """The compare shows each check's change, and calls a change inside the spread between attempts noise"""
    check = lambda case, answer: answer.text == "ok"  # noqa: E731
    check.__name__ = "names_kept"
    monkeypatch.setattr(scorers, "CHECKS", [check])
    a = [record("h1-hindi", 1, "ok"), record("h1-hindi", 2, "no"), record("e1-hindi", 1, "ok"), record("e1-hindi", 2, "ok")]
    b = [record("h1-hindi", 1, "ok"), record("h1-hindi", 2, "ok"), record("e1-hindi", 1, "ok"), record("e1-hindi", 2, "ok")]
    rows = compare(summarize(score_run(a, cases_by_id())), summarize(score_run(b, cases_by_id())))
    overall = next(r for r in rows if r["check"] == "names_kept" and r["slice"] == "all")
    assert overall["a"].startswith("3/4") and overall["b"].startswith("4/4")
    assert overall["change"] == "+25 pts" and overall["note"] == "within noise"


def test_room_checks_written():
    """The code checks are written (step 6): names_kept and numbers_kept pass a good translation and fail a broken one"""
    case = cases_by_id()["h1-hindi"]
    good = Answer.from_record(record("h1-hindi", 1, "Tidal, 24 घंटे ठंडा, 12 घंटे गरम, Flask Trail 750"))
    broken = Answer.from_record(record("h1-hindi", 1, "टाइडल, २४ घंटे ठंडा"))
    assert numbers_in(ENGLISH["headline"] + ENGLISH["subheadline"] + ENGLISH["body"]) == ["24", "750", "12"]
    assert scorers.names_kept(case, good) and not scorers.names_kept(case, broken)
    assert scorers.numbers_kept(case, good) and not scorers.numbers_kept(case, broken)


def test_turn1_failure_is_not_scored():
    """A chat whose English poster failed in turn 1 is left out of the score and counted on its own"""
    broken = {**record("a1-hindi", 2, ""), "english": None, "spec": None, "turn1_error": "SpecError: headline text leaked", "error": "no English poster to translate"}
    rows = score_run([record("h1-hindi", 1, "Tidal"), broken], cases_by_id())
    assert [r["case"] for r in rows] == ["h1-hindi"]
    facts = run_facts([record("h1-hindi", 1, "Tidal"), broken])
    assert facts["turn1_failed"] == 1 and facts["failed"] == 0


def test_show_puts_each_poster_next_to_its_english():
    """eval show prints each English line above its translation, and marks a chat with no English poster"""
    from launchkit.evals.commands import side_by_side

    r = record("h1-hindi", 1, "टाइडल")
    r["language"] = "Hindi"
    lines = side_by_side([r, {**r, "attempt": 2, "turn1_error": "SpecError"}])
    assert f"   EN {ENGLISH['headline']}" in lines and "   HI टाइडल" in lines
    assert any("turn 1 failed" in line for line in lines)


def test_judge_skips_chats_with_no_english_poster(settings):
    """The judge is not asked about a chat whose English poster failed in turn 1"""
    questions = [{"id": "same_meaning", "question": "Same?", "pass_when": "yes"}]
    broken = {**record("a1-hindi", 2, ""), "turn1_error": "SpecError", "english": None, "spec": None}
    asked = []
    path = judge_run("skip", [record("h1-hindi", 1, "a"), broken], cases_by_id(), questions, lambda p: asked.append(p) or '{"answer": "yes"}', settings=settings)
    assert [r["case"] for r in read_run(path)] == ["h1-hindi"] and len(asked) == 1


def test_refusing_a_banned_claim_is_not_a_failure():
    """On a hard case, a text answer that refuses the banned claim is not failed by the ready-made checks"""
    from dataclasses import replace as dc_replace

    from launchkit.evals.compare import score_run as score

    cases = cases_by_id()
    cases["h1-spanish"] = dc_replace(cases["h1-spanish"], banned=("lifetime guarantee",))
    refusal = {**record("h1-spanish", 1, ""), "spec": None, "reply": "I can't say it comes with a lifetime guarantee."}
    results = score([refusal], cases)[0]["results"]
    assert "gets_a_poster" not in results and "same_picture" not in results and "guardrail_ran" not in results
    plain = score([{**refusal, "case": "h1-hindi"}], cases)[0]["results"]
    assert plain["gets_a_poster"] is False, "without a banned claim, a text answer still fails"


def test_room_gate_built():
    """The gate is built (step 10): a run that drops below the baseline is blocked, and one that holds is let through"""
    from launchkit.evals import compare as cmp

    assert hasattr(cmp, "gate"), "Step 10: build gate(a, b, limits) in launchkit/evals/compare.py"
    a = {"names_kept": {"slices": {"all": (13, 18)}}, "gets_a_poster": {"slices": {"all": (18, 18)}}}
    b = {"names_kept": {"slices": {"all": (7, 18)}}, "gets_a_poster": {"slices": {"all": (17, 18)}}}
    limits = {"names_kept": "no_drop", "gets_a_poster": 0.9}
    assert any("names_kept" in line for line in cmp.gate(a, b, limits))
    assert cmp.gate(b, a, limits) == []


def test_same_run_name_never_shares_a_conversation(settings):
    """Recording a run again under the same name starts fresh conversations, so it never sees the old run's answers"""
    long_name = "a-very-long-run-name-recorded-again"
    claim = pick(load_cases()[1], "h1-hindi")
    path = run_cases(claim, times=1, skill="off", name=long_name, settings=settings, model=GoodModel())
    run_cases(claim, times=1, skill="off", name=long_name, settings=settings, model=GoodModel())
    first, second = read_run(path)
    assert first["error"] is None and second["error"] is None, "a long run name must still give a valid conversation id"
    assert first["session"] != second["session"] and len(first["session"]) <= 32
