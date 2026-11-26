# The agent's extra steps never fail an Answer

Routing, grading, Web search, Table query, verification and the one rewrite each fall back to the plain path or to the first Answer when their model or source fails, and the `done` event lists what was passed over so the analyst and the Eval script can see it. Free-tier rate limits make these failures ordinary, and a less checked Answer that says so is more useful than none. Only Retrieval and writing the first Answer are essential. The plain path stays available by config (`AGENT=false`) as what every agent feature is measured against.
