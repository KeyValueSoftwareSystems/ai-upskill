"""Session 7: a basic eval system in plain code, with no framework.

    cases.py    the test list, from evals/cases.yaml
    runner.py   runs every case k times, with the translation skill off or on, and saves each answer
    scorers.py  the code checks (the room writes them)
    judge.py    the yes/no questions a model answers, and how often it agrees with the room's labels
    compare.py  scores a run, compares two runs, and holds the gate
"""
