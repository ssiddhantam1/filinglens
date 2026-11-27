"""What the viewer sees on top of the app: a cursor, highlights and zooms, at a human pace."""

import asyncio

from playwright.async_api import Locator, Page

# Headless Chrome draws no pointer, so the page draws one. Zooming scales the app itself, so
# text stays sharp; the cursor and highlights sit outside it.
SCRIPT = """
(() => {
  if (window.top !== window) return;
  const ready = () => {
    if (window.demo) return;
    const style = document.createElement('style');
    style.textContent = `
      #demo-cursor{position:fixed;left:0;top:0;width:22px;height:22px;z-index:2147483647;
        pointer-events:none;transform:translate(-100px,-100px)}
      .demo-ripple{position:fixed;width:44px;height:44px;margin:-22px;border-radius:50%;
        border:3px solid #2563eb;z-index:2147483646;pointer-events:none;
        animation:demo-ripple .6s ease-out forwards}
      @keyframes demo-ripple{from{transform:scale(.2);opacity:1}to{transform:scale(1.3);opacity:0}}
      .demo-ring{position:fixed;border:3px solid #f59e0b;border-radius:10px;z-index:2147483645;
        pointer-events:none;box-shadow:0 0 0 5px rgba(245,158,11,.25);opacity:0;
        transition:opacity .35s}
    `;
    document.head.append(style);
    const cursor = document.createElement('div');
    cursor.id = 'demo-cursor';
    cursor.innerHTML = '<svg viewBox="0 0 22 22" width="22" height="22">'
      + '<path d="M3 2l15 9-7 1.5-3.5 6.5z" fill="#111827" stroke="#fff"'
      + ' stroke-width="1.6" stroke-linejoin="round"/></svg>';
    document.documentElement.append(cursor);
    addEventListener('mousemove', e =>
      cursor.style.transform = `translate(${e.clientX - 3}px,${e.clientY - 2}px)`, true);
    addEventListener('mousedown', e => {
      const ripple = document.createElement('div');
      ripple.className = 'demo-ripple';
      ripple.style.left = e.clientX + 'px';
      ripple.style.top = e.clientY + 'px';
      document.documentElement.append(ripple);
      setTimeout(() => ripple.remove(), 700);
    }, true);
    let view = {s: 1, x: 0, y: 0};
    const app = () => document.getElementById('root') || document.body;
    window.demo = {
      zoom(element, scale) {
        const root = app();
        root.style.transformOrigin = '0 0';
        root.style.transition = 'transform .8s cubic-bezier(.4,0,.2,1)';
        if (!element) {
          view = {s: 1, x: 0, y: 0};
          root.style.transform = 'translate(0px,0px) scale(1)';
          return;
        }
        const r = element.getBoundingClientRect();
        const cx = (r.left + r.width / 2 - view.x) / view.s;
        const cy = (r.top + r.height / 2 - view.y) / view.s;
        const clamp = (v, low) => Math.min(0, Math.max(low, v));
        view = {s: scale,
          x: clamp(innerWidth / 2 - cx * scale, innerWidth * (1 - scale)),
          y: clamp(innerHeight / 2 - cy * scale, innerHeight * (1 - scale))};
        root.style.transform = `translate(${view.x}px,${view.y}px) scale(${scale})`;
      },
      ring(element) {
        const r = element.getBoundingClientRect();
        const ring = document.createElement('div');
        ring.className = 'demo-ring';
        Object.assign(ring.style, {left: r.left - 7 + 'px', top: r.top - 7 + 'px',
          width: r.width + 8 + 'px', height: r.height + 8 + 'px'});
        document.documentElement.append(ring);
        requestAnimationFrame(() => ring.style.opacity = 1);
      },
      clear() { document.querySelectorAll('.demo-ring').forEach(ring => ring.remove()); },
    };
  };
  if (document.readyState === 'loading') addEventListener('DOMContentLoaded', ready);
  else ready();
})();
"""


class Stage:
    def __init__(self, page: Page) -> None:
        self.page = page
        self._at = (720.0, 420.0)

    async def pause(self, seconds: float) -> None:
        await asyncio.sleep(seconds)

    async def move(self, target: Locator, seconds: float = 0.7) -> None:
        await target.scroll_into_view_if_needed()
        box = await target.bounding_box()
        if box is None:
            raise RuntimeError(f"Nothing on screen to point at: {target}")
        x = box["x"] + min(box["width"] / 2, 220)
        y = box["y"] + box["height"] / 2
        (x0, y0), steps = self._at, max(2, int(seconds * 40))
        for step in range(1, steps + 1):
            eased = (t := step / steps) * t * (3 - 2 * t)
            await self.page.mouse.move(x0 + (x - x0) * eased, y0 + (y - y0) * eased)
            await asyncio.sleep(seconds / steps)
        self._at = (x, y)

    async def click(self, target: Locator) -> None:
        await self.move(target)
        await self.pause(0.2)
        await self.page.mouse.down()
        await self.page.mouse.up()
        await self.clear()  # what was highlighted may be about to move
        await self.pause(0.4)

    async def type(self, target: Locator, text: str) -> None:
        await self.click(target)
        await self.page.keyboard.type(text, delay=32)

    async def zoom(self, target: Locator, scale: float = 1.5) -> None:
        await self.clear()
        element = await target.element_handle()
        await self.page.evaluate("([e, s]) => demo.zoom(e, s)", [element, scale])
        await self.pause(0.9)

    async def unzoom(self) -> None:
        await self.clear()
        await self.page.evaluate("() => demo.zoom(null)")
        await self.pause(0.9)

    async def highlight(self, *targets: Locator, seconds: float = 0.0) -> None:
        for target in targets:
            await self.page.evaluate("e => demo.ring(e)", await target.element_handle())
        await self.pause(seconds)

    async def clear(self) -> None:
        await self.page.evaluate("() => demo.clear()")

    async def reveal(self, target: Locator) -> None:
        """Scrolls smoothly until the target is in the middle of its list."""
        await target.evaluate("e => e.scrollIntoView({behavior: 'smooth', block: 'center'})")
        await self.pause(0.9)
