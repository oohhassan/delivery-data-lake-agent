"""The insights analyst: turns a question into SQL, checks it, runs it and explains the result.

    enrich -> write_sql -> check_sql -> run_sql -> explain
                  ^            |           |
                  |            v           |
                  |     END if unsafe      |
                  +---- one more try if the SQL fails
"""

import datetime
import decimal
import io
import json
import re
import threading
from typing import TypedDict

import duckdb
import pyarrow.parquet as pq
import sqlglot
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field
from sqlglot import exp

from agent.settings import CLEAN_BUCKET, TABLES

MAX_ROWS = 200
MAX_SECONDS = 20
MAX_TRIES = 2

SQL_PROMPT = """You write one DuckDB SQL query that answers the user's question.

- Read only the tables described below, and follow the rules in the data dictionary.
- Write a single SELECT. WITH is fine. Never change data.
- Round percentages to 1 decimal place and give every column a clear name.
- If the tables can't answer the question, leave sql empty and say why.

{context}"""

EXPLAIN_PROMPT = """You explain a query result to someone who doesn't know SQL.

Answer the question in one to three short sentences. Use only numbers that appear in the
result, written the same way. Don't guess at causes the data doesn't show."""


class SqlPlan(BaseModel):
    """The SQL that answers the question."""

    sql: str = Field(description="One SELECT query, or empty if the tables can't answer")
    note: str = Field(description="One sentence: what the query does, or why it can't be done")


class AnalystState(TypedDict, total=False):
    messages: list       # the conversation so far; the last one is the question
    context: str         # tables, columns, sample rows and the data dictionary
    sql: str
    note: str
    refused: str         # why the SQL was not allowed to run
    error: str           # why the SQL failed when it ran
    tries: int
    result: dict         # {"columns": [...], "rows": [...], "cut_off": bool}
    answer: str


# ---------- the safety check ----------

def why_not_safe(sql):
    """Return the reason this SQL must not run, or an empty string if it is fine."""
    try:
        statements = sqlglot.parse(sql, read="duckdb")
    except sqlglot.errors.SqlglotError:
        return "the SQL could not be read"
    if len(statements) != 1 or statements[0] is None:
        return "only one query is allowed at a time"
    query = statements[0]
    if not isinstance(query, exp.Query):
        return "only SELECT queries are allowed"
    if query.find(exp.Insert, exp.Update, exp.Delete, exp.Create, exp.Drop, exp.Into):
        return "the query tries to change data"

    named_in_query = {cte.alias.lower() for cte in query.find_all(exp.CTE)}
    for table in query.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            return "it reads from a function, not a table"
        name = table.name.lower()
        if table.db or (name not in TABLES and name not in named_in_query):
            return f"'{table.sql(dialect='duckdb')}' is not one of the lake's tables"
    return ""


# ---------- helpers ----------

def open_tables(lake):
    """Load the lake's tables into an in-memory DuckDB, then lock it down."""
    con = duckdb.connect(":memory:")
    for table in TABLES:
        data = pq.read_table(io.BytesIO(lake.read_file(CLEAN_BUCKET, f"{table}/{table}.parquet")))
        con.register("incoming", data)
        con.execute(f"CREATE TABLE {table} AS SELECT * FROM incoming")
        con.unregister("incoming")
    # A second lock, in case a bad query ever gets past the check above:
    # no reading files, no internet, and no changing these settings back.
    con.execute("SET enable_external_access = false")
    con.execute("SET python_enable_replacements = false")
    con.execute("SET lock_configuration = true")
    return con


def plain(value):
    """Turn database values into plain Python values that are easy to show and save."""
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, datetime.datetime) and value.time() == datetime.time():
        return value.date().isoformat()
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat(sep=" ") if isinstance(value, datetime.datetime) else value.isoformat()
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def run_query(con, sql):
    timer = threading.Timer(MAX_SECONDS, con.interrupt)
    timer.start()
    try:
        cursor = con.execute(sql)
        columns = [c[0] for c in cursor.description]
        rows = cursor.fetchmany(MAX_ROWS + 1)
    finally:
        timer.cancel()
    return {
        "columns": columns,
        "rows": [[plain(v) for v in row] for row in rows[:MAX_ROWS]],
        "cut_off": len(rows) > MAX_ROWS,
    }


def numbers_not_in_result(answer, question, result):
    """Find numbers in the written answer that are not in the table or the question.

    AI models sometimes invent figures. This catches it, so the reader gets a warning.
    """
    def numbers(text):
        return [n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)]

    allowed = set(numbers(question)) | {str(len(result["rows"]))}
    values = []
    for row in result["rows"]:
        for value in row:
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                values.append(abs(float(value)))
            elif isinstance(value, str):
                allowed |= set(numbers(value))
    missing = []
    for number in numbers(answer):
        places = len(number.split(".")[1]) if "." in number else 0
        close = any(abs(round(v, places) - float(number)) < 1e-9 for v in values)
        if number not in allowed and not close:
            missing.append(number)
    return missing


# ---------- the flow ----------

def build_insights_analyst(model, lake):
    con = open_tables(lake)

    def enrich(state):
        parts = [lake.read_file(CLEAN_BUCKET, "data_dictionary.md").decode()]
        for table in TABLES:
            sample = run_query(con.cursor(), f"SELECT * FROM {table} LIMIT 3")
            types = con.cursor().execute(f"DESCRIBE {table}").fetchall()
            columns = ", ".join(f"{t[0]} {t[1]}" for t in types)
            parts.append(f"{table}({columns})\nSample rows: {json.dumps(sample['rows'])}")
        return {"context": "\n\n".join(parts), "tries": 0, "error": "", "refused": ""}

    def write_sql(state):
        prompt = [SystemMessage(SQL_PROMPT.format(context=state["context"])), *state["messages"]]
        if state["error"]:
            prompt.append(HumanMessage(
                f"This query failed:\n{state['sql']}\nError: {state['error']}\nPlease fix it."
            ))
        plan = model.with_structured_output(SqlPlan).invoke(prompt)
        if plan is None:
            plan = SqlPlan(sql="", note="The model did not write a query.")
        return {"sql": plan.sql.strip().rstrip(";"), "note": plan.note, "tries": state["tries"] + 1}

    def check_sql(state):
        if not state["sql"]:
            return {"refused": "no query", "answer": f"I can't answer that. {state['note']}"}
        reason = why_not_safe(state["sql"])
        if reason:
            return {"refused": reason, "answer": f"I didn't run the query, because {reason}."}
        return {"refused": ""}

    def run_sql(state):
        try:
            return {"result": run_query(con.cursor(), state["sql"]), "error": ""}
        except duckdb.Error as problem:
            message = str(problem)[:500]
            return {"error": message, "answer": f"The query failed twice, so I stopped. {message}"}

    def explain(state):
        result, question = state["result"], state["messages"][-1].content
        if not result["rows"]:
            return {"answer": "The query ran but found no matching rows."}
        shown = {"columns": result["columns"], "rows": result["rows"][:40], "total_rows": len(result["rows"])}
        reply = model.invoke([
            SystemMessage(EXPLAIN_PROMPT),
            HumanMessage(json.dumps({"question": question, "sql": state["sql"], "result": shown})),
        ])
        answer = reply.text.strip()
        missing = numbers_not_in_result(answer, question, result)
        if missing:
            answer += f"\n\nCheck this answer: {', '.join(missing)} is not in the table below."
        if result["cut_off"]:
            answer += f"\n\nOnly the first {MAX_ROWS} rows are shown."
        return {"answer": answer}

    def after_check(state):
        return END if state["refused"] else "run_sql"

    def after_run(state):
        if not state["error"]:
            return "explain"
        return "write_sql" if state["tries"] < MAX_TRIES else END

    flow = StateGraph(AnalystState)
    for step in (enrich, write_sql, check_sql, run_sql, explain):
        flow.add_node(step.__name__, step)
    flow.add_edge(START, "enrich")
    flow.add_edge("enrich", "write_sql")
    flow.add_edge("write_sql", "check_sql")
    flow.add_conditional_edges("check_sql", after_check, ["run_sql", END])
    flow.add_conditional_edges("run_sql", after_run, ["explain", "write_sql", END])
    flow.add_edge("explain", END)
    return flow.compile()
