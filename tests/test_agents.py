"""The whole flow, from message to reply."""

import pytest

from agent import web_researcher
from agent.demo_model import DemoModel
from agent.graph import answer_approval, ask, build_graph, waiting_for_approval
from agent.settings import CLEAN_BUCKET

ANALYST = ("Route", {"agent": "insights_analyst", "reason": "data"})
LAKE_DEV = ("Route", {"agent": "datalake_dev", "reason": "storage"})
WEB = ("Route", {"agent": "web_researcher", "reason": "web"})


@pytest.mark.parametrize("text, agent", [
    ("How many orders were late?", "insights_analyst"),
    ("create a bucket called reports", "datalake_dev"),
    ("search the web for parcel news", "web_researcher"),
    ("hello", "none"),
])
def test_router_sends_each_message_to_one_agent(lake, monkeypatch, text, agent):
    monkeypatch.setattr(web_researcher, "search_the_web", lambda q: [])
    assert ask(build_graph(DemoModel(), lake), text)["agent"] == agent


def test_numbers_match_the_late_delivery_project(lake):
    graph = build_graph(DemoModel(), lake)
    assert ask(graph, "How many orders were late?")["result"]["rows"] == [[62897, 36048, 57.3]]
    assert ask(graph, "Which shipping method is late most?")["result"]["rows"] == [
        ["First Class", 9602, 100.0], ["Second Class", 12256, 80.0],
        ["Same Day", 3407, 48.4], ["Standard Class", 37632, 39.8],
    ]


def test_result_can_be_saved_to_the_lake(lake):
    graph = build_graph(DemoModel(), lake)
    ask(graph, "Which shipping method is late most?")
    ask(graph, "create a bucket called reports")
    ask(graph, "save that to reports as late.csv")
    saved = lake.read_file("reports", "late.csv").decode().splitlines()
    assert saved[0] == "shipping_mode,shipped_orders,late_pct"
    assert saved[1] == "First Class,9602,100.0"


@pytest.mark.parametrize("approved, files_left", [(False, 1), (True, 0)])
def test_deleting_waits_for_a_person(lake, approved, files_left):
    lake.create_bucket("reports")
    lake.put_file("reports", "a.txt", "x")
    graph = build_graph(DemoModel(), lake)
    out = ask(graph, "delete a.txt from reports")
    assert waiting_for_approval(out) == ["delete the file reports/a.txt"]
    assert len(lake.list_files("reports")) == 1  # nothing has happened yet
    out = answer_approval(graph, out, approved)
    assert not waiting_for_approval(out)
    assert len(lake.list_files("reports")) == files_left
    assert ("nothing was deleted" in out["messages"][-1].text) == (not approved)


def test_source_tables_survive_an_approved_delete(lake):
    graph = build_graph(DemoModel(), lake)
    out = ask(graph, "delete orders/orders.parquet from clean")
    out = answer_approval(graph, out, True)
    assert "can't change it" in out["messages"][-1].text
    assert "orders/orders.parquet" in dict(lake.list_files(CLEAN_BUCKET))


def test_failed_sql_gets_one_more_try(lake, scripted):
    model = scripted(
        ANALYST,
        ("SqlPlan", {"sql": "SELECT count(*) AS n FROM orders WHERE colour = 'red'", "note": "count"}),
        ("SqlPlan", {"sql": "SELECT count(*) AS n FROM orders", "note": "count"}),
        "There are 65752 orders.",
    )
    out = ask(build_graph(model, lake), "How many orders?")
    assert out["result"]["rows"] == [[65752]]
    assert "Error" in model.seen[2][-1].text  # the model was shown what went wrong


def test_second_failure_stops(lake, scripted):
    bad = ("SqlPlan", {"sql": "SELECT nothing_here FROM orders", "note": "x"})
    out = ask(build_graph(scripted(ANALYST, bad, bad), lake), "How many orders?")
    assert "failed twice" in out["messages"][-1].text
    assert not out["result"]


def test_unsafe_sql_from_the_model_never_runs(lake, scripted):
    model = scripted(ANALYST, ("SqlPlan", {"sql": "DROP TABLE orders", "note": "x"}))
    out = ask(build_graph(model, lake), "Drop the orders table")
    assert "didn't run the query" in out["messages"][-1].text


def test_invented_number_gets_a_warning(lake, scripted):
    model = scripted(
        ANALYST,
        ("SqlPlan", {"sql": "SELECT count(*) AS n FROM orders", "note": "count"}),
        "There are 65752 orders, up 12% on last year.",
    )
    out = ask(build_graph(model, lake), "How many orders?")
    assert "Check this answer: 12 is not in the table" in out["messages"][-1].text


def test_web_researcher_can_search_twice(lake, scripted, monkeypatch):
    searches = []

    def fake_search(query):
        searches.append(query)
        return [{"title": "T", "href": "https://example.com", "body": "B"}]

    monkeypatch.setattr(web_researcher, "search_the_web", fake_search)
    model = scripted(
        WEB, ("web_search", {"query": "one"}), ("web_search", {"query": "two"}), "Done. https://example.com",
    )
    out = ask(build_graph(model, lake), "Look something up")
    assert searches == ["one", "two"]
    assert out["messages"][-1].text.startswith("Done")


def test_endless_loop_is_stopped(lake, scripted):
    model = scripted(LAKE_DEV, *[("list_buckets", {})] * 20)
    out = ask(build_graph(model, lake), "Loop forever")
    assert len([s for s in out["steps"] if s.startswith("list_buckets")]) == 8


def test_model_that_skips_the_choice_is_handled(lake, scripted):
    assert ask(build_graph(scripted("I refuse to choose"), lake), "hi")["agent"] == "none"
