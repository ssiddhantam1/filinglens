# 05: Table query

**What to build:** A Question becomes safe SQL over the SEC table, and its rows become Evidence.

**Blocked by:** 04

**Status:** ready-for-agent

- [ ] Only one read-only SELECT over the one table; no file or network access
- [ ] Time and row limits
- [ ] One retry with the error
- [ ] Evidence carries the query, exact values, units and a link to the filing
