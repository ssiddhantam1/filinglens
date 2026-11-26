"""Table query: finds Evidence by computing over SEC financial data.

Owns SQL safety: the model is shown one table's schema, its query must pass the
parser check, it runs read-only with no outside access and with time and row
limits, and it gets one retry.
"""

import logging
import re
import threading
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb

from app.evidence import Evidence, Figure, QueryLocation
from app.providers.base import ChatMessage, ChatModel
from app.tablequery.safety import UnsafeQuery, safe_sql

log = logging.getLogger(__name__)

DATASET = "SEC Financial Statement Data Sets"
TABLE = "facts"
# Columns that identify a fact. Their numbers are not figures an Answer would quote.
_LABELS = {"cik", "quarters", "fiscal_year", "year", "period_end", "filed", "accession"}

PROMPT = """\
You write one DuckDB SELECT query over this table of figures from company filings.

facts(
  company VARCHAR,      -- upper case, such as 'APPLE INC'; match with ILIKE '%name%'
  cik BIGINT,           -- the company's SEC number
  coregistrant VARCHAR, -- '' for the company itself, else a subsidiary such as 'EntergyArkansas'
  form VARCHAR,         -- '10-K' annual, '10-Q' quarterly
  period_end DATE,      -- last day of the period the figure covers
  quarters INTEGER,     -- length: 4 for a year, 1 for a quarter, 0 for a balance on that date
  tag VARCHAR,          -- US GAAP name of the figure
  unit VARCHAR,         -- 'USD', 'shares', 'USD/shares' or 'pure'
  value DOUBLE,         -- the full amount, not in thousands or millions
  accession VARCHAR,
  filed DATE
)

Common tags: Revenues, RevenueFromContractWithCustomerExcludingAssessedTax, SalesRevenueNet,
RegulatedAndUnregulatedOperatingRevenue, UtilityRevenue (utilities), OperatingIncomeLoss,
NetIncomeLoss, Assets, Liabilities, StockholdersEquity,
CashAndCashEquivalentsAtCarryingValue, LongTermDebt,
LongTermDebtNoncurrent, EarningsPerShareBasic, ResearchAndDevelopmentExpense,
NetCashProvidedByUsedInOperatingActivities, InterestExpense, OperatingExpenses.
Companies use different revenue tags, so match revenue with tag IN (...).

Rules:
- Unless a subsidiary is asked about, keep coregistrant = ''.
- Return at most {limit} rows, and only the columns needed to answer.
- Always select company, tag, period_end, unit, cik and accession with each figure.
- Name a column holding a filed amount "value". Name computed columns for what they are.
- The figures come from reports filed {first} to {last}, which also repeat earlier years.
Reply with the SQL only."""


class TableQuery:
    def __init__(
        self, database: Path, chat: ChatModel, row_limit: int = 20, timeout: float = 10
    ) -> None:
        self._database, self._chat = database, chat
        self._row_limit, self._timeout = row_limit, timeout

    @property
    def available(self) -> bool:
        return self._database.is_file()

    def ask(self, question: str) -> list[Evidence]:
        """One piece of Evidence per result row, or none if no query worked."""
        with duckdb.connect(
            str(self._database),
            read_only=True,
            config={
                "enable_external_access": False,
                "autoinstall_known_extensions": False,
                "autoload_known_extensions": False,
                "memory_limit": "512MB",
                "threads": 2,
                "lock_configuration": True,
            },
        ) as connection:
            [first, last] = connection.execute(
                f"SELECT min(filed), max(filed) FROM {TABLE}"
            ).fetchone() or (None, None)
            system = (
                PROMPT.replace("{limit}", str(self._row_limit))
                .replace("{first}", str(first))
                .replace("{last}", str(last))
            )
            messages: list[ChatMessage] = [
                {"role": "system", "content": system},
                {"role": "user", "content": question},
            ]
            for _ in range(2):
                reply = "".join(self._chat.stream(messages))
                try:
                    sql = safe_sql(_sql_in(reply), TABLE)
                    columns, rows = self._run(connection, sql)
                    if rows:
                        return [
                            _evidence(columns, row, sql, number)
                            for number, row in enumerate(rows, start=1)
                        ]
                    problem = "The query returned no rows."
                except UnsafeQuery as error:
                    problem = str(error)
                except duckdb.Error as error:
                    problem = str(error)[:400]
                log.warning("Table query attempt failed: %s", problem)
                messages = [
                    *messages[:2],
                    {"role": "assistant", "content": reply[:2000]},
                    {"role": "user", "content": f"{problem} Reply with a corrected query only."},
                ]
        return []

    def _run(
        self, connection: duckdb.DuckDBPyConnection, sql: str
    ) -> tuple[list[str], list[tuple[Any, ...]]]:
        timer = threading.Timer(self._timeout, connection.interrupt)
        timer.start()
        try:
            cursor = connection.execute(sql)
            rows = cursor.fetchmany(self._row_limit)
            return [column[0] for column in cursor.description or []], rows
        finally:
            timer.cancel()


def _sql_in(reply: str) -> str:
    fenced = re.search(r"```(?:sql)?\s*(.*?)```", reply, re.DOTALL | re.IGNORECASE)
    return (fenced.group(1) if fenced else reply).strip()


def _evidence(columns: Sequence[str], row: Sequence[Any], sql: str, number: int) -> Evidence:
    values = dict(zip((c.lower() for c in columns), row, strict=True))
    shown = {column: _shown(column, value) for column, value in values.items()}
    figures = tuple(
        Figure(column, shown[column], "USD" if _in_dollars(column, values) else "")
        for column, value in values.items()
        if column not in _LABELS
        and isinstance(value, (int, float, Decimal))
        and not isinstance(value, bool)
    )
    url = None
    cik, accession = values.get("cik"), str(values.get("accession") or "")
    if isinstance(cik, int) and re.fullmatch(r"[\d-]+", accession):
        folder = accession.replace("-", "")
        url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{folder}/"
    text = " | ".join(
        f"{column}: {value}"
        for column, value in shown.items()
        if column not in ("cik", "accession")
    )
    return Evidence("query_row", text, QueryLocation(DATASET, sql, number, url), figures=figures)


def _in_dollars(column: str, values: dict[str, Any]) -> bool:
    return values.get("unit") == "USD" and column.startswith("value")


def _shown(column: str, value: Any) -> str:
    """The exact value, written without an exponent."""
    if value is None:
        return ""
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return str(value)[:200]
    if column in _LABELS:
        return str(value)
    value = float(value) if isinstance(value, (float, Decimal)) else value
    if value == int(value):
        return f"{int(value):,}" if abs(value) >= 10_000 else str(int(value))
    if abs(value) >= 1:
        return f"{value:,.4f}".rstrip("0").rstrip(".")
    return f"{value:.6f}".rstrip("0")
