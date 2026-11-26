# SEC financial data is shared public data in its own DuckDB file

Table query reads one flat table built from SEC Financial Statement Data Sets, rebuilt by a loader and opened read-only with outside access disabled. It holds only public filings, so it carries no user id, an exception to ADR 0005 that ends if analysts upload spreadsheets of their own. One table keeps the schema small enough for a prompt, and Table query alone decides what SQL may run.
