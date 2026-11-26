import pytest

from app.evidence import Figure, QueryLocation
from app.tablequery.load import load
from app.tablequery.query import TableQuery
from tests.fakes import FakeChat
from tests.sec_data import quarter

GOOD = (
    "SELECT company, tag, period_end, unit, value, cik, accession FROM facts "
    "WHERE company ILIKE '%acme%' ORDER BY period_end DESC"
)


@pytest.fixture
def database(tmp_path):
    load([quarter(tmp_path / "q.zip")], tmp_path / "facts.duckdb")
    return tmp_path / "facts.duckdb"


def test_each_result_row_becomes_evidence_with_exact_values(database):
    chat = FakeChat(f"```sql\n{GOOD}\n```")

    latest, earlier = TableQuery(database, chat).ask("What was Acme's revenue?")

    assert latest.kind == "query_row"
    assert "company: ACME CORP" in latest.text
    assert latest.figures == (Figure("value", "13,535,000,000", "USD"),)
    assert earlier.figures[0].value == "12,000,000,000"
    assert isinstance(latest.location, QueryLocation)
    assert latest.location.row == 1
    assert "facts" in latest.location.query
    assert latest.location.url == (
        "https://www.sec.gov/Archives/edgar/data/101/000000000118000001/"
    )


@pytest.mark.parametrize(
    "question",
    ["What was Acme's revenue?", "How did The Acme Corporation Revenue change?"],
)
def test_the_model_is_given_the_registered_names_the_question_may_mean(database, question):
    chat = FakeChat(GOOD)

    TableQuery(database, chat).ask(question)

    assert "may be meant: ACME CORP\n" in chat.calls[0][0]["content"]


def test_computed_columns_carry_no_unit(database):
    sql = "SELECT company, max(value) / min(value) - 1 AS growth FROM facts GROUP BY company"

    [found] = TableQuery(database, FakeChat(sql)).ask("How fast did revenue grow?")

    assert found.figures == (Figure("growth", "0.127917", ""),)


def test_the_model_sees_one_table_and_when_it_was_filed(database):
    chat = FakeChat(GOOD)

    TableQuery(database, chat).ask("Revenue?")

    system = chat.calls[0][0]["content"]
    assert "facts(" in system
    assert "filed 2018-02-20 to 2018-02-20" in system


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE facts",
        "DELETE FROM facts",
        "SELECT 1; DROP TABLE facts",
        "COPY facts TO '/tmp/out.csv'",
        "ATTACH '/tmp/other.db'",
        "SET enable_external_access = true",
        "PRAGMA database_list",
        "SELECT * FROM read_csv('/etc/passwd')",
        "SELECT * FROM read_text('/etc/passwd')",
        "SELECT * FROM '/etc/passwd'",
        "SELECT * FROM information_schema.tables",
        "SELECT * FROM duckdb_settings()",
        "SELECT * FROM facts, range(1000000000)",
        "SELECT getenv('HOME') FROM facts",
        "SELECT (SELECT content FROM read_text('/etc/passwd')) FROM facts",
        "WITH RECURSIVE t AS (SELECT 1 UNION ALL SELECT * FROM t) SELECT * FROM t",
        "SELECT * FROM '/etc/passwd' WHERE EXISTS "
        '(WITH "/etc/passwd" AS (SELECT 1) SELECT * FROM "/etc/passwd")',
    ],
)
def test_anything_but_one_select_over_the_table_is_refused(database, sql):
    chat = FakeChat(sql)

    assert TableQuery(database, chat).ask("Revenue?") == []
    assert len(chat.calls) == 2  # the first try and one retry
    assert "corrected query" in chat.calls[1][-1]["content"]


@pytest.mark.parametrize(
    "bad", ["SELECT nope FROM facts", "SELECT * FROM facts WHERE value < 0", "I cannot do that."]
)
def test_a_query_that_fails_is_retried_once_with_the_reason(database, bad):
    chat = FakeChat(replies=[bad, GOOD])

    assert len(TableQuery(database, chat).ask("Revenue?")) == 2
    assert len(chat.calls) == 2


def test_rows_are_limited(database):
    assert len(TableQuery(database, FakeChat(GOOD), row_limit=1).ask("Revenue?")) == 1


def test_a_slow_query_is_stopped(database):
    slow = (
        "WITH a AS (SELECT value FROM facts), "
        "b AS (SELECT x.value FROM a x, a y, a z, a w, a v, a u, a t, a s, a r, a q), "
        "c AS (SELECT x.value FROM b x, b y, b z) SELECT sum(sqrt(value)) FROM c"
    )

    assert TableQuery(database, FakeChat(slow), timeout=0.2).ask("Revenue?") == []


def test_is_unavailable_until_the_data_is_loaded(tmp_path):
    assert not TableQuery(tmp_path / "missing.duckdb", FakeChat()).available
