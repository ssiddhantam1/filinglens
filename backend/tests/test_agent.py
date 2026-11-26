"""The agent graph, end to end through the HTTP API with fake Providers."""

import pytest

from app.main import create_app
from app.providers.base import ProviderError
from app.tablequery.load import load
from tests.fakes import (
    FakeChat,
    FakeEmbedder,
    FakeParser,
    FakeSmallChat,
    FakeWeb,
    fake_providers,
    signed_in,
)
from tests.sec_data import quarter
from tests.test_questions_api import FILING, ask, client_with_filing

SQL = "SELECT company, tag, period_end, unit, value FROM facts ORDER BY period_end DESC"
WEAK = '{"sufficient": false, "search": "hardware segment 2019"}'
ENOUGH = '{"sufficient": true}'


def steps(events) -> list[str]:
    return [data["step"] for name, data in events if name == "step"]


def done(events):
    assert events[-1][0] == "done", events[-1]
    return events[-1][1]


@pytest.fixture
def with_sec_data(settings, tmp_path):
    load([quarter(tmp_path / "q.zip")], settings.sec_database)
    return settings


def test_a_good_answer_passes_straight_through(settings):
    web = FakeWeb("News.")
    events = ask(client_with_filing(settings, web=web))

    assert steps(events) == ["route", "search", "grade", "write", "check"]
    assert done(events)["routes"] == ["filings"]
    assert done(events)["skipped"] == []
    assert web.queries == []


def test_the_router_sends_a_question_to_the_table_query(with_sec_data):
    chat = FakeChat(replies=[SQL, "Revenue was $13,535 million [1]."])
    small = FakeSmallChat(route=['{"routes": ["table"]}'])

    result = done(ask(client_with_filing(with_sec_data, chat=chat, small_chat=small)))

    [citation] = result["citations"]
    assert citation["evidence"]["kind"] == "query_row"
    assert citation["evidence"]["location"]["query"].startswith("SELECT")
    assert result["figures"] == [{"text": "$13,535 million", "status": "verified", "markers": [1]}]


def test_a_question_can_use_more_than_one_route(with_sec_data):
    chat = FakeChat(replies=[SQL, "Rose [1][3]."])
    small = FakeSmallChat(route=['{"routes": ["filings", "table", "web"]}'])
    client = client_with_filing(with_sec_data, chat=chat, small_chat=small, web=FakeWeb("Sales."))

    events = ask(client)
    saved = client.get(f"/answers/{done(events)['answer_id']}").json()

    assert [e["kind"] for e in saved["evidence"]] == [
        "query_row",
        "query_row",
        "web",
        "passage",
        "table_row",
    ]
    assert "your Filings, SEC financial data and the web" in events[1][1]["message"]


def test_the_table_route_is_not_offered_before_the_data_is_loaded(settings):
    small = FakeSmallChat()

    ask(client_with_filing(settings, small_chat=small))

    [router] = small.asked("You route")
    assert '"table"' not in router[0]["content"]
    assert '"web"' in router[0]["content"]


def test_a_greeting_is_answered_without_searching(settings):
    chat = FakeChat()
    small = FakeSmallChat(route=['{"routes": ["direct"]}'])

    events = ask(client_with_filing(settings, chat=chat, small_chat=small), "Hello")

    assert steps(events) == ["route", "write"]
    assert done(events)["citations"] == []
    assert chat.calls == []


@pytest.mark.parametrize(
    "small",
    [
        FakeSmallChat(route=["no idea"], grade=["?"], verify=["?"]),
        FakeSmallChat(error=ProviderError("Groq refused (status 429).")),
    ],
)
def test_a_failing_small_model_never_fails_the_answer(settings, small):
    result = done(ask(client_with_filing(settings, small_chat=small)))

    assert result["content"] == "Net sales rose [1]."
    assert result["routes"] == ["filings"]
    assert result["skipped"] == ["routing", "grading", "verification"]


def test_weak_evidence_searches_the_filings_again_with_better_words(settings):
    web = FakeWeb("News.")
    small = FakeSmallChat(grade=[WEAK, ENOUGH])

    events = ask(client_with_filing(settings, small_chat=small, web=web))

    assert "search_again" in steps(events)
    assert "web" not in steps(events)
    assert web.queries == []


def test_evidence_that_stays_weak_turns_to_the_web_once(settings):
    web = FakeWeb("Hardware sales news.")
    small = FakeSmallChat(grade=[WEAK])

    events = ask(client_with_filing(settings, small_chat=small, web=web))

    assert steps(events) == [
        "route",
        "search",
        "grade",
        "search_again",
        "grade",
        "web",
        "write",
        "check",
    ]
    assert web.queries == ["hardware segment 2019"]


def test_weak_evidence_tries_the_sec_data_before_the_web(with_sec_data):
    web = FakeWeb("News.")
    chat = FakeChat(replies=[SQL, "Revenue was $13,535 million [1]."])
    small = FakeSmallChat(grade=[WEAK, WEAK, ENOUGH])

    events = ask(client_with_filing(with_sec_data, chat=chat, small_chat=small, web=web))

    assert steps(events)[3:8] == ["search_again", "grade", "table", "grade", "write"]
    assert web.queries == []


def test_the_router_is_told_which_reports_were_uploaded(settings):
    small = FakeSmallChat()

    ask(client_with_filing(settings, small_chat=small))

    [router] = small.asked("You route")
    assert "acme.pdf" in router[0]["content"]


def test_with_web_search_off_weak_evidence_is_still_answered(settings):
    web = FakeWeb("News.")
    off = settings.model_copy(update={"web_search": False})

    events = ask(client_with_filing(off, small_chat=FakeSmallChat(grade=[WEAK]), web=web))

    assert "web" not in steps(events)
    assert done(events)["citations"]
    assert web.queries == []


def test_a_failed_web_search_is_passed_over(settings):
    web = FakeWeb(error=ProviderError("Web search could not be reached."))
    small = FakeSmallChat(grade=[WEAK])

    result = done(ask(client_with_filing(settings, small_chat=small, web=web)))

    assert result["skipped"] == ["web"]
    assert result["content"] == "Net sales rose [1]."


def test_says_it_does_not_know_when_nothing_is_found_anywhere(settings):
    chat = FakeChat()
    app = create_app(settings, parser=FakeParser(), providers=fake_providers(chat=chat))

    result = done(ask(signed_in(app)))

    assert "don't know" in result["content"]
    assert chat.calls == []


def test_a_wrong_figure_is_rewritten_once(settings):
    chat = FakeChat(replies=["Hardware was 1,540 [2].", "Hardware was 1,450 [2]."])

    events = ask(client_with_filing(settings, chat=chat))

    assert steps(events)[-3:] == ["check", "rewrite", "check"]
    assert ("generating", {"delta": "", "restart": True}) in events
    assert "1,540" in chat.calls[1][-1]["content"]
    assert done(events)["content"] == "Hardware was 1,450 [2]."
    assert done(events)["figures"][0]["status"] == "verified"


def test_a_figure_still_wrong_after_the_rewrite_is_flagged_and_saved(settings):
    chat = FakeChat("Hardware was 1,540 [2].")
    client = client_with_filing(settings, chat=chat)

    result = done(ask(client))
    saved = client.get(f"/answers/{result['answer_id']}").json()

    assert len(chat.calls) == 2
    assert result["figures"] == [{"text": "1,540", "status": "unverified", "markers": [2]}]
    assert saved["checks"]["figures"] == result["figures"]


def test_a_rewrite_that_makes_things_worse_is_discarded(settings):
    chat = FakeChat(replies=["Hardware was 1,540 [2].", "It was 1,540 or 1,600 [2]."])

    result = done(ask(client_with_filing(settings, chat=chat)))

    assert result["content"] == "Hardware was 1,540 [2]."


def test_a_rewrite_that_fails_keeps_the_first_answer(settings):
    class OnceChat(FakeChat):
        def stream(self, messages):
            if self.calls:
                raise ProviderError("Groq refused (status 429).")
            yield from super().stream(messages)

    result = done(ask(client_with_filing(settings, chat=OnceChat("Hardware was 1,540 [2]."))))

    assert result["content"] == "Hardware was 1,540 [2]."
    assert result["figures"][0]["status"] == "unverified"
    assert result["skipped"] == ["rewrite"]


def test_an_unsupported_claim_is_rewritten_then_listed(settings):
    chat = FakeChat("Net sales rose because of tariffs [1].")
    small = FakeSmallChat(verify=['{"unsupported": ["because of tariffs"]}'])

    result = done(ask(client_with_filing(settings, chat=chat, small_chat=small)))

    assert len(chat.calls) == 2
    assert result["unsupported"] == ["because of tariffs"]
    [first_check, _] = small.asked("Check an answer")
    assert "[1]" in first_check[1]["content"]


def test_an_answer_without_citations_is_rewritten(settings):
    chat = FakeChat(replies=["Net sales rose.", "Net sales rose [1]."])

    result = done(ask(client_with_filing(settings, chat=chat)))

    assert result["content"] == "Net sales rose [1]."


def test_admitting_it_does_not_know_needs_no_citation(settings):
    chat = FakeChat("I don't know from this evidence.")

    done(ask(client_with_filing(settings, chat=chat)))

    assert len(chat.calls) == 1


def test_a_figure_found_only_on_the_web_is_not_verified_and_not_rewritten(settings):
    chat = FakeChat("Sales hit $9 billion [1].")
    small = FakeSmallChat(route=['{"routes": ["web"]}'])
    web = FakeWeb("Sales hit $9 billion.")

    result = done(ask(client_with_filing(settings, chat=chat, small_chat=small, web=web)))

    assert result["figures"][0]["status"] == "web"
    assert len(chat.calls) == 1


def test_every_model_call_stays_near_the_token_cap(settings):
    from app.answering.prompt import estimate_prompt_tokens
    from app.ingestion.blocks import TableBlock

    huge = TableBlock(
        header=("Net sales item", "2019"),
        rows=tuple((f"Item {i}", "1,000") for i in range(900)),
        page=2,
        bbox=(0, 0, 1, 1),
    )
    chat = FakeChat("Net sales item was 7 [1]. " * 200)
    small = FakeSmallChat(grade=[WEAK])

    ask(client_with_filing(settings, [*FILING, huge], chat=chat, small_chat=small))

    assert max(estimate_prompt_tokens(call) for call in small.calls) <= 4500
    assert max(estimate_prompt_tokens(call) for call in chat.calls) <= 5000


def test_a_rewrite_that_could_not_be_verified_does_not_replace_a_flagged_answer(settings):
    chat = FakeChat(replies=["Rose on tariffs [1].", "Rose on taxes [1]."])
    small = FakeSmallChat(verify=['{"unsupported": ["on tariffs"]}', "?"])

    result = done(ask(client_with_filing(settings, chat=chat, small_chat=small)))

    assert result["content"] == "Rose on tariffs [1]."
    assert result["unsupported"] == ["on tariffs"]


def test_a_failed_second_retrieval_keeps_the_evidence_already_found(with_sec_data):
    embedder = FakeEmbedder()

    class FailsAfterTable(FakeSmallChat):
        def stream(self, messages):
            if messages[0]["content"].startswith("Decide whether"):
                embedder.fail_after = 0
            yield from super().stream(messages)

    chat = FakeChat(replies=[SQL, "Revenue was $13,535 million [1]."])
    small = FailsAfterTable(route=['{"routes": ["table"]}'], grade=[WEAK, ENOUGH])
    client = client_with_filing(with_sec_data, chat=chat, small_chat=small, embedder=embedder)

    result = done(ask(client))

    assert "filings" in result["skipped"]
    assert result["citations"]


def test_a_table_query_that_never_works_is_reported(with_sec_data):
    chat = FakeChat(replies=["DROP TABLE facts", "DROP TABLE facts", "Rose [1]."])
    small = FakeSmallChat(route=['{"routes": ["filings", "table"]}'])

    result = done(ask(client_with_filing(with_sec_data, chat=chat, small_chat=small)))

    assert result["skipped"] == ["table_query"]


def test_an_unexpected_table_failure_does_not_fail_the_answer(with_sec_data):
    with_sec_data.sec_database.write_bytes(b"not a database")
    small = FakeSmallChat(route=['{"routes": ["filings", "table"]}'])

    result = done(ask(client_with_filing(with_sec_data, small_chat=small)))

    assert result["skipped"] == ["table"]


def test_a_greeting_still_gets_a_reply_when_the_model_fails(settings):
    class RoutesThenFails(FakeSmallChat):
        def stream(self, messages):
            if messages[0]["content"].startswith("You are FilingLens"):
                raise ProviderError("Groq refused (status 429).")
            yield from super().stream(messages)

    small = RoutesThenFails(route=['{"routes": ["direct"]}'])

    result = done(ask(client_with_filing(settings, small_chat=small), "Hello"))

    assert "public companies" in result["content"]
    assert result["skipped"] == ["direct"]


def test_what_was_not_checked_is_saved_with_the_answer(settings):
    chat = FakeChat("Net sales rose.")
    small = FakeSmallChat(grade=["?"])
    client = client_with_filing(settings, chat=chat, small_chat=small)

    result = done(ask(client))
    saved = client.get(f"/answers/{result['answer_id']}").json()["checks"]

    assert result["uncited"] is True
    assert saved["uncited"] is True
    assert saved["skipped"] == ["grading"]


def test_the_verifier_is_told_what_evidence_was_left_out(settings, monkeypatch):
    from app.answering import judge
    from app.ingestion.blocks import TextBlock

    monkeypatch.setattr(judge, "VERIFY_TOKENS", 1500)  # room for two of the three
    long = [TextBlock(f"Net sales note {i}. " + "word " * 700, i, (0, 0, 1, 1)) for i in (1, 2, 3)]
    chat = FakeChat("Net sales [1][2][3].")
    small = FakeSmallChat()

    ask(client_with_filing(settings, long, chat=chat, small_chat=small))

    [check] = small.asked("Check an answer")
    assert "left out for length: [3]" in check[1]["content"]


NOW_QUESTIONS = [
    "What is Entergy's current CEO's name",
    "Who is the current chief executive of Entergy?",
    "Who runs Entergy currently?",
    "What is Entergy's stock price today?",
    "Any latest news about Entergy?",
]

# Words about the present that are ordinary accounting terms, answered from the Filings.
FILING_QUESTIONS = [
    "What were total current liabilities in 2016?",
    "How much was the current portion of long-term debt?",
    "What were currently maturing long-term debt amounts in 2004?",
    "What was current income tax expense?",
    "How did the present value of the obligation change?",
]


@pytest.mark.parametrize("question", NOW_QUESTIONS)
def test_a_question_about_the_present_also_searches_the_web(settings, question):
    web = FakeWeb("Entergy's chief executive is A. Person.")

    result = done(ask(client_with_filing(settings, web=web), question))

    assert result["routes"] == ["filings", "web"]
    assert web.queries == [question]


@pytest.mark.parametrize("question", FILING_QUESTIONS)
def test_accounting_words_about_the_present_stay_in_the_filings(settings, question):
    web = FakeWeb("News.")

    result = done(ask(client_with_filing(settings, web=web), question))

    assert result["routes"] == ["filings"]
    assert web.queries == []


def test_a_question_about_the_present_reaches_the_web_when_the_small_model_fails(settings):
    small = FakeSmallChat(error=ProviderError("Rate limited."))
    web = FakeWeb("News.")

    result = done(ask(client_with_filing(settings, small_chat=small, web=web), NOW_QUESTIONS[0]))

    assert result["routes"] == ["filings", "web"]
    assert "routing" in result["skipped"]
    assert web.queries == [NOW_QUESTIONS[0]]


def test_with_web_search_off_a_question_about_the_present_uses_the_filings(settings):
    off = settings.model_copy(update={"web_search": False})

    result = done(ask(client_with_filing(off), NOW_QUESTIONS[0]))

    assert result["routes"] == ["filings"]
