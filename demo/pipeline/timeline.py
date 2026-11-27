"""Fits a recorded scene to its narration: waits are sped up, short moments are held."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Piece:
    """A stretch of the recording and how long it plays for. A hold has start == end."""

    start: float
    end: float
    seconds: float


@dataclass(frozen=True)
class Plan:
    pieces: list[Piece]
    speech: list[float]  # when each narration starts, in the finished scene
    duration: float


def plan_scene(
    duration: float,
    marks: Mapping[str, float],
    waits: Sequence[tuple[float, float]],
    beats: Sequence[tuple[str, float]],  # (the mark it starts at, seconds of narration)
    tail: float = 0.4,  # quiet after each narration
    wait_floor: float = 2.5,  # a wait is never squeezed below this, so its steps can be seen
) -> Plan:
    anchors = []
    for mark, _ in beats:
        if mark != "start" and mark not in marks:
            raise ValueError(f"The recording has no mark named '{mark}'.")
        anchors.append(0.0 if mark == "start" else marks[mark])
    if anchors != sorted(anchors):
        raise ValueError("Narration marks are out of order in the recording.")

    blocks = [(at, seconds + tail) for at, (_, seconds) in zip(anchors, beats, strict=True)]
    if not blocks or blocks[0][0] > 0:
        blocks.insert(0, (0.0, 0.0))
    silent = len(blocks) - len(beats)
    ends = [at for at, _ in blocks[1:]] + [duration]

    pieces: list[Piece] = []
    speech: list[float] = []
    clock = 0.0
    for number, ((start, needed), end) in enumerate(zip(blocks, ends, strict=True)):
        if number >= silent:
            speech.append(clock)
        block = _fit(start, end, waits, needed, wait_floor)
        pieces += block
        clock += sum(piece.seconds for piece in block)
    return Plan(pieces, speech, clock)


def _fit(
    start: float,
    end: float,
    waits: Sequence[tuple[float, float]],
    needed: float,
    wait_floor: float,
) -> list[Piece]:
    inside = sorted((max(a, start), min(b, end)) for a, b in waits if a < end and b > start)
    waiting = sum(b - a for a, b in inside)
    playing = end - start - waiting
    shown = min(waiting, max(wait_floor, needed - playing))
    pieces, at = [], start
    for a, b in inside:
        pieces.append(Piece(at, a, a - at))
        pieces.append(Piece(a, b, (b - a) * shown / waiting))
        at = b
    pieces.append(Piece(at, end, end - at))
    if (short := needed - playing - shown) > 0:
        pieces.append(Piece(end, end, short))
    return [piece for piece in pieces if piece.seconds > 0]


def source_time(pieces: Sequence[Piece], at: float) -> float:
    """Which moment of the recording shows `at` seconds into the finished scene."""
    for piece in pieces:
        if at < piece.seconds:
            return piece.start + (piece.end - piece.start) * at / piece.seconds
        at -= piece.seconds
    return pieces[-1].end
