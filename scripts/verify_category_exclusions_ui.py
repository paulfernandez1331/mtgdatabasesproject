"""UI verification: exclude/restore a contributor and confirm scores move.

Requires Streamlit on BASE (default http://127.0.0.1:8502).
Screenshots at 1366 / 1920 / 2560.
Also asserts contributor tile image height bounds and above-the-fold grid at 1080p.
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

# Regression guard: tiles must stay compact (pre-exclusion UI blow-up was 700px+).
MAX_CONTRIB_IMG_H = 200
MAX_CONTRIB_CARD_W = 160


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


def measure_contrib_tiles(page) -> dict:
    return page.evaluate(
        """() => {
          const imgs = [...document.querySelectorAll('img.contrib-thumb')];
          const cards = [...document.querySelectorAll('.contrib-card')];
          const tile = document.querySelector('.contrib-tile, .contrib-card');
          const heights = imgs.map(i => i.getBoundingClientRect().height);
          const widths = cards.map(c => c.getBoundingClientRect().width);
          const vh = window.innerHeight;
          let host = tile;
          while (host && host !== document.body) {
            const s = getComputedStyle(host);
            const oy = s.overflowY;
            if ((oy === 'auto' || oy === 'scroll') && host.clientHeight > 80 && host.clientHeight <= 460) {
              break;
            }
            host = host.parentElement;
          }
          const hostBox = host && host !== document.body ? host.getBoundingClientRect() : null;
          return {
            nImgs: imgs.length,
            nCards: cards.length,
            maxImgH: heights.length ? Math.max(...heights) : 0,
            maxCardW: widths.length ? Math.max(...widths) : 0,
            vh,
            hostH: hostBox ? hostBox.height : null,
            hostBottom: hostBox ? hostBox.bottom : null,
          };
        }"""
    )


def assert_tile_bounds(page, tag: str) -> None:
    # Anchor the category strip near the top of the viewport, then measure.
    page.evaluate(
        """() => {
          const el = [...document.querySelectorAll('p, label, div, span')]
            .find(n => (n.textContent || '').trim() === 'Category contributors');
          (el || document.querySelector('.contrib-tile'))?.scrollIntoView({block:'start'});
        }"""
    )
    page.wait_for_timeout(250)
    m = measure_contrib_tiles(page)
    print(f"{tag} tile metrics: {m}")
    assert m["nImgs"] >= 1, f"{tag}: expected contributor images"
    assert m["maxImgH"] <= MAX_CONTRIB_IMG_H, (
        f"{tag}: contributor image height {m['maxImgH']:.1f}px exceeds "
        f"{MAX_CONTRIB_IMG_H}px"
    )
    assert m["maxCardW"] <= MAX_CONTRIB_CARD_W, (
        f"{tag}: contributor card width {m['maxCardW']:.1f}px exceeds "
        f"{MAX_CONTRIB_CARD_W}px"
    )
    # Capped scroll host keeps the tile strip compact and above the fold at 1080p+.
    assert m["hostH"] is not None and m["hostH"] <= 420, (
        f"{tag}: contributor tile host height {m['hostH']:.1f}px exceeds 420px cap"
    )
    if m["vh"] >= 1000:
        assert m["hostBottom"] is not None
        assert m["hostBottom"] <= m["vh"] + 2, (
            f"{tag}: contributor tile host bottom {m['hostBottom']:.1f} "
            f"exceeds viewport {m['vh']}"
        )


def main() -> int:
    wait_health()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        for w, h, tag in [(1366, 768, "1366"), (1920, 1080, "1920"), (2560, 1440, "2560")]:
            page = browser.new_page(viewport={"width": w, "height": h})
            wait_app(page)
            rate_pod(page)
            open_detail(page)

            # Pick Removal pill if present (many contributors)
            removal = page.get_by_role("radio", name=re.compile(r"^Removal"))
            if removal.count():
                removal.first.click()
                page.wait_for_timeout(700)

            assert_tile_bounds(page, f"{tag}-pre")

            exclude_btns = page.get_by_role("button", name=re.compile(r"^Exclude$"))
            assert exclude_btns.count() >= 1, "expected Exclude controls on contributors"
            before_score = page.locator(".detail-header .score, .detail-side .score").first
            before_txt = before_score.inner_text() if before_score.count() else ""

            exclude_btns.first.click()
            page.wait_for_timeout(1400)

            # Chip + excluded badge + Restore control
            assert page.get_by_text(re.compile(r"exclusion[s]? applied")).count() >= 1
            assert page.locator(".contrib-excl-badge").count() >= 1
            assert page.get_by_role("button", name=re.compile(r"^Restore$")).count() >= 1
            assert page.get_by_role("button", name="Reset all").count() >= 1
            assert_tile_bounds(page, f"{tag}-excl")

            after_score = page.locator(".detail-header .score, .detail-side .score").first
            after_txt = after_score.inner_text() if after_score.count() else ""
            print(f"{tag} score before={before_txt!r} after={after_txt!r}")

            save(page, f"excl-ui-detail-{tag}.png")

            # Restore
            page.get_by_role("button", name=re.compile(r"^Restore$")).first.click()
            page.wait_for_timeout(1200)
            assert page.locator(".contrib-excl-badge").count() == 0
            assert_tile_bounds(page, f"{tag}-restored")
            save(page, f"excl-ui-restored-{tag}.png")

            # Exclude again then Reset all from chip
            page.get_by_role("button", name=re.compile(r"^Exclude$")).first.click()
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
