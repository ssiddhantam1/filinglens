"""Lets through one read-only SELECT over the one table, and nothing else."""

import re

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

# Functions the parser does not know by name, which cannot reach outside the table.
_ALLOWED = {"strftime", "date_part", "list_value", "median", "year", "month"}


class UnsafeQuery(ValueError):
    """The message says why, so the model can correct itself."""


def safe_sql(sql: str, table: str) -> str:
    """The query rewritten from its parse tree, or UnsafeQuery."""
    try:
        statements = [s for s in sqlglot.parse(sql, dialect="duckdb") if s is not None]
    except SqlglotError as error:
        raise UnsafeQuery("The SQL could not be parsed.") from error
    if len(statements) != 1 or not isinstance(statements[0], exp.Query):
        raise UnsafeQuery("Write exactly one SELECT statement.")
    [query] = statements

    # Only top-level CTEs, with plain names, so a name can never be a file path.
    with_ = query.args.get("with_") or query.args.get("with")
    if with_ is not None and with_.args.get("recursive"):
        raise UnsafeQuery("Recursive queries are not allowed.")
    names = {table} | {cte.alias.lower() for cte in (with_.expressions if with_ else [])}
    if not all(re.fullmatch(r"[a-z_]\w*", name) for name in names):
        raise UnsafeQuery("Give each WITH part a plain name.")

    for node in query.walk():
        if isinstance(node, (exp.From, exp.Join)):
            if not isinstance(node.this, (exp.Table, exp.Subquery)):
                raise UnsafeQuery(f"Read only from the table {table}.")
        elif isinstance(node, exp.Table):
            plain = isinstance(node.this, exp.Identifier)
            qualified = node.args.get("db") or node.args.get("catalog")
            if not plain or qualified or node.name.lower() not in names:
                raise UnsafeQuery(f"Read only from the table {table}.")
        elif isinstance(node, exp.Anonymous) and node.name.lower() not in _ALLOWED:
            raise UnsafeQuery(f"The function {node.name} is not allowed.")
    return query.sql(dialect="duckdb")
