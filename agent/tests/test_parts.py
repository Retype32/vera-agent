"""Rows of one name in several parts of a table: kept to the part that is meant, or asked about."""

from __future__ import annotations

import pytest

from vera.agent import Agent
from vera.planner.base import Proposal
from vera.planner.scripted import ScriptedPlanner
from vera.report import ingest
from vera.store import Store

HEADED = ("Post,Staff,Hourly pay\nTotal posts,90,31\nDeck,50,12\nGalley,40,19\nOfficers,60,21\nDeck,33,8\n"
          "Galley,27,13\nCadets,30,10\nDeck,17,4\nGalley,13,6\n")
#: No part here is the whole.
HARBOURS = "Post,Staff,Hourly pay\nEastquay,,\nDeck,33,8\nGalley,27,13\nWestquay,,\nDeck,17,4\nGalley,13,6\n"
DECK = [{"col": "post", "op": "eq", "value": "Deck"}]


@pytest.fixture
def ask(tmp_path):
    def run(text, question, **step):
        path = tmp_path / "t.csv"
        path.write_text(text, encoding="utf-8")
        store = Store()
        plan = {"steps": [{"id": "a", **step}]}
        agent = Agent(store, ScriptedPlanner([Proposal("plan", plan=plan)] * 4), managerial=False, max_repairs=0)
        return agent.ask(ingest(store, path, use_library=False), question)
    return run


def _of(fn, col):
    return [{"fn": fn, "col": col, "as": "n"}]


def test_with_no_part_named_the_printed_whole_is_read_and_said(ask):
    answer = ask(HEADED, "How many staff are on Deck?", filter=DECK, measures=_of("sum", "staff"))
    assert answer.rows == [[50]]
    assert any("Total posts (row 3)" in note for note in answer.notes)
    assert "Total posts" in answer.read_as


def test_the_part_the_question_names_is_read(ask):
    for asked in ("How many staff on Deck are cadets?", "How many staff on Deck are Cadets in total?"):
        assert ask(HEADED, asked, filter=DECK, measures=_of("sum", "staff")).rows == [[17]]


def test_a_plan_that_gives_the_part_is_left_alone(ask):
    only = [*DECK, {"col": "part_of", "op": "eq", "value": "Officers"}]
    answer = ask(HEADED, "How many officers are on Deck?", filter=only, measures=_of("sum", "staff"))
    assert answer.rows == [[33]] and not answer.notes


def test_two_parts_side_by_side_are_not_read_from_the_whole(ask):
    answer = ask(HEADED, "How many staff on Deck are officers or cadets?", filter=DECK, measures=_of("sum", "staff"))
    assert answer.status != "answered" and not answer.rows


def test_each_figure_of_a_comparison_keeps_to_the_whole(ask):
    galley = [{"col": "post", "op": "eq", "value": "Galley"}]
    measures = [{"fn": "sum", "col": "staff", "filter": DECK, "as": "deck"},
                {"fn": "sum", "col": "staff", "filter": galley, "as": "galley"}]
    answer = ask(HEADED, "How many more staff has Deck than Galley?", measures=measures,
                 compute=[{"as": "more", "op": "sub", "left": "deck", "right": "galley"}])
    assert answer.rows[0][-1] == 10


def test_a_ranking_is_over_one_part(ask):
    top = {"group_by": ["post"], "order_by": [{"by": "n", "dir": "desc"}], "limit": 1}
    answer = ask(HEADED, "Which post has the most cadets?", measures=_of("sum", "staff"), **top)
    assert answer.rows == [["Deck", 17]]


def test_without_a_whole_the_person_is_asked_by_name(ask):
    answer = ask(HARBOURS, "How many staff are on Deck?", filter=DECK, measures=_of("sum", "staff"))
    assert answer.status == "clarify" and "Eastquay" in answer.text and "Westquay" in answer.text
    assert "rows 3, 6" in answer.text and "all of them together" in answer.text


def test_amounts_are_added_when_a_total_is_asked_for_but_rates_are_not(ask):
    asked = "What is the total {} for Deck?"
    assert ask(HARBOURS, asked.format("staff"), filter=DECK, measures=_of("sum", "staff")).rows == [[50]]
    rates = HARBOURS.replace("Hourly pay", "Average pay")
    answer = ask(rates, asked.format("average pay"), filter=DECK, measures=_of("sum", "average_pay"))
    assert answer.status == "clarify" and "together" not in answer.text


def test_a_list_of_events_under_sections_is_added_up(ask):
    events = ("Post,Staff,Hours\nShip: Alder,,\nDeck,3,8\nDeck,4,5\nGalley,2,7\nShip: Birch,,\nDeck,1,4\nDeck,6,6\n"
              "Galley,5,3\n")
    answer = ask(events, "How many staff were on Deck?", filter=DECK, measures=_of("sum", "staff"))
    assert answer.rows == [[14]]


def test_years_over_their_rows_are_parts_too(ask):
    years = HARBOURS.replace("Eastquay", "2031").replace("Westquay", "2032")
    assert ask(years, "How many staff were on Deck in 2032?", filter=DECK, measures=_of("sum", "staff")).rows == [[17]]
    answer = ask(years, "How many staff were on Deck?", filter=DECK, measures=_of("sum", "staff"))
    assert answer.status == "clarify" and "2031" in answer.text
