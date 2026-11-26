"""Whether a Question asks how things stand today, which no past Filing can say."""

import re

_NOW = re.compile(
    # "currently maturing", "currently payable" and "currently due" are accounting terms.
    r"\bcurrently\b(?!\s+(?:maturing|payable|due))"
    r"|\b(?:today|right now|at present|these days|latest news|recent news)\b"
    # "current" alone is too common in accounts ("current liabilities"), so it needs a
    # post, a price or news after it, with at most two words between.
    r"|\b(?:current|latest|present)\s+(?:[\w'’]+\s+){0,2}?"
    r"(?:ceo|cfo|coo|chief|chairman|chairwoman|chair|president|leader|stock price|share price"
    r"|news)\b",
    re.IGNORECASE,
)


def asks_about_now(question: str) -> bool:
    return bool(_NOW.search(question))
