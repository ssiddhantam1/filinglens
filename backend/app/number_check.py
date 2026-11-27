"""The Number check: compares each figure in an Answer with its cited Evidence.

Units, scale words and parentheses are normalised, and a figure may differ by half
of its last shown digit. Web Evidence can support a figure but never verifies it.
A figure no Evidence states, which is the difference or percentage of two verified
figures of the same Answer, is calculated. Its sign is not checked.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from itertools import permutations
from typing import Literal

from app.evidence import Evidence, FilingLocation, QueryLocation
from app.tablequery.safety import rescales

Status = Literal["verified", "calculated", "web", "unverified"]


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
    # From a table or a stated "(in millions)", where the printed digits may leave the unit off.
    tabular: bool = False


_SCALES = {"thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12}
_SCALES |= {"k": 1e3, "m": 1e6, "mm": 1e6, "mn": 1e6, "bn": 1e9, "b": 1e9}
# Digits and decimals are atomic, so a figure is read whole or not at all: never "$300" of
# "$300.7-million".
_NUMBER = re.compile(
    r"(?<![\w.,])(?:(?:US|EUR|GBP|USD|CAD)(?=[$€£\d]))?"
    r"(?P<open>\()?(?P<sign>[-−–](?=[$€£\d]))?[$€£]?\s?(?P<sign2>[-−])?"
    r"(?P<digits>(?>\d{1,3}(?:,\d{3})+|\d+))(?P<decimals>(?>(?:\.\d+)?))"
    r"(?P<close1>\))?"
    r"(?:[\s-]?(?P<scale>(?i:thousand|million|billion|trillion)s?"
    r"|(?:bn|mn|MM|[kmbMB])(?![\w-])))?"
    r"(?P<percent>\s?\\?%|\s(?:percent|per cent)\b)?"  # \% as a formula writes it
    r"(?P<times>x(?![\w-]))?"
    r"(?P<close2>\))?"
    r"(?![A-Za-z_]|-[A-Za-z]|\d)"
)
_CAPTION_SCALE = re.compile(r"\(\s*(?:\$\s*)?in (thousand|million|billion)s?\b", re.IGNORECASE)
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
    r"\b(?:decreas\w*|declin\w*|loss(?:es)?|lose|lost|fell|fall(?:s|ing|en)?|down|lower\w*|"
    r"reduc\w*|negative|outflows?|drop\w*|deficits?)\b",
    re.IGNORECASE,
)
_TIMES = r"(?:×|\*|\\times|\\cdot)"
_TIMES_BEFORE = re.compile(rf"{_TIMES}\s*$")
_TIMES_AFTER = re.compile(rf"^\s*{_TIMES}")
_CLAUSE_END = re.compile(r"[;:]|,(?!\d)")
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
    if isinstance(item.location, QueryLocation) and rescales(item.location.query):
        return []  # its amounts are not in the unit they are labelled with
    found = []
    for figure in item.figures:
        for number in _numbers(f"= {figure.value}"):
            unit = figure.unit.rstrip("s").lower()
            scale = 1.0 if unit == "usd" else _SCALES.get(unit, number.scale)
            percent = number.percent or figure.unit == "%"
            found.append(replace(number, scale=scale, percent=percent, tabular=True))
    if not item.figures:
        stated = _CAPTION_SCALE.search(item.text)
        for number in _numbers(item.text):
            if stated and number.scale is None and not number.percent:
                scale = _SCALES[stated.group(1).lower()]
                number = replace(number, scale=scale, tabular=True)
            found.append(number)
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

    unitless = source.scale is None
    if claim.percent != source.percent:
        if not (claim.percent and unitless):
            return False
        # A computed ratio such as 0.0611 may be written as 6.11%, and a table column of
        # percentages may leave the sign off.
        return (computed and close(value, other * 100)) or (source.tabular and close(value, other))
    if claim.scale is not None and source.scale is not None:
        return close(value * claim.scale, other * source.scale, claim.scale)
    if claim.scale is not None:
        # Plain digits stand for the scaled amount only where a table may leave the unit off.
        full = close(value * claim.scale, other, claim.scale)
        # A query's figures are full amounts: only a table may leave "million" unsaid.
        return full or (source.tabular and not computed and close(value, other))
    # No unit written: the same digits as printed, or the full amount.
    return close(value, other) or close(value, other * (source.scale or 1))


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


def _clause(answer: str, start: int, end: int, position: int) -> str:
    """The part of the sentence around one figure, between commas or semicolons."""
    ends = [start + m.end() for m in _CLAUSE_END.finditer(answer[start:end])]
    begins = max([start, *(e for e in ends if e <= position)])
    return answer[begins : min([end, *(e for e in ends if e > position)])]


def _converts(claim: _Number, answer: str) -> bool:
    """Whether this is the 100 that turns a ratio into a percentage."""
    if claim.text != "100":
        return False
    before, after = answer[: claim.start], answer[claim.start + len(claim.text) :]
    return bool(_TIMES_BEFORE.search(before) or _TIMES_AFTER.match(after))


def _calculated(claim: _Number, operands: Sequence[_Number]) -> bool:
    """Whether the figure is the difference or percentage of two of these figures."""
    shown = abs(claim.value)

    def close(result: float) -> bool:
        return abs(shown - result) <= claim.tolerance * (1 + 1e-9)

    for first, second in permutations(operands, 2):
        # Only figures written alike can be combined: both with a scale word, or neither.
        if (first.scale is None) != (second.scale is None):
            continue
        a = first.value * (first.scale or 1)
        b = second.value * (second.scale or 1)
        if a == b or not b:
            continue
        if claim.percent:
            if close(abs((a - b) / b) * 100) or close(abs(a / b) * 100):
                return True
        # With no scale word of its own, a difference is read in the first figure's.
        elif close(abs(a - b) / (claim.scale or first.scale or 1)):
            return True
    return False


def check_figures(
    answer: str, evidence: Sequence[Evidence], question: str = ""
) -> list[CheckedFigure]:
    """Every figure in the Answer, in order. `[n]` cites the nth piece of Evidence."""
    given = {(n.value, n.percent) for n in _numbers(question)}
    sources = [_evidence_numbers(item) for item in evidence]
    sentences = list(_sentences(answer))
    checked: list[tuple[_Number, CheckedFigure]] = []
    for claim in _numbers(answer):
        start, end, markers = next(s for s in sentences if s[0] <= claim.start < s[1])
        falling = bool(_DECREASE.search(_clause(answer, start, end, claim.start)))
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
        elif (claim.value, claim.percent) in given or _converts(claim, answer):
            continue
        checked.append((claim, CheckedFigure(claim.text, status, cited)))
    operands = [n for n, figure in checked if figure.status == "verified" and not n.percent]
    return [
        replace(figure, status="calculated")
        if figure.status == "unverified" and _calculated(claim, operands)
        else figure
        for claim, figure in checked
    ]
