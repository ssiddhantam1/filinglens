# FilingLens

A research assistant that answers questions about public companies from their filings, with every claim traced to its source. It presents research facts and gives no investment advice.

## Language

### Sources

**Filing**:
A public company's published annual report, as one uploaded document.
_Avoid_: Report, document, PDF

**Chunk**:
A piece of one Filing that can be found on its own, either a stretch of running text or a table.
_Avoid_: Segment, passage, split

**Table chunk**:
A Chunk holding one table, or one part of a table too large to keep whole, always with its column headings.

**Ingestion job**:
The tracked work of turning one uploaded Filing into searchable Chunks, with a status the analyst can see.
_Avoid_: Task, upload

### Answering

**Question**:
What the analyst asks about one or more companies.
_Avoid_: Query, prompt

**Answer**:
The reply to a Question, in which claims carry Citations.
_Avoid_: Response, completion

**Conversation**:
A series of Questions and their Answers that the analyst keeps together. Earlier ones do not yet influence later Answers.
_Avoid_: Thread, session, chat

**Evidence**:
One passage, table row or web snippet that can support a claim, together with its Source location and, where it states a figure, the exact value and unit.
_Avoid_: Context, source, result, hit

**Source location**:
Where a piece of Evidence can be checked: page and region of a Filing, query and row of financial data, or address of a web page.
_Avoid_: Reference, metadata

**Citation**:
A marker in an Answer that points to exactly one piece of Evidence.
_Avoid_: Footnote, source link

**Strength signal**:
A summary of how well the Evidence found for a Question matches it, used to judge whether it is enough to answer.
_Avoid_: Confidence

### Ways of finding Evidence

**Retrieval**:
Finding Evidence for a Question among the Chunks of one analyst's Filings.
_Avoid_: Search

**Table query**:
Finding Evidence by computing over SEC financial data.
_Avoid_: SQL search

**Web search**:
Finding Evidence on the public web, for information newer than the Filings.

### Providers and quality

**Provider**:
An outside company that runs a model FilingLens uses.
_Avoid_: Vendor, backend

**Budget**:
The daily amount of free usage a Provider allows, shared by everything that draws on it.
_Avoid_: Quota

**Number check**:
Comparing each figure in an Answer with the value in its cited Evidence, allowing for units and rounding. A figure ends up verified, calculated (the difference or percentage of verified figures), from the web, or unverified.

**Trace**:
The record of one run of a Question: each step in order, with what it was given and made, its time, model calls and any error.
_Avoid_: Log

**Verification**:
The checks run on an Answer before it is presented: the Number check and whether its claims are supported by their Citations.

**Route**:
A way of finding Evidence that the agent chooses for a Question.

**Grading**:
Judging whether the Evidence found is enough to answer the Question.

**Eval question**:
A Question with a known correct answer, used to measure quality.
_Avoid_: Test case

**Baseline**:
Quality measured with meaning-based Retrieval alone, which later improvements are compared against.
