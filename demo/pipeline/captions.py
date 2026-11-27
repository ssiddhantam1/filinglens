"""Captions burned into the video, made from the narration script."""

import re
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str


def split(text: str, limit: int = 80) -> list[str]:
    """Pieces of at most `limit` characters, ending at punctuation where possible."""
    pieces = []
    text = text.strip()
    while len(text) > limit:
        head = text[: limit + 1]
        breaks = [m.end() for m in re.finditer(r"[,:;.] ", head) if m.end() > limit * 0.4]
        at = breaks[-1] if breaks else head.rfind(" ")
        if at <= 0:
            at = limit
        pieces.append(text[:at].strip())
        text = text[at:].strip()
    return [*pieces, text]


def cues(text: str, start: float, seconds: float, limit: int = 80) -> list[Cue]:
    pieces = split(text, limit)
    total = sum(map(len, pieces))
    ends = [round(start + seconds * sum(map(len, pieces[: i + 1])) / total, 3)
            for i in range(len(pieces))]  # fmt: skip
    return [Cue(a, b, piece) for a, b, piece in zip([start, *ends], ends, pieces, strict=False)]


def ass(captions: Sequence[Cue], width: int, height: int) -> str:
    """An ASS subtitle file with the captions centred in the bar under the picture."""
    size = round(height * 0.038)
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Caption,Helvetica Neue,{size},&H00FFFFFF,&H00000000,&H00000000,0,1,0,0,2,"
        f"60,60,{round(height * 0.03)},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for cue in captions:
        text = cue.text.replace("{", "(").replace("}", ")")
        lines.append(f"Dialogue: 0,{_clock(cue.start)},{_clock(cue.end)},Caption,,0,0,0,,{text}")
    return "\n".join(lines) + "\n"


def _clock(seconds: float) -> str:
    hundredths = round(seconds * 100)
    minutes, hundredths = divmod(hundredths, 6000)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{hundredths // 100:02}.{hundredths % 100:02}"
