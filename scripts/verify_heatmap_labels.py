"""Verify heatmap deck header chips stay glued to names at 1366/1920/2560.

Pods: 4 decks (incl. long names) and 6 decks. Screenshots + geometry audit.
"""

from __future__ import annotations

import re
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

VIEWPORTS = ((1366, 768, "1366"), (1920, 1080, "1920"), (2560, 1440, "2560"))

FOUR_DECKS = [
    "Unshackled by Compassion",
    "Stackwarts School of Magecraft and Wizardry",
    "Kinnan, Bonder Prodigy",
    "The Menagerie",
]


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


def open_builder(page) -> None:
    if page.get_by_role("button", name="Rate pod").count():
        return
    edit = page.get_by_role("button", name=re.compile("Edit", re.I))
    if edit.count():
        edit.first.click()
        page.wait_for_timeout(700)
    page.wait_for_selector("text=Rate pod", timeout=60000)


def set_deck_count(page, n: int) -> None:
    open_builder(page)
    slider = page.get_by_role("slider", name=re.compile(r"Decks in pod", re.I))
    if not slider.count():
        slider = page.locator('[data-testid="stSlider"] [role="slider"]')
    assert slider.count(), "Decks in pod slider not found"
    thumb = slider.first
    thumb.focus()
    for _ in range(6):
        thumb.press("ArrowLeft")
        page.wait_for_timeout(40)
    for _ in range(max(0, n - 2)):
        thumb.press("ArrowRight")
        page.wait_for_timeout(40)
    page.wait_for_timeout(500)
    val = thumb.get_attribute("aria-valuenow")
    if val is not None and int(float(val)) != n:
        raise RuntimeError(f"slider stuck at {val}, wanted {n}")


def _select_sample(page, deck_idx: int, sample_name: str) -> None:
    boxes = page.locator('[data-testid="stSelectbox"]')
    assert boxes.count() > deck_idx, f"selectbox {deck_idx} missing (have {boxes.count()})"
    box = boxes.nth(deck_idx)
    box.scroll_into_view_if_needed()
    # Already selected?
    current = box.inner_text()
    if sample_name in current:
        return
    box.click()
    page.wait_for_timeout(350)
    opt = page.get_by_role("option", name=sample_name, exact=True)
    if opt.count() == 0:
        opt = page.get_by_role("option", name=re.compile("^" + re.escape(sample_name) + "$"))
    if opt.count() == 0:
        page.keyboard.press("Escape")
        raise RuntimeError(f"sample not found: {sample_name}")
    opt.first.click()
    page.wait_for_timeout(450)


def rate_pod(page, *, expect_n: int | None = None) -> None:
    open_builder(page)
    page.get_by_role("button", name="Rate pod").click()
    page.wait_for_function(
        """() => !((document.body && document.body.innerText) || '').includes('Analyzing')""",
        timeout=240000,
    )
    if expect_n is not None:
        page.wait_for_function(
            """(n) => document.querySelectorAll('.deck-banner').length >= n""",
            arg=expect_n,
            timeout=180000,
        )
    else:
        page.wait_for_selector(".deck-banner", timeout=180000)
    page.wait_for_timeout(900)


def open_compare(page) -> None:
    compare = page.get_by_role("radio", name="Compare")
    if compare.count() and compare.first.get_attribute("aria-checked") != "true":
        compare.first.click()
        page.wait_for_timeout(900)
    page.wait_for_selector("text=Category heatmap", timeout=60000)
    page.get_by_text("Category heatmap", exact=True).first.scroll_into_view_if_needed()
    page.wait_for_timeout(600)


def audit_axis(page) -> dict:
    return page.evaluate(
        """() => {
          const axis = document.querySelector('.heat-deck-axis');
          const cols = [...document.querySelectorAll('.heat-deck-col')];
          const charts = [...document.querySelectorAll('[data-testid="stEChartsChart"]')];
          const chart = charts.length > 1 ? charts[1] : charts[0];
          if (!axis || !cols.length || !chart) {
            return {ok:false, why:'missing axis/chart', n: cols.length};
          }
          const cr = chart.getBoundingClientRect();
          const gridLeft = cr.left + 138;
          const gridRight = cr.right - 18;
          const gridW = gridRight - gridLeft;
          const issues = [];
          const colGeom = cols.map((col, i) => {
            const chip = col.querySelector('.heat-deck-chip');
            const name = col.querySelector('.heat-deck-name');
            const inner = col.querySelector('.heat-deck-col-inner');
            const c = col.getBoundingClientRect();
            const ch = chip.getBoundingClientRect();
            const nm = name.getBoundingClientRect();
            const inn = inner.getBoundingClientRect();
            const gap = nm.left - ch.right;
            if (gap < -1 || gap > 14) issues.push('chip-gap col'+i+'='+gap.toFixed(1));
            // Chip must not sit inside the name text horizontally.
            if (ch.left >= nm.left - 0.5 && ch.right <= nm.right + 0.5 && nm.width > 20) {
              issues.push('chip-inside-name col'+i);
            }
            // Inner group (chip+name) should be roughly centered in the column.
            const colMid = c.left + c.width / 2;
            const innerMid = inn.left + inn.width / 2;
            if (Math.abs(colMid - innerMid) > Math.max(18, c.width * 0.22)) {
              issues.push('inner-not-centered col'+i);
            }
            return {
              i,
              name: (name.textContent || '').trim().slice(0, 48),
              colMid, innerMid, gap, w: c.width,
            };
          });
          const ws = colGeom.map(g => g.w);
          if (Math.max(...ws) - Math.min(...ws) > 10) issues.push('col-width-spread');
          const first = cols[0].getBoundingClientRect();
          const last = cols[cols.length - 1].getBoundingClientRect();
          if (Math.abs(first.left - gridLeft) > 18) {
            issues.push('axis-left-misalign d=' + (first.left - gridLeft).toFixed(1));
          }
          if (Math.abs(last.right - gridRight) > 18) {
            issues.push('axis-right-misalign d=' + (last.right - gridRight).toFixed(1));
          }
          const n = cols.length;
          for (let i = 0; i < n; i++) {
            const expected = gridLeft + (i + 0.5) * (gridW / n);
            const d = Math.abs(colGeom[i].colMid - expected);
            if (d > 24) issues.push('col-center ' + i + ' d=' + d.toFixed(1));
          }
          return {
            ok: issues.length === 0,
            issues,
            n,
            names: colGeom.map(g => g.name),
            gridLeft, gridRight, gridW,
          };
        }"""
    )


def crop_heatmap(page, name: str) -> None:
    box = page.evaluate(
        """() => {
          const axis = document.querySelector('.heat-deck-axis');
          const charts = [...document.querySelectorAll('[data-testid="stEChartsChart"]')];
          const chart = charts.length > 1 ? charts[1] : charts[0];
          const title = [...document.querySelectorAll('p, div, span')]
            .find(el => (el.textContent || '').trim() === 'Category heatmap');
          if (!axis || !chart) return null;
          const a = axis.getBoundingClientRect();
          const c = chart.getBoundingClientRect();
          const t = title ? title.getBoundingClientRect() : a;
          const left = Math.min(t.left, a.left, c.left) - 10;
          const top = Math.min(t.top, a.top) - 8;
          const right = Math.max(a.right, c.right) + 10;
          const bottom = c.bottom + 10;
          return {
            x: Math.max(0, left),
            y: Math.max(0, top),
            width: Math.min(window.innerWidth, right) - Math.max(0, left),
            height: bottom - top,
          };
        }"""
    )
    if not box or box["width"] < 40 or box["height"] < 40:
        save(page, name)
        return
    local = OUT / name
    store = STORE / name
    page.screenshot(path=str(local), clip=box)
    store.write_bytes(local.read_bytes())
    print("crop", name, local.stat().st_size)


def configure_and_rate(page, n: int, samples: list[str] | None) -> None:
    open_builder(page)
    set_deck_count(page, n)
    page.wait_for_timeout(700)
    if samples:
        for i, name in enumerate(samples):
            _select_sample(page, i, name)
    rate_pod(page, expect_n=n)
    open_compare(page)


def main() -> int:
    wait_health()
    fails: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        wait_app(page)

        configure_and_rate(page, 4, FOUR_DECKS)
        body = page.locator("body").inner_text()
        for need in ("Unshackled", "Stackwarts"):
            if need.lower() not in body.lower():
                fails.append(f"4deck missing name fragment {need}")

        for w, h, tag in VIEWPORTS:
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(450)
            open_compare(page)
            audit = audit_axis(page)
            print("audit4", tag, audit)
            if not audit.get("ok"):
                fails.append(f"4deck/{tag}: {audit.get('issues') or audit.get('why')}")
            if audit.get("n") != 4:
                fails.append(f"4deck/{tag}: expected 4 cols got {audit.get('n')}")
            save(page, f"heatmap-labels-4deck-{tag}.png")
            crop_heatmap(page, f"heatmap-labels-4deck-crop-{tag}.png")

        open_builder(page)
        set_deck_count(page, 6)
        page.wait_for_timeout(700)
        rate_pod(page, expect_n=6)
        open_compare(page)

        for w, h, tag in VIEWPORTS:
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(450)
            open_compare(page)
            audit = audit_axis(page)
            print("audit6", tag, audit)
            if not audit.get("ok"):
                fails.append(f"6deck/{tag}: {audit.get('issues') or audit.get('why')}")
            if audit.get("n") != 6:
                fails.append(f"6deck/{tag}: expected 6 cols got {audit.get('n')}")
            save(page, f"heatmap-labels-6deck-{tag}.png")
            crop_heatmap(page, f"heatmap-labels-6deck-crop-{tag}.png")

        browser.close()

    if fails:
        print("FAILS", fails)
        return 1
    print("ok heatmap labels")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
