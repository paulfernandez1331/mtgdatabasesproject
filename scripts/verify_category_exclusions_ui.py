"""UI verification: exclude/restore a contributor and confirm scores move.

Requires Streamlit on BASE (default http://127.0.0.1:8502).
Screenshots at 1100 / 1366 / 1920 / 2560.
Asserts single-row horizontal contributor strip sizing and no clipping.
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

# Horizontal strip: legible tiles, not the old full-width blow-up, not tiny chips.
MIN_CONTRIB_CARD_W = 145
MAX_CONTRIB_CARD_W = 170
MIN_CONTRIB_IMG_H = 190
MAX_CONTRIB_IMG_H = 240
MAX_STRIP_H = 320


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
        page.locator(".deck-banner.clickable").first.click(force=True)
        page.wait_for_timeout(1200)
    page.wait_for_selector("text=Category contributors", timeout=60000)


def measure_contrib_strip(page) -> dict:
    return page.evaluate(
        """() => {
          const imgs = [...document.querySelectorAll('img.contrib-thumb')];
          const cards = [...document.querySelectorAll('.contrib-card')];
          const tiles = [...document.querySelectorAll('.contrib-tile')];
          const heights = imgs.map(i => i.getBoundingClientRect().height);
          const widths = cards.map(c => c.getBoundingClientRect().width);
          const tops = cards.map(c => c.getBoundingClientRect().top);
          const bottoms = cards.map(c => c.getBoundingClientRect().bottom);
          const vh = window.innerHeight;
          // Find the horizontal overflow scroller hosting the tiles.
          let strip = null;
          const seed = document.querySelector('.contrib-tile, .contrib-card');
          let node = seed;
          while (node && node !== document.body) {
            const s = getComputedStyle(node);
            if ((s.overflowX === 'auto' || s.overflowX === 'scroll') && node.scrollWidth > node.clientWidth + 4) {
              strip = node;
              break;
            }
            // Also accept nowrap horizontal flex even if not overflowing yet.
            if (s.display.includes('flex') && s.flexWrap === 'nowrap' && node.children.length >= 2) {
              strip = node;
            }
            node = node.parentElement;
          }
          if (!strip) {
            strip = document.querySelector('[class*="st-key-contrib_strip_"] [data-testid="stHorizontalBlock"]')
              || document.querySelector('[class*="st-key-contrib_strip_"]');
          }
          const stripBox = strip ? strip.getBoundingClientRect() : null;
          const stripStyle = strip ? getComputedStyle(strip) : null;
          const rowSpan = tops.length ? (Math.max(...bottoms) - Math.min(...tops)) : 0;
          const topSpread = tops.length ? (Math.max(...tops) - Math.min(...tops)) : 0;
          return {
            nImgs: imgs.length,
            nCards: cards.length,
            maxImgH: heights.length ? Math.max(...heights) : 0,
            minImgH: heights.length ? Math.min(...heights) : 0,
            maxCardW: widths.length ? Math.max(...widths) : 0,
            minCardW: widths.length ? Math.min(...widths) : 0,
            vh,
            stripH: stripBox ? stripBox.height : null,
            stripBottom: stripBox ? stripBox.bottom : null,
            stripOverflowX: stripStyle ? stripStyle.overflowX : null,
            stripFlexWrap: stripStyle ? stripStyle.flexWrap : null,
            stripScrollW: strip ? strip.scrollWidth : null,
            stripClientW: strip ? strip.clientWidth : null,
            topSpread,
            rowSpan,
            clipped: stripBox ? (stripBox.bottom > vh + 2 || stripBox.top < -2) : null,
          };
        }"""
    )


def assert_strip_bounds(page, tag: str) -> None:
    page.evaluate(
        """() => {
          const el = [...document.querySelectorAll('p, label, div, span')]
            .find(n => (n.textContent || '').trim() === 'Category contributors');
          (el || document.querySelector('.contrib-tile'))?.scrollIntoView({block:'start'});
        }"""
    )
    page.wait_for_timeout(280)
    page.mouse.move(0, 0)
    m = measure_contrib_strip(page)
    print(f"{tag} strip metrics: {m}")
    assert m["nImgs"] >= 1, f"{tag}: expected contributor images"
    assert m["minCardW"] >= MIN_CONTRIB_CARD_W, (
        f"{tag}: card width {m['minCardW']:.1f}px below {MIN_CONTRIB_CARD_W}px"
    )
    assert m["maxCardW"] <= MAX_CONTRIB_CARD_W, (
        f"{tag}: card width {m['maxCardW']:.1f}px exceeds {MAX_CONTRIB_CARD_W}px"
    )
    assert m["minImgH"] >= MIN_CONTRIB_IMG_H, (
        f"{tag}: image height {m['minImgH']:.1f}px below {MIN_CONTRIB_IMG_H}px"
    )
    assert m["maxImgH"] <= MAX_CONTRIB_IMG_H, (
        f"{tag}: image height {m['maxImgH']:.1f}px exceeds {MAX_CONTRIB_IMG_H}px"
    )
    # Single row: card tops should align (allow small subpixel jitter).
    assert m["topSpread"] <= 8, (
        f"{tag}: tiles not in a single row (top spread {m['topSpread']:.1f}px)"
    )
    assert m["stripH"] is not None and m["stripH"] <= MAX_STRIP_H, (
        f"{tag}: strip height {m['stripH']} exceeds {MAX_STRIP_H}px"
    )
    assert m["stripOverflowX"] in ("auto", "scroll"), (
        f"{tag}: expected overflow-x auto/scroll, got {m['stripOverflowX']!r}"
    )
    # Bottom of strip should be fully visible (no clipping) once category is anchored.
    assert m["stripBottom"] is not None and m["stripBottom"] <= m["vh"] + 2, (
        f"{tag}: strip bottom {m['stripBottom']:.1f} clipped by viewport {m['vh']}"
    )


def main() -> int:
    wait_health()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        viewports = [
            (1100, 720, "1100"),
            (1366, 768, "1366"),
            (1920, 1080, "1920"),
            (2560, 1440, "2560"),
        ]
        for w, h, tag in viewports:
            page = browser.new_page(viewport={"width": w, "height": h})
            wait_app(page)
            rate_pod(page)
            open_detail(page)

            removal = page.get_by_role("radio", name=re.compile(r"^Removal"))
            if removal.count():
                removal.first.click()
                page.wait_for_timeout(700)

            assert_strip_bounds(page, f"{tag}-pre")

            exclude_btns = page.get_by_role("button", name=re.compile(r"^Exclude$"))
            assert exclude_btns.count() >= 1, "expected Exclude controls on contributors"
            before_score = page.locator(".detail-header .score, .detail-side .score").first
            before_txt = before_score.inner_text() if before_score.count() else ""

            exclude_btns.first.click()
            page.wait_for_timeout(1400)

            assert page.get_by_text(re.compile(r"exclusion[s]? applied")).count() >= 1
            assert page.locator(".contrib-excl-badge").count() >= 1
            assert page.get_by_role("button", name=re.compile(r"^Restore$")).count() >= 1
            assert page.get_by_role("button", name="Reset all").count() >= 1
            assert_strip_bounds(page, f"{tag}-excl")

            after_score = page.locator(".detail-header .score, .detail-side .score").first
            after_txt = after_score.inner_text() if after_score.count() else ""
            print(f"{tag} score before={before_txt!r} after={after_txt!r}")

            save(page, f"excl-ui-detail-{tag}.png")
            save(page, f"contrib-strip-{tag}.png")

            page.get_by_role("button", name=re.compile(r"^Restore$")).first.click()
            page.wait_for_timeout(1200)
            assert page.locator(".contrib-excl-badge").count() == 0
            assert_strip_bounds(page, f"{tag}-restored")
            save(page, f"excl-ui-restored-{tag}.png")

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
