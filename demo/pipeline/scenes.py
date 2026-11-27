"""What happens on screen in each scene. Narration for the marks is in script.toml."""

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from playwright.async_api import Locator, Page, expect

from pipeline.capture import Recording
from pipeline.config import APP, DEMO, REPO
from pipeline.scorecard import Report
from pipeline.stage import Stage

ANSWER_MINUTES = 4


@dataclass
class Take:
    page: Page
    stage: Stage
    rec: Recording
    script: dict
    report: Report | None
    draft: bool = False

    @property
    def last_answer(self) -> Locator:
        return self.page.locator("article").last


async def _open_app(take: Take) -> None:
    await take.page.goto(APP)
    await expect(take.page.get_by_role("button", name="New conversation")).to_be_visible()
    await take.page.wait_for_timeout(1200)


async def _no_cursor(take: Take) -> None:
    await take.page.add_style_tag(content="#demo-cursor{display:none}")


def _screen(take: Take, name: str) -> Locator:
    return take.page.get_by_role("navigation", name="Screens").get_by_role("button", name=name)


async def _ask(take: Take, question: str) -> Locator:
    """Types the Question and asks it, then waits, as a stretch to speed up, for the Answer."""
    page, stage, rec = take.page, take.stage, take.rec
    await stage.type(page.get_by_label("Question", exact=True), question)
    await stage.pause(0.5)
    await stage.click(page.get_by_role("button", name="Ask", exact=True))
    rec.mark("asked")
    answer = take.last_answer
    async with rec.waiting():
        done = answer.get_by_role("button", name=re.compile("^Copy"))
        refused = answer.get_by_role("alert")
        await expect(done.or_(refused).first).to_be_visible(timeout=ANSWER_MINUTES * 60_000)
    if await refused.count():
        raise RuntimeError(f"The app did not answer: {await refused.first.inner_text()}")
    await _all_checks_ran(take, answer)
    await stage.pause(1.0)
    return answer


async def _all_checks_ran(take: Take, answer: Locator) -> None:
    """A busy Provider makes the app pass a step over and say so; only a draft may show that."""
    flags = answer.get_by_role("list", name="Checks").get_by_role("listitem")
    for text in await flags.all_inner_texts():
        if "unavailable" in text or "could not be" in text:
            if not take.draft:
                raise RuntimeError(f"The app passed a step over: {text}")
            take.rec.notes["passed_over"] = text


async def _require(found: Locator, what: str) -> None:
    if not await found.count():
        raise RuntimeError(f"The Answer is not fit for the video: {what}. Record this scene again.")


def _says(text: str, *wanted: str) -> None:
    if not any(w.lower() in text.lower() for w in wanted):
        raise RuntimeError(f"The Answer does not say {wanted[0]}. It says: {text[:400]}")


async def hook(take: Take) -> None:
    """The opening, replayed from the saved Conversation of the filing scene."""
    page, stage, rec = take.page, take.stage, take.rec
    await _open_app(take)
    question = take.script["questions"]["filing"]
    await (
        page.get_by_role("navigation", name="Conversations")
        .get_by_title(re.compile(re.escape(question[:40])))
        .first.click()
    )
    answer = take.last_answer
    verified = answer.locator('mark[data-status="verified"]')
    await expect(verified.first).to_be_visible()
    await answer.evaluate("e => e.scrollIntoView({block: 'center'})")
    panel = page.get_by_role("complementary", name=re.compile("^Evidence"))
    await panel.get_by_role("button", name="Close evidence").click()  # so the click opens it
    await page.wait_for_timeout(600)
    await rec.start()
    await stage.pause(1.5)
    await stage.zoom(answer, 1.35)
    await stage.pause(1.2)
    rec.mark("figure")
    await stage.move(verified.first)
    await stage.highlight(verified.first, seconds=2.2)
    await stage.unzoom()
    rec.mark("citation")
    await stage.click(answer.get_by_role("button", name=re.compile(r"^Citation \d")).first)
    await stage.pause(1.6)  # the PDF page
    await stage.zoom(panel.locator("iframe"), 1.4)
    await stage.pause(2.5)
    await rec.stop()


async def upload(take: Take) -> None:
    page, stage, rec = take.page, take.stage, take.rec
    name = take.script["upload"]["filing"]
    await _open_app(take)
    filings = page.locator("details", has=page.get_by_role("heading", name=re.compile("^Filings")))
    if await filings.get_by_text(name, exact=True).count():
        raise RuntimeError(f"{name} is already uploaded. Record afresh with a full render.")
    await rec.start()
    await stage.pause(0.8)
    button = page.get_by_text("Upload a Filing (PDF)")
    await stage.move(button)
    await stage.highlight(button, seconds=0.8)
    async with page.expect_file_chooser() as chooser:
        await stage.click(button)
    await (await chooser.value).set_files(REPO / "sample" / name)
    await stage.clear()
    await stage.click(filings.locator("summary"))
    row = filings.get_by_role("listitem").filter(has_text=name)
    await stage.reveal(row)
    await stage.highlight(row, seconds=0.5)
    async with rec.waiting():
        await expect(row.get_by_text("Ready")).to_be_visible(timeout=20 * 60_000)
    await stage.clear()
    rec.mark("ready")
    await stage.highlight(row, seconds=2.0)
    chunks = row.get_by_role("button", name=f"View chunks of {name}")
    await stage.click(chunks)
    listed = page.get_by_role("list", name="Chunks of this Filing")
    await expect(listed).to_be_visible()
    rec.mark("chunks")
    await stage.pause(1.2)
    table = listed.locator(":scope > li").filter(has=page.get_by_text("Table", exact=True))
    await _require(table, "the uploaded Filing has no table chunk")
    await stage.reveal(table.first)
    await stage.zoom(table.first, 1.35)
    await stage.highlight(table.first, seconds=3.0)
    await stage.unzoom()
    await rec.stop()


async def filing(take: Take) -> None:
    page, stage, rec = take.page, take.stage, take.rec
    await _open_app(take)
    await rec.start()
    await stage.pause(0.5)
    answer = await _ask(take, take.script["questions"]["filing"])
    _says(await answer.inner_text(), "7.4")
    verified = answer.locator('mark[data-status="verified"]')
    await _require(verified, "it has no verified figure")
    await _require(
        answer.get_by_role("button", name=re.compile(r"^Citation \d")), "it cites nothing"
    )
    rec.mark("answer")
    await stage.reveal(answer.locator(".answer"))
    await stage.zoom(answer.locator(".answer"), 1.4)
    marks = answer.locator(".answer mark")
    await stage.highlight(*[marks.nth(i) for i in range(min(await marks.count(), 6))], seconds=3.5)
    await stage.unzoom()
    rec.mark("citation")
    await stage.click(answer.get_by_role("button", name=re.compile(r"^Citation \d")).first)
    panel = page.get_by_role("complementary", name=re.compile("^Evidence"))
    await stage.pause(1.2)
    await stage.zoom(panel.locator("iframe"), 1.4)
    await stage.pause(3.0)
    await stage.unzoom()
    await rec.stop()


async def sec(take: Take) -> None:
    page, stage, rec = take.page, take.stage, take.rec
    await _open_app(take)
    await rec.start()
    await stage.pause(0.5)
    answer = await _ask(take, take.script["questions"]["sec"])
    _says(await answer.inner_text(), "47,908", "47.9")
    source = answer.get_by_role("button", name=re.compile("^Show source")).filter(
        has_text="SEC financial data"
    )
    await _require(source, "it does not cite SEC financial data")
    steps = answer.get_by_role("group", name="Steps")
    if await steps.locator('li[data-source="web"]').count():
        if not take.draft:
            raise RuntimeError("The agent searched the web before the SEC data.")
        rec.notes["passed_over"] = "The agent searched the web before the SEC data."
    await stage.click(steps.locator("summary"))
    searched = steps.get_by_role("listitem").filter(has_text="SEC financial data")
    await stage.highlight(searched.first, seconds=1.2)
    await stage.clear()
    rec.mark("query")
    await stage.click(source.first)
    panel = page.get_by_role("complementary", name=re.compile("^Evidence"))
    await stage.click(panel.get_by_text("Query used"))
    await stage.zoom(panel.locator("pre"), 1.7)
    await stage.highlight(panel.locator("pre"), seconds=4.0)
    await stage.unzoom()
    await rec.stop()


async def web(take: Take) -> None:
    page, stage, rec = take.page, take.stage, take.rec
    await _open_app(take)
    await rec.start()
    await stage.pause(0.5)
    answer = await _ask(take, take.script["questions"]["web"])
    _says(await answer.inner_text(), "Lip-Bu", "Lip Bu", "Lip‑Bu")
    steps = answer.get_by_role("group", name="Steps")
    searched = steps.locator('li[data-source="web"]')
    await stage.click(steps.locator("summary"))
    await _require(searched, "it did not search the web")
    rec.mark("answer")
    await stage.zoom(steps, 1.5)
    await stage.highlight(searched.first, seconds=2.5)
    panel = page.get_by_role("complementary", name=re.compile("^Evidence"))
    await stage.zoom(panel.get_by_text("web page, not verified"), 1.5)
    await stage.pause(3.0)
    await stage.unzoom()
    await rec.stop()


async def traces(take: Take) -> None:
    page, stage, rec = take.page, take.stage, take.rec
    await _open_app(take)
    await rec.start()
    await stage.pause(0.4)
    await stage.click(_screen(take, "Traces"))
    recent = page.get_by_role("list", name="Recent questions")
    asked = take.script["questions"]["sec"]
    await stage.click(recent.get_by_role("button").filter(has_text=asked[:40]).first)
    trace = page.get_by_role("region", name="Trace")
    await expect(trace.get_by_role("list", name="Steps")).to_be_visible()
    await stage.pause(1.2)
    query = trace.get_by_role("button", name="Show SQL query")
    await _require(query, "the trace has no SQL query step")
    await stage.reveal(query.first)
    rec.mark("step")
    await stage.click(query.first)
    steps = trace.get_by_role("list", name="Steps").locator(":scope > li")
    opened = steps.filter(has=page.get_by_role("button", name="Show SQL query")).first
    await stage.pause(0.8)
    await stage.reveal(opened.get_by_role("region", name="Output"))
    await stage.zoom(opened, 1.25)
    await stage.pause(3.0)
    await stage.unzoom()
    await rec.stop()


async def scorecard(take: Take) -> None:
    page, stage, rec = take.page, take.stage, take.rec
    shown = take.report.page if take.report else DEMO / "slides" / "no-scorecard.html"
    await page.goto(shown.as_uri())
    await _no_cursor(take)
    if take.report:
        rec.notes["report"] = take.report.page.name
        await page.add_style_tag(content="body{background:#fff}")
    await rec.start()
    await stage.pause(3.0)
    if take.report:
        table = page.locator("table").first
        rec.mark("table")
        await stage.zoom(table, 1.14)  # any larger cuts off a column
        await stage.highlight(table.locator("tr").nth(1), seconds=4.0)
        await stage.unzoom()
        await page.mouse.wheel(0, 500)
        await stage.pause(1.5)
    await rec.stop()


async def architecture(take: Take) -> None:
    page, stage, rec = take.page, take.stage, take.rec
    await page.goto((DEMO / "slides" / "architecture.html").as_uri())
    await _no_cursor(take)
    await rec.start()
    await stage.pause(7.0)
    rec.mark("close")
    await page.evaluate("document.body.classList.add('closing')")
    await stage.pause(4.0)
    await rec.stop()


# In recording order: later scenes show what earlier ones asked.
SCENES: dict[str, Callable[[Take], Awaitable[None]]] = {
    "upload": upload,
    "filing": filing,
    "sec": sec,
    "web": web,
    "traces": traces,
    "scorecard": scorecard,
    "architecture": architecture,
    "hook": hook,
}
