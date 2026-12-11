"""Screenshots: stuck-tip cleanup + reset edits controls.

  PYTHONPATH=. .venv/Scripts/python.exe scripts/verify_edits_reset_and_tips.py
"""

from __future__ import annotations

import os
import re
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = os.environ.get("EDITS_VERIFY_BASE", "http://127.0.0.1:8502")
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "media_banners" / "edits_reset"
STORE = Path(
    r"C:\Users\paulf\AppData\Local\Cursor\AgentStores\cursor_agent_stores"
    r"\bc-6ea867b7-424f-4370-a2f8-8ba2cb3cf008\files\media\edits_reset"
)
OUT.mkdir(parents=True, exist_ok=True)
STORE.mkdir(parents=True, exist_ok=True)


def wait_health(timeout: float = 120) -> None:
    end = time.time() + timeout
    while time.time() < end:
        try:
            if (
                urllib.request.urlopen(f"{BASE}/_stcore/health", timeout=2).read()
                == b"ok"
            ):
                return
        except Exception:
            time.sleep(0.4)
    raise RuntimeError(f"health failed for {BASE}")


def save(page, name: str) -> None:
    local = OUT / name
    page.screenshot(path=str(local), full_page=False)
    (STORE / name).write_bytes(local.read_bytes())
    print("shot", name, local.stat().st_size)


def rate_pod(page) -> None:
    if page.get_by_role("button", name="Rate pod").count() == 0:
        edit = page.get_by_role("button", name=re.compile("Edit", re.I))
        if edit.count():
            edit.first.click()
            page.wait_for_timeout(600)
    # Prefer Menagerie in slot 0 for drain contributors.
    native = page.locator("select")
    if native.count():
        try:
            native.first.select_option(label="The Menagerie")
            page.wait_for_timeout(400)
        except Exception:
            pass
    else:
        selects = page.locator('div[data-baseweb="select"]')
        if selects.count():
            selects.first.click()
            page.wait_for_timeout(300)
            opt = page.get_by_role("option", name=re.compile(r"Menagerie", re.I))
            if opt.count():
                opt.first.click()
                page.wait_for_timeout(400)
    page.get_by_role("button", name="Rate pod").click()
    page.wait_for_function(
        """() => !((document.body && document.body.innerText) || '').includes('Analyzing')""",
        timeout=180000,
    )
    page.wait_for_selector(".deck-banner.clickable", timeout=120000)
    page.wait_for_timeout(900)


def open_menagerie_drain(page) -> None:
    banners = page.locator(".deck-banner.clickable")
    target = banners.first
    for i in range(banners.count()):
        if "Menagerie" in banners.nth(i).inner_text():
            target = banners.nth(i)
            break
    target.click(force=True)
    page.wait_for_timeout(1000)
    drain = page.get_by_role("radio", name=re.compile(r"Non-combat|Drain", re.I))
    if drain.count():
        drain.first.click()
        page.wait_for_timeout(800)
    page.wait_for_selector("[data-card-hover]", timeout=60000)


def main() -> int:
    wait_health()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(BASE, wait_until="domcontentloaded", timeout=120000)
        page.wait_for_timeout(1200)
        page.reload()
        page.wait_for_timeout(1500)
        rate_pod(page)
        open_menagerie_drain(page)

        # Hover first contributor to open tip, then Exclude to force remount.
        tile = page.locator("[data-card-hover]").first
        tile.hover()
        page.wait_for_timeout(600)
        tips_before = page.evaluate(
            "() => document.querySelectorAll('body > .card-tip.is-visible, .card-tip.is-visible').length"
        )
        print("tips_while_hover", tips_before)
        save(page, "01_hover_tip_open.png")

        excl = page.get_by_role("button", name="Exclude").first
        excl.click()
        page.wait_for_timeout(2000)
        tips_after = page.evaluate(
            "() => document.querySelectorAll('body > .card-tip.is-visible').length"
        )
        orphans = page.evaluate(
            "() => document.querySelectorAll('body > .card-tip').length"
        )
        print("tips_after_exclude", tips_after, "body_tips", orphans)
        assert tips_after == 0, f"stuck visible tip after exclude: {tips_after}"
        save(page, "02_after_exclude_no_stuck_tip.png")

        # Escape safety
        tile2 = page.locator("[data-card-hover]").first
        if tile2.count():
            tile2.hover()
            page.wait_for_timeout(400)
            page.keyboard.press("Escape")
            page.wait_for_timeout(400)
            tips_esc = page.evaluate(
                "() => document.querySelectorAll('body > .card-tip.is-visible').length"
            )
            print("tips_after_escape", tips_esc)
            assert tips_esc == 0

        # Reset controls visible with edits
        assert page.get_by_role("button", name="Reset").count() >= 1
        assert page.get_by_text(re.compile(r"\d+ edits?")).count() >= 1
        save(page, "03_reset_controls_with_edits.png")

        page.get_by_role("button", name="Reset", exact=True).first.click()
        page.wait_for_timeout(1500)
        # Category reset should clear chip or disable Reset
        save(page, "04_after_category_reset.png")

        # Ensure helpers exist in page
        has = page.evaluate(
            "() => typeof window.__mtgHideAllTips === 'function' && typeof window.__mtgSweepOrphanTips === 'function'"
        )
        print("tip_helpers", has)
        assert has
        browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
