"""The command line.

    vera read FILE                 what the report is: table, columns, checks
    vera ask FILE "QUESTION"       one question, with the work shown
    vera chat FILE                 a conversation about the report
    vera audit FILE                things in the report worth a look
    vera compare BEFORE AFTER      what changed between two versions, adding up to the change in the total
    vera brief FILE                a manager's brief: totals, who leads, the trend, what needs a look
    vera remember FILE…            keep every sheet of each file in memory, for later questions
    vera memory list|show|search|ask|export|forget    what is remembered, and getting it back
    vera serve [--port 8756]       the web page, on this machine only
    vera synth OUT_DIR             write made-up reports with known answers
    vera eval [--planner NAME]     measure reading and answering on made-up reports
    vera eval-tables --dir DIR     measure on real published tables (RealHiTBench)
    vera speed [--rows N]          measure how fast the memory is on a large made-up report
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from vera import audit as audits
from vera import insights
from vera.agent import Answer
from vera.core import CoreError, SeveralTables
from vera.llm.ollama import ModelError
from vera.report import Report
from vera.session import Session, choose_planner


def describe(report: Report) -> str:
    layout, profile = report.layout, report.profile
    counts = layout["row_counts"]
    lines = [
        f"{report.file_name}: {profile.title or 'untitled report'}",
        f"  table: header on row {layout['header_row']}, {counts['data']} data rows, "
        f"{counts['subtotal']} subtotal and {counts['total']} total rows, {counts['note']} other",
    ]
    for item in layout["metadata"]:
        if item["key"]:
            lines.append(f"  {item['key']}: {item['value']}")
    lines.append("  columns:")
    for c in profile.columns:
        extra = f"  [{c.note}]" if c.note else ""
        total = f"  total {c.total}" if c.total is not None else ""
        lines.append(f"    {c.name:<24} {c.type:<8} {c.role:<10}{total}{extra}")
    if profile.checks:
        lines.append("  checks:")
        for check in profile.checks:
            lines.append(f"    {'ok  ' if check.ok else 'FAIL'} {check.kind}: {check.subject}: {check.detail}")
    else:
        lines.append("  checks: the report prints no totals and no column is computed from others, "
                     "so the reading could not be checked against the report itself")
    for warning in profile.warnings:
        lines.append(f"  note: {warning}")
    return "\n".join(lines)


def show_answer(answer: Answer, work: bool = False) -> str:
    lines = [f"Read as: {answer.read_as}"] if answer.read_as else []
    lines.append(answer.text)
    lines += [f"({note})" for note in answer.notes]
    if answer.source_rows:
        rows = ", ".join(str(r) for r in answer.source_rows[:20])
        lines.append(f"[file rows: {rows}{', …' if len(answer.source_rows) > 20 else ''}]")
    if work and answer.plan:
        lines.append("plan: " + json.dumps(answer.plan))
        lines += [f"sql ({step['id']}): {step['sql']}  params={step['params']}" for step in answer.trace]
    return "\n".join(lines)


def show_table(columns: list[str], rows: list[list], limit: int = 40) -> str:
    lines = [" | ".join(columns)]
    lines += [" | ".join("—" if v is None else str(v) for v in row) for row in rows[:limit]]
    if len(rows) > limit:
        lines.append(f"… {limit} of {len(rows)} rows shown")
    return "\n".join(lines)


def _memory_command(args: argparse.Namespace) -> int:
    from vera.memory import Memory

    memory = Memory(args.db)
    try:
        if args.command == "remember":
            for path in args.files:
                for done in memory.remember(path, args.sheet or None):
                    where = f"{done.file_name}{':' + done.sheet if done.sheet else ''}"
                    if done.status == "skipped":
                        print(f"skipped  {where}: {done.detail}")
                    else:
                        extra = (f" in {done.seconds:.2f} s" if done.status == "new"
                                 else " (seen before, not read again)")
                        print(f"{done.status:<8} {done.id}  {where}: {done.rows} rows, {done.category}{extra}")
            return 0
        action = args.action
        if action == "list":
            reports = memory.reports()
            if not reports:
                print("Nothing is remembered yet. `vera remember FILE` keeps a report.")
            for r in reports:
                sheet = f":{r['sheet']}" if r["sheet"] else ""
                print(f"{r['id']}  {r['file_name']}{sheet}  {r['category']}, {r['rows']} rows"
                      f"{'  — ' + r['title'] if r['title'] else ''}")
            return 0
        if action == "search":
            hits = memory.search(" ".join(args.words), args.limit, mode=args.mode)
            if not hits:
                print("No report in memory mentions that.")
            for h in hits:
                where = f"{h.kind} {h.ref}".strip()
                print(f"{h.score:7.4f}  {h.report_id}  {h.file_name}  [{where} · {h.mode}] {h.text}")
            return 0
        if action == "ask":
            started = time.perf_counter()
            answer = memory.ask(args.question, choose_planner(args.planner), args.report)
            print(show_answer(answer, args.work))
            print(f"({time.perf_counter() - started:.3f} s)")
            return 0 if answer.status in ("answered", "chat") else 1
        report_id = memory.resolve(args.report)
        if action == "forget":
            memory.forget(report_id)
            print(f"Forgot {report_id}.")
        elif action == "export":
            print(f"{memory.export(report_id, args.out)} rows written to {args.out}")
        elif action == "show":
            started = time.perf_counter()
            if args.part == "summary":
                data = memory.summary(report_id)
                text = "\n".join(f"{k}: {v}" for k, v in data.items())
            elif args.part == "columns":
                data = memory.columns(report_id)
                text = show_table(["name", "type", "role", "category", "total"],
                                  [[c["name"], c["type"], c["role"], c["category"], c["total"]] for c in data], 200)
            elif args.part == "brief":
                data = memory.brief(report_id).to_dict()
                text = "\n".join(f["text"] for f in data["facts"])
            else:
                where = dict(item.split("=", 1) for item in args.where)
                data = memory.rows(report_id, args.offset, args.limit, where or None, args.contains)
                text = (show_table(data["columns"], data["rows"], args.limit)
                        + f"\n{data['matching']} matching rows")
            print(json.dumps(data, indent=2, default=str) if args.json else text)
            if not args.json:
                print(f"({(time.perf_counter() - started) * 1000:.1f} ms)")
        return 0
    finally:
        memory.close()


def _compare_command(args: argparse.Namespace) -> int:
    from vera.compare import KINDS, compare

    session = Session(choose_planner("baseline"))
    try:
        before, after = (session.load(f, args.sheet, table=args.table) for f in (args.before, args.after))
        found = compare(session.store, before, after, key=args.key, measure=args.measure, by=args.by)
    except (CoreError, OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(found.to_dict(), indent=2))
        return 0
    print(found.text)
    if found.groups:
        print("\n" + show_table([found.by, "before", "after", "change", *KINDS], found.groups))
    for note in found.notes:
        print(f"({note})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vera", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("read", "ask", "chat", "audit", "brief", "investigate"):
        sub = commands.add_parser(name)
        sub.add_argument("file", type=Path)
        sub.add_argument("--sheet")
        sub.add_argument("--table", type=int, help="which table, on a sheet that holds several")
        if name in ("ask", "investigate"):
            sub.add_argument("question")
        if name == "investigate":
            sub.add_argument("--max-steps", type=int, default=4, help="maximum verified steps (1 to 6)")
        if name in ("ask", "chat", "investigate"):
            sub.add_argument("--planner", choices=["auto", "llm", "baseline"], default=None)
            sub.add_argument("--work", action="store_true", help="show the plan and the SQL")
        if name in ("read", "ask", "audit", "brief", "investigate"):
            sub.add_argument("--json", action="store_true")
    versions = commands.add_parser("compare", help="what changed between two versions of a report")
    versions.add_argument("before", type=Path)
    versions.add_argument("after", type=Path)
    versions.add_argument("--key", action="append", help="a column that names each row (repeat to combine columns)")
    versions.add_argument("--measure", help="the amount to explain (default: the report's main one)")
    versions.add_argument("--by", help="also split the change by this column")
    versions.add_argument("--sheet")
    versions.add_argument("--table", type=int, help="which table, on a sheet that holds several")
    versions.add_argument("--json", action="store_true")
    remember = commands.add_parser("remember", help="keep reports in memory")
    remember.add_argument("files", type=Path, nargs="+")
    remember.add_argument("--sheet", action="append", help="only this sheet (may be given more than once)")
    remember.add_argument("--db", type=Path, default=None, help="the memory file (default work/memory.duckdb)")
    memory = commands.add_parser("memory", help="what is remembered, and getting it back")
    memory.add_argument("--db", type=Path, default=None)
    actions = memory.add_subparsers(dest="action", required=True)
    actions.add_parser("list")
    found = actions.add_parser("search")
    found.add_argument("words", nargs="+")
    found.add_argument("--limit", type=int, default=10)
    found.add_argument("--mode", choices=["hybrid", "lexical", "dense"], default="hybrid")
    asking = actions.add_parser("ask")
    asking.add_argument("question")
    asking.add_argument("--report", help="the report's id, file name or file:sheet; "
                        "found from the question if left out")
    asking.add_argument("--planner", choices=["auto", "llm", "baseline"], default=None)
    asking.add_argument("--work", action="store_true")
    showing = actions.add_parser("show")
    showing.add_argument("report")
    showing.add_argument("--part", choices=["summary", "columns", "brief", "rows"], default="summary")
    showing.add_argument("--offset", type=int, default=0)
    showing.add_argument("--limit", type=int, default=20)
    showing.add_argument("--where", action="append", default=[], help="column=value (may repeat)")
    showing.add_argument("--contains", help="rows with this text in any text column")
    showing.add_argument("--json", action="store_true")
    exporting = actions.add_parser("export")
    exporting.add_argument("report")
    exporting.add_argument("out", type=Path)
    forgetting = actions.add_parser("forget")
    forgetting.add_argument("report")
    serve = commands.add_parser("serve")
    serve.add_argument("--host", default="127.0.0.1", help="bind address (default 127.0.0.1)")
    serve.add_argument("--port", type=int, default=8756)
    serve.add_argument("--planner", choices=["auto", "llm", "baseline"], default=None)
    synth = commands.add_parser("synth")
    synth.add_argument("out", type=Path)
    synth.add_argument("--seed", type=int, default=7)
    synth.add_argument("--per-family", type=int, default=4)
    speed = commands.add_parser("speed", help="how fast the memory is, on a large made-up report")
    speed.add_argument("--rows", type=int, default=100_000)
    speed.add_argument("--variant", choices=list(("plain", "preamble")), default="plain")
    evaluate = commands.add_parser("eval")
    evaluate.add_argument("--planner", choices=["auto", "llm", "baseline"], default="baseline")
    evaluate.add_argument("--model", default=None, help="Ollama model name (overrides VERA_MODEL)")
    evaluate.add_argument("--arm", choices=["plan", "plan-no-repair", "direct-sql", "direct-answer"],
                          default="plan", help="evaluation mode for controlled ablation comparison")
    evaluate.add_argument("--seed", type=int, default=7)
    evaluate.add_argument("--seeds", default=None,
                          help="seeds to run: e.g. '7', '7,8', '100-104', 'test', or 'train' (overrides --seed)")
    evaluate.add_argument("--families", default=None,
                          help="comma-separated report families, or 'all', 'train', 'held-out'")
    evaluate.add_argument("--per-family", type=int, default=4)
    evaluate.add_argument("--log", type=Path, default=None, help="write one JSONL record per question here")
    evaluate.add_argument("--out", type=Path, default=None, help="write the report here as Markdown")
    compare = commands.add_parser("eval-compare", help="compare evaluation JSONL logs side by side")
    compare.add_argument("logs", type=Path, nargs="+")
    compare.add_argument("--out", type=Path, default=None, help="write the Markdown table here")
    pub = commands.add_parser("eval-public", help="evaluate on the bundled held-out suite or WikiTableQuestions")
    pub.add_argument("--wtq-dir", type=Path, default=None, help="optional local WikiTableQuestions directory")
    pub.add_argument("--split", default="pristine-unseen-tables", help="WTQ TSV split name")
    pub.add_argument("--planner", choices=["auto", "llm", "baseline"], default="baseline")
    pub.add_argument("--model", default=None, help="Ollama model name (overrides VERA_MODEL)")
    pub.add_argument("--arm", choices=["plan", "plan-no-repair", "direct-sql", "direct-answer"], default="plan")
    pub.add_argument("--limit", type=int, default=None, help="maximum questions to evaluate")
    pub.add_argument("--log", type=Path, default=None, help="write one JSONL record per question here")
    pub.add_argument("--out", type=Path, default=None, help="write the report here as Markdown")
    real = commands.add_parser("eval-tables", help="real published tables with questions other people wrote")
    real.add_argument("--dir", type=Path, required=True, help="folder filled by scripts/fetch-realhitbench.sh")
    real.add_argument("--planner", choices=["auto", "llm", "baseline"], default="baseline")
    real.add_argument("--model", default=None, help="Ollama model name (overrides VERA_MODEL)")
    real.add_argument("--arm", choices=["plan", "plan-no-repair", "direct-sql", "direct-answer"], default="plan")
    real.add_argument("--sample", type=int, default=None, help="ask this many questions, chosen by --seed")
    real.add_argument("--seed", type=int, default=7)
    real.add_argument("--log", type=Path, default=None, help="one JSON line per question; quotes the dataset")
    real.add_argument("--out", type=Path, default=None, help="write the report here as Markdown")
    matrix = commands.add_parser("eval-matrix", help="run matched baseline and local-model ablations")
    matrix.add_argument("--model", required=True, help="exact installed Ollama model tag")
    matrix.add_argument("--suite", choices=["synthetic", "held-out"], default="synthetic")
    matrix.add_argument("--seed", type=int, default=7)
    matrix.add_argument("--per-family", type=int, default=1)
    matrix.add_argument("--limit", type=int, default=None, help="question cap for the held-out suite")
    matrix.add_argument("--out-dir", type=Path, required=True)
    metrics = commands.add_parser("metrics", help="summarize local content-free turn metrics")
    metrics.add_argument("--log", type=Path, default=None)
    ret = commands.add_parser("eval-retrieval", help="benchmark lexical vs dense vs hybrid RRF retrieval")
    ret.add_argument("--embedder", choices=["hash", "ollama", "auto"], default="hash")
    ret.add_argument("--seed", type=int, default=7)
    ret.add_argument("--log", type=Path, default=None, help="write one JSONL record per query and arm")
    ret.add_argument("--out", type=Path, default=None, help="write the report here as Markdown")
    args = parser.parse_args(argv)

    if args.command == "serve":
        import uvicorn

        from vera.launcher import explain_port_problems
        from vera.server import create_app
        explain_port_problems(args.host, args.port)
        print(f"Vera is at http://{args.host}:{args.port}. Ctrl+C stops it.")
        uvicorn.run(create_app(Session(choose_planner(args.planner))), host=args.host, port=args.port,
                    log_level="warning")
        return 0
    if args.command == "synth":
        from vera.synth import write_all
        written = write_all(args.out, seed=args.seed, per_family=args.per_family)
        print(f"{len(written)} reports written to {args.out}")
        return 0
    if args.command == "speed":
        from vera.evals.speed import run_speed
        print(run_speed(args.rows, args.variant))
        return 0
    if args.command == "eval":
        from vera.evals import parse_families, parse_seeds, run_eval
        try:
            seeds = parse_seeds(args.seeds) if args.seeds else [args.seed]
            families = parse_families(args.families) if args.families else None
            planner = choose_planner(args.planner, model=args.model)
            if args.planner in ("auto", "llm"):
                from vera.evals.arms import extract_chat
                chat = extract_chat(planner)
                if chat is None or not chat.available():
                    raise ValueError(
                        f"Cannot benchmark {args.planner}: exact local Ollama model is not available. "
                        "Use --planner baseline explicitly."
                    )
            text = run_eval(planner, per_family=args.per_family, seeds=seeds, families=families,
                            log=args.log, arm=args.arm)
        except (ValueError, ModelError) as exc:
            print(exc.args[0] if exc.args else exc, file=sys.stderr)
            return 2
        print(text)
        if args.out:
            args.out.write_text(text, encoding="utf-8")
        return 0
    if args.command == "eval-matrix":
        from vera.evals.matrix import run_matrix
        try:
            print(run_matrix(args.out_dir, args.model, suite=args.suite, seed=args.seed,
                             per_family=args.per_family, limit=args.limit))
        except (ValueError, ModelError, OSError) as exc:
            print(str(exc), file=sys.stderr)
            return 2
        return 0
    if args.command == "metrics":
        from vera.log import summarize_metrics
        try:
            print(json.dumps(summarize_metrics(args.log), indent=2))
        except (ValueError, OSError) as exc:
            print(str(exc), file=sys.stderr)
            return 2
        return 0
    if args.command == "eval-compare":
        from vera.evals.compare import compare_logs
        text = compare_logs(args.logs)
        print(text)
        if args.out:
            args.out.write_text(text, encoding="utf-8")
        return 0
    if args.command == "eval-public":
        from vera.evals.public import run_public_eval
        try:
            planner = choose_planner(args.planner, model=args.model)
            if args.planner in ("auto", "llm"):
                from vera.evals.arms import extract_chat
                chat = extract_chat(planner)
                if chat is None or not chat.available():
                    raise ValueError(
                        f"Cannot benchmark {args.planner}: exact local Ollama model is not available. "
                        "Use --planner baseline explicitly."
                    )
            text = run_public_eval(planner, wtq_dir=args.wtq_dir, split=args.split,
                                   arm=args.arm, limit=args.limit, log=args.log)
        except (ValueError, ModelError, FileNotFoundError) as exc:
            print(exc.args[0] if exc.args else exc, file=sys.stderr)
            return 2
        print(text)
        if args.out:
            args.out.write_text(text, encoding="utf-8")
        return 0
    if args.command == "eval-tables":
        from vera.evals.hitbench import run_hitbench
        try:
            planner = choose_planner(args.planner, model=args.model)
            text = run_hitbench(planner, args.dir, arm=args.arm, size=args.sample, seed=args.seed, log=args.log)
        except (ValueError, ModelError, FileNotFoundError) as exc:
            print(exc.args[0] if exc.args else exc, file=sys.stderr)
            return 2
        print(text)
        if args.out:
            args.out.write_text(text, encoding="utf-8")
        return 0
    if args.command == "eval-retrieval":
        from vera.evals.retrieval import run_retrieval_eval
        try:
            text = run_retrieval_eval(embedder_mode=args.embedder, seed=args.seed, log=args.log)
        except (ValueError, ModelError) as exc:
            print(exc.args[0] if exc.args else exc, file=sys.stderr)
            return 2
        print(text)
        if args.out:
            args.out.write_text(text, encoding="utf-8")
        return 0

    if args.command in ("remember", "memory"):
        try:
            return _memory_command(args)
        except (KeyError, ValueError) as exc:
            print(exc.args[0] if exc.args else exc, file=sys.stderr)
            return 2

    if args.command == "compare":
        return _compare_command(args)

    session = Session(choose_planner(getattr(args, "planner", None) or "baseline")
                      if args.command in ("read", "audit", "brief") else choose_planner(args.planner))
    try:
        report = session.load(args.file, args.sheet, table=args.table)
    except SeveralTables as several:
        print(f"{args.file.name} holds {len(several.tables)} tables. Choose one with --table:", file=sys.stderr)
        for t in several.tables:
            name = f"{t['title']}: " if t["title"] else ""
            print(f"  --table {t['table']}  {name}{', '.join(t['columns'][:6])} "
                  f"({t['rows']} rows, header on row {t['header_row']})", file=sys.stderr)
        return 2
    except CoreError as exc:
        print(f"Vera did not read {args.file.name}: {exc}.", file=sys.stderr)
        return 2
    if args.command == "read":
        print(json.dumps(report.to_dict(), indent=2) if args.json else describe(report))
    elif args.command == "brief":
        brief = insights.build(session.store, report)
        print(json.dumps(brief.to_dict(), indent=2) if args.json else brief.text())
    elif args.command == "investigate":
        from vera.investigate import investigate
        case = investigate(
            session.store, report, args.question, session.planner,
            max_steps=args.max_steps, wording_chat=getattr(session.planner, "chat", None),
        )
        print(json.dumps(case.to_dict(), indent=2) if args.json else case.render_text(show_work=args.work))
        return 0 if case.status in ("completed", "partial") else 1
    elif args.command == "audit":
        findings = audits.run(session.store, report)
        if args.json:
            print(json.dumps([f.to_dict() for f in findings], indent=2))
        elif not findings:
            print("Nothing stood out.")
        for finding in ([] if args.json else findings):
            rows = ", ".join(str(r) for r in finding.rows[:12])
            print(f"[{finding.severity}] {finding.title}\n    {finding.detail}\n    file rows: {rows}")
    elif args.command == "ask":
        answer = session.ask(report.id, args.question)
        print(json.dumps(answer.to_dict(), indent=2) if args.json else show_answer(answer, args.work))
        return 0 if answer.status in ("answered", "chat") else 1
    elif args.command == "chat":
        print(describe(report))
        print(f"\nPlanner: {session.planner.name}. Ask about the report; an empty line ends.")
        while True:
            try:
                question = input("\n> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not question:
                break
            print(show_answer(session.ask(report.id, question), args.work))
    return 0


if __name__ == "__main__":
    sys.exit(main())
