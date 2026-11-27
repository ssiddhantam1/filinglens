"""The scorecard: adding scores up by mode and type, and saving it as a page."""

import json
from datetime import date

from evals.questions import Question
from evals.report import Run, save, summarise

ASKED = [
    Question("q1", "lookup", "Interest <b>?", "19.5", answers=(19.5,)),
    Question("q2", "unanswerable", "Revenue in 2031?", "unknown"),
]
RUN = Run(date(2026, 11, 27), "abc1234", "fp1", {"answers": "big", "judge": "other"})


def record(correct, seconds=2.0, answer="It was 19.5 [1].", **fields):
    judgement = {"correct": correct, "claims": [], "reason": "r"}
    return {
        "answer": answer,
        "evidence": [],
        "figures": [{"status": "verified"}],
        "seconds": seconds,
        "tokens": {"big": {"prompt": 100, "completion": 20}},
        "trace_id": "ab" * 16,
        "routes": ["filings"],
        "judgement": judgement,
        **fields,
    }


def full():
    return {
        ("dense", "q1"): record(False, 1.0),
        ("dense", "q2"): record(True, 3.0),
        ("agent", "q1"): record(True, 10.0),
        ("agent", "q2"): record(True, 20.0),
    }


def test_each_mode_is_scored_overall_and_by_type():
    summary = summarise(RUN, ASKED, ["dense", "agent"], full(), {})

    dense, agent = summary["modes"]["dense"], summary["modes"]["agent"]
    assert (dense["correct"], agent["correct"]) == (0.5, 1.0)
    assert (dense["seconds"], dense["tokens"]) == (2.0, 120)  # median, mean
    assert dense["types"]["lookup"]["correct"] == 0.0
    assert dense["types"]["unanswerable"]["correct"] == 1.0
    assert summary["complete"] is True


def test_modes_are_compared_only_on_questions_every_mode_finished():
    records = full()
    del records[("agent", "q2")]

    summary = summarise(RUN, ASKED, ["dense", "agent"], records, {("agent", "q2"): "limit"})

    assert summary["complete"] is False
    assert summary["compared"] == 1
    assert summary["modes"]["dense"]["correct"] == 0.0  # q2 is left out for both
    assert summary["modes"]["dense"]["finished"] == 2


def test_the_page_is_saved_under_the_date_and_commit_beside_its_numbers(tmp_path):
    page = save(tmp_path, summarise(RUN, ASKED, ["dense", "agent"], full(), {}), ASKED, full())

    assert page.name == "2026-11-27-abc1234-fp1.html"
    text = page.read_text()
    assert "Interest &lt;b&gt;?" in text and "<b>?" not in text
    assert "http://localhost:6006/redirects/traces/" + "ab" * 16 in text
    numbers = json.loads(page.with_suffix(".json").read_text())
    assert numbers["modes"]["agent"]["correct"] == 1.0


def test_an_unfinished_run_says_so(tmp_path):
    records = {("dense", "q1"): record(True)}
    summary = summarise(RUN, ASKED, ["dense", "agent"], records, {("agent", "q1"): "limit hit"})

    text = save(tmp_path, summary, ASKED, records).read_text()

    assert "Partial run" in text and "limit hit" in text


def test_earlier_runs_are_listed_for_comparison(tmp_path):
    earlier = Run(date(2026, 11, 20), "0ld0000", "fp0", RUN.models)
    save(tmp_path, summarise(earlier, ASKED, ["dense"], full(), {}), ASKED, full())

    text = save(tmp_path, summarise(RUN, ASKED, ["dense"], full(), {}), ASKED, full()).read_text()

    assert "Earlier runs" in text and "0ld0000" in text


def test_a_note_is_printed_on_the_page(tmp_path):
    noted = Run(RUN.date, RUN.commit, RUN.fingerprint, RUN.models, "Dense was <not> run.")

    page = save(tmp_path, summarise(noted, ASKED, ["agent"], full(), {}), ASKED, full())

    assert "Dense was &lt;not&gt; run." in page.read_text()
