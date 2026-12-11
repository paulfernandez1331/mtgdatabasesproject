"""Headless UI check: contributor tooltips show labeled factor breakdown.

Starts Streamlit if needed (BASE env or http://127.0.0.1:8515), rates the
default pod, opens Deck detail / Ramp, hovers a tile, and asserts tip text.

  PYTHONPATH=. python scripts/verify_contribution_tooltips.py
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE = os.environ.get("CONTRIB_VERIFY_BASE", "http://127.0.0.1:8515")
PORT = int(BASE.rsplit(":", 1)[-1])
OUT = ROOT / "media_banners" / "contrib_tips"
STORE = Path(
    r"C:\Users\paulf\AppData\Local\Cursor\AgentStores\cursor_agent_stores"
    r"\bc-6ea867b7-424f-4370-a2f8-8ba2cb3cf008\files\media\contrib_tips"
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
    print("shot", name, local.stat().st_size)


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
        page.locator(".deck-banner.clickable").first.click(force=True)
        page.wait_for_timeout(1200)
    page.wait_for_selector("text=Category contributors", timeout=60000)


def pick_ramp(page) -> None:
    ramp = page.get_by_role("radio", name=re.compile(r"Ramp", re.I))
    if ramp.count():
        ramp.first.click()
        page.wait_for_timeout(700)


def collect_tips(page) -> list[str]:
    return page.evaluate(
        """() => [...document.querySelectorAll('.tip-contrib')]
            .map(el => (el.textContent || '').trim())
            .filter(Boolean)"""
    )


def main() -> int:
    proc: subprocess.Popen | None = None
    owned = False
    try:
        try:
            wait_health(timeout=3)
        except RuntimeError:
            owned = True
            env = os.environ.copy()
            env["PYTHONPATH"] = str(ROOT)
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "streamlit",
                    "run",
                    str(ROOT / "streamlit_app.py"),
                    "--server.port",
                    str(PORT),
                    "--server.headless",
                    "true",
                    "--browser.gatherUsageStats",
                    "false",
                ],
                cwd=str(ROOT),
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            wait_health(timeout=120)

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            for width in (1366, 1920, 2560):
                page = browser.new_page(viewport={"width": width, "height": 900})
                page.goto(BASE, wait_until="domcontentloaded", timeout=120000)
                page.wait_for_selector("text=Pod Rater", timeout=120000)
                rate_pod(page)
                open_detail(page)
                pick_ramp(page)
                page.wait_for_selector(".contrib-card", timeout=60000)
                tips = collect_tips(page)
                card = page.locator(".contrib-card").first
                card.hover()
                page.wait_for_timeout(500)
                save(page, f"tip_hover_{width}.png")
                # Open Scoring dialog once at 1920
                if width == 1920:
                    scoring = page.get_by_role("button", name=re.compile(r"^Scoring$"))
                    if scoring.count():
                        scoring.first.click()
                        page.wait_for_timeout(800)
                        save(page, "scoring_dialog_1920.png")
                        page.keyboard.press("Escape")
                        page.wait_for_timeout(400)
                page.close()

            # Final assertions from last tips collection
            browser2 = p.chromium.launch(headless=True)
            page = browser2.new_page(viewport={"width": 1440, "height": 900})
            page.goto(BASE, wait_until="domcontentloaded", timeout=120000)
            page.wait_for_selector("text=Pod Rater", timeout=120000)
            rate_pod(page)
            open_detail(page)
            pick_ramp(page)
            tips = collect_tips(page)
            browser2.close()

        if not tips:
            print("FAIL: no .tip-contrib nodes found")
            return 1
        labeled = [
            t
            for t in tips
            if "Tag weight" in t and "Magnitude" in t and "Product" in t
        ]
        print(f"tips={len(tips)} labeled={len(labeled)}")
        for t in tips[:5]:
            print(" tip:", t[:220].replace("\n", " | "))
        if len(labeled) < max(1, len(tips) // 2):
            print("FAIL: tip texts missing labeled factor table")
            return 1
        if all(t.startswith("+1.0") for t in tips):
            print("FAIL: every tip is bare +1.0")
            return 1
        print("OK contribution tooltips show labeled factors + product")
        return 0
    finally:
        if owned and proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
