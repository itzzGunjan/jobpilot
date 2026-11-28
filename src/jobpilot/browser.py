"""Your own Google Chrome with a saved jobpilot profile. You log in to each site once by
hand (including any OTP or captcha). jobpilot then reuses that login, at a polite pace,
like a person using the site. It never solves captchas or hides that it's automated."""

from __future__ import annotations

import contextlib
import random
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import BrowserContext, Page, sync_playwright

from jobpilot.config import DATA

PROFILE_DIR = DATA / "browser"
DEBUG_DIR = DATA / "debug"


@contextmanager
def chrome(visible: bool = True) -> Iterator[BrowserContext]:
    """A persistent Chrome session. visible=False keeps the window off-screen."""
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    args = [] if visible else ["--window-position=3000,3000"]
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            str(PROFILE_DIR),
            channel="chrome",
            headless=False,  # job sites block headless browsers; a real window is honest
            args=args,
            viewport={"width": 1280, "height": 860},
            accept_downloads=False,
        )
        ctx.set_default_timeout(20_000)
        try:
            yield ctx
        finally:
            with contextlib.suppress(Exception):  # you may have closed the window yourself
                ctx.close()


def page_of(ctx: BrowserContext) -> Page:
    return ctx.pages[0] if ctx.pages else ctx.new_page()


def pause(seconds: tuple[int, int]) -> None:
    """Wait between applications so the site isn't flooded."""
    time.sleep(random.uniform(*seconds))


def snapshot(page: Page, name: str) -> Path:
    """Save a screenshot + HTML when something unexpected happens, to debug later."""
    DEBUG_DIR.mkdir(parents=True, exist_ok=True)
    stem = DEBUG_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}-{name}"
    try:
        page.screenshot(path=f"{stem}.png", full_page=True)
        Path(f"{stem}.html").write_text(page.content(), encoding="utf-8")
    except Exception:
        pass
    return stem
