"""Score the AI model you have chosen: python -m evals.run_evals

It asks 12 data questions and checks each answer against a query written by hand,
then checks that 10 messages go to the right agent. The last data question can't be
answered from this data, so the right response is to say so.
"""

import json
from pathlib import Path

from langchain_core.messages import HumanMessage

from agent import settings
from agent.insights_analyst import build_insights_analyst, open_tables, run_query
from agent.lake import Lake
from agent.load_lake import load_lake
from agent.router import choose_agent

QUESTIONS = json.loads((Path(__file__).parent / "questions.json").read_text())


def same(expected, value):
    """True if two values match. 57.3 also matches 57.31 and 0.573."""
    if isinstance(expected, (int, float)) and isinstance(value, (int, float)):
        if isinstance(expected, int):
            return abs(expected - value) < 0.001
        return abs(expected - value) <= 0.051 or abs(expected - value * 100) <= 0.051
    return str(expected).lower() == str(value).lower()


def is_correct(item, out, con):
    if item["correct_sql"] is None:  # should refuse
        return bool(out["refused"])
    result = out.get("result")
    if not result or not result["rows"]:
        return False
    first_row = result["rows"][0]
    as_text = " | ".join(str(v) for v in first_row)
    if any(option.lower() in as_text.lower() for option in item.get("also_accept", [])):
        return True
    expected = run_query(con.cursor(), item["correct_sql"])["rows"][0]
    return all(any(same(e, v) for v in first_row) for e in expected)


def main():
    lake = Lake(mode="local")
    load_lake(lake)
    model = settings.get_model()
    analyst, con = build_insights_analyst(model, lake), open_tables(lake)
    print(f"Model: {settings.MODEL or 'demo mode (fixed rules, no AI)'}\n")

    data_score = 0
    for item in QUESTIONS["data_questions"]:
        out = analyst.invoke({"messages": [HumanMessage(item["question"])]})
        correct = is_correct(item, out, con)
        data_score += correct
        print(f"{'right' if correct else 'WRONG':<6} {item['question']}")
        if not correct:
            print(f"       SQL: {' '.join(out['sql'].split()) or '(none)'}")

    route_score = 0
    for text, agent in QUESTIONS["routing_questions"]:
        chosen = choose_agent(model, [HumanMessage(text)]).agent
        route_score += chosen == agent
        if chosen != agent:
            print(f"WRONG  \"{text}\" went to {chosen}, not {agent}")

    print(f"\nData questions: {data_score} of {len(QUESTIONS['data_questions'])} right")
    print(f"Routing:        {route_score} of {len(QUESTIONS['routing_questions'])} right")
    lake.server.stop()


if __name__ == "__main__":
    main()
