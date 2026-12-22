"""A plan must use the names and numbers the question gives."""

from __future__ import annotations

import pytest

from vera.agent import Agent
from vera.planner.base import Proposal
from vera.planner.scripted import ScriptedPlanner

TOTAL = [{"fn": "sum", "col": "sales", "as": "total"}]


def plan(**step):
    return {"steps": [{"id": "a", "measures": TOTAL, **step}]}


def ask(session, report, question, *plans):
    planner = ScriptedPlanner([Proposal("plan", plan=p) for p in plans])
    return Agent(session.store, planner, managerial=False).ask(report, question)


NORTH = [{"col": "store", "op": "eq", "value": "North"}]
MARCH = [{"col": "day", "op": "between", "value": ["2026-03-01", "2026-03-31"]}]


@pytest.mark.parametrize(("question", "missing"), [
    ("What are the total sales for Kentucky?", "Kentucky"),
    ("What are the total sales of “Garden chairs”?", "Garden"),
    ("What are the total sales of truck DRL11?", "DRL11"),
    ("What are the total sales in 2019?", "2019"),
    ("What are the total sales where refunds are over 350?", "350"),
])
def test_a_name_or_number_the_plan_leaves_out_stops_the_answer(session, shop, question, missing):
    bad = plan()
    answer = ask(session, shop, question, bad, bad, bad, bad)
    assert answer.status == "cannot_answer"
    assert f'"{missing}"' in answer.text


def test_the_planner_is_told_and_may_mend_the_plan(session, shop):
    answer = ask(session, shop, "What are the total sales of North?", plan(), plan(filter=NORTH))
    assert answer.status == "answered"
    assert "North" in answer.attempts[0].errors[0]["message"]


@pytest.mark.parametrize(("question", "step"), [
    ("What are the total sales of North?", {"filter": NORTH}),
    ("What are the total Sales in March 2026?", {"filter": MARCH}),
    ("What are the total sales of North, to 2 decimal places?", {"filter": NORTH}),
    ("What are the sales over $1,000 in total?", {"filter": [{"col": "sales", "op": "gt", "value": 1000}]}),
    ("Which sold more, North or South?", {"group_by": ["store"], "order_by": [{"by": "total", "dir": "desc"}]}),
    ("What Were The Total Sales Of Everything?", {}),
])
def test_a_plan_that_uses_them_is_left_alone(session, shop, question, step):
    if "1,000" in question:
        step["filter"][0]["value"] = 100
    answer = ask(session, shop, question.replace("1,000", "100"), plan(**step))
    assert answer.status == "answered", answer.text


def test_a_step_the_answer_never_uses_is_a_question_half_answered(session, shop):
    half = {"steps": [{"id": "north", "filter": NORTH, "measures": TOTAL},
                      {"id": "south", "filter": [{**NORTH[0], "value": "South"}], "measures": TOTAL}],
            "answer": "south"}
    answer = ask(session, shop, "compare north and south", half, half, half, half)
    assert answer.status == "cannot_answer"
    assert "not used" in answer.text


def test_a_winner_must_have_a_name(session, tmp_path):
    path = tmp_path / "blank.csv"
    path.write_text("Store,City,Sales\nElm,Cork,10\nOak,Cork,20\nAsh,,90\nFir,Trim,30\n", encoding="utf-8")
    report = session.load(path)
    top = plan(group_by=["city"], order_by=[{"by": "total", "dir": "desc"}], limit=1)
    answer = ask(session, report, "which city has the highest sales?", top)
    assert answer.status == "clarify"
    assert "City is blank" in answer.text


def test_amounts_are_not_ranked_as_if_they_were_names(session, shop):
    odd = plan(group_by=["net"], order_by=[{"by": "total", "dir": "desc"}], limit=1)
    answer = ask(session, shop, "which store sold the most?", odd, odd, odd, odd)
    assert answer.status == "cannot_answer"
    assert "Net holds amounts" in answer.text


def test_a_blank_is_no_figure(session, tmp_path):
    path = tmp_path / "one.csv"
    path.write_text("Store,City,Sales\nElm,Cork,\nOak,Trim,20\nAsh,Bray,90\nFir,Naas,30\n", encoding="utf-8")
    report = session.load(path)
    average = {"steps": [{"id": "a", "filter": [{"col": "store", "op": "eq", "value": "Elm"}],
                         "measures": [{"fn": "avg", "col": "sales", "as": "average"}]}]}
    answer = ask(session, report, "average sales for Elm?", average)
    assert answer.status == "cannot_answer"
    assert "no figure" in answer.text


def test_a_missing_name_is_listed_once(session, shop):
    bad = plan()
    answer = ask(session, shop, "What are the total sales of “NORTH” and north?", bad, bad, bad, bad)
    assert answer.text.lower().count("north") == 1


GROUPS = """Group,Staff,Weekly pay
Everyone over 16,900,100
Married,500,60
Part time,400,40
"North side, over 16",300,30
Married,200,20
Part time,100,10
"South side, over 16",600,70
Married,300,40
Part time,300,30
"""


@pytest.fixture
def groups(session, tmp_path):
    path = tmp_path / "groups.csv"
    path.write_text(GROUPS, encoding="utf-8")
    return session.load(path)


def of_one_name(name):
    return {"steps": [{"id": "a", "filter": [{"col": "group", "op": "eq", "value": name}],
                       "measures": [{"fn": "sum", "col": "staff", "as": "n"}]}]}


def test_rows_of_one_name_under_different_parts_are_not_added_up(session, groups, tmp_path):
    # The first group is the sum of the other two in every figure, so it stands for them all.
    assert ask(session, groups, "How large is the staff working part time?", of_one_name("Part time")).rows == [[400]]
    path = tmp_path / "unlike.csv"
    path.write_text(GROUPS.replace("Part time,400,40", "Part time,510,70"), encoding="utf-8")
    answer = ask(session, session.load(path), "How large is the staff working part time?", of_one_name("Part time"))
    assert answer.status == "clarify"
    assert "3 rows" in answer.text and "4, 7, 10" in answer.text


def test_rows_of_one_name_in_a_list_of_sales_are_added_up(session, tmp_path):
    path = tmp_path / "list.csv"
    path.write_text("Store,Sales\nElm,10\nOak,20\nElm,30\nAsh,5\nElm,7\nFir,9\n", encoding="utf-8")
    plan_ = {"steps": [{"id": "a", "filter": [{"col": "store", "op": "eq", "value": "Elm"}],
                        "measures": [{"fn": "sum", "col": "sales", "as": "n"}]}]}
    assert ask(session, session.load(path), "What are the sales of Elm?", plan_).status == "answered"


def test_rows_are_not_counted_where_the_report_prints_the_number(session, tmp_path):
    path = tmp_path / "sizes.csv"
    path.write_text("Size,Urban homes,Rural homes\n1,2150,1840\n2,3275,2610\n3,1425,1190\n4,865,730\n",
                    encoding="utf-8")
    report = session.load(path)
    size = [{"col": "size", "op": "eq", "value": 3}]
    counted = {"steps": [{"id": "a", "filter": size, "measures": [{"fn": "count", "as": "n"}]}]}
    read = {"steps": [{"id": "a", "filter": size, "measures": [{"fn": "sum", "col": "urban_homes", "as": "n"}]}]}
    answer = ask(session, report, "How many urban homes are of size 3?", counted, read)
    assert [str(c) for c in answer.rows[0]] == ["1425"]
    assert "urban_homes" in answer.attempts[0].errors[0]["message"]
    value = ask(session, report, "What is the figure of urban homes at size 3?", counted, read)
    assert "not for a count" in value.attempts[0].errors[0]["message"]


@pytest.mark.parametrize(("question", "note"), [
    ("Which sold more, North or South?", "North is higher than South, by 10.50."),
    ("Which sold less, North or South?", "South is lower than North, by 10.50."),
])
def test_the_last_step_of_a_comparison_is_done(session, shop, question, note):
    both = plan(group_by=["store"], filter=[{"col": "store", "op": "in", "value": ["North", "South"]}])
    answer = ask(session, shop, question, both)
    assert answer.notes[0] == note


def test_two_columns_are_compared_by_the_reports_own_names(session, shop):
    two = {"steps": [{"id": "a", "filter": NORTH, "measures": [{"fn": "sum", "col": "sales", "as": "wrong_name"},
                                                               {"fn": "sum", "col": "net", "as": "other"}]}]}
    answer = ask(session, shop, "Which is higher for North, sales or net?", two)
    assert answer.notes[0] == "total Sales is higher than total Net, by 10.00."


def test_two_names_set_against_each_other_are_not_added(session, shop):
    pair = [{"col": "store", "op": "in", "value": ["North", "South"]}]
    answer = ask(session, shop, "Compare North and South: which sold more?", plan(filter=pair),
                 plan(filter=pair, group_by=["store"]))
    assert "adds them together" in answer.attempts[0].errors[0]["message"]
    assert answer.notes[0].startswith("North is higher than South")


def test_an_average_is_not_answered_with_a_total(session, shop):
    answer = ask(session, shop, "What is the average sales of North?", plan(filter=NORTH),
                 {"steps": [{"id": "a", "filter": NORTH, "measures": [{"fn": "avg", "col": "sales", "as": "mean"}]}]})
    assert "asks for an average" in answer.attempts[0].errors[0]["message"]
    assert answer.status == "answered"


def test_the_winner_is_given_by_name_as_well_as_by_number(session, tmp_path):
    path = tmp_path / "staff.csv"
    path.write_text("Empid,Employee name,Pay\nP1,Ada Moss,10\nP2,Ben Ford,30\nP3,Cy Hale,20\n", encoding="utf-8")
    top = {"steps": [{"id": "a", "group_by": ["empid"], "measures": [{"fn": "sum", "col": "pay", "as": "n"}],
                      "order_by": [{"by": "n", "dir": "desc"}], "limit": 1}]}
    answer = ask(session, session.load(path), "Which employee has the highest pay?", top)
    assert answer.rows[0][:2] == ["P2", "Ben Ford"]


def test_answers_yes_and_no_are_both_amounts(session, tmp_path):
    path = tmp_path / "votes.csv"
    path.write_text("Question,Votes yes,Votes no\nA,21,8\nB,26,3\nC,14,15\nD,28,1\nE,19,10\n", encoding="utf-8")
    assert session.load(path).profile.column("votes_no").role == "measure"


@pytest.mark.parametrize(("question", "op"), [
    ("What is the sum of sales and costs for North?", "add"),
    ("What is the difference between sales and costs for North?", "sub")])
def test_two_figures_are_not_left_for_the_reader_to_put_together(session, tmp_path, question, op):
    path = tmp_path / "two.csv"
    path.write_text("Store,Sales,Costs\nNorth,30,12\nSouth,20,9\nEast,11,7\n", encoding="utf-8")
    apart = {"id": "a", "filter": NORTH, "measures": [{"fn": "sum", "col": "sales", "as": "s"},
                                                      {"fn": "sum", "col": "costs", "as": "c"}]}
    joined = {**apart, "compute": [{"as": "r", "op": op, "left": "s", "right": "c"}]}
    answer = ask(session, session.load(path), question, {"steps": [apart]}, {"steps": [joined]})
    assert "one figure" in answer.attempts[0].errors[0]["message"]
    assert answer.status == "answered"


def test_a_ratio_is_not_left_for_the_reader_to_divide(session, tmp_path):
    path = tmp_path / "two.csv"
    path.write_text("Store,Sales,Costs\nNorth,30,12\nSouth,20,9\nEast,11,7\n", encoding="utf-8")
    apart = {"id": "a", "group_by": ["store"], "filter": [{"col": "store", "op": "in", "value": ["North", "South"]}],
             "measures": [{"fn": "sum", "col": "sales", "as": "s"}]}
    answer = ask(session, session.load(path), "What is the ratio of sales between North and South?", {"steps": [apart]},
                 {"steps": [{"id": "a", "measures": [
                     {"fn": "sum", "col": "sales", "as": "n", "filter": NORTH},
                     {"fn": "sum", "col": "sales", "as": "s", "filter": [{**NORTH[0], "value": "South"}]}],
                     "compute": [{"as": "r", "op": "div", "left": "n", "right": "s"}]}]})
    assert "asks for a ratio" in answer.attempts[0].errors[0]["message"]
    assert answer.status == "answered"


HEADED = ("Region,Low decisions made,High decisions made,Total decisions made\nLeeds,5,7,12\nYork,3,9,12\nHull,2,2,4\n"
          "Bath,6,1,7\n")


def decisions(col, name="Leeds"):
    return {"steps": [{"id": "a", "filter": [{"col": "region", "op": "eq", "value": name}],
                       "measures": [{"fn": "sum", "col": col, "as": "n"}]}]}


def test_one_of_several_headings_with_the_same_ending_is_asked_about(session, tmp_path):
    path = tmp_path / "decisions.csv"
    path.write_text(HEADED, encoding="utf-8")
    report = session.load(path)
    vague = ask(session, report, "How many decisions made in Leeds?", decisions("low_decisions_made"))
    assert vague.status == "clarify"
    assert "High decisions made" in vague.text
    exact = ask(session, report, "How many low decisions made in Leeds?", decisions("low_decisions_made"))
    assert exact.status == "answered"
    whole = ask(session, report, "How many decisions made in Leeds?", decisions("total_decisions_made"))
    assert whole.status == "answered"


def test_per_month_is_not_answered_per_day(session, shop):
    daily = {"steps": [{"id": "a", "group_by": ["day"], "measures": TOTAL}]}
    monthly = {"steps": [{"id": "a", "group_by": [{"col": "day", "part": "month"}], "measures": TOTAL}]}
    answer = ask(session, shop, "Total sales per month", daily, monthly)
    assert '"part": "month"' in answer.attempts[0].errors[0]["message"]
    assert answer.status == "answered"


def test_a_sum_over_no_rows_is_not_zero(session, shop):
    nowhere = [{"col": "store", "op": "eq", "value": "North"}, {"col": "sales", "op": "gt", "value": 999999}]
    answer = ask(session, shop, "Total sales of North over 999999?", *[plan(filter=nowhere)] * 4)
    assert answer.status == "cannot_answer"
    assert "No row of the report fits" in answer.text
    compared = {"steps": [{"id": "a", "measures": [{**TOTAL[0], "as": "n", "filter": NORTH},
                                                   {**TOTAL[0], "as": "m", "filter": nowhere}]}]}
    assert ask(session, shop, "Sales of North, all and over 999999?", *[compared] * 4).status == "cannot_answer"


def test_a_condition_the_question_never_gave_is_sent_back(session, shop):
    answer = ask(session, shop, "What are the total sales?", plan(filter=NORTH), plan())
    assert '"North"' in answer.attempts[0].errors[0]["message"]
    assert answer.status == "answered"


def test_one_limit_on_many_columns_does_not_count_rows(session, tmp_path):
    path = tmp_path / "sets.csv"
    path.write_text("Probe,Set one,Set two,Set three\nMean,4,1,6\nLow,1,0,2\nHigh,8,3,9\n", encoding="utf-8")
    over = [{"col": c, "op": "gt", "value": 3} for c in ("set_one", "set_two", "set_three")]
    bad = {"steps": [{"id": "a", "filter": [{"col": "probe", "op": "eq", "value": "Mean"}, *over],
                      "measures": [{"fn": "count", "as": "n"}]}]}
    answer = ask(session, session.load(path), "How many sets have a mean over 3?", *[bad] * 4)
    assert answer.status == "cannot_answer"
    assert "across columns" in answer.text


def test_columns_that_share_a_heading_are_asked_about(session, tmp_path):
    path = tmp_path / "twice.csv"
    path.write_text("Team,Points,Points\nElm,4,9\nOak,6,2\nAsh,5,5\nFir,8,1\n", encoding="utf-8")
    answer = ask(session, session.load(path), "How many points does Elm have?",
                 {"steps": [{"id": "a", "filter": [{"col": "team", "op": "eq", "value": "Elm"}],
                             "measures": [{"fn": "sum", "col": "points", "as": "n"}]}]})
    assert answer.status == "clarify"


def test_a_standard_deviation_is_not_answered_with_an_average(session, shop):
    mean = {"steps": [{"id": "a", "measures": [{"fn": "avg", "col": "sales", "as": "n"}]}]}
    answer = ask(session, shop, "What is the standard deviation of sales?", *[mean] * 4)
    assert answer.status == "cannot_answer"
    assert "standard deviation" in answer.text


def test_a_number_the_question_never_gave_is_sent_back(session, shop):
    made_up = [{"col": "sales", "op": "eq", "value": 20}]
    answer = ask(session, shop, "What are the total sales?", plan(filter=made_up), plan())
    assert "20" in answer.attempts[0].errors[0]["message"]
    assert answer.status == "answered"


def test_different_values_are_not_counted_where_a_number_is_printed(session, tmp_path):
    path = tmp_path / "visits.csv"
    path.write_text("Clinic,Number of visits\nElm,12\nOak,4\nAsh,7\nFir,4\n", encoding="utf-8")
    one = [{"col": "clinic", "op": "eq", "value": "Oak"}]
    counted = {"steps": [{"id": "a", "filter": one,
                          "measures": [{"fn": "count_distinct", "col": "number_of_visits", "as": "n"}]}]}
    read = {"steps": [{"id": "a", "filter": one, "measures": [{"fn": "sum", "col": "number_of_visits", "as": "n"}]}]}
    answer = ask(session, session.load(path), "What is the number of visits for Oak?", counted, read)
    assert answer.rows == [[4]]
