"""The scorecard: one HTML page and a JSON file of the same numbers, named by date and commit."""

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date
from html import escape
from pathlib import Path
from statistics import mean, median
from typing import Any

from evals.cache import Key
from evals.questions import TYPES, Question
from evals.scoring import Scores, scores

REPORTS = Path(__file__).parent / "reports"
PHOENIX = "http://localhost:6006"

# The key in a summary, its column heading, and how it is written.
METRICS = (
    ("correct", "Correct", "percent"),
    ("exact", "Exact match", "percent"),
    ("judged", "Judge", "percent"),
    ("hit", "Retrieval hit", "percent"),
    ("faithfulness", "Faithful claims", "percent"),
    ("citation_accuracy", "Citation accuracy", "percent"),
    ("verified", "Figures verified", "percent"),
    ("confirmed", "Verified or calculated", "percent"),
    ("seconds", "Median seconds", "seconds"),
    ("tokens", "Mean tokens", "count"),
)
NOTES = """\
<dl>
<dt>Correct</dt><dd>The judge says the Answer agrees with the expected answer and, where that is \
a number or a name, the Answer also states it.</dd>
<dt>Retrieval hit</dt><dd>Every expected Filing page or SEC figure, or a web snippet naming a \
current fact, was in the Evidence the model was given.</dd>
<dt>Faithful claims</dt><dd>Share of an Answer's claims that some of its Evidence supports, by \
the judge. Averaged over Answers that make claims.</dd>
<dt>Citation accuracy</dt><dd>Share of claims that cite Evidence supporting them. An uncited \
claim counts against it.</dd>
<dt>Figures verified</dt><dd>Share of an Answer's figures the Number check found in the cited \
Evidence. Run the same way over every mode.</dd>
<dt>Seconds and tokens</dt><dd>Per Answer, without time spent waiting out rate limits and \
without the judge's tokens. Answers that reused cached model replies count their tokens but are \
left out of the seconds.</dd>
</dl>"""
STYLE = """\
body{font:14px/1.5 system-ui,sans-serif;margin:2rem auto;max-width:76rem;padding:0 1rem;\
color:#1c2330}
table{border-collapse:collapse;margin:.5rem 0 1.5rem;width:100%}
th,td{border:1px solid #d8dde6;padding:.3rem .5rem;text-align:right;vertical-align:top}
th:first-child,td:first-child{text-align:left}th{background:#f2f4f8}
.scroll{overflow-x:auto}.partial{background:#fff3cd;border:1px solid #e0b84c;padding:.75rem}
.yes{color:#0a6b2d}.no{color:#a11212}details{margin:.25rem 0}
pre{white-space:pre-wrap;background:#f7f8fa;padding:.5rem}dt{font-weight:600}"""


@dataclass(frozen=True)
class Run:
    date: date
    commit: str
    fingerprint: str  # of everything that shapes an Answer
    models: Mapping[str, str]
    note: str = ""  # anything a reader should know, such as a mode left out and why


def summarise(
    run: Run,
    questions: Sequence[Question],
    modes: Sequence[str],
    records: Mapping[Key, Mapping[str, Any]],
    unfinished: Mapping[Key, str],
) -> dict[str, Any]:
    scored = {
        (mode, q.id): scores(q, records[(mode, q.id)])
        for q in questions
        for mode in modes
        if (mode, q.id) in records and records[(mode, q.id)]["judgement"]
    }
    common = [q for q in questions if all((mode, q.id) in scored for mode in modes)]
    summary: dict[str, Any] = {
        **asdict(run),
        "date": run.date.isoformat(),
        "complete": len(common) == len(questions),
        "questions": len(questions),
        "compared": len(common),
        "unfinished": {f"{mode} {id}": why for (mode, id), why in unfinished.items()},
        "modes": {},
    }
    for mode in modes:
        types = {}
        for type_ in TYPES:
            chosen = [q for q in common if q.type == type_]
            if chosen:
                types[type_] = _totals(mode, chosen, scored, records)
        summary["modes"][mode] = {
            **_totals(mode, common, scored, records),
            "finished": sum((mode, q.id) in scored for q in questions),
            "types": types,
        }
    return summary


def _totals(
    mode: str,
    questions: Sequence[Question],
    scored: Mapping[Key, Scores],
    records: Mapping[Key, Mapping[str, Any]],
) -> dict[str, Any]:
    keys = [(mode, q.id) for q in questions]
    totals: dict[str, Any] = {"count": len(keys)}
    for name, _, _ in METRICS[:-2]:
        marks = [m for key in keys if (m := getattr(scored[key], name)) is not None]
        totals[name] = mean(marks) if marks else None
    # An Answer that reused model replies took no time of its own.
    timed = [records[k]["seconds"] for k in keys if not records[k].get("reused_replies")]
    totals["seconds"] = median(timed) if timed else None
    spent = [sum(sum(used.values()) for used in records[k]["tokens"].values()) for k in keys]
    totals["tokens"] = mean(spent) if spent else None
    return totals


def save(
    folder: Path,
    summary: Mapping[str, Any],
    questions: Sequence[Question],
    records: Mapping[Key, Mapping[str, Any]],
) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{summary['date']}-{summary['commit']}-{summary['fingerprint']}"
    earlier = [
        json.loads(path.read_text())
        for path in sorted(folder.glob("*.json"), reverse=True)
        if path.stem != name
    ]
    (folder / f"{name}.json").write_text(json.dumps(summary, indent=2) + "\n")
    page = folder / f"{name}.html"
    page.write_text(_page(summary, questions, records, earlier))
    return page


def _page(
    summary: Mapping[str, Any],
    questions: Sequence[Question],
    records: Mapping[Key, Mapping[str, Any]],
    earlier: Sequence[Mapping[str, Any]],
) -> str:
    modes = list(summary["modes"])
    title = f"FilingLens scorecard, {summary['date']}, {summary['commit']}"
    models = ", ".join(f"{role}: {model}" for role, model in summary["models"].items())
    parts = [
        f"<!doctype html><meta charset='utf-8'><title>{escape(title)}</title>",
        f"<style>{STYLE}</style><h1>{escape(title)}</h1>",
        f"<p>{escape(models)}. Configuration {escape(summary['fingerprint'])}.</p>",
    ]
    if note := summary.get("note"):
        parts.append(f"<p><b>Note.</b> {escape(note)}</p>")
    if not summary["complete"]:
        finished = ", ".join(
            f"{mode} {totals['finished']} of {summary['questions']}"
            for mode, totals in summary["modes"].items()
        )
        reasons = "".join(
            f"<li>{escape(key)}: {escape(why)}</li>" for key, why in summary["unfinished"].items()
        )
        parts.append(
            f"<div class='partial'><b>Partial run.</b> Finished: {escape(finished)}. The tables "
            f"compare the {summary['compared']} questions every mode finished."
            f"<ul>{reasons}</ul></div>"
        )
    parts.append(f"<h2>By mode ({summary['compared']} questions)</h2>")
    rows = [
        [escape(label)] + [_written(summary["modes"][m][name], how) for m in modes]
        for name, label, how in METRICS
    ]
    parts.append(_table(["Score", *modes], rows))
    for name, label, how in (METRICS[0], METRICS[3], METRICS[8], METRICS[9]):
        rows = []
        for type_ in TYPES:
            held = [summary["modes"][m]["types"].get(type_) for m in modes]
            if any(held):
                count = next(t["count"] for t in held if t)
                cells = [_written(t[name] if t else None, how) for t in held]
                rows.append([f"{escape(type_)} ({count})", *cells])
        parts.append(f"<h2>{escape(label)} by question type</h2>")
        parts.append(_table(["Type", *modes], rows))
    parts.append("<h2>Every question</h2>")
    parts += [_question(q, modes, records) for q in questions]
    if earlier:
        rows = [
            [
                escape(f"{run['date']} {run['commit']} {run['fingerprint']}"),
                escape(mode),
                f"{totals['count']} of {run['questions']}",
                *[_written(totals[name], how) for name, _, how in METRICS],
            ]
            for run in earlier
            for mode, totals in run["modes"].items()
        ]
        headings = ["Run", "Mode", "Compared", *[label for _, label, _ in METRICS]]
        parts.append("<h2>Earlier runs</h2><p>Compare runs only when they asked the same ")
        parts.append("questions with the same models.</p>" + _table(headings, rows))
    parts.append(f"<h2>What the scores mean</h2>{NOTES}")
    return "\n".join(parts) + "\n"


def _question(
    question: Question, modes: Sequence[str], records: Mapping[Key, Mapping[str, Any]]
) -> str:
    marks, answers = [], []
    for mode in modes:
        record = records.get((mode, question.id))
        if not record or not record["judgement"]:
            marks.append(f"{mode}: –")
            continue
        found = scores(question, record)
        mark = "<span class='yes'>✓</span>" if found.correct else "<span class='no'>✗</span>"
        marks.append(f"{mode}: {mark}")
        trace = ""
        if record["trace_id"]:
            link = f"{PHOENIX}/redirects/traces/{record['trace_id']}"
            trace = f" · <a href='{escape(link)}'>trace</a>"
        answers.append(
            f"<p><b>{escape(mode)}</b> {mark} exact {_mark(found.exact)}, judge "
            f"{_mark(found.judged)}, hit {_mark(found.hit)} · {record['seconds']} s · "
            f"{escape(' + '.join(record['routes']))}{trace}<br>"
            f"<i>{escape(record['judgement'].get('reason', ''))}</i></p>"
            f"<pre>{escape(record['answer'])}</pre>"
        )
    return (
        f"<details><summary>{' · '.join(marks)} — <b>{escape(question.id)}</b> "
        f"{escape(question.question)}</summary><p>Expected: {escape(question.expected)}</p>"
        f"{''.join(answers)}</details>"
    )


def _mark(value: bool | None) -> str:
    return "–" if value is None else "yes" if value else "no"


def _table(headings: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    head = "".join(f"<th>{escape(h)}</th>" for h in headings)
    body = "".join(f"<tr>{''.join(f'<td>{cell}</td>' for cell in row)}</tr>" for row in rows)
    return f"<div class='scroll'><table><tr>{head}</tr>{body}</table></div>"


def _written(value: float | None, how: str) -> str:
    if value is None:
        return "–"
    if how == "percent":
        return f"{value:.0%}"
    return f"{value:.1f}" if how == "seconds" else f"{value:,.0f}"
