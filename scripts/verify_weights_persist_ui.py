"""Playwright: open Weights, set Combo=2.0, dismiss, confirm overall stays changed.

  PYTHONPATH=. .venv/Scripts/python.exe scripts/verify_weights_persist_ui.py
"""

from __future__ import annotations

import os
import re
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = os.environ.get("WEIGHTS_VERIFY_BASE", "http://127.0.0.1:8502")
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "media_banners" / "weights_fix"
STORE = Path(
    r"C:\Users\paulf\AppData\Local\Cursor\AgentStores\cursor_agent_stores"
    r"\bc-6ea867b7-424f-4370-a2f8-8ba2cb3cf008\files\media\weights_fix"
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


def rate_default_pod(page) -> None:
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
    page.wait_for_timeout(800)


def overall_scores(page) -> list[float]:
    # Rank cards show a large overall number in .score-card / banner.
    texts = page.locator(".score-card").all_inner_texts()
    scores = []
    for t in texts:
        m = re.search(r"\b(\d{2,3}(?:\.\d)?)\b", t)
        if m:
            scores.append(float(m.group(1)))
    return scores


def main() -> int:
    wait_health()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(BASE, wait_until="domcontentloaded", timeout=120000)
        page.wait_for_timeout(1200)
        rate_default_pod(page)
        before = overall_scores(page)
        print("before", before)
        page.get_by_role("button", name="Weights").click()
        page.wait_for_timeout(800)
        # Combo potential slider — last categories; use label.
        combo_label = page.get_by_text("Combo potential", exact=True)
        combo_label.first.scroll_into_view_if_needed()
        # Streamlit slider: set via keyboard on the thumb near the label.
        slider = page.locator(
            'div[data-testid="stSlider"]:has-text("Combo potential") input'
        )
        if slider.count() == 0:
            slider = page.locator('div[data-testid="stSlider"]').filter(
                has_text="Combo potential"
            ).locator("input")
        slider.first.fill("2")
        slider.first.dispatch_event("input")
        slider.first.press("Enter")
        page.wait_for_timeout(1500)
        save(page, "weights_dialog_combo_2.png")
        # Dismiss dialog (Escape)
        page.keyboard.press("Escape")
        page.wait_for_timeout(1500)
        after = overall_scores(page)
        print("after", after)
        save(page, "weights_after_dismiss.png")
        # Re-open weights to prove value stuck
        page.get_by_role("button", name="Weights").click()
        page.wait_for_timeout(800)
        save(page, "weights_reopen_still_2.png")
        browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
