import json

import pytest

from pipeline.scorecard import latest_report, narrate


def report(folder, name, *, complete, correct=0.7):
    modes = {
        "hybrid": {"correct": 0.5, "faithfulness": 0.9, "verified": 0.8},
        "agent": {"correct": correct, "faithfulness": 0.95, "verified": 0.85},
    }
    summary = {"complete": complete, "questions": 30, "compared": 30, "modes": modes}
    (folder / f"{name}.json").write_text(json.dumps(summary))
    (folder / f"{name}.html").write_text("<h1>scorecard</h1>")


def test_the_newest_complete_scorecard_is_used(tmp_path):
    report(tmp_path, "2026-11-26-aaa-1", complete=True, correct=0.6)
    report(tmp_path, "2026-11-27-bbb-2", complete=True, correct=0.7)
    report(tmp_path, "2026-11-28-ccc-3", complete=False)

    found = latest_report(tmp_path)

    assert found.page.name == "2026-11-27-bbb-2.html"
    assert narrate("{agent_correct} against {hybrid_correct} on {compared}", found) == (
        "70 against 50 on 30"
    )


def test_a_partial_scorecard_is_never_quoted(tmp_path):
    report(tmp_path, "2026-11-28-ccc-3", complete=False)

    assert latest_report(tmp_path) is None


def test_an_unknown_figure_in_the_script_is_refused(tmp_path):
    report(tmp_path, "2026-11-27-bbb-2", complete=True)

    with pytest.raises(ValueError, match="accuracy"):
        narrate("{accuracy}", latest_report(tmp_path))
