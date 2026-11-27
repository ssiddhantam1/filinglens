import pytest

from app.evidence import Figure, QueryLocation
from app.tablequery.load import load
from app.tablequery.query import QueryFailed, TableQuery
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
        "WITH a AS (SELECT * FROM duckdb_databases), duckdb_databases AS (SELECT 1) "
        "SELECT * FROM a",
        "WITH sqlite_master AS (SELECT * FROM sqlite_master) SELECT * FROM sqlite_master",
        "WITH a AS (SELECT * FROM b), b AS (SELECT 1) SELECT * FROM a",
        "SELECT length(range(0, 60000000)) FROM facts",
        "SELECT repeat('a', 1000000000) FROM facts",
        "SELECT lpad('a', 1000000000, 'b') FROM facts",
        "SELECT rpad('a', 1000000000, 'b') FROM facts",
        "SELECT format('{:>1000000000}', 'a') FROM facts",
        "SELECT printf('%1000000000d', 1) FROM facts",
    ],
)
def test_anything_but_one_select_over_the_table_is_refused(database, sql):
    chat = FakeChat(sql)

    with pytest.raises(QueryFailed):
        TableQuery(database, chat).ask("Revenue?")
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

    with pytest.raises(QueryFailed):
        TableQuery(database, FakeChat(slow), timeout=0.2).ask("Revenue?")


def test_is_unavailable_until_the_data_is_loaded(tmp_path):
    assert not TableQuery(tmp_path / "missing.duckdb", FakeChat()).available


def test_a_query_that_honestly_finds_nothing_is_not_a_failure(database):
    chat = FakeChat("SELECT value FROM facts WHERE value < 0")

    assert TableQuery(database, chat).ask("Losses?") == []


@pytest.mark.parametrize("expression", ["1.0 / 0", "-1.0 / 0", "'nan'::DOUBLE"])
def test_a_value_that_is_not_a_number_is_shown_but_is_no_figure(database, expression):
    sql = f"SELECT company, {expression} AS ratio FROM facts LIMIT 1"

    [found] = TableQuery(database, FakeChat(sql)).ask("Ratio?")

    assert found.figures == ()


def test_columns_with_the_same_name_are_all_kept(database):
    sql = "SELECT a.value, b.value FROM facts a, facts b WHERE a.value > b.value"

    [found] = TableQuery(database, FakeChat(sql)).ask("Both?")

    assert [f.value for f in found.figures] == ["13,535,000,000", "12,000,000,000"]


def test_only_a_filed_amount_is_marked_as_dollars(database):
    sql = "SELECT unit, value, value / value AS value_pct FROM facts ORDER BY value LIMIT 1"

    [found] = TableQuery(database, FakeChat(sql)).ask("Share?")

    assert [f.unit for f in found.figures] == ["USD", ""]


@pytest.mark.parametrize(
    "amount",
    [
        "value / 1e6 AS value",
        "value / 1000000.0 AS value_millions",
        "round(value / (1000 * 1000), 1) AS value",
        "value * 0.000001 AS net_income",
        "value // 1000 AS value",
        "value / power(10, 9) AS billions",
        "value / CAST('1000000' AS DOUBLE) AS value",
        "max(value) / 1000000 AS value",
    ],
)
def test_a_query_that_rescales_amounts_is_refused_and_corrected(database, amount):
    rescaled = f"SELECT company, unit, {amount} FROM facts GROUP BY company, unit, value"
    chat = FakeChat(replies=[rescaled, GOOD])

    latest, _ = TableQuery(database, chat).ask("Acme's revenue in millions?")

    assert latest.figures == (Figure("value", "13,535,000,000", "USD"),)
    assert "in full" in chat.calls[1][-1]["content"]


def test_a_rescaling_hidden_in_a_with_part_is_refused(database):
    hidden = "WITH m AS (SELECT company, value / 1e6 AS v FROM facts) SELECT company, v FROM m"

    with pytest.raises(QueryFailed, match="in full"):
        TableQuery(database, FakeChat(hidden)).ask("Revenue?")


@pytest.mark.parametrize(
    "query",
    [
        "SELECT company, value, value / value * 100 AS share_pct FROM facts",
        "SELECT company, value FROM facts WHERE value / 1e9 > 1",
    ],
)
def test_percentages_and_filters_by_size_are_still_allowed(database, query):
    assert TableQuery(database, FakeChat(query)).ask("Which are large?")
