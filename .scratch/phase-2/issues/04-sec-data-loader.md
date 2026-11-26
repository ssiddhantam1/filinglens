# 04: Load SEC financial data

**What to build:** A command turns Financial Statement Data Sets ZIPs into one DuckDB table.

**Blocked by:** None

**Status:** resolved

- [x] Joins submissions and figures, keeping filer, period, tag, unit, value and accession
- [x] A fact repeated across quarters keeps the latest filing
- [x] Handles files with and without the segments column
