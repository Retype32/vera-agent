"""Tests for local JSONL conversation logging."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from vera.agent import Agent
from vera.memory import Memory
from vera.planner.base import Proposal
from vera.planner.baseline import BaselinePlanner
from vera.planner.llm import LLMPlanner
from vera.session import Session

from .conftest import SHOP, write_csv


@pytest.fixture(autouse=True)
def enable_debug_logging(monkeypatch):
    monkeypatch.setenv("VERA_CONVERSATION_LOG", "full")


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_session_logs_turns_without_raw_rows(work_dir, session, shop):
    first = session.ask(shop.id, "Total sales?")
    second = session.ask(shop.id, "Show rows where store is North")
    assert first.status == "answered" and second.status == "answered"

    log_file = work_dir / "logs" / "conversations.jsonl"
    assert log_file.exists()
    entries = _read_jsonl(log_file)
    assert len(entries) == 2

    one, two = entries
    assert one["session_id"] == session.session_id == two["session_id"]
    assert one["turn"] == 1 and one["history_turns"] == 0
    assert two["turn"] == 2 and two["history_turns"] == 1
    assert one["source"] == "session"
    assert one["report_id"] == shop.id
    assert one["fingerprint"] == shop.profile.fingerprint
    assert one["file_name"] == "report.csv"
    assert one["report_rows"] == 6
    assert [c["name"] for c in one["columns"]] == ["store", "cashier", "day", "sales", "refunds", "net"]
    assert one["question"] == "Total sales?"
    assert one["status"] == "answered"
    assert one["plan"] is not None
    assert one["sql"] and all(isinstance(s, str) for s in one["sql"])
    assert one["row_count"] == 1
    assert one["seconds"] >= 0
    assert one["repaired"] is False
    # Raw row cells are never written to the conversation log, even for a row-listing query.
    assert "rows" not in two
    assert two["row_count"] == 3
    raw_line = json.dumps(two)
    assert "250.50" not in raw_line and "Bea" not in raw_line and "Ann" not in raw_line


def test_repair_attempts_raw_and_tokens_logged(work_dir, tmp_path):
    class FakeLLM:
        model = "qwen-fake"

        def __init__(self) -> None:
            self.calls = 0
            self.last_stats: dict | None = None

        def chat(self, messages, schema=None):
            self.calls += 1
            if self.calls == 1:
                self.last_stats = {"model": self.model, "prompt_tokens": 120, "output_tokens": 30, "seconds": 0.4}
                return json.dumps({
                    "action": "plan",
                    "plan": {"steps": [{"id": "bad", "measures": [{"fn": "sum", "col": "nope", "as": "total"}]}]},
                })
            if self.calls == 2:
                self.last_stats = {"model": self.model, "prompt_tokens": 180, "output_tokens": 35, "seconds": 0.5}
                return json.dumps({
                    "action": "plan",
                    "plan": {"steps": [{"id": "ok", "measures": [{"fn": "sum", "col": "sales", "as": "total"}]}]},
                })
            raise AssertionError("A checked quantitative result must not trigger a third model wording call")

    model = FakeLLM()
    session = Session(LLMPlanner(model, name="llm:qwen-fake"))
    report = session.load(write_csv(tmp_path, SHOP))
    answer = session.ask(report.id, "How much in sales?")
    assert answer.status == "answered"

    entries = _read_jsonl(work_dir / "logs" / "conversations.jsonl")
    assert len(entries) == 1
    entry = entries[0]
    assert entry["repaired"] is True
    assert len(entry["attempts"]) == 2
    assert entry["attempts"][0]["errors"]
    assert entry["attempts"][0]["raw"] is not None
    assert entry["attempts"][1]["errors"] == []
    assert entry["prompt_tokens"] == 300
    assert entry["output_tokens"] == 65
    assert entry["text"] == answer.text == "total: 910.75."
    assert model.calls == 2


def test_memory_ask_logs_with_memory_source(work_dir, tmp_path):
    memory = Memory()
    try:
        memory.remember(write_csv(tmp_path, SHOP, "shop.csv"))
        answer = memory.ask("Total sales?", BaselinePlanner())
        assert answer.status == "answered"
    finally:
        memory.close()

    entries = _read_jsonl(work_dir / "logs" / "conversations.jsonl")
    assert len(entries) == 1
    assert entries[0]["source"] == "memory"
    assert entries[0]["notes"] and entries[0]["notes"][0].startswith("From shop.csv")


def test_chat_turn_logged(work_dir, tmp_path):
    class ChatOnlyPlanner:
        name = "llm:chat-only"

        def propose(self, question, report, history=None, feedback=None):
            return Proposal("chat", None, "Hello! Ask me anything about this report.")

    session = Session(ChatOnlyPlanner())
    report = session.load(write_csv(tmp_path, SHOP))
    answer = session.ask(report.id, "Hello")
    assert answer.status == "chat"

    entries = _read_jsonl(work_dir / "logs" / "conversations.jsonl")
    assert len(entries) == 1
    assert entries[0]["status"] == "chat"
    assert entries[0]["plan"] is None
    assert entries[0]["sql"] == []
    assert entries[0]["text"] == "Hello! Ask me anything about this report."


def test_env_disable_and_custom_path(work_dir, tmp_path, monkeypatch, session, shop):
    monkeypatch.setenv("VERA_CONVERSATION_LOG", "off")
    session.ask(shop.id, "Total sales?")
    assert not (work_dir / "logs" / "conversations.jsonl").exists()

    custom = tmp_path / "custom" / "my_log.jsonl"
    monkeypatch.setenv("VERA_CONVERSATION_LOG", str(custom))
    session.ask(shop.id, "Total refunds?")
    assert custom.exists()
    entries = _read_jsonl(custom)
    assert len(entries) == 1 and entries[0]["question"] == "Total refunds?"


def test_direct_agent_ask_does_not_write_conversation_log(work_dir, session, shop):
    """`vera eval` calls `Agent.ask` directly and must never pollute the interactive log."""
    agent = Agent(session.store, BaselinePlanner())
    answer = agent.ask(shop, "Total sales?")
    assert answer.status == "answered"
    assert not (work_dir / "logs" / "conversations.jsonl").exists()


def test_default_metrics_do_not_contain_report_or_question(work_dir, monkeypatch, session, shop):
    monkeypatch.delenv("VERA_CONVERSATION_LOG", raising=False)
    answer = session.ask(shop.id, "Total sales?")
    assert answer.status == "answered"
    path = work_dir / "logs" / "metrics.jsonl"
    record, = _read_jsonl(path)
    assert record["schema"] == "turn-metrics-v1"
    assert record["status"] == "answered" and record["seconds"] >= 0
    assert set(record) == {"schema", "timestamp", "source", "status", "seconds", "attempts",
                           "checker_rejections", "repaired", "truncated", "prompt_tokens", "output_tokens"}
    assert "910.75" not in path.read_text() and "sales" not in path.read_text()
    assert not (work_dir / "logs" / "conversations.jsonl").exists()


def test_metrics_summary_ignores_debug_and_malformed_records(tmp_path):
    from vera.log import summarize_metrics

    p = tmp_path / "metrics.jsonl"
    row = {"schema": "turn-metrics-v1", "status": "answered", "seconds": 0.1,
           "checker_rejections": 1, "repaired": True}
    p.write_text(json.dumps(row) + "\n" + json.dumps(row | {"seconds": 0.3}) +
                 '\n{"question":"private"}\ninvalid\n', encoding="utf-8")
    result = summarize_metrics(p)
    assert result == {"turns": 2, "status_counts": {"answered": 2}, "checker_rejections": 2,
                      "repaired_turns": 2, "median_ms": 200.0, "p95_ms": 300.0, "invalid_records": 2}
