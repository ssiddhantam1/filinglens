"""The Cloudflare adapter against a fake HTTP transport."""

import json

import httpx
import pytest

from app.db.session import make_session_factory
from app.providers.base import BudgetExhausted, ProviderError
from app.providers.budget import DailyBudget
from app.providers.cloudflare import CloudflareAI


class FakeCloudflare:
    def __init__(self, *failures: httpx.Response) -> None:
        self.failures = list(failures)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.failures:
            return self.failures.pop(0)
        body = json.loads(request.content)
        if "text" in body:
            result: dict = {"data": [[float(len(t)), 1.0] for t in body["text"]]}
        else:
            result = {
                "response": [
                    {"id": i, "score": float(len(c["text"]))}
                    for i, c in reversed(list(enumerate(body["contexts"])))
                ]
            }
        return httpx.Response(200, json={"success": True, "result": result})


def adapter(settings, server, *, limit: float = 10_000, waits: list | None = None):
    return CloudflareAI(
        account_id="acct",
        api_token="secret",
        base_url="https://cf.test/client/v4",
        budget=DailyBudget(make_session_factory(settings), "cloudflare", limit),
        transport=httpx.MockTransport(server),
        sleep=(waits if waits is not None else []).append,
    )


def out_of_capacity() -> httpx.Response:
    return httpx.Response(429, json={"errors": [{"code": 3040, "message": "busy"}]})


def test_embeds_texts_in_small_batches_keeping_their_order(settings):
    server = FakeCloudflare()
    texts = ["x" * n for n in range(1, 41)]

    vectors = adapter(settings, server).embed(texts)

    assert [v[0] for v in vectors] == [float(n) for n in range(1, 41)]
    assert len(server.requests) == 3
    assert str(server.requests[0].url).endswith("/accounts/acct/ai/run/@cf/baai/bge-m3")
    assert server.requests[0].headers["authorization"] == "Bearer secret"


def test_rerank_returns_one_score_per_text_in_the_order_given(settings):
    scores = adapter(settings, FakeCloudflare()).rerank("question", ["a", "bbb", "cc"])

    assert scores == [1.0, 3.0, 2.0]


def test_a_busy_service_is_retried_with_growing_waits(settings):
    server = FakeCloudflare(out_of_capacity(), httpx.Response(503))
    waits: list[float] = []

    adapter(settings, server, waits=waits).embed(["hello"])

    assert len(server.requests) == 3
    assert len(waits) == 2 and waits[1] > waits[0]


def test_a_service_that_stays_rate_limited_is_reported_in_plain_words(settings):
    server = FakeCloudflare(*[out_of_capacity() for _ in range(10)])

    with pytest.raises(ProviderError, match="rate limited.*try again later"):
        adapter(settings, server).embed(["hello"])


def test_a_service_that_stays_busy_is_reported_in_plain_words(settings):
    server = FakeCloudflare(*[httpx.Response(503) for _ in range(10)])

    with pytest.raises(ProviderError, match="busy.*try again later"):
        adapter(settings, server).embed(["hello"])


def test_gives_up_after_repeated_failures(settings):
    server = FakeCloudflare(*[httpx.Response(500) for _ in range(10)])

    with pytest.raises(ProviderError):
        adapter(settings, server).embed(["hello"])

    assert len(server.requests) == 4


def test_a_rejected_request_is_not_retried(settings):
    server = FakeCloudflare(httpx.Response(401, json={"errors": [{"code": 10000}]}))

    with pytest.raises(ProviderError):
        adapter(settings, server).embed(["hello"])

    assert len(server.requests) == 1


def test_the_daily_allocation_error_is_reported_as_budget_exhausted(settings):
    server = FakeCloudflare(httpx.Response(429, json={"errors": [{"code": 3036}]}))

    with pytest.raises(BudgetExhausted):
        adapter(settings, server).embed(["hello"])

    assert len(server.requests) == 1


def test_embedding_and_reranking_share_one_budget_that_survives_restarts(settings):
    server = FakeCloudflare()
    # 400,000 characters is about 100,000 tokens, or 107.5 neurons to embed.
    adapter(settings, server, limit=120).embed(["y" * 400_000])

    with pytest.raises(BudgetExhausted):
        adapter(settings, server, limit=120).rerank("q", ["y" * 200_000])

    assert len(server.requests) == 1


def test_missing_keys_are_explained(settings):
    ai = CloudflareAI(
        account_id="",
        api_token="",
        base_url="https://cf.test",
        budget=DailyBudget(make_session_factory(settings), "cloudflare", 10),
    )

    with pytest.raises(ProviderError, match="CLOUDFLARE_ACCOUNT_ID"):
        ai.embed(["hello"])
