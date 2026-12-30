"""A stand-in for the AI model, so the app runs with no key and no cost.

This is NOT AI. It follows fixed rules and only knows the questions in DEMO_QUERIES.
It plugs in exactly where a real model would, so everything else in the project
(the router, the tools, the approval step, the SQL check) is the real code.
"""

import json
import re
import uuid

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool

LATE_PCT = "round(100.0 * avg(is_late::int), 1) AS late_pct"

# (wording it recognises, SQL, what the SQL does)
DEMO_QUERIES = [
    (r"which shipping (method|mode)",
     f"SELECT shipping_mode, count(*) AS shipped_orders, {LATE_PCT}\n"
     "FROM orders\nWHERE NOT is_cancelled\nGROUP BY shipping_mode\nORDER BY late_pct DESC",
     "Works out the late rate for each shipping method."),
    (r"which regions?\b",
     f"SELECT region, count(*) AS shipped_orders, {LATE_PCT}\n"
     "FROM orders\nWHERE NOT is_cancelled\nGROUP BY region\nHAVING count(*) >= 1000\nORDER BY late_pct DESC",
     "Works out the late rate for each region with at least 1,000 orders."),
    (r"which (product )?categor|best.selling",
     "SELECT p.category, round(sum(i.line_total)) AS sales\n"
     "FROM order_items i\nJOIN orders o USING (order_id)\nJOIN products p USING (product_id)\n"
     "WHERE NOT o.is_cancelled\nGROUP BY p.category\nORDER BY sales DESC\nLIMIT 5",
     "Adds up sales for each category and keeps the top five."),
    (r"better or worse|late rate .*\byear",
     f"SELECT year(order_date) AS year, count(*) AS shipped_orders, {LATE_PCT}\n"
     "FROM orders\nWHERE NOT is_cancelled\nGROUP BY year\nORDER BY year",
     "Works out the late rate for each year."),
    (r"how many orders (were|are) late|what percentage of (shipped )?orders",
     "SELECT count(*) AS shipped_orders, count(*) FILTER (WHERE is_late) AS late_orders,\n"
     f"       {LATE_PCT}\nFROM orders\nWHERE NOT is_cancelled",
     "Counts shipped orders and how many were late."),
]


def choose_route(text):
    if re.search(r"\b(buckets?|files?|folder|save|delete|data ?lake)\b|\.(csv|txt|md|parquet)\b", text):
        return "datalake_dev", "it is about storage"
    if re.search(r"\b(web|online|internet|news|google|search for|look up)\b", text):
        return "web_researcher", "it needs a web search"
    if re.search(r"\b(late|orders?|deliver\w*|ship\w*|sales|sell\w*|region|categor\w*|products?|customers?)\b", text):
        return "insights_analyst", "it is about the delivery data"
    return "none", "none of the agents fits"


def plan_sql(text):
    for words, sql, note in DEMO_QUERIES:
        if re.search(words, text):
            return {"sql": sql, "note": note}
    return {"sql": "", "note": "Demo mode only knows a few questions. Add an AI model to ask anything."}


def choose_tool(text):
    """Turn a simple storage request into one tool call."""
    path = re.search(r"\b([\w/-]+\.(?:csv|txt|md|parquet))\b", text)
    path = path.group(1) if path else None
    bucket = re.search(r"(?:bucket (?:called |named )?|(?:in|from|to) (?:the )?)([a-z0-9][a-z0-9-]+)(?! *\.)\b", text)
    bucket = bucket.group(1) if bucket else None
    if re.search(r"\b(delete|remove)\b", text):
        if path and bucket:
            return "delete_file", {"bucket": bucket, "path": path}
        if bucket:
            return "delete_bucket", {"bucket": bucket}
    elif re.search(r"\b(create|make|new)\b", text) and bucket:
        return "create_bucket", {"bucket": bucket}
    elif "save" in text and bucket:
        return "save_last_result", {"bucket": bucket, "path": path or "result.csv"}
    elif re.search(r"\b(list|show|what)\b", text):
        if bucket and bucket not in ("the", "data", "lake"):
            return "list_files", {"bucket": bucket}
        return "list_buckets", {}
    return None, None


def explain(payload):
    """Put the first row of a result into words."""
    result = payload["result"]
    first = ", ".join(
        f"{name.replace('_', ' ')} {value}" for name, value in zip(result["columns"], result["rows"][0])
    )
    if result["total_rows"] == 1:
        return f"Result: {first}."
    return f"Top row of {result['total_rows']}: {first}."


class DemoModel(BaseChatModel):
    @property
    def _llm_type(self):
        return "demo-rules"

    def bind_tools(self, tools, **kwargs):
        return self.bind(tools=[convert_to_openai_tool(t) for t in tools])

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        offered = {t["function"]["name"] for t in kwargs.get("tools", [])}
        last = messages[-1]
        text = next((m.text for m in reversed(messages) if isinstance(m, HumanMessage)), "").lower()

        if "Route" in offered:
            agent, reason = choose_route(text)
            return self._call("Route", {"agent": agent, "reason": reason})
        if "SqlPlan" in offered:
            return self._call("SqlPlan", plan_sql(text))
        if isinstance(last, ToolMessage):  # the tool has run, or a person said no
            return self._say("OK, nothing was deleted." if last.status == "error" else last.text)
        if "web_search" in offered:
            return self._call("web_search", {"query": text})
        if "list_buckets" in offered:
            name, args = choose_tool(text)
            if name:
                return self._call(name, args)
            return self._say("Demo mode didn't understand that. Try \"create a bucket called reports\".")
        return self._say(explain(json.loads(last.text)))

    @staticmethod
    def _wrap(message):
        return ChatResult(generations=[ChatGeneration(message=message)])

    def _say(self, text):
        return self._wrap(AIMessage(text))

    def _call(self, name, args):
        call = {"name": name, "args": args, "id": f"call_{uuid.uuid4().hex[:8]}"}
        return self._wrap(AIMessage("", tool_calls=[call]))
