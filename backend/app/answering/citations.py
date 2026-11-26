import re

# [1], [1, 2] and the 【1†L3】 form some models write.
_MARKER = re.compile(r"\s?(?:\[(\d+(?:\s*,\s*\d+)*)\]|【(\d+)[^】]*】)")


def resolve_citations(answer: str, evidence_count: int) -> tuple[str, list[int]]:
    """Rewrites markers as [n], drops those pointing to nothing, and lists the rest."""
    cited: set[int] = set()

    def rewrite(match: re.Match[str]) -> str:
        numbers = [int(n) for n in re.findall(r"\d+", match.group(1) or match.group(2))]
        valid = [n for n in numbers if 1 <= n <= evidence_count]
        cited.update(valid)
        if not valid:
            return ""
        space = " " if match.group(0)[0].isspace() else ""
        return space + "".join(f"[{n}]" for n in valid)

    return _MARKER.sub(rewrite, answer), sorted(cited)
