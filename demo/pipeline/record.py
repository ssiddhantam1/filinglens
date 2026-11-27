"""Drives the real app in the Mac's Google Chrome and records each scene."""

import json

from playwright.async_api import Route, async_playwright

from pipeline.app import SHOWN_AS
from pipeline.capture import Recording
from pipeline.config import APP, PICTURE, SCENES, VIEW, script
from pipeline.scenes import SCENES as ACTIONS
from pipeline.scenes import Take
from pipeline.stage import SCRIPT, Stage
from pipeline.voice import spoken_seconds

TOOLBAR = 87  # headless Chrome keeps this much of its window for itself


async def _rename(route: Route) -> None:
    response = await route.fetch()
    body = await response.json()
    if response.ok and "email" in body:
        body["email"] = SHOWN_AS
    await route.fulfill(response=response, body=json.dumps(body))


async def record(
    names: list[str], account: dict[str, str], audio: dict[str, bytes], draft: bool = False
) -> None:
    async with async_playwright() as playwright:
        # A new, empty profile: nothing of the owner's browser is used.
        browser = await playwright.chromium.launch(
            channel="chrome",
            args=[
                f"--force-device-scale-factor={PICTURE[0] / VIEW[0]}",
                f"--window-size={VIEW[0]},{VIEW[1] + TOOLBAR}",
                "--hide-scrollbars",
            ],
        )
        try:
            for name in names:
                print(f"Recording {name}")
                context = await browser.new_context(no_viewport=True, locale="en-US")
                await context.add_init_script(SCRIPT)
                await context.route("**/api/auth/me", _rename)
                if name != "front":  # that scene signs in on camera
                    signed_in = await context.request.post(f"{APP}/api/auth/login", data=account)
                    if not signed_in.ok:
                        raise RuntimeError("The demo account cannot sign in. Run a full render.")
                page = await context.new_page()
                page.set_default_timeout(30_000)
                recording = Recording(page, SCENES / name)
                plan = script()
                lines = next(s["say"] for s in plan["scene"] if s["id"] == name)
                seconds = {mark: spoken_seconds(line, audio) for mark, line in lines}
                take = Take(page, Stage(page), recording, plan, seconds, account, draft)
                try:
                    await ACTIONS[name](take)
                except Exception:
                    await page.screenshot(path=SCENES.parent / f"failed-{name}.png")
                    raise
                finally:
                    await context.close()
        finally:
            await browser.close()
