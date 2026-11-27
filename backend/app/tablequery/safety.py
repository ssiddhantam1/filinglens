"""Lets through one read-only SELECT over the one table, and nothing else."""

import re

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

# Functions the parser does not know by name, which cannot reach outside the table.
_ALLOWED = {"strftime", "date_part", "list_value", "median", "year", "month"}


# One call to any of these can use more memory than the interrupt can stop in time.
_HUGE = (exp.GenerateSeries, exp.Repeat, exp.Pad, exp.Format)


# Factors this large or small change an amount's scale. 100, for a percentage, does not.
_SCALE = 1000
RESCALED = (
    "Return filed amounts in full, as stored: never multiply or divide them by a scale such as "
    "1000000, even when the question asks for millions."
)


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
    ctes = list(with_.expressions) if with_ is not None else []
    names = {table} | {cte.alias.lower() for cte in ctes}
    if not all(re.fullmatch(r"(?!duckdb_|sqlite_|pg_)[a-z_]\w*", name) for name in names):
        raise UnsafeQuery("Give each WITH part a plain name.")

    # A WITH part may read only the table and the parts before it: any other name would
    # reach one of the database's own views.
    for position, cte in enumerate(ctes):
        _check(cte, {table} | {earlier.alias.lower() for earlier in ctes[:position]}, table)
    if with_ is not None:
        query_body = query.copy()
        query_body.set("with_" if query_body.args.get("with_") else "with", None)
    else:
        query_body = query
    _check(query_body, names, table)
    if _rescales(query):
        raise UnsafeQuery(RESCALED)
    return query.sql(dialect="duckdb")


def rescales(sql: str) -> bool:
    """Whether a query returns an amount divided or multiplied by a scale.

    Its result would still be labelled with the filed unit, so a figure of millions would
    read as dollars.
    """
    try:
        statements = sqlglot.parse(sql, dialect="duckdb")
    except SqlglotError:
        return False
    return any(_rescales(statement) for statement in statements if statement is not None)


def _rescales(query: exp.Expr) -> bool:
    # Only what is returned: filtering or ordering by "value / 1e9" changes no result.
    for select in query.find_all(exp.Select):
        for returned in select.expressions:
            for node in returned.find_all(exp.Mul, exp.Div, exp.IntDiv):
                for amount, factor in ((node.left, node.right), (node.right, node.left)):
                    size = _constant(factor)
                    if size is None or not amount.find(exp.Column):
                        continue
                    if abs(size) >= _SCALE or 0 < abs(size) <= 1 / _SCALE:
                        return True
    return False


def _constant(node: exp.Expr) -> float | None:
    """The value of an expression made of numbers alone, or None."""
    if isinstance(node, exp.Literal):
        try:
            return float(node.this)
        except ValueError:
            return None
    if isinstance(node, (exp.Paren, exp.Cast, exp.TryCast)):
        return _constant(node.this)
    if isinstance(node, exp.Neg):
        inner = _constant(node.this)
        return None if inner is None else -inner
    if isinstance(node, (exp.Mul, exp.Div, exp.IntDiv, exp.Pow)):
        left, right = _constant(node.this), _constant(node.expression)
        if left is None or right is None:
            return None
        try:
            if isinstance(node, exp.Mul):
                return left * right
            if isinstance(node, exp.Pow):
                return float(left**right)
            return left / right
        except (ZeroDivisionError, OverflowError):
            return None
    return None


def _check(tree: exp.Expr, names: set[str], table: str) -> None:
    for node in tree.walk():
        if isinstance(node, _HUGE):
            raise UnsafeQuery("Functions that build long lists or texts are not allowed.")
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
