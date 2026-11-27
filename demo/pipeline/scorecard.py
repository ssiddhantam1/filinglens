"""The Eval scorecard shown in the video, and the figures the narration quotes from it."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Report:
    page: Path
    summary: dict[str, Any]


def latest_report(folder: Path) -> Report | None:
    """The newest scorecard of a finished run that compared the agent with hybrid retrieval."""
    for path in sorted(folder.glob("*.json"), key=lambda p: p.name, reverse=True):
        summary = json.loads(path.read_text())
        page = path.with_suffix(".html")
        if summary["complete"] and {"agent", "hybrid"} <= summary["modes"].keys():
            if page.is_file():
                return Report(page, summary)
    return None


def narrate(line: str, report: Report) -> str:
    """Fills `{agent_correct}` and the like with this scorecard's numbers."""
    figures = {key: str(report.summary[key]) for key in ("questions", "compared")}
    for mode, totals in report.summary["modes"].items():
        for name in ("correct", "faithfulness", "citation_accuracy", "verified"):
            if totals.get(name) is not None:
                figures[f"{mode}_{name}"] = str(round(totals[name] * 100))
    try:
        return line.format_map(figures)
    except KeyError as missing:
        raise ValueError(f"The scorecard has no figure named {missing}.") from None
