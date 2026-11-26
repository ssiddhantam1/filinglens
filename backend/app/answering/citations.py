import re

# [1], [1, 2], [1-3] and the 【1†L3】 form some models write. Four digits is a year, not a marker.
_ITEM = r"\d{1,3}(?:\s*[-–]\s*\d{1,3})?"
_MARKER = re.compile(rf"\s?(?:\[({_ITEM}(?:\s*[,;]\s*{_ITEM})*)\]|【(\d{{1,3}})[^】]*】)")


def resolve_citations(answer: str, evidence_count: int) -> tuple[str, list[int]]:
    """Rewrites markers as [n], drops those pointing to nothing, and lists the rest."""
    cited: set[int] = set()

    def rewrite(match: re.Match[str]) -> str:
        valid: list[int] = []
        for item in re.findall(_ITEM, match.group(1) or match.group(2)):
            ends = [int(n) for n in re.findall(r"\d+", item)]
            valid += range(max(ends[0], 1), min(ends[-1], evidence_count) + 1)
        cited.update(valid)
        if not valid:
            return ""
        space = " " if match.group(0)[0].isspace() else ""
        return space + "".join(f"[{n}]" for n in valid)

    return _MARKER.sub(rewrite, answer), sorted(cited)
