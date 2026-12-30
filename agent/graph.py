"""Joins it all together: message -> router -> one of three agents -> reply."""

from typing import Annotated, TypedDict

from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import Command

from agent.datalake_dev import build_datalake_dev
from agent.insights_analyst import build_insights_analyst
from agent.router import choose_agent
from agent.web_researcher import build_web_researcher

HISTORY = 5  # recent messages the agents see: the question plus two earlier exchanges

HELP = (
    "I can answer questions about the delivery data, look after files in the data lake, "
    "or search the web. Try: \"Which shipping method is late most often?\""
)


class State(TypedDict, total=False):
    messages: Annotated[list, add_messages]
    agent: str            # who handled the last message
    steps: list           # what happened, in order, for the screen
    sql: str              # the analyst's query for this message
    result: dict          # the analyst's table for this message
    last_result: dict     # the most recent table, kept so it can be saved to the lake


def tool_steps(messages):
    """List the tools an agent used, in order."""
    return [
        f"{call['name']}({', '.join(f'{k}={v!r}' for k, v in call['args'].items())})"
        for message in messages
        for call in getattr(message, "tool_calls", None) or []
    ]


def build_graph(model, lake):
    analyst = build_insights_analyst(model, lake)
    researcher = build_web_researcher(model)

    def router(state):
        route = choose_agent(model, state["messages"][-HISTORY:])
        return {
            "agent": route.agent,
            "steps": [f"Router chose {route.agent}: {route.reason}"],
            "sql": "",
            "result": None,
        }

    def insights_analyst(state):
        out = analyst.invoke({"messages": state["messages"][-HISTORY:]})
        steps = [f"Wrote SQL: {out['note']}"]
        if out["tries"] > 1:
            steps.append("The first query failed, so it wrote another")
        if out["refused"]:
            steps.append(f"Stopped before running: {out['refused']}")
        elif out["error"]:
            steps.append("The query failed")
        else:
            count = len(out["result"]["rows"])
            steps.append(f"Safety check passed, query returned {count} row{'' if count == 1 else 's'}")
        update = {
            "messages": [AIMessage(out["answer"])],
            "steps": state["steps"] + steps,
            "sql": out["sql"],
        }
        if out.get("result"):
            update["result"] = update["last_result"] = out["result"]
        return update

    def datalake_dev(state):
        recent = state["messages"][-HISTORY:]
        out = build_datalake_dev(model, lake, state.get("last_result")).invoke({"messages": recent})
        new = out["messages"][len(recent):]
        return {
            "messages": [AIMessage(new[-1].text)],
            "steps": state["steps"] + tool_steps(new),
        }

    def web_researcher(state):
        recent = state["messages"][-HISTORY:]
        new = researcher.invoke({"messages": recent})["messages"][len(recent):]
        return {
            "messages": [AIMessage(new[-1].text)],
            "steps": state["steps"] + tool_steps(new),
        }

    def none(state):
        return {"messages": [AIMessage(HELP)]}

    graph = StateGraph(State)
    agents = [insights_analyst, datalake_dev, web_researcher, none]
    graph.add_node("router", router)
    graph.add_edge(START, "router")
    for agent in agents:
        graph.add_node(agent.__name__, agent)
        graph.add_edge(agent.__name__, END)
    graph.add_conditional_edges("router", lambda s: s["agent"], [a.__name__ for a in agents])
    return graph.compile(checkpointer=InMemorySaver())


# ---------- how the app talks to the graph ----------

def ask(graph, text, chat_id="main"):
    return graph.invoke(
        {"messages": [("user", text)]}, {"configurable": {"thread_id": chat_id}}
    )


def waiting_for_approval(out):
    """Return the deletions waiting for a yes or no, as a list of plain sentences."""
    return [
        f"delete the {action['name'].removeprefix('delete_')} {'/'.join(str(v) for v in action['args'].values())}"
        for pause in out.get("__interrupt__", [])
        for action in pause.value["action_requests"]
    ]


def answer_approval(graph, out, approved, chat_id="main"):
    decision = {"type": "approve"} if approved else {
        "type": "reject",
        "message": "The user said no. Don't try again. Tell them nothing was deleted.",
    }
    count = len(waiting_for_approval(out))
    return graph.invoke(
        Command(resume={"decisions": [decision] * count}), {"configurable": {"thread_id": chat_id}}
    )
