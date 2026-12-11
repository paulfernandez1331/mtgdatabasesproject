"""Headless UI check: contributor tooltips show fractional contrib + factors.

Starts Streamlit if needed (BASE env or http://127.0.0.1:8515), rates the
default pod, opens Deck detail, and asserts tip-contrib text is not all +1.0.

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
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.goto(BASE, wait_until="domcontentloaded", timeout=120000)
            page.wait_for_selector("text=Pod Rater", timeout=120000)
            rate_pod(page)
            open_detail(page)
            page.wait_for_selector(".contrib-card", timeout=60000)
            tips = collect_tips(page)
            browser.close()

        if not tips:
            print("FAIL: no .tip-contrib nodes found")
            return 1
        ones = [t for t in tips if re.search(r"\+1\.0\b", t) and "S " not in t]
        fractional = [
            t
            for t in tips
            if re.search(r"\+[2-9]\.|[1-9]\.[1-9]", t) or ("S " in t and "M " in t)
        ]
        print(f"tips={len(tips)} fractionalish={len(fractional)}")
        for t in tips[:8]:
            print(" tip:", t[:160])
        if len(fractional) < max(1, len(tips) // 4):
            print("FAIL: tip texts look stuck at flat +1.0")
            return 1
        # At least one tip must not be exactly the old flat phrase.
        if all(t.startswith("+1.0") and "S " not in t for t in tips):
            print("FAIL: every tip is bare +1.0")
            return 1
        print("OK contribution tooltips show fractional values + factor breakdown")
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
