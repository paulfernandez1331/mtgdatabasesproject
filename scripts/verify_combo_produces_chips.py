"""Screenshot combo contributors pane with full produces chips.

  PYTHONPATH=. .venv/Scripts/python.exe scripts/verify_combo_produces_chips.py
"""

from __future__ import annotations

import os
import re
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE = os.environ.get("COMBO_VERIFY_BASE", "http://127.0.0.1:8502")
OUT = ROOT / "media_banners" / "combo_reform"
STORE = Path(
    r"C:\Users\paulf\AppData\Local\Cursor\AgentStores\cursor_agent_stores"
    r"\bc-6ea867b7-424f-4370-a2f8-8ba2cb3cf008\files\media\combo_reform"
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
    store = STORE / name
    store.write_bytes(local.read_bytes())
    print("shot", name, local.stat().st_size, "->", store)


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


def load_stackwarts_slot0(page) -> None:
    """Put Stackwarts (combo-rich) into deck slot 1 before rating."""
    # Edit pod if already rated.
    edit = page.get_by_role("button", name=re.compile("Edit", re.I))
    if edit.count():
        edit.first.click()
        page.wait_for_timeout(800)
    # Sample selectbox for slot 0 — Streamlit labels vary; match option text.
    selects = page.locator('div[data-baseweb="select"]')
    # Fallback: native select if present
    native = page.locator("select")
    target_name = "Stackwarts School of Magecraft and Wizardry"
    loaded = False
    if native.count():
        try:
            native.first.select_option(label=target_name)
            loaded = True
            page.wait_for_timeout(500)
        except Exception:
            pass
    if not loaded and selects.count():
        selects.first.click()
        page.wait_for_timeout(400)
        opt = page.get_by_role("option", name=re.compile(r"Stackwarts", re.I))
        if opt.count():
            opt.first.click()
            loaded = True
            page.wait_for_timeout(500)
    print("loaded_stackwarts", loaded)


def open_combo_pane(page) -> None:
    banners = page.locator(".deck-banner.clickable")
    target = None
    for i in range(banners.count()):
        txt = banners.nth(i).inner_text()
        if "Stackwarts" in txt or "Kinnan" in txt or "Unshackled" in txt or "Veloci" in txt:
            target = banners.nth(i)
            break
    if target is None:
        target = banners.first
    target.click(force=True)
    page.wait_for_timeout(1000)
    combo = page.get_by_role("radio", name=re.compile(r"Combo", re.I))
    if combo.count():
        combo.first.click()
        page.wait_for_timeout(800)
    page.wait_for_selector(".combo-produces-chips", timeout=60000)


def main() -> int:
    wait_health()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        page.goto(BASE, wait_until="domcontentloaded", timeout=120000)
        page.wait_for_timeout(1500)
        load_stackwarts_slot0(page)
        rate_pod(page)
        open_combo_pane(page)
        chips = page.locator(".combo-produces-chips .prod-chip")
        n = chips.count()
        print("chip_count", n)
        assert n >= 1, "expected at least one produce chip"
        # Prefer a row with multiple chips for the screenshot.
        multi = page.locator(".combo-row").filter(
            has=page.locator(".combo-produces-chips .prod-chip")
        )
        if multi.count():
            multi.first.scroll_into_view_if_needed()
            page.wait_for_timeout(400)
        save(page, "combo_contributors_all_chips.png")
        # Crop-ish: also shot the contributors section if present.
        pane = page.locator(".combo-row").first
        if pane.count():
            pane.screenshot(path=str(OUT / "combo_row_chips_closeup.png"))
            (STORE / "combo_row_chips_closeup.png").write_bytes(
                (OUT / "combo_row_chips_closeup.png").read_bytes()
            )
            print("shot combo_row_chips_closeup.png")
        browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
