"""UI verification: contributor strip + Deck detail layout regression guards.

Requires Streamlit on BASE (default http://127.0.0.1:8502).
Screenshots at 1366 / 1920 / 2560.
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

MIN_CONTRIB_CARD_W = 145
MAX_CONTRIB_CARD_W = 175
MIN_CONTRIB_IMG_H = 190
MAX_CONTRIB_IMG_H = 250
MAX_STRIP_H = 330
MIN_BARS_W = 360
MIN_BARS_H = 220
# No global max-width: at 1920/2560 the main container must use near-full viewport.
MIN_BLOCK_FRAC = 0.90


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


def measure_layout(page) -> dict:
    return page.evaluate(
        """() => {
          const vw = window.innerWidth;
          const vh = window.innerHeight;
          const block = document.querySelector('div.block-container');
          const blockBox = block ? block.getBoundingClientRect() : null;
          const blockStyle = block ? getComputedStyle(block) : null;
          const header = document.querySelector('.detail-header');
          const headerBox = header ? header.getBoundingClientRect() : null;
          const barsHost = document.querySelector('[class*="st-key-detail_bars_"]')
            || document.querySelector('[data-testid="stEChartsChart"]');
          const barsChart = document.querySelector(
            '[class*="st-key-detail_bars_"] [data-testid="stEChartsChart"]'
          ) || document.querySelector('[data-testid="stEChartsChart"]');
          const barsBox = barsChart ? barsChart.getBoundingClientRect() : null;
          const imgs = [...document.querySelectorAll('img.contrib-thumb')];
          const wraps = [...document.querySelectorAll('.contrib-card .thumb-wrap')];
          const cards = [...document.querySelectorAll('.contrib-card')];
          // Prefer wrap height (img may overscan absolutely for corner crop).
          const heights = (wraps.length ? wraps : imgs).map(
            i => i.getBoundingClientRect().height
          );
          const widths = cards.map(c => c.getBoundingClientRect().width);
          const tops = cards.map(c => c.getBoundingClientRect().top);
          const bottoms = cards.map(c => c.getBoundingClientRect().bottom);
          const sample = imgs[0];
          const sampleSrc = sample ? sample.getAttribute('src') : null;
          const sampleCurrent = sample ? (sample.currentSrc || sample.src) : null;
          const sampleSrcset = sample ? sample.getAttribute('srcset') : null;
          const sampleNatW = sample ? sample.naturalWidth : 0;
          const fracW = widths.length ? widths.filter(w => Math.abs(w - Math.round(w)) > 0.05).length : 0;
          let strip = null;
          const seed = document.querySelector('.contrib-tile, .contrib-card');
          let node = seed;
          while (node && node !== document.body) {
            const s = getComputedStyle(node);
            if ((s.overflowX === 'auto' || s.overflowX === 'scroll') && node.scrollWidth > node.clientWidth + 4) {
              strip = node;
              break;
            }
            if (s.display.includes('flex') && s.flexWrap === 'nowrap' && node.children.length >= 2) {
              strip = node;
            }
            node = node.parentElement;
          }
          if (!strip) {
            strip = document.querySelector(
              '[class*="st-key-contrib_strip_"] [data-testid="stHorizontalBlock"]'
            );
          }
          const stripBox = strip ? strip.getBoundingClientRect() : null;
          const stripStyle = strip ? getComputedStyle(strip) : null;
          let overlap = false;
          if (headerBox && barsBox) {
            overlap = !(
              headerBox.right <= barsBox.left + 1
              || headerBox.left >= barsBox.right - 1
              || headerBox.bottom <= barsBox.top + 1
              || headerBox.top >= barsBox.bottom - 1
            );
          }
          return {
            vw, vh,
            blockW: blockBox ? blockBox.width : null,
            blockMaxW: blockStyle ? blockStyle.maxWidth : null,
            headerBox: headerBox && {
              top: headerBox.top, bottom: headerBox.bottom,
              left: headerBox.left, right: headerBox.right,
              w: headerBox.width, h: headerBox.height,
            },
            barsW: barsBox ? barsBox.width : null,
            barsH: barsBox ? barsBox.height : null,
            overlapHeaderBars: overlap,
            nImgs: imgs.length,
            nCards: cards.length,
            maxImgH: heights.length ? Math.max(...heights) : 0,
            minImgH: heights.length ? Math.min(...heights) : 0,
            maxCardW: widths.length ? Math.max(...widths) : 0,
            minCardW: widths.length ? Math.min(...widths) : 0,
            topSpread: tops.length ? (Math.max(...tops) - Math.min(...tops)) : 0,
            stripH: stripBox ? stripBox.height : null,
            stripOverflowX: stripStyle ? stripStyle.overflowX : null,
            stripBottom: stripBox ? stripBox.bottom : null,
            sampleSrc,
            sampleCurrent,
            sampleSrcset,
            sampleNatW,
            fractionalWidths: fracW,
          };
        }"""
    )


def assert_no_global_max_width(page, tag: str) -> None:
    m = measure_layout(page)
    print(f"{tag} layout: blockW={m['blockW']} maxW={m['blockMaxW']} vw={m['vw']}")
    assert m["blockW"] is not None
    # Must not be capped near 1480 on wide viewports.
    if m["vw"] >= 1920:
        assert m["blockW"] >= m["vw"] * MIN_BLOCK_FRAC, (
            f"{tag}: block-container width {m['blockW']:.0f} is capped "
            f"(expected >= {m['vw'] * MIN_BLOCK_FRAC:.0f} on vw={m['vw']})"
        )
        max_w = (m["blockMaxW"] or "").strip()
        assert max_w in ("none", "", "100%") or max_w.endswith("px") and float(
            max_w.replace("px", "")
        ) >= m["vw"] * MIN_BLOCK_FRAC, (
            f"{tag}: unexpected block max-width {m['blockMaxW']!r}"
        )


def assert_bars_readable(page, tag: str) -> None:
    m = measure_layout(page)
    print(
        f"{tag} bars: w={m['barsW']} h={m['barsH']} "
        f"overlap={m['overlapHeaderBars']} header={m['headerBox']}"
    )
    assert m["barsW"] is not None and m["barsW"] >= MIN_BARS_W, (
        f"{tag}: bars width {m['barsW']} < {MIN_BARS_W}"
    )
    assert m["barsH"] is not None and m["barsH"] >= MIN_BARS_H, (
        f"{tag}: bars height {m['barsH']} < {MIN_BARS_H}"
    )
    assert m["overlapHeaderBars"] is False, (
        f"{tag}: category bars overlap detail header"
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
    m = measure_layout(page)
    print(f"{tag} strip: {m}")
    assert m["nImgs"] >= 1, f"{tag}: expected contributor images"
    assert m["minCardW"] >= MIN_CONTRIB_CARD_W
    assert m["maxCardW"] <= MAX_CONTRIB_CARD_W
    assert m["minImgH"] >= MIN_CONTRIB_IMG_H
    assert m["maxImgH"] <= MAX_CONTRIB_IMG_H
    assert m["topSpread"] <= 8, f"{tag}: not single-row (spread {m['topSpread']})"
    assert m["stripH"] is not None and m["stripH"] <= MAX_STRIP_H
    assert m["stripOverflowX"] in ("auto", "scroll")
    assert m["stripBottom"] is not None and m["stripBottom"] <= m["vh"] + 2
    # Image quality: small@1x / normal@2x (cap ~2× downscale; never large@150).
    assert m["sampleSrcset"] and "/small/" in m["sampleSrcset"] and "1x" in m["sampleSrcset"], (
        f"{tag}: expected small@1x srcset, got {m['sampleSrcset']!r}"
    )
    assert m["sampleSrcset"] and "/normal/" in m["sampleSrcset"] and "2x" in m["sampleSrcset"], (
        f"{tag}: expected normal@2x srcset, got {m['sampleSrcset']!r}"
    )
    assert "/large/" not in (m["sampleSrcset"] or ""), (
        f"{tag}: large must not be in tile srcset (over-downscale), got {m['sampleSrcset']!r}"
    )
    current = m.get("sampleCurrent") or m.get("sampleSrc") or ""
    assert "/small/" in current or "/normal/" in current, (
        f"{tag}: unexpected currentSrc {current!r}"
    )
    # small≈146 (or density-adjusted); normal≈488 (or ~244 @2x density).
    assert m["sampleNatW"] >= 120, (
        f"{tag}: naturalWidth {m['sampleNatW']} too small"
    )
    assert m["fractionalWidths"] == 0, (
        f"{tag}: {m['fractionalWidths']} tiles have fractional CSS widths"
    )


def main() -> int:
    wait_health()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        for w, h, tag in [
            (1366, 768, "1366"),
            (1920, 1080, "1920"),
            (2560, 1440, "2560"),
        ]:
            page = browser.new_page(viewport={"width": w, "height": h})
            wait_app(page)
            rate_pod(page)
            assert_no_global_max_width(page, f"{tag}-compare")
            save(page, f"layout-full-{tag}.png")

            open_detail(page)
            assert_no_global_max_width(page, f"{tag}-detail")
            assert_bars_readable(page, f"{tag}-bars")
            save(page, f"detail-after-{tag}.png")

            removal = page.get_by_role("radio", name=re.compile(r"^Removal"))
            if removal.count():
                removal.first.click()
                page.wait_for_timeout(700)

            assert_strip_bounds(page, f"{tag}-pre")

            exclude_btns = page.get_by_role("button", name=re.compile(r"^Exclude$"))
            assert exclude_btns.count() >= 1
            exclude_btns.first.click()
            page.wait_for_timeout(1400)
            assert page.locator(".contrib-excl-badge").count() >= 1
            assert_strip_bounds(page, f"{tag}-excl")
            assert_bars_readable(page, f"{tag}-bars-excl")
            save(page, f"excl-ui-detail-{tag}.png")
            save(page, f"contrib-strip-{tag}.png")

            page.get_by_role("button", name=re.compile(r"^Restore$")).first.click()
            page.wait_for_timeout(1200)
            assert page.locator(".contrib-excl-badge").count() == 0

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
