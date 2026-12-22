"""The loop: propose, check, repair, run, word. And what it refuses to do."""

from __future__ import annotations

from vera.agent import Agent
from vera.planner.base import Proposal
from vera.planner.scripted import ScriptedPlanner

TOTAL = {"steps": [{"id": "t", "measures": [{"fn": "sum", "col": "sales", "as": "total_sales"}]}]}


def agent_with(session, *proposals):
    planner = ScriptedPlanner(list(proposals))
    return Agent(session.store, planner), planner


def test_a_checked_plan_is_run_and_worded_from_the_result(session, shop):
    agent, _ = agent_with(session, Proposal("plan", plan=TOTAL))
    answer = agent.ask(shop, "total sales?")
    assert answer.status == "answered"
    assert answer.text == "total sales: 910.75."
    assert answer.rows == [["910.75"]]
    assert answer.trace[0]["sql"].startswith("WITH")
    assert answer.plan["answer"] == "t"


def test_rows_listed_carry_their_place_in_the_file(session, shop):
    plan = {"steps": [{"id": "s", "filter": [{"col": "refunds", "op": "gt", "value": 0}],
                       "select": ["store", "refunds"]}]}
    agent, _ = agent_with(session, Proposal("plan", plan=plan))
    answer = agent.ask(shop, "which sales had refunds?")
    assert answer.source_rows == [3, 5]
    assert [c["name"] for c in answer.columns] == ["_row", "store", "refunds"]


def test_a_refused_plan_goes_back_with_the_reasons_and_is_repaired(session, shop):
    bad = {"steps": [{"id": "t", "measures": [{"fn": "sum", "col": "takings", "as": "x"}]}]}
    agent, planner = agent_with(session, Proposal("plan", plan=bad), Proposal("plan", plan=TOTAL))
    answer = agent.ask(shop, "total takings?")
    assert answer.status == "answered"
    assert planner.calls[0]["feedback"] is None
    assert "no column 'takings'" in planner.calls[1]["feedback"][0]["message"]
    assert [a.errors != [] for a in answer.attempts] == [True, False]


def test_it_gives_up_after_three_tries_and_says_why(session, shop):
    bad = {"steps": [{"id": "t", "measures": [{"fn": "sum", "col": "store", "as": "x"}]}]}
    agent, planner = agent_with(session, *[Proposal("plan", plan=bad)] * 5)
    answer = agent.ask(shop, "add up the stores")
    assert answer.status == "cannot_answer"
    assert "cannot be applied to 'store'" in answer.text
    assert len(planner.calls) == 3


def test_a_name_the_report_does_not_hold_is_asked_about_not_guessed(session, shop):
    plan = {"steps": [{"id": "t", "filter": [{"col": "store", "op": "eq", "value": "Nort"}],
                       "measures": [{"fn": "sum", "col": "sales", "as": "x"}]}]}
    agent, _ = agent_with(session, *[Proposal("plan", plan=plan)] * 3)
    answer = agent.ask(shop, "total for Nort")
    assert answer.status == "clarify"
    assert "'Nort' is not a value of 'store'. Closest: North" in answer.text


def test_the_planner_may_decline(session, shop):
    agent, _ = agent_with(session, Proposal("cannot_answer", message="The report has no weather."))
    answer = agent.ask(shop, "what was the weather?")
    assert (answer.status, answer.text, answer.rows) == ("cannot_answer", "The report has no weather.", [])


def test_nothing_but_a_plan_can_reach_the_database(session, shop):
    hostile = [
        {"steps": [{"id": "t", "sql": "DROP TABLE x"}]},
        {"steps": [{"id": "t", "from": "information_schema.tables"}]},
        {"steps": [{"id": "t", "select": ["store\"; DROP TABLE x; --"]}]},
        {"steps": [{"id": "t", "measures": [{"fn": "read_csv", "col": "store", "as": "x"}]}]},
    ]
    for plan in hostile:
        agent, _ = agent_with(session, *[Proposal("plan", plan=plan)] * 3)
        assert agent.ask(shop, "q").status == "cannot_answer", plan
    # A hostile *value* is only ever a parameter: the query runs and matches nothing.
    plan = {"steps": [{"id": "t", "filter": [{"col": "cashier", "op": "contains",
                                              "value": "'; DROP TABLE r; --"}]}]}
    agent, _ = agent_with(session, Proposal("plan", plan=plan))
    answer = agent.ask(shop, "q")
    assert answer.status == "answered" and answer.rows == []
    assert session.store.has_table(shop.table)


def test_follow_ups_see_the_conversation(session, shop):
    north = {"steps": [{**TOTAL["steps"][0], "filter": [{"col": "store", "op": "eq", "value": "North"}]}]}
    planner = ScriptedPlanner([Proposal("plan", plan=TOTAL), Proposal("plan", plan=north)])
    session.agent = Agent(session.store, planner)
    session.ask(shop.id, "total sales?")
    session.ask(shop.id, "and for North?")
    assert [t.question for t in session.history[shop.id]] == ["total sales?", "and for North?"]


def test_ties_at_a_ranking_cutoff_are_mentioned(tmp_path, session):
    from tests.conftest import write_csv

    tied = """Rule,Seal,Diff
Retail,S1,50.00
Night Safe,S2,50.00
Change Order,S3,50.00
Retail,S4,-10.00
"""
    report = session.load(write_csv(tmp_path, tied, "ties.csv"))
    report.profile.row_label = "deposit"
    answer = session.ask(report.id, "which deposit has the largest diff?")
    assert answer.status == "answered"
    assert len(answer.rows) == 1
    assert any("2 other deposits tie at Diff = 50.00 (3 in all)" in note for note in answer.notes)


def test_a_report_whose_totals_do_not_add_up_says_so_beside_the_answer(session, tmp_path):
    rows = "Branch,Declared\nElm,100\nOak,1250\nAsh,300\nTotal,650\n"
    path = tmp_path / "declared.csv"
    path.write_text(rows, encoding="utf-8")
    answer = session.ask(session.load(path).id, "total declared")
    assert answer.status == "answered"
    note = next(n for n in answer.notes if "do not add up" in n)
    assert "rows add up to 1650, the report prints 650" in note

    path.write_text(rows.replace("1250", "250"), encoding="utf-8")
    sound = session.ask(session.load(path).id, "total declared")
    assert not any("add up" in n for n in sound.notes)


def test_a_model_that_stops_answering_is_said_in_words(session, shop):
    from vera.llm.ollama import ModelError

    class Gone:
        name = "llm:gone"

        def propose(self, *args):
            raise ModelError("no answer from the local model at http://127.0.0.1:11434: connection reset")

    answer = Agent(session.store, Gone()).ask(shop, "total sales?")
    assert answer.status == "cannot_answer"
    assert "The local language model did not answer" in answer.text
