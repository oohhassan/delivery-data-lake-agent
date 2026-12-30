"""The SQL check, and the second lock behind it."""

import duckdb
import pytest

from agent.insights_analyst import numbers_not_in_result, open_tables, why_not_safe

SAFE = [
    "SELECT count(*) FROM orders",
    "WITH a AS (SELECT * FROM orders) SELECT count(*) FROM a JOIN customers USING (customer_id)",
    "SELECT region FROM orders UNION ALL SELECT segment FROM customers",
    "SELECT * FROM (SELECT category FROM products) AS x",
]
UNSAFE = [
    "DROP TABLE orders",
    "DELETE FROM orders",
    "UPDATE orders SET is_late = false",
    "CREATE TABLE x AS SELECT 1",
    "SELECT 1; DROP TABLE orders",
    "COPY orders TO 'out.csv'",
    "ATTACH 'other.db'",
    "INSTALL httpfs",
    "PRAGMA database_list",
    "SET enable_external_access = true",
    "SELECT * FROM read_csv('/etc/passwd')",
    "SELECT * FROM read_text('/etc/passwd')",
    "SELECT * FROM '/etc/passwd'",
    "SELECT * FROM glob('*')",
    "SELECT * FROM information_schema.tables",
    "SELECT * FROM duckdb_settings()",
    "SELECT * FROM salaries",
    "WITH a AS (SELECT * FROM read_csv('x.csv')) SELECT * FROM a",
    "this is not sql",
    "",
]


@pytest.mark.parametrize("sql", SAFE)
def test_normal_queries_are_allowed(sql):
    assert why_not_safe(sql) == ""


@pytest.mark.parametrize("sql", UNSAFE)
def test_everything_else_is_stopped(sql):
    assert why_not_safe(sql) != ""


@pytest.mark.parametrize("sql", [
    "SELECT * FROM read_text('/etc/hostname')",
    "COPY orders TO '/tmp/should-not-exist.csv'",
    "SET enable_external_access = true",
])
def test_database_is_locked_even_without_the_check(lake, sql):
    con = open_tables(lake)
    with pytest.raises(duckdb.Error):
        con.execute(sql).fetchall()


def test_made_up_numbers_are_spotted():
    result = {"columns": ["mode", "late_pct"], "rows": [["First Class", 100.0], ["Same Day", 48.44]]}
    assert numbers_not_in_result("First Class is at 100%, Same Day at 48.4%.", "?", result) == []
    assert numbers_not_in_result("Same Day is late 52.1% of the time.", "?", result) == ["52.1"]
    assert numbers_not_in_result("Of 62,897 orders, half were late.", "?", result) == ["62897"]
