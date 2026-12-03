"""Scores a run, and compares two runs.

    uv run launchkit eval score no-skill
    uv run launchkit eval compare no-skill skill

The ready-made checks (given_checks.py) come first, then the room's code checks (scorers.py).
A score counts, for every check, the tries that passed: for the whole run, per language and per brand. The spread is
the lowest and the highest pass rate across the attempts (attempt 1, 2, 3): the same cases, run again, move by about
that much with no change at all. A difference between two runs smaller than the spread is noise.

The judge's answers join the score when `launchkit eval judge <run>` has run, as checks named judge:<question id>.

The gate (step 11) is not built yet: evals/gate.yaml holds the limits, and compare does not read it.
"""

from collections import defaultdict

from launchkit.evals import scorers
from launchkit.evals.given_checks import GIVEN
from launchkit.evals.cases import Answer, Case
from launchkit.evals.runner import TRANSLATION_SKILL

NOT_WRITTEN = None


def score_run(records: list[dict], cases: dict[str, Case], judged: list[dict] | None = None) -> list[dict]:
    """One row per try: its case, brand, language, attempt, and a result per check (True, False, or None: not written)."""
    judge_by_try = defaultdict(dict)
    for row in judged or []:
        judge_by_try[(row["case"], row["attempt"])][f"judge:{row['question']}"] = row["passed"]
    rows = []
    for record in records:
        case = cases.get(record["case"])
        if case is None or record.get("turn1_error"):  # no English poster: nothing was translated, so nothing to score
            continue
        answer = Answer.from_record(record)
        results = {}
        for check in GIVEN:
            result = check(case, answer, record)
            if result is not None:  # None: the check does not apply to this case, e.g. a correct refusal
                results[check.__name__] = bool(result)
        for check in scorers.CHECKS:
            try:
                results[check.__name__] = False if answer.failed else bool(check(case, answer))
            except NotImplementedError:
                results[check.__name__] = NOT_WRITTEN
        results.update(judge_by_try.get((record["case"], record["attempt"]), {}))
        rows.append({"case": case.id, "brand": case.brand, "language": case.language, "attempt": record["attempt"], "results": results})
    return rows


def summarize(rows: list[dict]) -> dict[str, dict]:
    """Per check: passed and total for the run, per language and per brand, and the spread across attempts."""
    out: dict[str, dict] = {}
    checks = list(dict.fromkeys(name for row in rows for name in row["results"]))
    for name in checks:
        counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        per_attempt: dict[int, list[int]] = defaultdict(lambda: [0, 0])
        written = False
        for row in rows:
            result = row["results"].get(name)
            if result is NOT_WRITTEN:
                continue
            written = True
            for key in ("all", f"language: {row['language']}", f"brand: {row['brand']}"):
                counts[key][0] += int(result)
                counts[key][1] += 1
            per_attempt[row["attempt"]][0] += int(result)
            per_attempt[row["attempt"]][1] += 1
        rates = [p / n for p, n in per_attempt.values() if n]
        out[name] = {
            "written": written,
            "slices": {k: tuple(v) for k, v in counts.items()},
            "spread": (min(rates), max(rates)) if len(rates) > 1 else None,
        }
    return out


def run_facts(records: list[dict]) -> dict:
    """What a score alone does not show: failed tries, time and cost of turn 2, steps, repairs, and how often the
    translation skill was picked."""
    n = len(records) or 1
    costs = [r.get("chat_cost_usd", r.get("cost_usd")) for r in records]
    costs = [c for c in costs if c is not None]
    seconds = [r.get("seconds", 0) for r in records]
    return {
        "tries": len(records),
        "turn1_failed": sum(1 for r in records if r.get("turn1_error")),
        "failed": sum(1 for r in records if not r.get("turn1_error") and Answer.from_record(r).failed),
        "seconds": sum(seconds) / n,
        "longest": max(seconds, default=0),
        "cost_usd": sum(costs) if costs else None,
        "steps": sum(r.get("steps", 0) for r in records) / n,
        "repaired": sum(1 for r in records if r.get("checks")),
        "skill_used": sum(1 for r in records if TRANSLATION_SKILL in (r.get("skills") or [])),
    }


def pct(passed: int, total: int) -> str:
    return f"{passed}/{total} ({100 * passed / total:.0f}%)" if total else "-"


def compare(a: dict[str, dict], b: dict[str, dict]) -> list[dict]:
    """Each check and slice in either run: A, B, the change in pass rate, and whether it is inside the noise."""
    rows = []
    for name in dict.fromkeys([*a, *b]):
        sa, sb = a.get(name, {}), b.get(name, {})
        if not (sa.get("written") or sb.get("written")):
            rows.append({"check": name, "slice": "all", "a": "not written", "b": "not written", "change": "", "note": ""})
            continue
        slices = list(dict.fromkeys([*sa.get("slices", {}), *sb.get("slices", {})]))
        noise = max((s[1] - s[0] for s in (sa.get("spread"), sb.get("spread")) if s), default=None)
        for key in slices:
            pa, na = sa.get("slices", {}).get(key, (0, 0))
            pb, nb = sb.get("slices", {}).get(key, (0, 0))
            change = (pb / nb if nb else 0) - (pa / na if na else 0)
            if not (na and nb):
                note = ""
            elif change == 0:
                note = "same"
            elif noise is None:
                note = "1 try each: cannot tell noise"
            else:
                note = "within noise" if abs(change) <= noise else "changed"
            rows.append({"check": name, "slice": key, "a": pct(pa, na), "b": pct(pb, nb), "change": f"{100 * change:+.0f} pts" if na and nb else "", "note": note})
    return rows


def gate(a: dict[str, dict], b: dict[str, dict], limits: dict) -> list[str]:
    """Step 10: every limit in evals/gate.yaml that run B breaks. Empty list: B may ship.
    A limit is "no_drop" (B's pass rate may not fall below A's) or a number (B's pass rate must reach it)."""
    broken = []
    for check, limit in limits.items():
        pb, nb = b.get(check, {}).get("slices", {}).get("all", (0, 0))
        if not nb:
            broken.append(f"{check}: no results in the new run")
            continue
        rate_b = pb / nb
        if limit == "no_drop":
            pa, na = a.get(check, {}).get("slices", {}).get("all", (0, 0))
            if na and rate_b < pa / na:
                broken.append(f"{check}: fell from {pct(pa, na)} to {pct(pb, nb)}")
        elif rate_b < float(limit):
            broken.append(f"{check}: {pct(pb, nb)}, below the limit of {float(limit):.0%}")
    return broken
