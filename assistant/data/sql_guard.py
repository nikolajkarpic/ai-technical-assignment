"""Makes SQL written by the model safe to run.

The query is parsed, checked against allow-lists and generated again from the checked tree. The four
table names resolve to limited `WITH` tables that we put in front, so the query itself never touches a
real table. Whatever is not on an allow-list is refused, including syntax and functions added later.
"""

import re

from sqlglot import exp, parse, tokenize
from sqlglot.errors import ErrorLevel, SqlglotError
from sqlglot.tokens import TokenType

from assistant.models import Scope

MAX_ROWS = 1000
_NO_LIMIT = 2**63 - 1
TABLES = ("products", "order_items", "orders", "users")
_USER_COLUMNS = ("id", "age", "gender", "city", "state", "country", "traffic_source", "created_at")


class ForbiddenQuery(Exception):
    """The query breaks a rule. Never retried."""


class InvalidSql(Exception):
    """The query cannot be parsed or needs a rewrite. The message goes to the model."""


# Only used to tell "not a read-only query" apart from a typing mistake.
_STATEMENTS = frozenset(
    """ALTER ANALYZE ASSERT BEGIN BREAK CALL CLONE COMMIT CONTINUE COPY CREATE DECLARE DEFINE DELETE DESC
    DESCRIBE DROP END EXECUTE EXPLAIN EXPORT FOR GRANT IF IMPORT INSERT ITERATE LEAVE LOAD LOOP MERGE RAISE
    REPEAT RETURN REVOKE ROLLBACK SET START TRUNCATE UNDROP UPDATE USE WHILE""".split()
)

# Syntax that is allowed besides functions, which are checked by name in _check_functions.
_NODES = (
    exp.Alias, exp.Aliases, exp.All, exp.Any, exp.AtTimeZone, exp.Between, exp.Binary, exp.Boolean,
    exp.Bracket, exp.Column, exp.CTE, exp.Cube, exp.DataType, exp.Distinct, exp.EQ, exp.From,
    exp.Group, exp.GroupingSets, exp.Having, exp.HavingMax, exp.Identifier, exp.IgnoreNulls, exp.In,
    exp.Interval, exp.Join, exp.Limit, exp.Literal, exp.Null, exp.Offset, exp.Order, exp.Ordered,
    exp.Pivot, exp.PivotAlias, exp.PropertyEQ, exp.RawString, exp.RespectNulls, exp.Rollup, exp.Select,
    exp.SetOperation, exp.Slice, exp.Star, exp.Subquery, exp.Table, exp.TableAlias, exp.TableSample,
    exp.Tuple, exp.Unary, exp.Unnest, exp.Var, exp.WeekStart, exp.Where, exp.Window, exp.WindowSpec,
    exp.With, exp.Qualify,
)  # fmt: skip
_FORBIDDEN_NODES = (
    exp.Command, exp.DDL, exp.DML, exp.Parameter, exp.Placeholder, exp.SessionParameter,
    exp.TableArgument, exp.Version,
)  # fmt: skip

# Words that may stand before "(" without being a function call.
_SYNTAX = frozenset(
    """ALL AND ANY ARRAY AS BETWEEN BY CASE CUBE DISTINCT ELSE EXCEPT EXISTS FOR FROM HAVING IN INTERSECT
    INTERVAL IS JOIN LIKE LIMIT NOT OFFSET ON OR OVER PIVOT QUALIFY REPLACE ROLLUP SELECT SETS SOME STRUCT
    SYSTEM THEN UNION UNNEST UNPIVOT USING VALUE WHEN WHERE""".split()
)
# An allow-list: BigQuery keeps adding functions that call models, connections or other tables.
# ERROR is left out on purpose: it can print a value.
_FUNCTIONS = frozenset(
    """ABS ANY_VALUE APPROX_COUNT_DISTINCT APPROX_QUANTILES APPROX_TOP_COUNT APPROX_TOP_SUM ARRAY_AGG
    ARRAY_CONCAT ARRAY_CONCAT_AGG ARRAY_FIRST ARRAY_LAST ARRAY_LENGTH ARRAY_REVERSE ARRAY_SLICE
    ARRAY_TO_STRING AVG BYTE_LENGTH CAST CEIL CEILING CHARACTER_LENGTH CHAR_LENGTH COALESCE CONCAT
    CONTAINS_SUBSTR CORR COUNT COUNTIF COVAR_POP COVAR_SAMP CUME_DIST CURRENT_DATE CURRENT_DATETIME
    CURRENT_TIME CURRENT_TIMESTAMP DATE DATETIME DATETIME_ADD DATETIME_BUCKET DATETIME_DIFF DATETIME_SUB
    DATETIME_TRUNC DATE_ADD DATE_BUCKET DATE_DIFF DATE_FROM_UNIX_DATE DATE_SUB DATE_TRUNC DENSE_RANK DIV
    EDIT_DISTANCE ENDS_WITH EXP EXTRACT FARM_FINGERPRINT FIRST_VALUE FLOOR FORMAT FORMAT_DATE
    FORMAT_DATETIME FORMAT_TIME FORMAT_TIMESTAMP GENERATE_ARRAY GENERATE_DATE_ARRAY
    GENERATE_TIMESTAMP_ARRAY GREATEST GROUPING IEEE_DIVIDE IF IFNULL INITCAP INSTR IS_INF IS_NAN LAG
    LAST_DAY LAST_VALUE LEAD LEAST LEFT LENGTH LN LOG LOG10 LOGICAL_AND LOGICAL_OR LOWER LPAD LTRIM MAX
    MAX_BY MEDIAN MIN MIN_BY MOD NORMALIZE NORMALIZE_AND_CASEFOLD NTH_VALUE NTILE NULLIF ORDINAL
    PARSE_DATE PARSE_DATETIME PARSE_TIME PARSE_TIMESTAMP PERCENTILE_CONT PERCENTILE_DISC PERCENT_RANK POW
    POWER RAND RANGE_BUCKET RANK REGEXP_CONTAINS REGEXP_EXTRACT REGEXP_EXTRACT_ALL REGEXP_INSTR
    REGEXP_REPLACE REGEXP_SUBSTR REPEAT REVERSE RIGHT ROUND ROW_NUMBER RPAD RTRIM SAFE_ADD SAFE_CAST
    SAFE_DIVIDE SAFE_MULTIPLY SAFE_NEGATE SAFE_OFFSET SAFE_ORDINAL SAFE_SUBTRACT SIGN SPLIT SQRT
    STARTS_WITH STDDEV STDDEV_POP STDDEV_SAMP STRING STRING_AGG STRPOS SUBSTR SUBSTRING SUM TIME
    TIMESTAMP TIMESTAMP_ADD TIMESTAMP_BUCKET TIMESTAMP_DIFF TIMESTAMP_MICROS TIMESTAMP_MILLIS
    TIMESTAMP_SECONDS TIMESTAMP_SUB TIMESTAMP_TRUNC TIME_ADD TIME_DIFF TIME_SUB TIME_TRUNC
    TO_JSON_STRING TRANSLATE TRIM TRUNC UNIX_DATE UNIX_MICROS UNIX_MILLIS UNIX_SECONDS UPPER VARIANCE
    VAR_POP VAR_SAMP WEEK WIDTH_BUCKET""".split()
)
# Reaching for these is a broken rule rather than a mistake to correct.
_FORBIDDEN_FUNCTIONS = frozenset(
    """APPENDS CHANGES CURRENT_USER ERROR EXTERNAL_QUERY GAP_FILL SESSION_USER VECTOR_SEARCH""".split()
)


def guard(sql: str, scope: Scope, dataset: str) -> str:
    """Return the complete BigQuery SQL that is safe to run for this scope."""
    if not scope.has_access:
        raise ForbiddenQuery("This user has no access to any data.")
    try:
        tree = _parse(sql)
        _check(tree)
        # Once more on our own output, in case generating it changed the meaning.
        tree = _parse(_generate(tree))
        _check(tree)
        _limit_rows(tree)
        _add_tables(tree, scope, dataset)
        result = _generate(tree)
        _check_functions(result)
    except SqlglotError as error:
        raise InvalidSql(_syntax_message(error)) from None  # the original error quotes the query
    except RecursionError:
        raise InvalidSql("The query is nested too deeply. Simplify it.") from None
    return result


def _syntax_message(error: SqlglotError) -> str:
    details = getattr(error, "errors", None)
    if details and details[0].get("line"):
        return f"Syntax error at line {details[0]['line']}, column {details[0]['col']}."
    return "The query is not valid BigQuery SQL."


def _generate(tree: exp.Expression) -> str:
    return tree.sql(dialect="bigquery", comments=False, unsupported_level=ErrorLevel.RAISE)


def _parse(sql: str) -> exp.Expression:
    tokens = tokenize(sql, read="bigquery")
    while tokens and tokens[-1].token_type == TokenType.SEMICOLON:
        tokens.pop()
    if not tokens:
        raise InvalidSql("The query is empty.")
    if any(token.token_type == TokenType.SEMICOLON for token in tokens):
        raise ForbiddenQuery("Only one statement is allowed.")
    first = next((t.text.upper() for t in tokens if t.token_type != TokenType.L_PAREN), "")
    # The tokenizer keeps some commands together with their text, so look at the first word only.
    if _STATEMENTS.intersection(first.split(maxsplit=1)[:1]):
        raise ForbiddenQuery("Only read-only SELECT queries are allowed.")
    if first not in ("SELECT", "WITH"):
        raise InvalidSql("The query must start with SELECT or WITH.")
    if any(token.token_type == TokenType.PIPE_GT for token in tokens):
        raise InvalidSql("Pipe syntax is not supported. Use standard SQL.")

    statements = [statement for statement in parse(sql, read="bigquery") if statement is not None]
    if len(statements) != 1:
        raise ForbiddenQuery("Only one statement is allowed.")
    tree = statements[0]
    while isinstance(tree, exp.Subquery) and not any(v for k, v in tree.args.items() if k != "this"):
        tree = tree.this
    if not isinstance(tree, exp.Query):
        raise ForbiddenQuery("Only read-only SELECT queries are allowed.")
    return tree


def _check(tree: exp.Expression) -> None:
    for node in tree.walk():
        if isinstance(node, _FORBIDDEN_NODES):
            raise ForbiddenQuery("Only a plain read-only query is allowed: no writes, parameters or time travel.")
        if not isinstance(node, (*_NODES, exp.Func)):
            raise InvalidSql(f"Unsupported syntax ({type(node).__name__}). Write it another way.")
        if isinstance(node, exp.Table):
            _check_table(node)
        elif isinstance(node, exp.With) and node.args.get("recursive"):
            raise InvalidSql("WITH RECURSIVE is not supported.")
        elif isinstance(node, exp.CTE) and node.alias.lower() in TABLES:
            raise InvalidSql(f"Rename the WITH table {node.alias}: that name is already a table.")
        elif isinstance(node, exp.CTE) and not isinstance(node.this, (exp.Query, *_FORBIDDEN_NODES)):
            raise InvalidSql("A WITH table must be a SELECT query.")
        elif isinstance(node, exp.In) and node.args.get("field"):
            raise InvalidSql("After IN, use a list, a subquery or UNNEST.")
        # BigQuery and sqlglot escape names differently, and a dot in backticks makes a path.
        # The other characters are the ones that BigQuery accepts in column names.
        elif isinstance(node, exp.Identifier) and not re.fullmatch(r"[\w %&+#:=<>|'/-]+", node.name):
            raise InvalidSql("Use only letters, digits, spaces, underscores and % & + - / in names and aliases.")
    _check_functions(_generate(tree))


def _check_table(table: exp.Table) -> None:
    if not isinstance(table.this, exp.Identifier):
        raise ForbiddenQuery("Table functions are not allowed.")
    name = table.name.lower()
    if table.db or table.catalog:
        raise ForbiddenQuery("Use plain table names without a project or dataset.")
    if name not in TABLES and not _with_name_visible(table, name):
        raise ForbiddenQuery(f"Table {table.name} is not available. Available: {', '.join(TABLES)}.")


def _with_name_visible(table: exp.Table, name: str) -> bool:
    """Whether `name` is a WITH table that BigQuery can see here: `WITH x AS (SELECT * FROM x)` is not."""
    child, node = table, table.parent
    while node is not None:
        if isinstance(node, exp.With):
            visible = node.expressions[: child.index]  # only the ones defined earlier
            child, node = node.parent, node.parent.parent
        else:
            with_ = node.args.get("with_")
            visible = with_.expressions if with_ else []
            child, node = node, node.parent
        if any(cte.alias.lower() == name for cte in visible):
            return True
    return False


def _check_functions(sql: str) -> None:
    """Check every `name(` in the generated text, so that it does not matter how sqlglot models it."""
    tokens = tokenize(sql, read="bigquery")
    for i, token in enumerate(tokens[1:], start=1):
        if token.token_type != TokenType.L_PAREN:
            continue
        before = tokens[i - 1]
        name = before.text.upper()
        dotted = i > 1 and tokens[i - 2].token_type == TokenType.DOT
        if before.token_type == TokenType.IDENTIFIER:
            raise ForbiddenQuery("User-defined functions are not allowed.")
        if not re.fullmatch(r"\w+", name) or before.token_type in (TokenType.STRING, TokenType.NUMBER):
            continue  # an operator or a bracket
        if dotted:
            safe = tokens[i - 3]
            plain = i == 3 or tokens[i - 4].token_type != TokenType.DOT
            if not (plain and safe.token_type != TokenType.IDENTIFIER and safe.text.upper() == "SAFE"):
                raise ForbiddenQuery("Functions with a dotted name are not allowed, except SAFE.")
        if name in _FORBIDDEN_FUNCTIONS:
            raise ForbiddenQuery(f"Function {name} is not allowed.")
        if name not in _FUNCTIONS and (dotted or name not in _SYNTAX):
            raise InvalidSql(f"Function {name} is not available. Use another one.")


def _limit_rows(tree: exp.Query) -> None:
    limit = tree.args.get("limit")
    value = limit.expression if isinstance(limit, exp.Limit) else None
    if isinstance(value, exp.Literal) and not value.is_string and re.fullmatch(r"[0-9]{1,9}", value.name):
        if int(value.name) <= MAX_ROWS:
            return
    tree.set("limit", exp.Limit(expression=exp.Literal.number(MAX_ROWS)))


def _add_tables(tree: exp.Query, scope: Scope, dataset: str) -> None:
    *project, db = dataset.split(".")

    def source(name: str) -> exp.Table:
        return exp.table_(name, db=db, catalog=".".join(project) or None, quoted=True)

    def bought(column: str, key: str) -> exp.Expression:
        return exp.column(column).isin(query=exp.select(key).from_("order_items"))

    products = exp.select("*").from_(source("products"))
    order_items = (
        exp.select("*")
        .from_(source("order_items"))
        .where(exp.column("created_at") <= exp.CurrentTimestamp())
    )
    if not scope.all_brands:
        # Also leaves out products without a brand: NULL is never IN a list.
        brands = [exp.Literal.string(brand) for brand in scope.brands]
        products = products.where(exp.In(this=exp.column("brand"), expressions=brands))
        order_items = order_items.where(
            exp.column("product_id").isin(query=exp.select("id").from_("products"))
        )
    # All brands: also the customers who never ordered.
    users = exp.select(*_USER_COLUMNS).from_(source("users"))
    if not scope.all_brands:
        users = users.where(bought("id", "user_id"))
    orders = exp.select(exp.Star(except_=[exp.to_identifier("num_of_item")]))
    queries = {
        "products": products,
        "order_items": order_items,
        "orders": orders.from_(source("orders")).where(bought("order_id", "order_id")),
        "users": users,
    }
    if not scope.all_brands:
        # BigQuery may run the query's own filter before ours. `WHERE 1 / IF(<other brand>, 0, 1) = 1` or a
        # failing CAST then reports on hidden rows through the error. It cannot move a filter past a LIMIT.
        queries = {name: query.limit(_NO_LIMIT) for name, query in queries.items()}
    ctes = [
        exp.CTE(this=query, alias=exp.TableAlias(this=exp.to_identifier(name)))
        for name, query in queries.items()
    ]
    own = tree.args.get("with_")
    tree.set("with_", exp.With(expressions=[*ctes, *(own.expressions if own else [])]))
