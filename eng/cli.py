"""Command line for the scripts the skills call. Output is JSON or one-liners,
because the reader is usually an agent with a reading budget of its own."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from . import budget, confidential, gates, init, install, journal, learning, records, research, retro, todo, track, verify, visual
from .settings import REPO, NotConfigured, load


def _day(text: str | None) -> date:
    return date.fromisoformat(text) if text else date.today()


def _out(value) -> None:
    print(json.dumps(value, indent=1, ensure_ascii=False, default=str))


def status(settings, args) -> int:
    """Two or three lines every skill reads first."""
    modes = " · ".join(f"{name} {'on' if on else 'OFF'}" for name, on in learning.modes(settings).items())
    print(f"learning: {modes}")
    try:
        warning = journal.warning(journal.health(settings))
        if warning:
            print(warning)
        due = len(learning.due_cards(settings)) if settings.config["learning"]["spaced_review"] else 0
        if due:
            print(f"review: {due} card(s) due")
    except (NotConfigured, OSError) as error:
        print(f"not fully configured: {error}")
    return 0


def where(settings, args) -> int:
    """Where notes go. Skills ask instead of carrying a path."""
    home = settings.home
    _out({"vault": str(settings.vault), "home": str(home), "templates": str(REPO / "templates"),
          **{name.lower(): str(home / name) for name in ("Maps", "Briefs", "Retros", "Adapters", "Visuals")},
          "proposals": str(home / "Proposals.md")})
    return 0


def metrics_cmd(settings, args) -> int:
    first, last = _day(args.first), _day(args.last)
    summary, _, _ = retro.measure(settings, first, last)
    result = {"window": {"first": first.isoformat(), "last": last.isoformat()}, "summary": summary}
    if args.save_baseline:
        path = settings.home / "Metrics" / "baseline.json"
        if path.exists() and not args.force:
            print("a baseline already exists; it is the fixed point of comparison (use --force to replace it)")
            return 1
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, indent=1) + "\n")
    _out(result)
    return 0


def journal_cmd(settings, args) -> int:
    try:
        if args.action == "collect":
            _out(journal.collect(settings, _day(args.day)))
            return 0
        if args.action == "write":
            _out(journal.write(settings, _day(args.day), Path(args.body).read_text()))
            return 0
        if args.action == "stamp":
            _out(journal.stamp(settings, _day(args.day), args.sources or []))
            return 0
        if args.action == "exchange":
            _out(journal.exchange(settings, args.link or ""))
            return 0
    except journal.Refused as error:
        print(error)
        return 1
    else:
        report = journal.health(settings)
        _out(report)
        return 1 if report["missed"] else 0


def health_tick(settings, args) -> int:
    """For a scheduler: silent when all is well, one line that wakes an agent when not."""
    warning = journal.warning(journal.health(settings))
    print(warning if warning else json.dumps({"wakeAgent": False}))
    return 0


def retro_cmd(settings, args) -> int:
    _out(retro.pack(settings, _day(args.end) if args.end else date.today() - timedelta(days=1)))
    return 0


def research_cmd(settings, args) -> int:
    if args.action == "fetch":
        _out(research.fetch(settings, args.friction))
    elif args.action == "rank":
        data = json.load(open(args.input) if args.input else sys.stdin)
        candidates = data["candidates"] if isinstance(data, dict) else data
        if args.wide:   # step one: a wide list of one-liners, for the agent to judge fit
            for item in research.rank(settings, candidates, limit=3 * settings.config["research"]["logged_per_run"]):
                print(f"{item['source']} {item['score']:>8} [{item['friction']}] {item['title'][:90]} | {item['url']}")
            return 0
        ranked = research.rank(settings, candidates, fit=args.fit)
        if args.log:
            research.log_run(settings, ranked, args.shown or [], considered=len({c["url"] for c in candidates}))
            (settings.home / "Research").mkdir(parents=True, exist_ok=True)
            (settings.home / "Research" / "Seen.md").write_text(research.seen_note(settings))
        _out(ranked)
    elif args.action == "react":
        _out(research.react(settings, args.url, args.reaction))
        (settings.home / "Research" / "Seen.md").write_text(research.seen_note(settings))
    return 0


def gates_cmd(settings, args) -> int:
    if args.write:
        (settings.home / "Gates.md").write_text(gates.note(settings))
    _out(gates.evaluate(settings))
    return 0


def verify_cmd(settings, args) -> int:
    if args.action == "challenge":
        print(verify.challenge(Path(args.brief).read_text(), args.repo or ""))
    elif args.action == "prompt":
        change = ""
        if args.phase == "after":
            change = Path(args.diff).read_text() if args.diff else verify.diff(Path(args.repo), args.base)
        print(verify.prompt(Path(args.brief).read_text(), args.phase, change, args.repo or ""))
    elif args.action == "record":
        _out(gates.record_verdict(settings, args.task, args.tier, args.verdict, args.note or ""))
    else:
        _out(gates.record_sent_back(settings, args.task, args.check_gap, args.note or ""))
    return 0


def learn_cmd(settings, args) -> int:
    if args.action == "skip":
        _out(learning.skip(settings, args.mode, args.why or ""))
    elif args.action == "predict":
        _out(learning.predict(settings, args.domain, args.claim, args.confidence))
    elif args.action == "score":
        _out(learning.score_prediction(settings, args.id, args.correct == "yes", args.truth or ""))
    elif args.action == "calibration":
        _out(learning.calibration(settings))
    elif args.action == "card":
        _out(learning.add_card(settings, args.question, args.answer, args.source or ""))
    elif args.action == "due":
        _out(learning.due_cards(settings))
    elif args.action == "grade":
        _out(learning.grade_card(settings, args.id, args.result))
    return 0


def show(settings, args) -> int:
    """Turn a map description into a page (thread and vault) and a Mermaid block (note)."""
    spec = json.loads(Path(args.spec).read_text())
    page = Path(args.out) if args.out else Path(args.spec).with_suffix(".html")
    if page.is_dir():
        page = page / (Path(args.spec).stem + ".html")
    page.write_text(visual.map_page(spec))
    page.with_suffix(".svg").write_text(visual.map_svg(spec, themed=False))
    print(visual.map_mermaid(spec))
    print(f"\npage: {page}\nimage: {page.with_suffix('.svg')}")
    return 0


def budget_cmd(settings, args) -> int:
    """Is this note within its reading budget? One line per limit; exit 1 when over."""
    text = Path(args.note).read_text()
    rows = budget.measure(settings, args.kind, journal.section(text) if args.kind == "journal" else text)
    for row in rows:
        print(f"{'OVER' if row['count'] > row['limit'] else 'ok'}: {row['count']} of {row['limit']} {row['what']}")
    return 1 if budget.over(rows) else 0


def check(settings, args) -> int:
    repo = Path(args.repo) if args.repo else REPO
    try:
        findings = confidential.check(repo, settings.forbidden_terms, staged=args.staged)
    except (confidential.CannotCheck, NotConfigured) as error:
        print(f"CANNOT CHECK: {error}")
        return 2
    for finding in findings:
        print(finding)
    print(f"confidentiality check: {'FAILED, ' + str(len(findings)) + ' finding(s)' if findings else 'passed'}")
    return 1 if findings else 0


def install_cmd(settings, args) -> int:
    _out(install.apply(settings) if args.apply else install.plan(settings))
    return 0


def doctor(settings, args) -> int:
    problems = install.doctor(settings)
    print("\n".join(problems) if problems else "ok")
    return 1 if problems else 0


def init_cmd(settings, args) -> int:
    try:
        result = init.run(
            runtime=args.runtime,
            agents=args.agents,
            vault=args.vault,
            settings_path=args.settings,
            skills_dir=args.skills_dir,
            non_interactive=args.non_interactive,
        )
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    _out(result)
    return 0


def track_cmd(settings, args) -> int:
    return track.run(
        settings,
        vault_override=args.vault,
        days=args.days,
        as_json=args.json,
        to_stdout=args.stdout,
        no_write=args.no_write,
        quiet=args.quiet,
    )


def todo_cmd(settings, args) -> int:
    return todo.run(settings, args)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="eng")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status").set_defaults(run=status)
    sub.add_parser("where").set_defaults(run=where)
    sub.add_parser("health-tick").set_defaults(run=health_tick)
    sub.add_parser("doctor").set_defaults(run=doctor)

    p = sub.add_parser("metrics"); p.set_defaults(run=metrics_cmd)
    p.add_argument("--first", required=True); p.add_argument("--last", required=True)
    p.add_argument("--save-baseline", action="store_true"); p.add_argument("--force", action="store_true")

    p = sub.add_parser("journal"); p.set_defaults(run=journal_cmd)
    p.add_argument("action", choices=["collect", "write", "stamp", "exchange", "health"])
    p.add_argument("--day"); p.add_argument("--body"); p.add_argument("--sources", nargs="*"); p.add_argument("--link")

    p = sub.add_parser("retro"); p.set_defaults(run=retro_cmd); p.add_argument("--end")

    p = sub.add_parser("research"); p.set_defaults(run=research_cmd)
    p.add_argument("action", choices=["fetch", "rank", "react"])
    p.add_argument("--friction", nargs="*", default=[]); p.add_argument("--input")
    p.add_argument("--log", action="store_true"); p.add_argument("--shown", nargs="*")
    p.add_argument("--wide", action="store_true"); p.add_argument("--fit", nargs="*")
    p.add_argument("--url"); p.add_argument("--reaction", choices=["opened", "useful", "adopted", "dismissed"])

    p = sub.add_parser("gates"); p.set_defaults(run=gates_cmd); p.add_argument("--write", action="store_true")

    p = sub.add_parser("verify"); p.set_defaults(run=verify_cmd)
    p.add_argument("action", choices=["prompt", "challenge", "record", "sent-back"])
    p.add_argument("--brief"); p.add_argument("--phase", choices=list(verify.PHASES))
    p.add_argument("--repo"); p.add_argument("--base", default="HEAD"); p.add_argument("--diff")
    p.add_argument("--task"); p.add_argument("--tier", type=int); p.add_argument("--verdict")
    p.add_argument("--check-gap", action="store_true"); p.add_argument("--note")

    p = sub.add_parser("learn"); p.set_defaults(run=learn_cmd)
    p.add_argument("action", choices=["skip", "predict", "score", "calibration", "card", "due", "grade"])
    p.add_argument("--mode"); p.add_argument("--why"); p.add_argument("--domain"); p.add_argument("--claim")
    p.add_argument("--confidence", type=int); p.add_argument("--id"); p.add_argument("--correct", choices=["yes", "no"])
    p.add_argument("--truth"); p.add_argument("--question"); p.add_argument("--answer"); p.add_argument("--source")
    p.add_argument("--result")

    p = sub.add_parser("show"); p.set_defaults(run=show); p.add_argument("spec"); p.add_argument("--out")

    p = sub.add_parser("budget"); p.set_defaults(run=budget_cmd)
    p.add_argument("kind", choices=["brief", "return", "map", "retro", "journal"]); p.add_argument("note")

    p = sub.add_parser("check"); p.set_defaults(run=check)
    p.add_argument("--staged", action="store_true"); p.add_argument("--repo")

    p = sub.add_parser("install"); p.set_defaults(run=install_cmd); p.add_argument("--apply", action="store_true")

    p = sub.add_parser("init"); p.set_defaults(run=init_cmd)
    p.add_argument("--runtime", choices=list(init.RUNTIMES))
    p.add_argument("--agents")
    p.add_argument("--vault")
    p.add_argument("--settings")
    p.add_argument("--skills-dir")
    p.add_argument("--non-interactive", action="store_true")

    p = sub.add_parser("track"); p.set_defaults(run=track_cmd)
    p.add_argument("action", nargs="?", default="sync", choices=["sync"])
    p.add_argument("--vault")
    p.add_argument("--days", type=int, default=14)
    p.add_argument("--json", action="store_true")
    p.add_argument("--stdout", action="store_true")
    p.add_argument("--no-write", action="store_true")
    p.add_argument("--quiet", action="store_true")

    p = sub.add_parser("todo"); p.set_defaults(run=todo_cmd)
    p.add_argument("--vault")
    p.add_argument("--quiet", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--dump-sources", action="store_true")
    p.add_argument("--check-queue", action="store_true")
    p.add_argument("--open-cooldown-hours", type=float, default=todo.OPEN_COOLDOWN_HOURS)
    p.add_argument("--unverifiable-cooldown-hours", type=float, default=todo.UNVERIFIABLE_COOLDOWN_HOURS)
    p.add_argument("--all", action="store_true")
    p.add_argument("--record-evidence", metavar="PATH")
    p.add_argument("--now")
    p.add_argument("--fixture")
    p.add_argument("--force", action="store_true")

    args = parser.parse_args(argv)
    try:
        return args.run(load(), args)
    except NotConfigured as error:
        print(f"not configured: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
