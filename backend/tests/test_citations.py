import pytest

from app.answering.citations import resolve_citations


@pytest.mark.parametrize(
    ("written", "shown", "cited"),
    [
        ("Rose [1-3].", "Rose [1][2][3].", [1, 2, 3]),
        ("Rose [2–9].", "Rose [2][3].", [2, 3]),
        ("Rose [1; 3].", "Rose [1][3].", [1, 3]),
        ("Rose in fiscal [2019] [1].", "Rose in fiscal [2019] [1].", [1]),
    ],
)
def test_ranges_and_lists_are_resolved_and_bracketed_years_are_left_alone(written, shown, cited):
    assert resolve_citations(written, evidence_count=3) == (shown, cited)
