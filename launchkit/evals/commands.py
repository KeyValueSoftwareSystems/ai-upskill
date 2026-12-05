"""`launchkit eval ...`: the Session 7 commands. run makes a run; judge, score and compare read one."""

from dataclasses import replace

import yaml
from rich.console import Console
from rich.table import Table

from launchkit.evals.cases import load_cases, pick
from launchkit.evals.compare import compare, gate, pct, run_facts, score_run, summarize
from launchkit.evals.judge import LABELS_FILE, agreement, find_judge, judge_run, load_labels, load_questions, model_asker
from launchkit.evals.runner import find_run, read_run, run_cases
from launchkit.settings import ROOT, settings

GATE_FILE = ROOT / "evals" / "gate.yaml"

console = Console(soft_wrap=True)


def _find(name: str):
    """find_run, and say which file it read: your own run in data/evals/ wins over a recorded run of the same name."""
    path = find_run(name)
    shown = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
    console.print(f"[dim]reading {shown}[/dim]", highlight=False)
    return path


def add_eval_parser(sub):
    ev = sub.add_parser("eval", help="Session 7: run the test list, judge it, score it, compare two runs")
    actions = ev.add_subparsers(dest="action", required=True)

    run = actions.add_parser("run", help="run the test list through the main agent and save every answer")
    run.add_argument("--skill", choices=["off", "on", "v2", "shorter"], default="off", help="the translation skill off, on (version 3), v2 (an earlier version), or shorter (version 3 plus the shorter-line rule of step 7, the bad change of step 8)")
    run.add_argument("--times", type=int, default=3, help="how many times to run each case")
    run.add_argument("--cases", help="only these cases: an id, a brand or a language, e.g. hindi")
    run.add_argument("--name", help="the run's name; default: the date and time")
    run.add_argument("--model", help="override LAUNCHKIT_MODEL, e.g. fake:good")

    judge = actions.add_parser("judge", help="ask the judge's questions about every try in a run")
    judge.add_argument("run", help="a run name, e.g. no-skill, or a path to a run file")
    judge.add_argument("--cases", help="only these cases: an id, a brand or a language")

    show = actions.add_parser("show", help="print each translated poster next to its English poster, to read and take notes")
    show.add_argument("run")
    show.add_argument("--cases", help="only these cases: an id, a brand or a language")

    score = actions.add_parser("score", help="score one run: every check, per language and per brand")
    score.add_argument("run")

    cmp_ = actions.add_parser("compare", help="compare two runs: A is the baseline, B is the change")
    cmp_.add_argument("a")
    cmp_.add_argument("b")

    ev.set_defaults(func=cmd_eval)


def cmd_eval(args):
    return {"run": eval_run, "judge": eval_judge, "show": eval_show, "score": eval_score, "compare": eval_compare}[args.action](args)


def eval_run(args):
    current = replace(settings, model=args.model) if args.model else settings
    _, cases = load_cases()
    chosen = pick(cases, args.cases)
    console.print(f"[bold]{len(chosen)} cases x {args.times}[/bold], translation skill {args.skill}, model {current.model}")

    def show(r):
        mark = "FAILED" if r.error else "poster" if r.spec else "text only"
        head = (r.spec or {}).get("headline", r.reply[:60])
        console.print(f"  {r.case:<12} #{r.attempt}  {mark:<10} {r.seconds:>5.1f} s  skills: {', '.join(r.skills) or '-'}  {head}", highlight=False, markup=False)

    path = run_cases(chosen, times=args.times, skill=args.skill, name=args.name, settings=current, on_record=show)
    console.print(f"\nsaved to {path}\nnext: uv run launchkit eval score {path.stem}")
    return 0


def _cases():
    return {c.id: c for c in load_cases()[1]}


def eval_judge(args):
    questions = load_questions()
    if not questions:
        console.print("[yellow]evals/judge_questions.yaml has no questions yet.[/yellow] Write the yes/no questions first (step 4).")
        return 1
    path = _find(args.run)
    records = read_run(path)
    if args.cases:
        keep = {c.id for c in pick(list(_cases().values()), args.cases)}
        records = [r for r in records if r["case"] in keep]
    console.print(f"[bold]judging {len(records)} tries x {len(questions)} questions[/bold] from {path.name}")
    out = judge_run(path.stem, records, _cases(), questions, model_asker(), on_answer=lambda row: console.print(
        f"  {row['case']:<16} #{row['attempt']}  {row['question']:<22} {row['answer']:<9} {row['reason'][:70]}", highlight=False, markup=False))
    labelled_run, labels = load_labels()
    if labels and labelled_run == path.stem:
        judged = read_run(out)
        console.print("\n[bold]judge against your labels[/bold]")
        for q, (same, total) in agreement(judged, labels).items():
            console.print(f"  {q:<22} agrees on {same} of {total}")
    elif labels:
        console.print(f"\nyour labels are for the run {labelled_run!r}, not {path.stem!r}: no agreement shown")
    else:
        console.print(f"\nno labels yet in {LABELS_FILE.name}: label some tries by hand to check the judge (step 5)")
    return 0


LANGUAGE_CODES = {"Hindi": "HI", "Spanish": "ES"}


def side_by_side(records: list[dict]) -> list[str]:
    """Each chat's English poster (EN) above its translation (XX), line by line, and what happened to the picture."""
    out = []
    for r in records:
        if r.get("turn1_error"):
            out.append(f"== {r['case']} #{r['attempt']}   no English poster (turn 1 failed): not scored\n")
            continue
        english, answer = r.get("english") or {}, r.get("spec") or {}
        same = answer.get("image_prompt", "") == english.get("image_prompt", "")
        out.append(f"== {r['case']} #{r['attempt']}   picture: {', '.join(r.get('picture') or []) or '-'}   picture text same: {'yes' if same else 'no'}")
        if not answer:
            out.append(f"   text only: {r.get('reply') or r.get('error')}")
        for key in ("headline", "subheadline", "body"):
            out.append(f"   EN {english.get(key, '')}")
            if answer:
                out.append(f"   {LANGUAGE_CODES.get(r['language'], r['language'][:2].upper())} {answer.get(key, '')}")
        if r.get("words"):
            boxes = ", ".join(f"{b['box']} {'fits' if b['fits'] else 'SPILLS'}" for b in r["words"])
            out.append(f"   words on the picture: {boxes}   {r.get('poster_file') or ''}")
        out.append("")
    return out


def eval_show(args):
    records = read_run(_find(args.run))
    if args.cases:
        keep = {c.id for c in pick(list(_cases().values()), args.cases)}
        records = [r for r in records if r["case"] in keep]
    for line in side_by_side(records):
        console.print(line, highlight=False, markup=False)
    return 0


def _summary(name: str, keep: set[str] | None = None):
    """A run's score. keep: only these case ids, so two runs are scored on the same cases."""
    path = _find(name)
    records = read_run(path)
    judged_path = find_judge(path.stem)
    judged = read_run(judged_path) if judged_path else []
    if keep is not None:
        records = [r for r in records if r["case"] in keep]
        judged = [r for r in judged if r["case"] in keep]
    return path, records, summarize(score_run(records, _cases(), judged))


def _facts_line(records) -> str:
    f = run_facts(records)
    cost = f"${f['cost_usd']:.3f}" if f["cost_usd"] is not None else "cost unknown"
    return (f"{f['tries']} chats, {f['turn1_failed']} with no English poster (not scored), {f['failed']} failed in turn 2, turn 2 took {f['seconds']:.0f} s on average ({f['longest']:.0f} s longest), "
            f"{cost} in all, {f['steps']:.1f} tool calls, {f['repaired']} needed a repair, translation skill picked in {f['skill_used']}")


def eval_score(args):
    path, records, summary = _summary(args.run)
    console.print(f"[bold]{path.stem}[/bold]  {_facts_line(records)}\n", highlight=False)
    table = Table("check", "slice", "passed", "spread across attempts")
    for name, s in summary.items():
        if not s["written"]:
            table.add_row(name, "", "[yellow]not written[/yellow]", "")
            continue
        spread = f"{100 * s['spread'][0]:.0f}% to {100 * s['spread'][1]:.0f}%" if s["spread"] else "-"
        for i, (key, (p, n)) in enumerate(s["slices"].items()):
            table.add_row(name if i == 0 else "", key, pct(p, n), spread if i == 0 else "")
    console.print(table)
    return 0


def eval_compare(args):
    cases_a = {r["case"] for r in read_run(find_run(args.a))}
    cases_b = {r["case"] for r in read_run(find_run(args.b))}
    shared = cases_a & cases_b
    if not shared:
        console.print(f"[red]{args.a} and {args.b} have no case in common[/red]: nothing to compare.")
        return 1
    path_a, rec_a, a = _summary(args.a, shared)
    path_b, rec_b, b = _summary(args.b, shared)
    if shared != cases_a | cases_b:
        left_out = ", ".join(sorted((cases_a | cases_b) - shared))
        console.print(f"compared on the {len(shared)} cases both runs have. Left out: {left_out}", highlight=False)
    console.print(f"[bold]A[/bold] {path_a.stem}: {_facts_line(rec_a)}", highlight=False)
    console.print(f"[bold]B[/bold] {path_b.stem}: {_facts_line(rec_b)}\n", highlight=False)
    table = Table("check", "slice", f"A {path_a.stem}", f"B {path_b.stem}", "change", "")
    last = None
    for row in compare(a, b):
        table.add_row(row["check"] if row["check"] != last else "", row["slice"], row["a"], row["b"], row["change"], row["note"])
        last = row["check"]
    console.print(table)
    limits = (yaml.safe_load(GATE_FILE.read_text(encoding="utf-8")) or {}) if GATE_FILE.exists() else {}
    if not limits.get("limits"):
        return 0
    broken = gate(a, b, limits["limits"])
    if broken:
        console.print(f"\n[red]GATE FAILED[/red]: B may not ship. Only {limits.get('owner') or 'the owner'} may overrule this.")
        for line in broken:
            console.print(f"  {line}", highlight=False)
        return 1
    console.print("\n[green]GATE PASSED[/green]: B holds every limit in evals/gate.yaml.")
    return 0
