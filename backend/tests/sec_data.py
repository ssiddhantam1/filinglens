"""A tiny made-up quarter in the shape of the SEC Financial Statement Data Sets."""

import zipfile
from pathlib import Path

SUB = ["adsh", "cik", "name", "form", "filed"]
NUM = ["adsh", "tag", "version", "coreg", "ddate", "qtrs", "uom", "value", "footnote"]


def tsv(header: list[str], rows: list[list[str]]) -> str:
    return "".join("\t".join(row) + "\n" for row in [header, *rows])


def quarter(
    path: Path,
    sub: list[list[str]] | None = None,
    num: list[list[str]] | None = None,
    num_header: list[str] = NUM,
) -> Path:
    sub = sub or [["0000000001-18-000001", "101", "ACME CORP", "10-K", "20180220"]]
    num = num or [
        fact("Revenues", "20171231", "13535000000"),
        fact("Revenues", "20161231", "12000000000"),
    ]
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("sub.txt", tsv(SUB, sub))
        archive.writestr("num.txt", tsv(num_header, num))
    return path


def fact(
    tag: str,
    ddate: str,
    value: str,
    adsh: str = "0000000001-18-000001",
    version: str = "us-gaap/2017",
    coreg: str = "",
    qtrs: str = "4",
) -> list[str]:
    return [adsh, tag, version, coreg, ddate, qtrs, "USD", value, ""]
