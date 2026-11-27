"""Table query: finds Evidence by computing over SEC financial data.

Owns SQL safety: the model is shown one table's schema, its query must pass the
parser check, it runs read-only with no outside access and with time and row
limits, and it gets one retry.
"""

import logging
import math
import re
import threading
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
from opentelemetry.trace import Span

from app import tracing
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
- Match a company from the start of its name, such as company ILIKE 'FORD MOTOR%', using the
  names listed below when one fits. Registered names often drop "The" and add "INC" or "CORP".
- Ask only for the periods the question needs, so every company asked about fits in the rows.
- Never rescale an amount: no value / 1000000, even if the question asks for millions.
- Return the filed figures themselves, one per row, even when the question asks for a
  difference, ratio or growth: whoever reads the rows does that arithmetic. Compute in SQL only
  to rank or filter across many companies, and then select the figures you computed from too.
- Never add different tags together: they overlap. For total revenue ask for every revenue tag
  and keep them as separate rows.
- For a fiscal year use form = '10-K' and quarters = 4, or quarters = 0 for a balance. Fiscal
  years end in different months, so filter period_end by a range of dates.
- Return at most {limit} rows, and only the columns needed to answer.
- Always select company, tag, period_end, unit, cik and accession with each filed figure.
- Name a column holding a filed amount "value". Name computed columns for what they are.
- The figures come from reports filed {first} to {last}, which also repeat earlier years.
Company names in the data that may be meant: {companies}
Reply with the SQL only."""


class QueryFailed(Exception):
    """Neither query could be run, which is not the same as finding nothing."""


class TableQuery:
    def __init__(
        self, database: Path, chat: ChatModel, row_limit: int = 30, timeout: float = 10
    ) -> None:
        self._database, self._chat = database, chat
        self._row_limit, self._timeout = row_limit, timeout

    @property
    def available(self) -> bool:
        return self._database.is_file()

    def ask(self, question: str) -> list[Evidence]:
        """One piece of Evidence per result row, or none if nothing matched."""
        with tracing.step("table query", "TOOL") as span:
            attempts: list[dict[str, Any]] = []
            found: list[Evidence] = []
            try:
                found = self._ask(question, span, attempts)
            finally:
                rows = [item.text for item in found]
                tracing.note(span, made={"attempts": attempts, "rows": rows})
            span.set_attribute(tracing.EVIDENCE_COUNT, len(found))
            if found and isinstance(found[0].location, QueryLocation):
                span.set_attribute(tracing.DETAIL, found[0].location.query[:2000])
            return found

    def _ask(self, question: str, span: Span, attempts: list[dict[str, Any]]) -> list[Evidence]:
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
            companies = _companies(connection, question)
            tracing.note(
                span, given={"question": question, "companies that may be meant": companies}
            )
            system = (
                PROMPT.replace("{limit}", str(self._row_limit))
                .replace("{first}", str(first))
                .replace("{last}", str(last))
                .replace("{companies}", "; ".join(companies) or "unknown")
            )
            messages: list[ChatMessage] = [
                {"role": "system", "content": system},
                {"role": "user", "content": question},
            ]
            for _ in range(2):
                reply = "".join(self._chat.stream(messages))
                failed = True
                attempt: dict[str, Any] = {"sql": _sql_in(reply)}
                attempts.append(attempt)
                try:
                    sql = safe_sql(attempt["sql"], TABLE)
                    attempt["parse check"] = "passed"
                    attempt["sql run"] = sql
                    columns, rows = self._run(connection, sql)
                    attempt["rows"] = len(rows)
                    if rows:
                        return [
                            _evidence(columns, row, sql, number)
                            for number, row in enumerate(rows, start=1)
                        ]
                    problem, failed = "The query returned no rows.", False
                except UnsafeQuery as error:
                    problem = str(error)
                    attempt["parse check"] = "refused"
                except duckdb.Error as error:
                    problem = str(error)[:400]
                attempt["problem"] = problem
                log.warning("Table query attempt failed: %s", problem)
                messages = [
                    *messages[:2],
                    {"role": "assistant", "content": reply[:2000]},
                    {"role": "user", "content": f"{problem} Reply with a corrected query only."},
                ]
        if failed:
            raise QueryFailed(problem)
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


# Words that start a sentence or a period rather than a company's name.
_NOT_NAMES = {
    "the",
    "a",
    "an",
    "and",
    "or",
    "of",
    "in",
    "by",
    "for",
    "what",
    "which",
    "who",
    "how",
    "did",
    "does",
    "was",
    "were",
    "is",
    "are",
    "between",
    "compare",
    "fiscal",
}
_MATCHES = 4  # names offered for each one the Question seems to mention


def _companies(connection: duckdb.DuckDBPyConnection, question: str) -> list[str]:
    """Registered names that start like the capitalised words in the Question."""
    found: dict[str, None] = {}
    for run in re.findall(r"[A-Z][\w&.\-]*(?:'s)?(?:\s+[A-Z&][\w&.\-]*(?:'s)?)*", question):
        words = [w.removesuffix("'s") for w in run.split()]
        while words and words[0].lower() in _NOT_NAMES:
            words.pop(0)
        while words:
            # Shortest names first: the parent company before its subsidiaries.
            matches = connection.execute(
                f"SELECT DISTINCT company FROM {TABLE} WHERE company ILIKE ? "
                "ORDER BY length(company), company LIMIT ?",
                [" ".join(words).replace("%", "").replace("_", "") + "%", _MATCHES],
            ).fetchall()
            if matches:
                found.update(dict.fromkeys(name for [name] in matches))
                break
            words.pop()  # "Intel Research" is not a company; "Intel" is
    return list(found)[:12]


def _sql_in(reply: str) -> str:
    fenced = re.search(r"```(?:sql)?\s*(.*?)```", reply, re.DOTALL | re.IGNORECASE)
    return (fenced.group(1) if fenced else reply).strip()


def _evidence(columns: Sequence[str], row: Sequence[Any], sql: str, number: int) -> Evidence:
    values = dict(zip(_distinct(columns), row, strict=True))
    shown = {column: _shown(column, value) for column, value in values.items()}
    figures = tuple(
        Figure(column, shown[column], "USD" if _in_dollars(column, values) else "")
        for column, value in values.items()
        if column not in _LABELS
        and isinstance(value, (int, float, Decimal))
        and not isinstance(value, bool)
        and math.isfinite(value)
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


def _distinct(columns: Sequence[str]) -> list[str]:
    """Lower case names, numbering repeats so that no column is lost."""
    names: list[str] = []
    for column in (c.lower() for c in columns):
        name, number = column, 2
        while name in names:
            name, number = f"{column}_{number}", number + 1
        names.append(name)
    return names


def _in_dollars(column: str, values: dict[str, Any]) -> bool:
    # "value" alone, or numbered when a query returns several: not "value_pct".
    return values.get("unit") == "USD" and bool(re.fullmatch(r"value(_\d+)?", column))


def _shown(column: str, value: Any) -> str:
    """The exact value, written without an exponent."""
    if value is None:
        return ""
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return str(value)[:200]
    if column in _LABELS or not math.isfinite(value):
        return str(value)
    value = float(value) if isinstance(value, (float, Decimal)) else value
    if value == int(value):
        return f"{int(value):,}" if abs(value) >= 10_000 else str(int(value))
    if abs(value) >= 1:
        return f"{value:,.4f}".rstrip("0").rstrip(".")
    return f"{value:.6f}".rstrip("0")
