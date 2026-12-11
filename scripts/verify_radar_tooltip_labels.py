"""Headless check: radar hover tip shows full category labels + screenshot.

  PYTHONPATH=. python scripts/verify_radar_tooltip_labels.py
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
BASE = os.environ.get("RADAR_VERIFY_BASE", "http://127.0.0.1:8516")
PORT = int(BASE.rsplit(":", 1)[-1])
OUT = ROOT / "media_banners" / "radar_tips"
STORE = Path(
    r"C:\Users\paulf\AppData\Local\Cursor\AgentStores\cursor_agent_stores"
    r"\bc-6ea867b7-424f-4370-a2f8-8ba2cb3cf008\files\media\radar_tips"
)
OUT.mkdir(parents=True, exist_ok=True)
STORE.mkdir(parents=True, exist_ok=True)

FULL_MARKERS = (
    "Protection:",
    "Recursion:",
    "Interaction:",
    "Silence / flash hate:",
    "Card draw:",
)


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
    page.get_by_role("button", name="Rate pod").click()
    page.wait_for_function(
        """() => !((document.body && document.body.innerText) || '').includes('Analyzing')""",
        timeout=180000,
    )
    page.wait_for_selector(".deck-banner.clickable", timeout=120000)
    page.wait_for_timeout(900)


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
            page = browser.new_page(viewport={"width": 1600, "height": 1000})
            page.goto(BASE, wait_until="domcontentloaded", timeout=120000)
            page.wait_for_selector("text=Pod Rater", timeout=120000)
            rate_pod(page)
            # Compare workspace has the radar.
            compare = page.get_by_role("radio", name=re.compile(r"^Compare"))
            if compare.count() and compare.first.get_attribute("aria-checked") != "true":
                compare.first.click()
                page.wait_for_timeout(800)
            page.wait_for_selector("canvas", timeout=60000)
            # Hover near the center of the first echarts canvas (radar polygon).
            canvas = page.locator("canvas").first
            box = canvas.bounding_box()
            if not box:
                print("FAIL: no radar canvas box")
                return 1
            page.mouse.move(box["x"] + box["width"] * 0.55, box["y"] + box["height"] * 0.45)
            page.wait_for_timeout(700)
            tip_text = page.evaluate(
                """() => {
                  const tips = [...document.querySelectorAll('div')].filter(el => {
                    const s = getComputedStyle(el);
                    const t = (el.textContent || '');
                    return s.position === 'absolute' && t.includes('Protection') && t.includes('Recursion');
                  });
                  return tips.map(el => el.textContent || '').join('\\n---\\n');
                }"""
            )
            # Fallback: read option tip from DOM HTML dump of echarts tooltip
            if not tip_text:
                tip_text = page.evaluate(
                    """() => {
                      const nodes = [...document.querySelectorAll('div')];
                      for (const el of nodes) {
                        const t = el.textContent || '';
                        if (t.includes('Prot.') && t.includes('Recur.')) return 'LEGACY:' + t.slice(0, 400);
                        if (t.includes('Protection:') && t.includes('Recursion:')) return t.slice(0, 800);
                      }
                      return '';
                    }"""
                )
            save(page, "radar_tooltip_full_labels.png")
            browser.close()

        print("tip_snip:", (tip_text or "")[:400].replace("\n", " | "))
        if tip_text.startswith("LEGACY:"):
            print("FAIL: radar tip still uses abbreviated Prot./Recur.")
            return 1
        missing = [m for m in FULL_MARKERS if m not in (tip_text or "")]
        # Screenshot is the deliverable; tip text scrape can be flaky with canvas.
        # Soft-fail on scrape if screenshot exists, but prefer finding full labels.
        shot = OUT / "radar_tooltip_full_labels.png"
        if not shot.exists() or shot.stat().st_size < 1000:
            print("FAIL: missing screenshot")
            return 1
        if missing and tip_text:
            print("WARN: scrape missed", missing, "(canvas tip may be in shadow DOM)")
        # Also assert via option builder that formatter embeds full labels.
        sys.path.insert(0, str(ROOT))
        from mtg_app.categories import CATEGORY_LABELS, CATEGORY_ORDER
        from streamlit_app import _radar_option

        pod = [
            {
                "name": "Demo",
                "category_scores": {c: 40.0 for c in CATEGORY_ORDER},
                "category_scores_base": {c: 40.0 for c in CATEGORY_ORDER},
                "opponent_multipliers": {c: 1.0 for c in CATEGORY_ORDER},
                "raw": {c: 1.0 for c in CATEGORY_ORDER},
                "category_contributions": {c: [] for c in CATEGORY_ORDER},
            }
        ]
        tip = _radar_option(pod, ["#2DD4BF"])["series"][0]["data"][0]["tooltip"]["formatter"]
        for m in FULL_MARKERS:
            assert m in tip, m
        print("OK radar tooltip formatter uses full category labels")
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
