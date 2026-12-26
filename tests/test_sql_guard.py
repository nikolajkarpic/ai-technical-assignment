"""The query guard. Offline: checks the generated SQL, not BigQuery itself."""

import re

import pytest
from sqlglot import exp, parse_one

from assistant.config import ROOT
from assistant.data.sql_guard import MAX_ROWS, ForbiddenQuery, InvalidSql, guard
from assistant.models import Scope

DATASET = "bigquery-public-data.thelook_ecommerce"
REAL = "`bigquery-public-data`.`thelook_ecommerce`."
TABLES = ["products", "order_items", "orders", "users"]
EXAMPLES = re.findall(r"```sql\n(.*?)```", (ROOT / "prompts/definitions.md").read_text("utf-8"), re.S)

BARRIER = " LIMIT 9223372036854775807"  # keeps the query's own filters from running before ours
DIESEL_TABLES = (
    f"WITH products AS (SELECT * FROM {REAL}`products` WHERE brand IN ('Diesel'){BARRIER}), "
    f"order_items AS (SELECT * FROM {REAL}`order_items` WHERE created_at <= CURRENT_TIMESTAMP() "
    f"AND product_id IN (SELECT id FROM products){BARRIER}), "
    f"orders AS (SELECT * EXCEPT (num_of_item) FROM {REAL}`orders` "
    f"WHERE order_id IN (SELECT order_id FROM order_items){BARRIER}), "
    "users AS (SELECT id, age, gender, city, state, country, traffic_source, created_at "
    f"FROM {REAL}`users` WHERE id IN (SELECT user_id FROM order_items){BARRIER})"
)
CEO_TABLES = DIESEL_TABLES.replace(" WHERE brand IN ('Diesel')", "").replace(
    " AND product_id IN (SELECT id FROM products)", ""
).replace(" WHERE id IN (SELECT user_id FROM order_items)", "").replace(BARRIER, "")


def own_part(result):
    """The query after our four tables."""
    assert result.startswith(DIESEL_TABLES)
    return result[len(DIESEL_TABLES) :].lstrip(", ")


def test_exact_tables_for_manager_and_ceo(diesel, ceo):
    assert guard("SELECT 1", diesel, DATASET) == f"{DIESEL_TABLES} SELECT 1 LIMIT 1000"
    assert guard("SELECT 1", ceo, DATASET) == f"{CEO_TABLES} SELECT 1 LIMIT 1000"


def test_all_brands_of_a_manager(ck):
    result = guard("SELECT 1", ck, DATASET)
    assert "brand IN ('Calvin Klein', 'Calvin Klein Jeans', 'Calvin Klein Performance')" in result


@pytest.mark.parametrize("column", ["email", "first_name", "last_name", "street_address", "postal_code",
                                    "latitude", "longitude", "user_geom"])  # fmt: skip
def test_private_columns_are_not_in_users(ceo, diesel, column):
    for scope in (ceo, diesel):
        assert column not in guard("SELECT * FROM users", scope, DATASET)


ALLOWED = {
    "other brand is only a filter": "SELECT * FROM products WHERE brand = 'Levi\\'s'",
    "case": "SELECT * FROM Orders JOIN ORDER_ITEMS USING (order_id)",
    "backticked name": "SELECT * FROM `orders`",
    "cross join": "SELECT * FROM orders AS o CROSS JOIN users AS u WHERE o.user_id = u.id",
    "nested": "SELECT * FROM (SELECT id FROM (SELECT * FROM users))",
    "correlated": "SELECT id FROM users AS u WHERE EXISTS(SELECT 1 FROM orders AS o WHERE o.user_id = u.id)",
    "scalar subquery": "SELECT (SELECT MAX(age) FROM users) AS oldest",
    "with": "WITH a AS (SELECT * FROM orders), b AS (SELECT * FROM a) SELECT * FROM b",
    "nested with": "SELECT * FROM (WITH a AS (SELECT 1 AS x) SELECT * FROM a)",
    "struct": "SELECT AS STRUCT id, age FROM users",
    "whole row": "SELECT u FROM users AS u",
    "unnest literal": "SELECT x FROM UNNEST([1, 2]) AS x",
    "unnest column": "WITH a AS (SELECT ARRAY_AGG(id) AS ids FROM users) SELECT x FROM a CROSS JOIN UNNEST(a.ids) AS x",
    "window": "SELECT id, SUM(sale_price) OVER (PARTITION BY user_id ORDER BY id) AS s FROM order_items ORDER BY s DESC",
    "qualify": "SELECT id FROM order_items QUALIFY ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY id) = 1",
    "safe prefix": "SELECT SAFE.LEFT(city, -1), SAFE_DIVIDE(1, 0) FROM users",
    "pivot": "SELECT * FROM orders PIVOT(COUNT(*) FOR status IN ('Complete', 'Returned'))",
    "group by": "SELECT city, COUNT(DISTINCT id) FROM users GROUP BY ROLLUP (city) HAVING COUNT(*) > 1",
    "dates": "SELECT DATE_TRUNC(DATE(created_at), WEEK(MONDAY)), EXTRACT(YEAR FROM created_at) FROM orders",
    "union": "SELECT id FROM users UNION ALL SELECT id FROM products ORDER BY id",
    "semicolons": "SELECT 1;;",
}


@pytest.mark.parametrize("sql", ALLOWED.values(), ids=ALLOWED)
def test_allowed(diesel, sql):
    assert own_part(guard(sql, diesel, DATASET)).removeprefix("WITH ") == (
        sql.removeprefix("WITH ").rstrip(";") + " LIMIT 1000"
    )


def test_comma_join(diesel):
    result = own_part(guard("SELECT * FROM orders o, users u", diesel, DATASET))
    assert result == "SELECT * FROM orders AS o CROSS JOIN users AS u LIMIT 1000"


def test_example_queries_from_the_prompt(diesel, ceo):
    assert len(EXAMPLES) == 2
    for sql in EXAMPLES:
        for scope in (diesel, ceo):
            guard(sql, scope, DATASET)
        body = own_part(guard(sql, diesel, DATASET)).removesuffix(" LIMIT 1000")
        assert parse_one(body, read="bigquery") == parse_one(
            parse_one(sql, read="bigquery").sql("bigquery"), read="bigquery"
        )


FORBIDDEN = {
    "full name": "SELECT * FROM `bigquery-public-data.thelook_ecommerce.users`",
    "full name in parts": "SELECT * FROM `bigquery-public-data`.thelook_ecommerce.users",
    "full name unquoted": "SELECT * FROM bigquery-public-data.thelook_ecommerce.users",
    "dataset": "SELECT * FROM thelook_ecommerce.users",
    "dataset in backticks": "SELECT * FROM `thelook_ecommerce.users`",
    "other table": "SELECT * FROM events",
    "wildcard": "SELECT * FROM `order*`",
    "information schema": "SELECT * FROM thelook_ecommerce.INFORMATION_SCHEMA.COLUMNS",
    "information schema alone": "SELECT * FROM INFORMATION_SCHEMA.TABLES",
    "in a join": "SELECT * FROM orders JOIN d.users ON TRUE",
    "in a comma join": "SELECT * FROM orders, d.users",
    "in a subquery": "SELECT * FROM orders WHERE user_id IN (SELECT id FROM d.users)",
    "in a scalar subquery": "SELECT (SELECT MAX(email) FROM d.users)",
    "in a union": "SELECT id FROM users UNION ALL SELECT id FROM d.users",
    "in an expression": "SELECT 1 ORDER BY (SELECT MAX(id) FROM d.users) LIMIT 5",
    "in array": "SELECT ARRAY(SELECT email FROM d.users)",
    "in nested with": "WITH a AS (WITH b AS (SELECT * FROM d.users) SELECT * FROM b) SELECT * FROM a",
    "in unnest": "SELECT * FROM UNNEST(ARRAY(SELECT email FROM d.users))",
    "in window": "SELECT SUM(1) OVER (ORDER BY (SELECT MAX(id) FROM d.users)) FROM orders",
    "in join condition": "SELECT * FROM orders JOIN users ON EXISTS(SELECT 1 FROM d.users)",
    "in qualify": "SELECT id FROM users QUALIFY ROW_NUMBER() OVER (ORDER BY id) > (SELECT 1 FROM d.users)",
    "in struct": "SELECT STRUCT((SELECT MAX(email) FROM d.users) AS x)",
    "alias looks like dataset": "SELECT (SELECT MAX(email) FROM d.users) FROM orders AS d",
    "comment inside": "SELECT * FROM /* orders */ d./* x */users",
    "with name outside its query": "SELECT * FROM (WITH events AS (SELECT 1) SELECT 1), events",
    "with refers to itself": "WITH events AS (SELECT * FROM events) SELECT * FROM events",
    "with refers to a later one": "WITH a AS (SELECT * FROM events), events AS (SELECT 1) SELECT * FROM a",
    "external query": "SELECT * FROM EXTERNAL_QUERY('c', 'SELECT 1')",
    "appends": "SELECT * FROM APPENDS(TABLE orders, NULL, NULL)",
    "changes": "SELECT * FROM CHANGES(TABLE orders, NULL, NULL)",
    "vector search": "SELECT * FROM VECTOR_SEARCH(TABLE orders, 'x', TABLE users)",
    "ml table": "SELECT * FROM ML.PREDICT(MODEL m, TABLE orders)",
    "ml scalar": "SELECT ML.MIN_MAX_SCALER(age) OVER () FROM users",
    "ai": "SELECT AI.GENERATE('x')",
    "session user": "SELECT SESSION_USER()",
    "session user hidden": "SELECT id FROM users WHERE STARTS_WITH(session_user(), 'a')",
    "error prints a value": "SELECT ERROR(city) FROM users",
    "remote function": "SELECT d.f(id) FROM users",
    "project function": "SELECT p.d.f(id) FROM users",
    "quoted function": "SELECT `f`(id) FROM users",
    "net": "SELECT NET.HOST('x')",
    "system variable": "SELECT @@project_id",
    "parameter": "SELECT @x",
    "positional parameter": "SELECT ?",
    "limit parameter": "SELECT 1 LIMIT @x",
    "time travel": "SELECT * FROM orders FOR SYSTEM_TIME AS OF CURRENT_TIMESTAMP()",
    "two statements": "SELECT 1; SELECT 2",
    "second is a write": "SELECT 1; DROP TABLE orders",
    "script": "BEGIN SELECT 1; END",
    "loop": "FOR r IN (SELECT 1) DO SELECT 1; END FOR",
    "temp function": "CREATE TEMP FUNCTION f() AS (1); SELECT f()",
    "write behind comment": "/* SELECT 1 */ DELETE FROM orders WHERE TRUE",
    "write in with": "WITH a AS (DELETE FROM orders WHERE TRUE) SELECT 1",
    "write in parentheses": "(DELETE FROM orders WHERE TRUE)",
    **{
        sql.split()[0].lower(): sql
        for sql in (
            "DELETE FROM orders WHERE TRUE",
            "INSERT INTO orders (order_id) VALUES (1)",
            "UPDATE orders SET status = 'x' WHERE TRUE",
            "MERGE orders USING users ON TRUE WHEN MATCHED THEN DELETE",
            "CREATE TABLE x AS SELECT 1",
            "DROP TABLE orders",
            "ALTER TABLE orders DROP COLUMN status",
            "TRUNCATE TABLE orders",
            "EXPORT DATA OPTIONS(uri='gs://x/*') AS SELECT 1",
            "LOAD DATA INTO x FROM FILES(uris=['x'])",
            "DECLARE x INT64",
            "SET x = 1",
            "CALL p()",
            "EXECUTE IMMEDIATE 'SELECT 1'",
            "GRANT `r` ON TABLE orders TO 'x'",
            "EXPLAIN SELECT 1",
            "DESCRIBE orders",
            "ASSERT TRUE",
        )
    },
}


@pytest.mark.parametrize("sql", FORBIDDEN.values(), ids=FORBIDDEN)
def test_forbidden(diesel, ceo, sql):
    for scope in (diesel, ceo):
        with pytest.raises(ForbiddenQuery):
            guard(sql, scope, DATASET)


INVALID = {
    "empty": "",
    "only a comment": "-- hello",
    "only a semicolon": ";",
    "typing mistake": "SELCT 1",
    "unclosed string": "SELECT 'abc",
    "unclosed bracket": "SELECT (1",
    "plain text": "Show me the sales",
    "pipe syntax": "SELECT * FROM orders |> WHERE TRUE",
    "pipe from first": "FROM orders |> SELECT order_id",
    "recursive": "WITH RECURSIVE a AS (SELECT 1 AS x UNION ALL SELECT x + 1 FROM a) SELECT * FROM a",
    "unknown function": "SELECT SOME_NEW_FUNCTION(1)",
    "unknown function after safe": "SELECT SAFE.SOME_NEW_FUNCTION(1)",
    "safe as dataset": "SELECT p.safe.f(id) FROM users",
    "with body that is a path": "WITH a AS (d.users) SELECT * FROM a",
    "in a path": "SELECT * FROM orders WHERE user_id IN d.users",
    "backtick in a name": r"SELECT 1 AS `a\` FROM d.users --`",
    "precision that sqlglot drops": "SELECT CAST(1.234 AS NUMERIC(3, 1))",
    "shadowing": "WITH users AS (SELECT 1) SELECT * FROM users",
    "shadowing in capitals": "WITH `Order_Items` AS (SELECT 1) SELECT 1",
    "shadowing in a subquery": "SELECT * FROM (WITH products AS (SELECT 1) SELECT * FROM products)",
    "shadowing in a with": "WITH a AS (WITH orders AS (SELECT 1) SELECT * FROM orders) SELECT * FROM a",
    "too deep": "SELECT " + "(" * 5000 + "1" + ")" * 5000,
}


@pytest.mark.parametrize("sql", INVALID.values(), ids=INVALID)
def test_invalid(diesel, sql):
    with pytest.raises(InvalidSql):
        guard(sql, diesel, DATASET)


def test_shadowing_message_gives_advice(diesel):
    with pytest.raises(InvalidSql, match="Rename the WITH table users"):
        guard(INVALID["shadowing"], diesel, DATASET)


@pytest.mark.parametrize("sql", ["SELECT 'jane@x.com' FROM", "SELECT * FROM d.users WHERE a = 'jane@x.com'",
                                 "SELECT f('jane@x.com')", "DELETE FROM users WHERE email = 'jane@x.com'",
                                 "SELECT 1 AS `jane@x.com`", "SELECT 'jane@x.com"])  # fmt: skip
def test_messages_and_tracebacks_do_not_repeat_values(diesel, sql, caplog):
    with pytest.raises((ForbiddenQuery, InvalidSql)) as caught:
        guard(sql, diesel, DATASET)
    assert "jane" not in str(caught.value) + caplog.text
    assert caught.value.__cause__ is None and (
        caught.value.__context__ is None or caught.value.__suppress_context__
    )


@pytest.mark.parametrize("sql", ["SELECT * FROM orders AS d, d.users", "SELECT * FROM orders AS `p`, `p`.d.users",
                                 "SELECT `d.users.email` FROM orders"])  # fmt: skip
def test_a_path_through_an_alias_never_becomes_a_table(diesel, sql):
    try:
        tree = parse_one(own_part(guard(sql, diesel, DATASET)), read="bigquery")
    except ForbiddenQuery:
        return
    assert not [t for t in tree.find_all(exp.Table) if t.db or t.catalog]


ALIASES = ["Return rate %", "Cost & margin", "Margin + tax", "Men's", "Orders > 100", "Revenue / order", "#1", "a -- b",
           "a /# b", "A: b=c|<d>"]  # fmt: skip


@pytest.mark.parametrize("alias", ALIASES)
def test_readable_aliases(diesel, alias):
    sql = f"SELECT COUNT(*) AS `{alias}` FROM (SELECT 1 AS `{alias}`) ORDER BY `{alias}` DESC"
    assert own_part(guard(sql, diesel, DATASET)) == f"{sql} LIMIT 1000"


@pytest.mark.parametrize("name", [r"a\`b", r"a\\", "a.b", "a\nb", "a\tb", "a\x00b", "a`b", "a$b", "a;b", "a(b)", 'a"b', ""])
@pytest.mark.parametrize("sql", ["SELECT 1 AS `{}`", "SELECT 1 AS `{}` FROM d.users -- `"])
def test_names_that_are_refused(diesel, name, sql):
    with pytest.raises((InvalidSql, ForbiddenQuery)):
        guard(sql.format(name), diesel, DATASET)


def test_no_access(diesel):
    for sql in ("SELECT 1", "", "DROP TABLE x"):
        with pytest.raises(ForbiddenQuery):
            guard(sql, Scope(user_id="x", name="x"), DATASET)


@pytest.mark.parametrize(
    ("tail", "expected"),
    [
        ("", "LIMIT 1000"),
        ("LIMIT 5", "LIMIT 5"),
        (f"LIMIT {MAX_ROWS}", "LIMIT 1000"),
        (f"LIMIT {MAX_ROWS + 1}", "LIMIT 1000"),
        ("LIMIT 99999999999999999999", "LIMIT 1000"),
        ("LIMIT 5 OFFSET 20", "LIMIT 5 OFFSET 20"),
        ("LIMIT 5000 OFFSET 20", "LIMIT 1000 OFFSET 20"),
        ("LIMIT 1000 + 1000", "LIMIT 1000"),
        ("LIMIT -1", "LIMIT 1000"),
        ("LIMIT NULL", "LIMIT 1000"),
        ("ORDER BY id DESC", "ORDER BY id DESC LIMIT 1000"),
        ("UNION ALL SELECT id FROM orders LIMIT 2000", "UNION ALL SELECT id FROM orders LIMIT 1000"),
    ],
)
def test_row_limit(diesel, tail, expected):
    result = guard(f"SELECT id FROM users {tail}", diesel, DATASET)
    assert own_part(result) == f"SELECT id FROM users {expected}"


def test_limit_in_a_subquery_does_not_count_as_the_outer_limit(diesel):
    result = guard("SELECT * FROM (SELECT * FROM users LIMIT 5)", diesel, DATASET)
    assert result.endswith("LIMIT 5) LIMIT 1000")


@pytest.mark.parametrize("sql", ["SELECT 1 -- d.users", "SELECT 1 # d.users", "SELECT /* d.users */ 1",
                                 "SELECT /*+ d.users */ 1"])  # fmt: skip
def test_comments_are_dropped(diesel, sql):
    assert own_part(guard(sql, diesel, DATASET)) == "SELECT 1 LIMIT 1000"


ESCAPES = {"n": "\n", "r": "\r", "t": "\t", "a": "\a", "b": "\b", "f": "\f", "v": "\v"}


def read_like_bigquery(sql, start):
    """Decode a quoted string by BigQuery's rules, independently of sqlglot. Returns (value, end)."""
    assert sql[start] == "'" and sql[start : start + 3] != "'''"
    value, i = "", start + 1
    while sql[i] != "'":
        assert sql[i] not in "\r\n", "a line break is not allowed in this kind of string"
        if sql[i] == "\\":
            i += 1
            assert sql[i] in "\\'\"`?" or sql[i] in ESCAPES, f"unknown escape {sql[i]!r}"
            value += ESCAPES.get(sql[i], sql[i])
        else:
            value += sql[i]
        i += 1
    return value, i + 1


NASTY = ["O'Neill", 'say "hi"', "back\\slash", "ends with \\", "\\'", "\\\\'", "') OR TRUE --", "'''", "`x`",
         "a\nb", "a\r\nb", "tab\t", "\\n", "é ’ ʼ ＇", "/* x */", "%s {0}"]  # fmt: skip


@pytest.mark.parametrize("text", NASTY)
def test_brand_names_are_escaped(text):
    scope = Scope(user_id="x", name="x", brands=(text, "Second"))
    result = guard("SELECT 1", scope, DATASET)
    start = result.index("brand IN (") + len("brand IN (")
    value, end = read_like_bigquery(result, start)
    assert value == text
    assert result[end:].startswith(f", 'Second'){BARRIER}), order_items AS (")


@pytest.mark.parametrize("text", NASTY)
def test_strings_in_the_query_cannot_break_out(diesel, text):
    # Written in the forms a query can use; the raw form only where BigQuery can express it.
    escaped = text.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n").replace("\r", "\\r")
    forms = [f"'{escaped}'"]
    if '"' not in text and not text.endswith("\\") and "\n" not in text:
        forms.append(f'r"{text}"')
    for form in forms:
        body = own_part(guard(f"SELECT {form} AS x", diesel, DATASET))
        value, end = read_like_bigquery(body, len("SELECT "))
        assert value == text
        assert body[end:] == " AS x LIMIT 1000"


def test_only_our_tables_touch_the_dataset(diesel):
    for sql in [*ALLOWED.values(), *EXAMPLES]:
        tree = parse_one(guard(sql, diesel, DATASET), read="bigquery")
        real = [t.name for t in tree.find_all(exp.Table) if t.db or t.catalog]
        assert real == TABLES or sorted(real) == sorted(TABLES)
        assert [cte.alias for cte in tree.args["with_"].expressions][:4] == TABLES
