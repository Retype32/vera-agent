"""Of several rows with one name, the one for the whole is read, or the person is asked."""

from __future__ import annotations

import pytest

from vera.agent import Agent
from vera.planner.base import Proposal
from vera.planner.scripted import ScriptedPlanner
from vera.report import ingest
from vera.store import Store

#: One block for everybody and one for each half, with nothing in the rows that says so.
BLOCKS = ("Post,Staffed,Vacant\nPotters,1412,164\nGlazers,937,81\nPackers,2205,240\n"
          "Potters,803,97\nGlazers,415,33\nPackers,1290,151\n"
          "Potters,609,67\nGlazers,522,48\nPackers,915,89\n")
#: The same, with a heading over each block.
NAMED = ("Post,Staffed,Vacant\nTOTAL,,\nAll posts,2349,245\nPotters,1412,164\nGlazers,937,81\n"
         "Day shift,,\nAll posts,1218,130\nPotters,803,97\nGlazers,415,33\n"
         "Night shift,,\nAll posts,1131,115\nPotters,609,67\nGlazers,522,48\n")


@pytest.fixture
def ask(tmp_path):
    def run(text, question, **step):
        path = tmp_path / "t.csv"
        path.write_text(text, encoding="utf-8")
        store = Store()
        report = ingest(store, path, use_library=False)
        plan = {"steps": [{"id": "a", **step}]}
        return Agent(store, ScriptedPlanner([Proposal("plan", plan=plan)] * 3), managerial=False).ask(report, question)
    return run


def _is(column, value):
    return {"col": column, "op": "eq", "value": value}


def _sum(column):
    return [{"fn": "sum", "col": column, "as": "n"}]


def test_the_whole_is_read_when_the_blocks_have_no_name(ask):
    answer = ask(BLOCKS, "What is the total number of staffed posts for Glazers?", filter=[_is("post", "Glazers")],
                 measures=_sum("staffed"))
    assert answer.rows == [[937]]
    assert any("row 3" in note for note in answer.notes)


def test_a_question_about_one_part_is_not_given_the_whole(ask):
    answer = ask(BLOCKS, "How many posts are staffed by women, for Glazers?", filter=[_is("post", "Glazers")],
                 measures=_sum("staffed"))
    assert answer.status == "clarify"


def test_like_named_rows_that_do_not_add_up_are_asked_about(ask):
    apart = BLOCKS.replace("937,81", "701,52")
    question = "How many posts are staffed for Glazers?"
    assert ask(apart, question, filter=[_is("post", "Glazers")], measures=_sum("staffed")).status == "clarify"


def test_sales_of_one_thing_are_still_added_up(ask):
    sales = "Item,Units,Paid\nJug,30,210\nBowl,4,20\nJug,10,70\nCup,9,18\nJug,20,140\nVase,3,60\n"
    answer = ask(sales, "How many units of Jug were sold in total?", filter=[_is("item", "Jug")],
                 measures=_sum("units"))
    assert answer.rows == [[60]]


def test_the_section_for_the_whole_is_read(ask):
    answer = ask(NAMED, "What is the total staffed across all posts?", filter=[_is("post", "All posts")],
                 measures=_sum("staffed"))
    assert answer.rows == [[2349]]


def test_a_named_section_is_kept(ask):
    answer = ask(NAMED, "How many are staffed in all posts on the night shift?",
                 filter=[_is("post", "All posts"), _is("section", "Night shift")], measures=_sum("staffed"))
    assert answer.rows == [[1131]]


def test_the_whole_is_read_when_section_names_come_again(ask):
    twice = NAMED + ("Trainees,,\nAll posts,410,52\nPotters,250,31\nGlazers,160,21\n"
                     "Day shift,,\nAll posts,230,28\nPotters,140,17\nGlazers,90,11\n")
    answer = ask(twice, "How many are staffed in all posts?", filter=[_is("post", "All posts")],
                 measures=_sum("staffed"))
    assert answer.rows == [[2349]]


def test_the_whole_is_not_given_for_a_section_the_plan_missed(ask):
    answer = ask(NAMED, "How many potters work on the night shift?", filter=[_is("post", "Potters")],
                 measures=_sum("staffed"))
    assert answer.rows != [[1412]]
