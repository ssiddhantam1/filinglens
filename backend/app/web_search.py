"""Web search: finds Evidence on the public web. It uses result snippets only,
so no address a search returns is ever fetched by us."""

import ipaddress
from urllib.parse import urlsplit

from app.evidence import Evidence, WebLocation
from app.providers.base import WebSearcher

SNIPPET = 600  # characters kept from each result


def web_evidence(searcher: WebSearcher, question: str, k: int) -> list[Evidence]:
    return [
        Evidence(
            "web",
            f"{result.title}: {result.text}"[:SNIPPET],
            WebLocation(result.url, result.title[:200]),
        )
        for result in searcher.search(question, k)
        if result.text.strip() and _public(result.url)
    ][:k]


def _public(url: str) -> bool:
    """An address safe to show as a link: http or https to a public host."""
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
    except ValueError:
        return False
    if parts.scheme not in ("http", "https") or "." not in host or parts.username:
        return False
    try:
        return ipaddress.ip_address(host).is_global
    except ValueError:  # a name, not a number
        return not host.endswith((".local", ".internal", ".localhost"))
