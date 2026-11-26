"""The Number check: compares each figure in an Answer with its cited Evidence.

Units, scale words and parentheses are normalised, and a figure may differ by half
of its last shown digit. Web Evidence can support a figure but never verifies it.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Literal

from app.evidence import Evidence, FilingLocation

Status = Literal["verified", "web", "unverified"]


@dataclass(frozen=True)
class CheckedFigure:
    text: str  # as the Answer writes it
    status: Status
    markers: tuple[int, ...]  # the Evidence it was compared with


@dataclass(frozen=True)
class _Number:
    text: str
    value: float  # as shown, before any scale
    scale: float | None  # None when no unit is stated
    percent: bool
    tolerance: float  # half of the last shown digit, before any scale
    start: int = 0


_SCALES = {"thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12}
_SCALES |= {"k": 1e3, "m": 1e6, "mn": 1e6, "bn": 1e9, "b": 1e9}
_NUMBER = re.compile(
    r"(?<![\w.,])(?P<open>\()?(?P<sign>[-−–](?=[$€£\d]))?[$€£]?\s?(?P<sign2>[-−])?"
    r"(?P<digits>\d{1,3}(?:,\d{3})+|\d+)(?P<decimals>\.\d+)?"
    r"(?P<close1>\))?"
    r"(?:\s?(?P<scale>(?i:thousand|million|billion|trillion)s?|(?:bn|mn|[kmbMB])(?![\w-])))?"
    r"(?P<percent>\s?%|\s(?:percent|per cent)\b)?"
    r"(?P<close2>\))?"
    r"(?![A-Za-z_]|-[A-Za-z]|\d)"
)
_MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|"
    r"Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
)
# Numbers that name something rather than measure it.
_NAMING_BEFORE = re.compile(rf"(?:\b{_MONTH}\s|\b(?:page|note|item)s?\s)$", re.IGNORECASE)
_DURATION_AFTER = re.compile(
    rf"^(?:[-\s](?:day|week|month|quarter|year)s?\b|\s{_MONTH}\b)", re.IGNORECASE
)
_LIST_NUMBER = re.compile(r"^[.)]\s")
_DECREASE = re.compile(
    r"\b(?:decreas|declin|loss|los[et]|fell|fall|down|lower|reduc|negative|outflow|drop|deficit)",
    re.IGNORECASE,
)
_MARKER = re.compile(r"\[(\d{1,3})\]")
_SENTENCE_END = re.compile(r"[.!?](?:\s?\[\d+\])*\s+(?=[A-Z])")


def _numbers(text: str) -> Iterator[_Number]:
    text = _MARKER.sub(lambda m: " " * len(m.group()), text)
    for match in _NUMBER.finditer(text):
        digits, decimals = match["digits"], match["decimals"] or ""
        scale_word = (match["scale"] or "").lower()
        percent = bool(match["percent"])
        shown = match.group()
        opened = bool(match["open"])
        closed = bool(match["close1"] or match["close2"])
        # A bracket belongs to the figure only when it has its partner.
        if opened and not closed:
            shown, opened = shown[1:], False
        elif closed and not opened:
            shown = shown.replace(")", "")
        bare = not (scale_word or percent or decimals or re.search(r"[$€£,]", shown))
        before, after = text[: match.start()], text[match.end() :]
        if bare and (
            (len(digits) == 4 and digits[:2] in ("19", "20"))
            or _NAMING_BEFORE.search(before)
            or _DURATION_AFTER.match(after)
        ):
            continue
        line_start = not before.rsplit("\n", 1)[-1].strip(" -*#")
        if bare and line_start and _LIST_NUMBER.match(after):
            continue
        value = float(digits.replace(",", "") + decimals)
        if opened or match["sign"] or match["sign2"]:
            value = -value
        scale = _SCALES[scale_word.rstrip("s")] if scale_word else None
        tolerance = 0.5 * 10 ** -max(len(decimals) - 1, 0)
        offset = len(shown) - len(shown.lstrip())
        yield _Number(shown.strip(), value, scale, percent, tolerance, match.start() + offset)


def _evidence_numbers(item: Evidence) -> list[_Number]:
    """The figures a piece of Evidence states, each with its unit."""
    found = []
    for figure in item.figures:
        for number in _numbers(f"= {figure.value}"):
            unit = figure.unit.rstrip("s").lower()
            scale = 1.0 if unit == "usd" else _SCALES.get(unit, number.scale)
            percent = number.percent or figure.unit == "%"
            found.append(_Number(number.text, number.value, scale, percent, number.tolerance))
    if not item.figures:
        found.extend(_numbers(item.text))
    elif isinstance(item.location, FilingLocation) and item.location.row:
        found.extend(_numbers(f"= {item.location.row}"))
    return found


def _matches(claim: _Number, source: _Number, computed: bool, falling: bool) -> bool:
    value, other = claim.value, source.value
    if value < 0 and other >= 0:
        return False
    if value >= 0 and other < 0:
        if not falling:
            return False
        other = -other

    def close(a: float, b: float, scale: float = 1) -> bool:
        return abs(a - b) <= claim.tolerance * scale * (1 + 1e-9)

    if claim.percent != source.percent:
        # A computed ratio such as 0.0611 may be written as 6.11%.
        if claim.percent and source.scale is None:
            return close(value, other * 100 if computed else other)
        return False
    if claim.scale is not None and source.scale is not None:
        return close(value * claim.scale, other * source.scale, claim.scale)
    if claim.scale is not None:
        return close(value, other) or close(value * claim.scale, other, claim.scale)
    # No unit written: the same digits as printed, or the full amount.
    full = other * (source.scale or 1)
    printed = source.scale != 1 and close(value, other)
    return printed or close(value, other) or close(value, full)


def _sentences(answer: str) -> Iterator[tuple[int, int, list[int]]]:
    """Each sentence's span, with the markers that apply to it."""
    everywhere = [int(n) for n in _MARKER.findall(answer)]
    offset = 0
    for line in answer.split("\n"):
        in_line = [int(n) for n in _MARKER.findall(line)]
        ends = [m.end() for m in _SENTENCE_END.finditer(line)] + [len(line)]
        start = 0
        for end in ends:
            own = [int(n) for n in _MARKER.findall(line[start:end])]
            yield offset + start, offset + end, own or in_line or everywhere
            start = end
        offset += len(line) + 1


def check_figures(
    answer: str, evidence: Sequence[Evidence], question: str = ""
) -> list[CheckedFigure]:
    """Every figure in the Answer, in order. `[n]` cites the nth piece of Evidence."""
    given = {(n.value, n.percent) for n in _numbers(question)}
    sources = [_evidence_numbers(item) for item in evidence]
    sentences = list(_sentences(answer))
    checked = []
    for claim in _numbers(answer):
        start, end, markers = next(s for s in sentences if s[0] <= claim.start < s[1])
        falling = bool(_DECREASE.search(answer[start:end]))
        cited = tuple(sorted({n for n in markers if 0 < n <= len(evidence)}))
        kinds = {
            evidence[n - 1].kind
            for n in cited
            if any(
                _matches(claim, source, evidence[n - 1].kind == "query_row", falling)
                for source in sources[n - 1]
            )
        }
        status: Status = "unverified"
        if kinds - {"web"}:
            status = "verified"
        elif kinds:
            status = "web"
        elif (claim.value, claim.percent) in given:
            continue
        checked.append(CheckedFigure(claim.text, status, cited))
    return checked
