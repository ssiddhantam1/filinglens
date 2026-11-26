# 05: Table query

**What to build:** A Question becomes safe SQL over the SEC table, and its rows become Evidence.

**Blocked by:** 04

**Status:** resolved

- [x] Only one read-only SELECT over the one table; no file or network access
- [x] Time and row limits
- [x] One retry with the error
- [x] Evidence carries the query, exact values, units and a link to the filing
