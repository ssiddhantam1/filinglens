import pytest
from ddgs.exceptions import DDGSException

from app.evidence import WebLocation
from app.providers.base import ProviderError
from app.providers.web import DdgsSearcher
from app.web_search import web_evidence


class FakeClient:
    def __init__(self, results=(), error: Exception | None = None) -> None:
        self.results, self.error = list(results), error

    def text(self, query, max_results):
        if self.error:
            raise self.error
        return self.results


def searcher(*urls: str) -> DdgsSearcher:
    results = [{"title": "News", "href": url, "body": "Sales rose."} for url in urls]
    return DdgsSearcher(lambda: FakeClient(results))


def test_results_become_web_evidence_with_their_address():
    [found] = web_evidence(searcher("https://example.com/a"), "sales", 4)

    assert found.kind == "web"
    assert found.text == "News: Sales rose."
    assert found.location == WebLocation("https://example.com/a", "News")


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "file:///etc/passwd",
        "http://localhost/x",
        "http://127.0.0.1/",
        "http://192.168.1.1/",
        "https://user:pw@example.com/",
        "http://printer.local/",
        "http://127.1/",
        "http://0x7f.1/",
        "http://localhost./",
        "",
    ],
)
def test_only_public_web_addresses_are_cited(url):
    assert web_evidence(searcher(url), "sales", 4) == []


def test_long_snippets_are_shortened_and_results_limited():
    results = [{"title": "T", "href": "https://example.com", "body": "x" * 5000}] * 9
    found = web_evidence(DdgsSearcher(lambda: FakeClient(results)), "q", 3)

    assert len(found) == 3
    assert len(found[0].text) == 600


def test_a_refused_search_is_tried_again():
    clients = [
        FakeClient(error=DDGSException("No results found.")),
        FakeClient([{"title": "News", "href": "https://example.com", "body": "Sales."}]),
    ]

    assert len(web_evidence(DdgsSearcher(lambda: clients.pop(0)), "q", 3)) == 1


def test_a_search_failure_is_a_provider_error():
    failing = DdgsSearcher(lambda: FakeClient(error=DDGSException("rate limited")))

    with pytest.raises(ProviderError):
        web_evidence(failing, "q", 3)
