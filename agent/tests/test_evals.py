from __future__ import annotations

import json
import threading
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from vera import cli, synth
from vera.agent import Answer, Attempt
from vera.evals import (
    HELD_OUT_FAMILY,
    TEST_SEED,
    TRAIN_FAMILIES,
    TRAIN_SEEDS,
    grade_answer,
    grade_detail,
    parse_families,
    parse_seeds,
    run_eval,
)
from vera.planner.baseline import BaselinePlanner


def answered(rows):
    return Answer("answered", "", "q", "test", rows=rows)


def test_grading():
    q = synth.Question
    assert grade_answer(q("", "direct", "scalar", Decimal("10.5")), answered([["10.5"]])) == "right"
    assert grade_answer(q("", "direct", "scalar", Decimal("10.5")), answered([["10.6"]])) == "wrong"
    assert grade_answer(q("", "direct", "scalar", Decimal("10.5")), answered([["10.5"], ["1"]])) == "wrong"
    pair = q("", "direct", "scalar", (Decimal("10.5"), Decimal("4.0")))
    assert grade_answer(pair, answered([["10.5", "4.0"]])) == "right"
    assert grade_answer(pair, answered([["10.5"]])) == "wrong"
    assert grade_answer(q("", "direct", "key", "North"), answered([["north", "1"]])) == "right"
    table = q("", "direct", "table", {"A": Decimal(1), "B": Decimal(2)})
    assert grade_answer(table, answered([["A", "1"], ["B", "2"]])) == "right"
    assert grade_answer(table, answered([["A", "1"]])) == "wrong"
    two_group = q("", "direct", "table", {("North", "Ann"): Decimal(3), ("South", "Cal"): Decimal(5)})
    assert grade_answer(two_group, answered([["North", "Ann", "3"], ["South", "Cal", "5"]])) == "right"
    assert grade_answer(two_group, answered([["North", "3"], ["South", "5"]])) == "wrong"
    ranking = q("", "direct", "ranking", [("B", Decimal(2)), ("A", Decimal(1))])
    assert grade_answer(ranking, answered([["B", "2"], ["A", "1"]])) == "right"
    assert grade_answer(ranking, answered([["A", "1"], ["B", "2"]])) == "wrong"
    declined = Answer("cannot_answer", "", "q", "test")
    assert grade_answer(q("", "unanswerable", "none"), declined) == "right"
    assert grade_answer(q("", "unanswerable", "none"), answered([["1"]])) == "wrong"
    assert grade_answer(q("", "direct", "scalar", Decimal(1)), declined) == "declined"


def test_the_same_seed_writes_the_same_reports(tmp_path):
    a = synth.make("stock", 11)
    b = synth.make("stock", 11)
    assert a.rows == b.rows and [x.text for x in a.questions] == [x.text for x in b.questions]


def test_the_evaluation_runs_end_to_end():
    text = run_eval(BaselinePlanner(), seed=3, per_family=1)
    assert "| **all** | 30 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |" in text
    assert "## Answering" in text and "Wrong answers:" not in text
    assert f"| {HELD_OUT_FAMILY} (held out) |" in text


def test_finer_grades():
    q = synth.Question("What is the total sales?", "direct", "scalar", Decimal("10"))
    unans = synth.Question("What is the rainfall?", "unanswerable", "none")
    assert grade_detail(q, Answer("answered", "", "q", "test", rows=[["10"]])) == "right"
    assert grade_detail(q, Answer("answered", "", "q", "test", rows=[["99"]])) == "wrong_plan"
    assert grade_detail(unans, Answer("answered", "", "q", "test", rows=[["1"]])) == "wrong_plan"
    assert grade_detail(unans, Answer("cannot_answer", "", "q", "test")) == "right"
    voluntary = Answer("cannot_answer", "unsure", "q", "test",
                       attempts=[Attempt("cannot_answer", None, "unsure")])
    assert grade_detail(q, voluntary) == "declined_answerable"
    malformed = Answer("cannot_answer", "bad json", "q", "test",
                       attempts=[Attempt("invalid", None, "bad json", raw="oops")])
    assert grade_detail(q, malformed) == "invalid"
    refused = Answer("cannot_answer", "bad col", "q", "test",
                     attempts=[Attempt("plan", {"steps": []}, "", errors=[{"code": "unknown_column", "message": "x"}])])
    assert grade_detail(q, refused) == "invalid"


def test_seed_and_family_splits_and_parsing():
    assert TEST_SEED == 7
    assert TEST_SEED not in TRAIN_SEEDS
    assert HELD_OUT_FAMILY not in TRAIN_FAMILIES
    assert parse_seeds("test") == [7]
    assert parse_seeds("train") == list(range(100, 600))
    assert parse_seeds("7, 10-12") == [7, 10, 11, 12]
    assert parse_families("held-out") == [HELD_OUT_FAMILY]
    assert parse_families("train") == list(TRAIN_FAMILIES)
    assert parse_families("deposits, sales") == ["deposits", "sales"]
    with pytest.raises(ValueError, match="not a valid seed"):
        parse_seeds("abc")
    with pytest.raises(ValueError, match="Unknown report family"):
        parse_families("weather")


def test_cli_eval_llm_writes_valid_jsonl_against_stubbed_server(tmp_path, monkeypatch):
    seen_models: list[str] = []
    calls = 0

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            data = json.dumps({"models": [{"name": "stub:4b", "digest": "stub-digest"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):  # noqa: N802
            nonlocal calls
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen_models.append(body["model"])
            calls += 1
            if calls == 1:
                content = json.dumps({
                    "action": "plan",
                    "plan": {"steps": [{"id": "a", "measures": [{"fn": "sum", "col": "gross", "as": "total_gross"}]}]},
                })
            elif calls == 2:
                content = "not valid json"
            else:
                content = json.dumps({"action": "cannot_answer", "message": "stub decline"})
            reply = {
                "message": {"content": content},
                "prompt_eval_count": 400,
                "eval_count": 30,
                "total_duration": 500_000_000,
                "load_duration": 50_000_000,
                "eval_duration": 300_000_000,
            }
            data = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log_path = tmp_path / "logs" / "eval.jsonl"
    out_path = tmp_path / "eval.md"
    try:
        monkeypatch.setenv("VERA_OLLAMA_HOST", f"http://127.0.0.1:{server.server_port}")
        code = cli.main([
            "eval", "--planner", "llm", "--model", "stub:4b",
            "--seeds", "7", "--families", "held-out", "--per-family", "1",
            "--log", str(log_path), "--out", str(out_path),
        ])
    finally:
        server.shutdown()

    assert code == 0
    assert seen_models and set(seen_models) == {"stub:4b"}
    lines = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
    assert len(lines) == 25
    required = {"seed", "family", "held_out", "variant", "file", "tier", "kind", "question",
                "planner", "status", "grade", "detail", "attempts", "repaired", "errors",
                "raw", "plan", "seconds", "prompt_tokens", "output_tokens", "load_seconds", "eval_seconds"}
    assert all(required <= set(row) for row in lines)
    assert all(row["seed"] == 7 and row["family"] == HELD_OUT_FAMILY and row["held_out"] is True for row in lines)
    # A question may take more than one call: the tokens of each are added.
    assert all(row["prompt_tokens"] == 400 * row["attempts"] and row["output_tokens"] == 30 * row["attempts"]
               for row in lines)
    assert all(row["model_manifest"]["digest"] == "stub-digest" for row in lines)
    assert lines[0]["detail"] == "right"
    assert lines[1]["detail"] == "invalid" and lines[1]["raw"] == "not valid json"
    assert lines[2]["detail"] == "declined_answerable"
    report = out_path.read_text(encoding="utf-8")
    assert "planner `llm:stub:4b`" in report
    assert "median prompt tokens: 400" in report


def test_ablation_arms_and_compare_logs(session, shop, tmp_path):
    from tests.test_llm import PLAN, Canned
    from vera.agent import Agent
    from vera.evals.arms import ask_direct_answer, ask_direct_sql
    from vera.evals.compare import compare_logs
    from vera.planner.llm import LLMPlanner

    # 1. max_repairs=0 stops on first checker error (no retry).
    wrong = {"action": "plan", "plan": {"steps": [{"id": "a", "filter": [{"col": "day", "op": "eq", "value": "x"}]}]}}
    chat_no_repair = Canned(json.dumps(wrong), json.dumps(PLAN))
    no_rep = Agent(session.store, LLMPlanner(chat_no_repair), max_repairs=0).ask(shop, "best store?")
    assert no_rep.status == "cannot_answer" and len(no_rep.attempts) == 1

    # 2. direct-sql runs valid read-only SELECT and rejects mutating or broken SQL.
    sql_chat = Canned(
        json.dumps({"action": "sql", "sql": f'SELECT sum(sales) FROM "{shop.table}"'}),
        json.dumps({"action": "sql", "sql": f'DROP TABLE "{shop.table}"'}),
        json.dumps({"action": "sql", "sql": f'SELECT missing_col FROM "{shop.table}"'}),
        json.dumps({"action": "cannot_answer", "message": "not present"}),
    )
    ok_sql = ask_direct_sql(session.store, shop, "total sales?", sql_chat)
    assert ok_sql.status == "answered" and ok_sql.rows == [["910.75"]]
    blocked_sql = ask_direct_sql(session.store, shop, "drop it", sql_chat)
    assert blocked_sql.status == "cannot_answer" and blocked_sql.attempts[0].action == "invalid"
    assert session.store.has_table(shop.table)
    bad_col = ask_direct_sql(session.store, shop, "bad", sql_chat)
    assert bad_col.status == "cannot_answer" and bad_col.attempts[0].action == "invalid"
    declined_sql = ask_direct_sql(session.store, shop, "who?", sql_chat)
    assert declined_sql.status == "cannot_answer" and declined_sql.attempts[0].action == "cannot_answer"

    # 3. direct-answer returns unverified table cells directly or hallucinates if wrong.
    ans_chat = Canned(
        json.dumps({"action": "answer", "rows": [["910.75"]], "text": "910.75"}),
        json.dumps({"action": "answer", "rows": [["999.00"]], "text": "999.00"}),
    )
    right_direct = ask_direct_answer(session.store, shop, "total sales?", ans_chat)
    assert right_direct.status == "answered" and right_direct.rows == [["910.75"]]
    wrong_direct = ask_direct_answer(session.store, shop, "total sales?", ans_chat)
    assert wrong_direct.rows == [["999.00"]]

    # 4. compare_logs summarizes JSONL logs cleanly into Markdown.
    log_a = tmp_path / "run_a.jsonl"
    log_b = tmp_path / "run_b.jsonl"
    run_eval(BaselinePlanner(), seed=7, per_family=1, families=["deposits"], log=log_a, arm="plan")
    run_eval(BaselinePlanner(), seed=7, per_family=1, families=["deposits"], log=log_b, arm="plan-no-repair")
    md = compare_logs([log_a, log_b])
    assert "| run_a | `baseline` | `plan` |" in md
    assert "| run_b | `baseline` | `plan-no-repair` |" in md
    assert cli.main(["eval-compare", str(log_a), str(log_b)]) == 0
    assert cli.main(["eval", "--planner", "baseline", "--arm", "direct-sql"]) == 2



def test_direct_sql_eval_isolates_files_and_other_tables(session, shop, tmp_path):
    from tests.test_llm import Canned
    from vera.evals.arms import ask_direct_sql

    path = tmp_path / "synthetic.csv"
    path.write_text("secret\nsynthetic-canary\n")
    session.store.db.execute("CREATE TABLE unrelated(secret VARCHAR)")
    session.store.db.execute("INSERT INTO unrelated VALUES ('synthetic-canary')")
    for query in (
        f"SELECT * FROM read_csv_auto('{path.as_posix()}')",
        "SELECT * FROM unrelated",
        f"SELECT * FROM {shop.table}; SELECT 1",
    ):
        result = ask_direct_sql(session.store, shop, "untrusted", Canned(json.dumps({"action": "sql", "sql": query})))
        assert result.status == "cannot_answer" and not result.rows
    assert session.store.query("SELECT * FROM unrelated")[1] == [("synthetic-canary",)]
    assert session.store.has_table(shop.table)

def test_matrix_refuses_missing_model_before_writing(tmp_path, monkeypatch):
    from vera.evals import matrix
    monkeypatch.setattr(matrix, "choose_planner", lambda *args, **kwargs: BaselinePlanner())
    import pytest
    with pytest.raises(ValueError, match="identifiable Ollama digest"):
        matrix.run_matrix(tmp_path / "matrix", "missing", suite="synthetic", seed=7, per_family=1)
    assert not (tmp_path / "matrix").exists()


def test_matrix_runs_same_suite_for_each_arm(tmp_path, monkeypatch):
    from vera.evals import matrix
    from vera.evals.arms import ARMS

    class Chat:
        num_ctx = 8192
        num_predict = 1024
        num_thread = None

        def model_info(self):
            return {"name": "stub:latest", "digest": "test"}

    class Planner:
        chat = Chat()

    calls = []
    monkeypatch.setattr(matrix, "choose_planner",
                        lambda kind, **kw: BaselinePlanner() if kind == "baseline" else Planner())
    monkeypatch.setattr(matrix, "extract_chat", lambda planner: getattr(planner, "chat", None))

    def fake_eval(planner, *, seed, per_family, arm, log):
        calls.append((seed, per_family, arm))
        log.write_text(json.dumps({"question": "test", "grade": "right", "arm": arm}), encoding="utf-8")
        return "synthetic stub"

    monkeypatch.setattr(matrix, "run_eval", fake_eval)
    output = tmp_path / "matrix"
    result = matrix.run_matrix(output, "stub:latest", suite="synthetic", seed=42, per_family=2)
    assert calls == [(42, 2, arm) for arm in ("plan", "plan", *ARMS)]
    assert len(list(output.glob("*.jsonl"))) == 6 and "comparison" in result


def test_the_evaluation_reports_the_harder_layouts():
    text = run_eval(BaselinePlanner(), per_family=1, families=["sales"])
    assert "## Harder layouts" in text
    for variant, questions, declined in (("two_row", 3, 0), ("three_row", 3, 0), ("years", 3, 0), ("year_blocks", 2, 0),
                                         ("greek", 2, 0), ("in_parts", 23, 2), ("wide_heads", 3, 0)):
        assert f"| {variant} | 1 | 1 | {questions} | 0 | {declined} |" in text
    for variant in ("stacked", "beside"):
        assert f"| {variant} | 1 | 1 |" in text
