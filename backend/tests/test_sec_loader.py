import duckdb

from app.tablequery.load import load
from tests.sec_data import NUM, fact, quarter


def rows(database, columns="company, tag, period_end::VARCHAR, value"):
    with duckdb.connect(str(database), read_only=True) as connection:
        return connection.execute(f"SELECT {columns} FROM facts ORDER BY ALL").fetchall()


def test_joins_each_figure_to_the_company_that_filed_it(tmp_path):
    count = load([quarter(tmp_path / "q.zip")], tmp_path / "facts.duckdb")

    assert count == 2
    assert rows(tmp_path / "facts.duckdb") == [
        ("ACME CORP", "Revenues", "2016-12-31", 12e9),
        ("ACME CORP", "Revenues", "2017-12-31", 13.535e9),
    ]


def test_leaves_out_custom_tags_empty_values_and_other_forms(tmp_path):
    sub = [
        ["0000000001-18-000001", "101", "ACME CORP", "10-K", "20180220"],
        ["0000000002-18-000001", "102", "BETA INC", "8-K", "20180220"],
    ]
    num = [
        fact("Revenues", "20171231", "5"),
        fact("OwnTag", "20171231", "6", version="0000000001-18-000001"),
        fact("Assets", "20171231", ""),
        fact("Revenues", "20171231", "7", adsh="0000000002-18-000001"),
    ]

    load([quarter(tmp_path / "q.zip", sub, num)], tmp_path / "facts.duckdb")

    assert rows(tmp_path / "facts.duckdb", "tag, value") == [("Revenues", 5.0)]


def test_a_fact_filed_again_later_keeps_the_latest_value(tmp_path):
    first = quarter(tmp_path / "a.zip", num=[fact("Revenues", "20171231", "5")])
    later = quarter(
        tmp_path / "b.zip",
        sub=[["0000000001-19-000001", "101", "ACME CORP", "10-K", "20190220"]],
        num=[fact("Revenues", "20171231", "6", adsh="0000000001-19-000001")],
    )

    load([later, first], tmp_path / "facts.duckdb")

    assert rows(tmp_path / "facts.duckdb", "value") == [(6.0,)]


def test_leaves_out_figures_broken_down_by_segment(tmp_path):
    header = [*NUM, "segments"]
    num = [
        [*fact("Revenues", "20171231", "5"), ""],
        [*fact("Revenues", "20171231", "2"), "BusinessSegments=Retail;"],
    ]

    load([quarter(tmp_path / "q.zip", num=num, num_header=header)], tmp_path / "facts.duckdb")

    assert rows(tmp_path / "facts.duckdb", "value") == [(5.0,)]
