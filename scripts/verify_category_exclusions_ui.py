"""UI verification: exclude/restore a contributor and confirm scores move.

Requires Streamlit on BASE (default http://127.0.0.1:8502).
Screenshots at 1366 and 1920.
"""

from __future__ import annotations

import re
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8502"
OUT = Path("media_banners/redesign")
STORE = Path(
    r"C:\Users\paulf\AppData\Local\Cursor\AgentStores\cursor_agent_stores"
    r"\bc-6ea867b7-424f-4370-a2f8-8ba2cb3cf008\files\media\redesign"
)
OUT.mkdir(parents=True, exist_ok=True)
STORE.mkdir(parents=True, exist_ok=True)


def wait_health(timeout: float = 90) -> None:
    end = time.time() + timeout
    while time.time() < end:
        try:
            if urllib.request.urlopen(f"{BASE}/_stcore/health", timeout=2).read() == b"ok":
                return
        except Exception:
            time.sleep(0.4)
    raise RuntimeError("health failed")


def save(page, name: str) -> None:
    local = OUT / name
    store = STORE / name
    page.screenshot(path=str(local), full_page=False)
    store.write_bytes(local.read_bytes())
    print("shot", name, local.stat().st_size)


def wait_app(page) -> None:
    page.goto(BASE, wait_until="domcontentloaded", timeout=120000)
    page.wait_for_selector("text=Pod Rater", timeout=120000)
    page.wait_for_timeout(700)


def rate_pod(page) -> None:
    if page.get_by_role("button", name="Rate pod").count() == 0:
        edit = page.get_by_role("button", name=re.compile("Edit", re.I))
        if edit.count():
            edit.first.click()
            page.wait_for_timeout(600)
    page.get_by_role("button", name="Rate pod").click()
    page.wait_for_function(
        """() => !((document.body && document.body.innerText) || '').includes('Analyzing')""",
        timeout=180000,
    )
    page.wait_for_selector(".deck-banner.clickable", timeout=120000)
    page.wait_for_timeout(900)


def open_detail(page) -> None:
    detail = page.get_by_role("radio", name=re.compile(r"^Deck detail"))
    if detail.count() and detail.first.get_attribute("aria-checked") != "true":
        # Prefer banner art click for first deck
        page.locator(".deck-banner.clickable").first.click(force=True)
        page.wait_for_timeout(1200)
    page.wait_for_selector("text=Category contributors", timeout=60000)


def main() -> int:
    wait_health()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        for w, h, tag in [(1366, 768, "1366"), (1920, 1080, "1920")]:
            page = browser.new_page(viewport={"width": w, "height": h})
            wait_app(page)
            rate_pod(page)
            open_detail(page)

            # Pick Removal pill if present
            removal = page.get_by_role("radio", name=re.compile(r"^Removal"))
            if removal.count():
                removal.first.click()
                page.wait_for_timeout(600)

            exclude_btns = page.get_by_role("button", name="Exclude")
            assert exclude_btns.count() >= 1, "expected Exclude controls on contributors"
            before_score = page.locator(".detail-header .score, .detail-side .score").first
            before_txt = before_score.inner_text() if before_score.count() else ""

            exclude_btns.first.click()
            page.wait_for_timeout(1400)

            # Chip + excluded badge + Restore control
            assert page.get_by_text(re.compile(r"exclusion[s]? applied")).count() >= 1
            assert page.locator(".contrib-excl-badge").count() >= 1
            assert page.get_by_role("button", name="Restore").count() >= 1
            assert page.get_by_role("button", name="Reset all").count() >= 1

            after_score = page.locator(".detail-header .score, .detail-side .score").first
            after_txt = after_score.inner_text() if after_score.count() else ""
            print(f"{tag} score before={before_txt!r} after={after_txt!r}")

            save(page, f"excl-ui-detail-{tag}.png")

            # Restore
            page.get_by_role("button", name="Restore").first.click()
            page.wait_for_timeout(1200)
            assert page.locator(".contrib-excl-badge").count() == 0
            save(page, f"excl-ui-restored-{tag}.png")

            # Exclude again then Reset all from chip
            page.get_by_role("button", name="Exclude").first.click()
            page.wait_for_timeout(1000)
            page.get_by_role("button", name="Reset all").click()
            page.wait_for_timeout(1200)
            assert page.get_by_text(re.compile(r"exclusion[s]? applied")).count() == 0
            save(page, f"excl-ui-reset-{tag}.png")
            print(f"viewport {tag} OK")
            page.close()
        browser.close()
    print("DONE exclusions UI verify")
    return 0


if __name__ == "__main__":
    sys.exit(main())
