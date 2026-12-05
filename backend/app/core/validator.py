import re

import sqlglot
import sqlglot.errors
from sqlglot import exp

MAX_RESULT_ROWS = 1000  # ceiling on rows any single query is allowed to return

# nodes that write or lock. checked across the whole tree, because postgres allows
# writes inside a WITH clause and the root of such a query is still a SELECT
_FORBIDDEN_NODES = (exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Into, exp.Lock)

# functions that reach outside "read some rows": server/admin functions (pg_*), remote
# and large-object access, settings changes, and ones that execute a string as sql
_BLOCKED_FUNCTION_PREFIXES = ("pg_", "dblink", "lo_")
_BLOCKED_FUNCTIONS = {"set_config", "ts_stat", "ts_rewrite"}

_CATALOG_SCHEMAS = {"pg_catalog", "information_schema"}

# U&"..." / U&'...' spells a name with escapes, which would slip past the name checks
_UNICODE_ESCAPE = re.compile(r"u&[\"']", re.IGNORECASE)


class SQLValidationError(ValueError): # raised when generated sql fails structural validation
    pass


def validate_sql(sql: str) -> str: # parse and validate an sql string before execution
    if _UNICODE_ESCAPE.search(sql):
        raise SQLValidationError("Unicode-escaped identifiers are not permitted")

    # 1. parse to catch syntax errors (SqlglotError also covers tokenizer errors)
    try:
        statements = sqlglot.parse(sql, dialect="postgres")
    except sqlglot.errors.SqlglotError as e:
        raise SQLValidationError(f"SQL syntax error: {e}") from e

    # 2. check for exactly one statement
    if len(statements) != 1:
        raise SQLValidationError(
            f"Expected exactly 1 statement, got {len(statements)}"
        )

    statement = statements[0]

    if statement is None:
        raise SQLValidationError("SQL parsed to empty statement")

    # 3. the root must be a query: SELECT, or UNION / INTERSECT / EXCEPT of selects
    if not isinstance(statement, (exp.Select, exp.SetOperation)):
        kind = type(statement).__name__
        raise SQLValidationError(
            f"Only SELECT statements are permitted, got {kind}"
        )

    # 4. nothing anywhere in the tree may write, lock, or reach into the server
    for node in statement.walk():
        _check_node(node)

    return sql


def _check_node(node: exp.Expression) -> None:
    if isinstance(node, _FORBIDDEN_NODES):
        raise SQLValidationError(f"{type(node).__name__} is not permitted in a read-only query")

    if isinstance(node, exp.Anonymous):  # any function sqlglot has no dedicated node for
        name = node.name.lower()
        if (
            name.startswith(_BLOCKED_FUNCTION_PREFIXES)
            or name in _BLOCKED_FUNCTIONS
            or "_to_xml" in name  # query_to_xml, table_to_xml, ... run their argument
        ):
            raise SQLValidationError(f"Function {name} is not permitted")

    if isinstance(node, exp.Table):
        name, schema = node.name.lower(), node.db.lower()
        if schema in _CATALOG_SCHEMAS or name.startswith("pg_"):
            raise SQLValidationError("System catalogs are not permitted")


def enforce_row_limit(sql: str, max_rows: int = MAX_RESULT_ROWS) -> str:
    # caps how many rows a validated query can return. called after validate_sql.
    # always returns sql regenerated from the checked tree (comments dropped), so what
    # runs is what was validated, not a string postgres might read differently.
    statement = sqlglot.parse_one(sql, dialect="postgres")

    limit = statement.args.get("limit")
    if limit is None:
        statement.set("limit", exp.Limit(expression=exp.Literal.number(max_rows + 1)))
    else:
        # only "LIMIT <integer>" can be checked here. FETCH FIRST, LIMIT 4000+1000 or
        # LIMIT '5000' would otherwise let postgres send any number of rows
        value = limit.expression if isinstance(limit, exp.Limit) else None
        if not (isinstance(value, exp.Literal) and value.is_int):
            raise SQLValidationError("Use LIMIT with a plain integer")
        if int(value.this) > max_rows:
            raise SQLValidationError(
                f"LIMIT {value.this} exceeds the maximum of {max_rows} rows"
            )

    return statement.sql(dialect="postgres", comments=False)
