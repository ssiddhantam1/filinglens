"""Records one scene as timed screenshots, with named marks and the stretches spent waiting.

Chrome sends a frame whenever the page changes, at the full picture size, which is far sharper
than Playwright's own video.
"""

import asyncio
import base64
import json
import shutil
import time
from contextlib import asynccontextmanager
from pathlib import Path

from playwright.async_api import Page

from pipeline.config import PICTURE


class Recording:
    def __init__(self, page: Page, folder: Path) -> None:
        self._page, self._folder = page, folder
        self._frames: list[tuple[float, str]] = []
        self._marks: dict[str, float] = {}
        self._waits: list[tuple[float, float]] = []
        self._start = 0.0
        self.notes: dict[str, str] = {}

    async def start(self) -> None:
        shutil.rmtree(self._folder, ignore_errors=True)
        (self._folder / "frames").mkdir(parents=True)
        self._cdp = await self._page.context.new_cdp_session(self._page)
        self._cdp.on("Page.screencastFrame", self._frame)
        self._start = time.time()
        await self._cdp.send(
            "Page.startScreencast",
            {"format": "jpeg", "quality": 94, "maxWidth": PICTURE[0], "maxHeight": PICTURE[1]},
        )
        await self._page.mouse.move(720, 420)  # a change, so the first frame is sent
        await asyncio.sleep(0.4)

    def _frame(self, event: dict) -> None:
        name = f"frames/{len(self._frames):06}.jpg"
        (self._folder / name).write_bytes(base64.b64decode(event["data"]))
        self._frames.append((max(0.0, event["metadata"]["timestamp"] - self._start), name))
        asyncio.ensure_future(
            self._cdp.send("Page.screencastFrameAck", {"sessionId": event["sessionId"]})
        )

    def _now(self) -> float:
        return time.time() - self._start

    def mark(self, name: str) -> None:
        self._marks[name] = self._now()

    @asynccontextmanager
    async def waiting(self):
        """A stretch the editor may speed up."""
        began = self._now()
        yield
        self._waits.append((began, self._now()))

    async def stop(self) -> None:
        await asyncio.sleep(0.3)
        duration = self._now()
        await self._cdp.send("Page.stopScreencast")
        if not self._frames:
            raise RuntimeError("Chrome sent no frames.")
        scene = {
            "duration": duration,
            "marks": self._marks,
            "waits": self._waits,
            "frames": self._frames,
            "notes": self.notes,
        }
        # Written last: a scene without it did not finish and is recorded again.
        (self._folder / "scene.json").write_text(json.dumps(scene))
