"""The manager's brief and the categories: figures checked by hand, words checked by kind."""

from __future__ import annotations

from decimal import Decimal

import pytest

from vera import insights, synth
from vera.categorize import categorize
from vera.report import ingest
from vera.store import Store


def facts(brief, kind):
    return [f for f in brief.facts if f.kind == kind]


def test_headline_totals_and_the_difference_the_report_computes(session, shop):
    brief = insights.build(session.store, shop)
    assert brief.measure == "sales"
    head = facts(brief, "headline")[0]
    by_name = dict(zip([c["name"] for c in head.columns], head.rows[0], strict=True))
    assert by_name["rows"] == 6
    assert Decimal(by_name["sales"]) == Decimal("910.75")
    # net = sales − refunds: a difference the report computes is always in the headline.
    assert Decimal(by_name["net"]) == Decimal("875.75")
    assert "2026-03-02 to 2026-04-02" in head.text


def test_breakdown_ranks_members_with_shares_and_classes(session, shop):
    brief = insights.build(session.store, shop)
    store = next(f for f in facts(brief, "breakdown") if f.about[0] == "store")
    assert [r[0] for r in store.rows] == ["North", "South", "East"]
    assert [Decimal(r[1]) for r in store.rows] == [Decimal("430.5"), Decimal("420"), Decimal("60.25")]
    # 430.50 + 420.00 = 850.50 passes 80% of 910.75; East starts after it, before 95%.
    assert [r[4] for r in store.rows] == ["A", "A", "B"]
    assert store.rows[0][3] == "47.3"
    assert "North leads with 430.50 (47.3% of 910.75)" in store.text


def test_a_part_month_is_shown_but_not_compared(session, shop):
    trend = facts(insights.build(session.store, shop), "trend")[0]
    assert [r[0] for r in trend.rows] == ["2026-03", "2026-04"]
    assert [r[3] for r in trend.rows] == [True, False]
    assert "2026-04 is a part month" in trend.text
    assert "Too few whole months" in trend.text


def test_attention_names_a_dependency_and_a_decline(tmp_path):
    rows = ["Site,Day,Sales"]
    rows += [f"Alpha,2026-01-{d:02d},500" for d in range(1, 29)]
    rows += [f"Alpha,2026-02-{d:02d},300" for d in range(1, 29)]
    rows += [f"{site},2026-01-15,10" for site in ("Beta", "Gamma", "Delta")]
    path = tmp_path / "sites.csv"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    store = Store()
    report = ingest(store, path)
    brief = insights.build(store, report)
    attention = facts(brief, "attention")[0]
    assert "dependency: Alpha alone is" in attention.text
    # January 14,030, February 8,400: down 40.1%.
    assert "decline: the latest whole period (2026-02) is 40.1% below" in attention.text


@pytest.mark.parametrize("family, kind", [("sales", "sales"), ("stock", "inventory"), ("timesheets", "workforce"),
                                          ("ledger", "finance"), ("expenses", "expenses"), ("deposits", "cash")])
def test_every_made_up_report_is_put_in_its_kind(tmp_path, family, kind):
    written = synth.write(synth.make(family, 2), "plain", tmp_path, family)
    store = Store()
    report = ingest(store, written.path)
    assert categorize(report.profile, report.file_name).report == kind


def test_columns_get_categories_with_reasons(session, tmp_path):
    written = synth.write(synth.make("sales", 1), "preamble", tmp_path, "sales")
    report = session.load(written.path)
    found = categorize(report.profile, report.file_name)
    assert found.of("store") == "place"
    assert found.of("product") == "product"
    assert found.of("units") == "quantity"
    assert found.of("revenue") == "money"
    # A price is compared, never added up: the brief does not total it.
    assert found.of("unit_price") == "rate"
    brief = insights.build(session.store, report)
    assert "unit price" not in facts(brief, "headline")[0].text
    assert all(c.reasons for c in found.columns)


def test_no_question_the_evaluation_asks_is_taken_for_a_managerial_one():
    """The brief must not take over questions that name a figure: the planner answers those exactly."""
    for family in synth.FAMILIES:
        for seed in (0, 1, 2, 3, 7):
            for question in synth.make(family, seed).questions:
                assert insights.intent(question.text) is None, question.text


@pytest.mark.parametrize("question, intent", [
    ("How are we doing?", "overview"), ("Give me a summary", "overview"),
    ("What do you see on that report?", "overview"), ("Walk me through this report", "overview"),
    ("Explain that report", "overview"),
    ("What needs my attention?", "attention"), ("Any red flags?", "attention"),
    ("What is worth a look and why?", "attention"), ("Explain the audit findings", "attention"),
    ("Is revenue growing?", "trend"), ("Who are the top performers?", "breakdown"),
    ("How concentrated are sales?", "breakdown"), ("Can I trust these figures?", "trust"),
])
def test_managerial_questions_are_recognised(question, intent):
    assert insights.intent(question)[0] == intent


def test_the_agent_answers_a_manager_from_the_brief(session, shop):
    answer = session.ask(shop.id, "How are we doing?")
    assert answer.status == "answered"
    assert answer.planner == "briefing"
    assert "910.75" in answer.text
    assert all(step["sql"].startswith("SELECT") for step in answer.trace if step["sql"])


def test_a_named_group_narrows_the_brief(session, shop):
    answer = session.ask(shop.id, "Who are the top performers by cashier?")
    assert answer.status == "answered"
    assert "Sales by cashier: Cal leads with 420.00" in answer.text
    assert "by store" not in answer.text


def test_a_grouped_answer_carries_each_members_share(session, shop):
    answer = session.ask(shop.id, "total sales by store")
    assert answer.planner != "briefing"
    assert "North is 47.3% of the total shown." in answer.notes
    two_groups = session.ask(shop.id, "total sales by store and cashier")
    assert any("South / Cal is 46.1% of the total shown" in n for n in two_groups.notes)
    two_measures = session.ask(shop.id, "total sales and net by store")
    assert not any("of the total shown" in n for n in two_measures.notes)


def test_what_do_you_see_explains_worth_a_look_and_why(tmp_path):
    from vera.planner.baseline import BaselinePlanner
    from vera.session import Session

    from .test_audit import ledger

    text = ledger(["T9998,W03,Cashier 3,2026-03-28,9500.00"])
    text += text.splitlines()[1] + "\n"
    path = tmp_path / "audited.csv"
    path.write_text(text, encoding="utf-8")

    session = Session(BaselinePlanner())
    report = session.load(path)
    answer = session.ask(report.id, "What do you see on that report?")
    assert answer.status == "answered"
    assert answer.planner == "briefing"
    assert "### What is worth a look — and why" in answer.text
    assert "[HIGH]" in answer.text and "identical rows" in answer.text
    assert "Why it matters:" in answer.text
    assert "double export" in answer.text
    assert "unusual amounts" in answer.text


def test_grouped_findings_do_not_repeat_boilerplate_per_rule():
    from vera.answer import render_brief_explanation
    from vera.audit import WHY, Finding
    from vera.insights import Fact

    findings = [
        Finding("broken_pairing", "medium", "3 values of A seen with more than one B",
                "10 of 13 match.", ["a", "b"], [1, 2, 3], None, WHY["broken_pairing"]),
        Finding("broken_pairing", "medium", "2 values of C seen with more than one D",
                "11 of 13 match.", ["c", "d"], [4, 5], None, WHY["broken_pairing"]),
        Finding("broken_pairing", "medium", "4 values of E seen with more than one F",
                "9 of 13 match.", ["e", "f"], [6, 7], None, WHY["broken_pairing"]),
    ]
    text = render_brief_explanation([Fact("headline", "Headline", "100 rows.")], findings)
    assert text.count("Why it matters:") == 1
    assert "(3 findings)" in text


def test_check_figures_accepts_human_shorthands_and_blocks_fabricated_numbers():
    from vera.answer import check_figures

    verified = "Total processed 12,682,584.08; CASH OVERAGE 289,246.32 (60.3%); CASH SHORTAGE 146,610.52."
    # Valid human shorthands and clean percentage rounding pass in narrative prose mode.
    good = "Processed volume is about €12.7M, with CASH OVERAGE around €289k (60%) and CASH SHORTAGE near €146k."
    assert check_figures(good, [], allowed=verified, allow_shorthand=True) == []
    # Invented scaled or plain figures are still caught.
    assert check_figures("CASH OVERAGE was €999k.", [], allowed=verified, allow_shorthand=True) == ["999k"]
    assert check_figures("There were 777 hidden errors.", [], allowed=verified, allow_shorthand=True) == ["777"]
    # Strict mode (default, used on single-figure query wording) still rejects shorthands.
    assert check_figures("CASH OVERAGE was €289k.", [], allowed=verified) == ["289k"]


def test_conversational_followup_uses_verified_thread_memory_without_bot_refusal(tmp_path):
    from vera.planner.baseline import BaselinePlanner
    from vera.session import Session

    from .test_audit import ledger

    path = tmp_path / "audited.csv"
    path.write_text(ledger(["T9998,W03,Cashier 3,2026-03-28,9500.00"]), encoding="utf-8")

    class WarmAnalystChat:
        def __init__(self) -> None:
            self.calls = 0
            self.temps: list[float | None] = []
            self.prompts: list[str] = []

        def chat(self, messages, schema=None, *, temperature=None):
            self.calls += 1
            self.temps.append(temperature)
            self.prompts.append("\n".join(m["content"] for m in messages))
            if self.calls == 1:
                return (
                    "### What you are seeing\nThis file has 61 rows totalling 15,951.00.\n\n"
                    "### What is worth a look — and why\nThere is 1 row with unusual amounts."
                )
            return (
                "Happy to break that down further: out of the 61 rows totalling about 16k, "
                "that 1 unusual row stands far outside the normal spread, so it is the first thing to verify."
            )

    chat = WarmAnalystChat()
    session = Session(BaselinePlanner())
    session.agent.wording_chat = chat
    report = session.load(path)

    turn1 = session.ask(report.id, "What do you see on this report?")
    assert turn1.status == "answered"
    turn2 = session.ask(report.id, "Can you explain it more?")
    assert turn2.status == "chat"
    assert "Happy to break that down further" in turn2.text
    assert chat.temps == [0.4, 0.4]
    # Raw row cells must never appear in prompts to the analyst voice.
    assert all("T9998" not in p and "9500" not in p for p in chat.prompts)


def test_model_brief_explanation_never_sees_raw_rows_and_repairs_stray_figures(tmp_path):
    from vera.agent import Agent
    from vera.planner.baseline import BaselinePlanner
    from vera.report import ingest

    from .test_audit import ledger

    text = ledger(["T9998,W03,Cashier 3,2026-03-28,9500.00"])
    path = tmp_path / "audited.csv"
    path.write_text(text, encoding="utf-8")
    store = Store()
    report = ingest(store, path, use_library=False)

    seen_prompts: list[str] = []

    class FakeChat:
        def __init__(self) -> None:
            self.calls = 0
            self.last_stats = {"prompt_tokens": 200, "output_tokens": 90, "total_seconds": 1.2}

        def chat(self, messages, schema=None):
            self.calls += 1
            seen_prompts.append(messages[-1]["content"])
            if self.calls == 1:
                # First reply invents a stray number (777) that must be caught and repaired.
                return "I see 61 rows and 777 unexpected dollars in the report."
            return (
                "Here is what I see in audited.csv: there are 61 rows in total. "
                "Under Worth a look, there is 1 row with unusual amounts (robust z-score beyond 3.5), "
                "which is worth checking because it could be a typo or an unusually large entry."
            )

    chat = FakeChat()
    agent = Agent(store, BaselinePlanner(), wording_chat=chat)
    answer = agent.ask(report, "What do you see on that report?")
    assert answer.status == "answered"
    assert answer.planner == "briefing"
    assert chat.calls == 2
    assert "777" not in answer.text
    assert "robust z-score beyond 3.5" in answer.text
    assert "every figure was checked" in answer.notes[0]
    # Raw row identifiers and outlier cell values must never appear in the prompt sent to the model.
    assert "T9998" not in seen_prompts[0] and "9500" not in seen_prompts[0]
    assert len(answer.attempts) == 2


def test_model_brief_falls_back_to_code_if_stray_figure_persists(tmp_path):
    from vera.agent import Agent
    from vera.planner.baseline import BaselinePlanner
    from vera.report import ingest

    from .test_audit import ledger

    path = tmp_path / "audited.csv"
    path.write_text(ledger(["T9998,W03,Cashier 3,2026-03-28,9500.00"]), encoding="utf-8")
    store = Store()
    report = ingest(store, path, use_library=False)

    class BadChat:
        def chat(self, messages, schema=None):
            return "There are 999999 mystery errors here."

    agent = Agent(store, BaselinePlanner(), wording_chat=BadChat())
    answer = agent.ask(report, "Explain what is worth a look")
    assert answer.status == "answered"
    assert "999999" not in answer.text
    assert "### What is worth a look — and why" in answer.text
    assert "Why it matters:" in answer.text


@pytest.mark.parametrize("question", ["average sales by store", "top 2 stores by total sales"])
def test_no_share_is_given_of_something_that_is_not_the_whole(session, shop, question):
    # A sum of averages is nothing, and two stores are not all the sales.
    answer = session.ask(shop.id, question)
    assert answer.status == "answered"
    assert not any("of the total shown" in n for n in answer.notes)
