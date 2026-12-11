"""UI verification: Add-cards art grid dialog + contributor strip regression.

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
MAX_STRIP_H = 330
MIN_BLOCK_FRAC = 0.90
MIN_ADD_TILES = 8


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
    page.locator(".deck-banner.clickable").first.click(force=True)
    page.wait_for_timeout(800)
    if page.locator("text=Category contributors").count() == 0:
        page.get_by_text("Deck detail", exact=False).first.click()
        page.wait_for_timeout(700)
    page.wait_for_selector("text=Category contributors", timeout=60000)


def open_add_dialog(page) -> None:
    add_btn = page.get_by_role("button", name=re.compile(r"Add cards", re.I))
    if add_btn.count() == 0:
        raise RuntimeError("Add cards button missing")
    add_btn.first.click()
    page.wait_for_timeout(700)
    page.wait_for_selector(".add-tile", timeout=60000)


def dialog_metrics(page) -> dict:
    return page.evaluate(
        """() => {
          const tiles = [...document.querySelectorAll('.add-tile')];
          const imgs = [...document.querySelectorAll('.add-tile img.add-thumb')];
          const multi = document.querySelector('[data-baseweb="select"], [data-testid="stMultiSelect"]');
          const dialog = document.querySelector('[role="dialog"]') || document.body;
          const ws = tiles.map(t => t.getBoundingClientRect().width);
          return {
            tiles: tiles.length,
            imgs: imgs.length,
            hasMulti: !!multi,
            minW: ws.length ? Math.min(...ws) : 0,
            maxW: ws.length ? Math.max(...ws) : 0,
            selected: document.querySelectorAll('.add-tile.selected').length,
            inCat: document.querySelectorAll('.add-tile.in-cat').length,
            dialogText: (dialog.innerText || '').slice(0, 200),
          };
        }"""
    )


def main() -> int:
    wait_health()
    fails: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        wait_app(page)
        rate_pod(page)
        open_detail(page)
        open_add_dialog(page)

        m = dialog_metrics(page)
        print("dialog", m)
        if m["tiles"] < MIN_ADD_TILES:
            fails.append(f"too few tiles {m['tiles']}")
        if m["hasMulti"]:
            fails.append("multiselect still present")
        if m["imgs"] < MIN_ADD_TILES:
            fails.append(f"too few images {m['imgs']}")
        # Toggle via the invisible overlay button for the first selectable tile.
        toggle = page.get_by_role("button", name=re.compile(r"^Toggle ", re.I)).first
        if toggle.count() == 0:
            fails.append("no toggle buttons for selectable tiles")
        else:
            toggle.click(force=True)
            page.wait_for_timeout(700)
            if page.locator(".add-tile").count() == 0:
                fails.append("dialog closed after tile click")
            else:
                m2 = dialog_metrics(page)
                print("after click", m2)
                if m2["selected"] < 1:
                    # Fallback: click tile center after CSS overlay settles
                    tile = page.locator(".add-tile:not(.in-cat)").first
                    box = tile.bounding_box() if tile.count() else None
                    if box:
                        page.mouse.click(
                            box["x"] + box["width"] / 2,
                            box["y"] + box["height"] / 2,
                        )
                        page.wait_for_timeout(700)
                        m2 = dialog_metrics(page)
                        print("after tile click", m2)
                if m2["selected"] < 1:
                    fails.append("selection did not stick")
                # Footer should reflect selection
                if page.get_by_text(re.compile(r"\d+\s+selected")).count() == 0:
                    fails.append("selected count footer missing")
        save(page, "add_cards_dialog_1920.png")

        for w, h, tag in ((1366, 768, "1366"), (1920, 1080, "1920"), (2560, 1440, "2560")):
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(350)
            # Re-open if needed
            if page.locator(".add-tile").count() == 0:
                page.keyboard.press("Escape")
                page.wait_for_timeout(300)
                open_detail(page)
                open_add_dialog(page)
            save(page, f"add_cards_dialog_{tag}.png")
            dm = dialog_metrics(page)
            print("dialog", tag, dm)
            if dm["tiles"] < MIN_ADD_TILES:
                fails.append(f"{tag} tiles {dm['tiles']}")
            if dm["hasMulti"]:
                fails.append(f"{tag} multiselect present")
            if dm["minW"] and not (90 <= dm["minW"] <= 220):
                fails.append(f"{tag} tile width {dm['minW']}")

            page.keyboard.press("Escape")
            page.wait_for_timeout(300)
            open_detail(page)
            save(page, f"add_cards_detail_{tag}.png")
            metrics = page.evaluate(
                """() => {
                  const cards = [...document.querySelectorAll('.contrib-card')];
                  if (!cards.length) return {n:0};
                  const ws = cards.map(c => c.getBoundingClientRect().width);
                  const strip = document.querySelector('[class*=\"st-key-contrib_strip_\"]');
                  const sh = strip ? strip.getBoundingClientRect().height : 0;
                  const main = document.querySelector('section.main') || document.body;
                  return {
                    n: cards.length,
                    minW: Math.min(...ws),
                    maxW: Math.max(...ws),
                    stripH: sh,
                    mainW: main.getBoundingClientRect().width,
                    vw: window.innerWidth,
                  };
                }"""
            )
            print("strip", tag, metrics)
            if metrics.get("n", 0) > 0:
                if not (MIN_CONTRIB_CARD_W <= metrics["minW"] <= MAX_CONTRIB_CARD_W):
                    fails.append(f"{tag} contrib minW {metrics['minW']}")
                if metrics["stripH"] > MAX_STRIP_H:
                    fails.append(f"{tag} strip tall {metrics['stripH']}")
            if metrics.get("vw") and metrics.get("mainW"):
                if metrics["mainW"] / metrics["vw"] < MIN_BLOCK_FRAC:
                    fails.append(f"{tag} main narrow")

        browser.close()

    if fails:
        print("FAILS", fails)
        return 1
    print("ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
