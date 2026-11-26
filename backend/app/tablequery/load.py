"""Loads SEC Financial Statement Data Sets into the one table Table query reads.

Run from `backend/`: `uv run python -m app.tablequery.load <quarter>.zip [...]`
"""

import argparse
import shutil
import tempfile
import zipfile
from collections.abc import Sequence
from pathlib import Path

import duckdb

from app.core.config import Settings

FORMS = ("10-K", "10-K/A", "10-Q", "10-Q/A")
_FILES = ("sub.txt", "num.txt")


def load(archives: Sequence[Path], database: Path) -> int:
    """Replaces the database with the facts in these quarterly ZIPs. Returns their count."""
    database.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=database.parent) as scratch:
        built = Path(scratch) / "facts.duckdb"
        with duckdb.connect(str(built)) as connection:
            for number, archive in enumerate(archives):
                _read(connection, archive, Path(scratch) / str(number), first=number == 0)
            # A later filing repeats earlier figures, sometimes restated: keep the latest.
            connection.execute("""
                CREATE TABLE facts AS
                SELECT * FROM staged
                QUALIFY row_number() OVER (
                    PARTITION BY cik, coregistrant, tag, period_end, quarters, unit
                    ORDER BY filed DESC, accession DESC
                ) = 1
                ORDER BY company, tag, period_end
            """)
            connection.execute("DROP TABLE staged")
            [count] = connection.execute("SELECT count(*) FROM facts").fetchone() or (0,)
        built.replace(database)
    return int(count)


def _read(connection: duckdb.DuckDBPyConnection, archive: Path, folder: Path, first: bool) -> None:
    folder.mkdir()
    # Only these two names are ever written, whatever else the archive holds.
    with zipfile.ZipFile(archive) as zipped:
        for name in _FILES:
            with zipped.open(name) as source, (folder / name).open("wb") as target:
                shutil.copyfileobj(source, target)
    for name in _FILES:
        connection.execute(
            f"CREATE OR REPLACE TEMP TABLE {name[:3]} AS SELECT * FROM read_csv("
            "?, delim='\t', header=true, quote='', escape='', all_varchar=true, "
            "null_padding=true, strict_mode=false)",
            [str(folder / name)],
        )
    columns = {row[0] for row in connection.execute("DESCRIBE num").fetchall()}
    # Figures broken down by segment are left out: they are parts of the totals.
    whole = "AND coalesce(num.segments, '') = ''" if "segments" in columns else ""
    forms = ", ".join(f"'{form}'" for form in FORMS)
    into = "CREATE TABLE staged AS" if first else "INSERT INTO staged"
    connection.execute(f"""
        {into}
        SELECT
            sub.name AS company,
            CAST(sub.cik AS BIGINT) AS cik,
            coalesce(num.coreg, '') AS coregistrant,
            sub.form AS form,
            try_strptime(num.ddate, '%Y%m%d')::DATE AS period_end,
            CAST(num.qtrs AS INTEGER) AS quarters,
            num.tag AS tag,
            num.uom AS unit,
            CAST(num.value AS DOUBLE) AS value,
            num.adsh AS accession,
            try_strptime(sub.filed, '%Y%m%d')::DATE AS filed
        FROM num JOIN sub ON num.adsh = sub.adsh
        WHERE sub.form IN ({forms})
          AND num.version != num.adsh  -- a company's own tags mean nothing elsewhere
          AND try_cast(num.value AS DOUBLE) IS NOT NULL
          {whole}
    """)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", nargs="+", type=Path)
    arguments = parser.parse_args()
    database = Settings().sec_database
    print(f"Loaded {load(arguments.archives, database):,} facts into {database}")


if __name__ == "__main__":
    main()
