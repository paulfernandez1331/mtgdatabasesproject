"""Coordinate-click verification: leaderboard commander art opens Deck detail.

Reproduces the real-user failure mode (mouse clicks on art pixels), not
Playwright role-clicks on the invisible overlay button.

Requires a running app at BASE (default http://127.0.0.1:8502).

Usage:
  .venv/Scripts/python.exe scripts/verify_banner_art_clicks.py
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
OUT.mkdir(parents=True, exist_ok=True)
STORE = Path(
    r"C:\Users\paulf\AppData\Local\Cursor\AgentStores\cursor_agent_stores"
    r"\bc-6ea867b7-424f-4370-a2f8-8ba2cb3cf008\files\media\redesign"
)
STORE.mkdir(parents=True, exist_ok=True)

VIEWPORTS = [(1366, 768, "1366"), (1920, 1080, "1920"), (2560, 1440, "2560")]
DECK_COUNTS = (2, 3, 4, 5, 6)


def wait_health(timeout: float = 90) -> None:
    end = time.time() + timeout
    while time.time() < end:
        try:
            if urllib.request.urlopen(f"{BASE}/_stcore/health", timeout=2).read() == b"ok":
                return
        except Exception:
            time.sleep(0.4)
    raise RuntimeError(f"Streamlit health check failed at {BASE}")


def save(page, name: str) -> None:
    local = OUT / name
    store = STORE / name
    page.screenshot(path=str(local), full_page=False)
    store.write_bytes(local.read_bytes())
    print("shot", name, local.stat().st_size)


def page_crashed(page) -> bool:
    body = page.locator("body").inner_text()
    return any(
        s in body
        for s in (
            "StreamlitWidgetAlreadyInstantiatedError",
            "App failed to render",
            "Exception:",
            "Traceback",
        )
    )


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
        # Streamlit sometimes exposes the thumb without the label role text.
        slider = page.locator('[data-testid="stSlider"] [role="slider"]')
    assert slider.count(), "Decks in pod slider not found"
    thumb = slider.first
    thumb.focus()
    # Normalize to 2, then step up to n (slider range is 2–6).
    for _ in range(6):
        thumb.press("ArrowLeft")
        page.wait_for_timeout(40)
    for _ in range(max(0, n - 2)):
        thumb.press("ArrowRight")
        page.wait_for_timeout(40)
    page.wait_for_timeout(400)
    val = thumb.get_attribute("aria-valuenow")
    if val is not None and int(float(val)) != n:
        raise RuntimeError(f"slider stuck at {val}, wanted {n}")


def rate_pod(page, *, expect_n: int | None = None) -> None:
    open_builder(page)
    page.get_by_role("button", name="Rate pod").click()
    # Wait until analyzing finishes — do not accept stale banners from the prior run.
    page.wait_for_function(
        """() => !((document.body && document.body.innerText) || '').includes('Analyzing')""",
        timeout=180000,
    )
    if expect_n is not None:
        page.wait_for_function(
            """(n) => document.querySelectorAll('.deck-banner.clickable').length === n""",
            arg=expect_n,
            timeout=180000,
        )
    else:
        page.wait_for_selector(".deck-banner.clickable", timeout=180000)
    page.wait_for_timeout(800)


def detail_tab(page):
    """Deck detail tab — label includes deck name (e.g. 'Deck detail: Quick Draw')."""
    return page.get_by_role("radio", name=re.compile(r"^Deck detail"))


def open_compare(page) -> None:
    compare = page.get_by_role("radio", name="Compare")
    detail = detail_tab(page)
    if compare.count() and compare.first.get_attribute("aria-checked") != "true":
        compare.first.click()
        page.wait_for_timeout(900)
    elif detail.count() and detail.first.get_attribute("aria-checked") == "true":
        compare.first.click()
        page.wait_for_timeout(900)


def assert_detail(page) -> None:
    detail = detail_tab(page)
    assert detail.count(), "Deck detail radio missing"
    assert detail.first.get_attribute("aria-checked") == "true", "not on Deck detail"
    label = (detail.first.get_attribute("aria-label") or detail.first.inner_text() or "").strip()
    assert re.search(r"^Deck detail:", label) or "Deck detail" in label, label
    assert page.locator(".detail-header").count() >= 1, "detail header missing"
    assert page.locator(".deck-banner-pill").count() >= 1, "Viewing pill missing on active deck"
    assert not page_crashed(page), "page crashed after art click"


def assert_no_details_buttons(page) -> None:
    details = page.get_by_role("button", name=re.compile(r"^(Details|Selected)$"))
    assert details.count() == 0, f"legacy Details/Selected buttons still present: {details.count()}"


def button_box_ok(page, idx: int) -> dict:
    return page.evaluate(
        """(i) => {
          const ov = document.querySelectorAll('[class*="st-key-banner_select_"]')[i];
          const banner = document.querySelectorAll('.deck-banner.clickable')[i];
          if (!ov || !banner) return {ok:false, reason:'missing'};
          const btn = ov.querySelector('button');
          if (!btn) return {ok:false, reason:'no button'};
          const or = ov.getBoundingClientRect();
          const br = btn.getBoundingClientRect();
          const ban = banner.getBoundingClientRect();
          const hRatio = br.height / Math.max(ban.height, 1);
          const wRatio = br.width / Math.max(ban.width, 1);
          return {
            ok: hRatio >= 0.9 && wRatio >= 0.9,
            hRatio, wRatio,
            btnH: br.height, banH: ban.height,
            btnW: br.width, banW: ban.width,
            overlayH: or.height,
          };
        }""",
        idx,
    )


def art_points(box: dict) -> list[tuple[str, float, float]]:
    x, y, w, h = box["x"], box["y"], box["width"], box["height"]
    return [
        ("center", x + w / 2, y + h / 2),
        ("top-left", x + 14, y + 14),
        ("top-right", x + w - 14, y + 14),
        ("bot-left", x + 14, y + h - 14),
        ("bot-right", x + w - 14, y + h - 14),
    ]


def click_art_point(page, x: float, y: float, *, hover_first: bool = True) -> None:
    if hover_first:
        page.mouse.move(x, y)
        page.wait_for_timeout(280)  # engage hover-zoom before click
    page.mouse.click(x, y)
    page.wait_for_timeout(1100)


def click_banner_art(page, idx: int, point: str = "center") -> None:
    banners = page.locator(".deck-banner.clickable")
    assert banners.count() > idx, f"banner {idx} missing (have {banners.count()})"
    box = banners.nth(idx).bounding_box()
    assert box, f"no box for banner {idx}"
    pts = {name: (px, py) for name, px, py in art_points(box)}
    assert point in pts, point
    px, py = pts[point]
    # Confirm hit target is the real <button>, not art or empty wrapper.
    hit = page.evaluate(
        """([x, y]) => {
          const el = document.elementFromPoint(x, y);
          if (!el) return {tag:null};
          const btn = el.closest('button');
          return {
            tag: el.tagName,
            isButton: !!(btn && btn.closest('[class*="st-key-banner_select_"]')),
            btnH: btn ? btn.getBoundingClientRect().height : 0,
          };
        }""",
        [px, py],
    )
    assert hit.get("isButton"), f"art {point} on banner {idx} not on overlay button: {hit}"
    click_art_point(page, px, py, hover_first=True)


def run_deck_count(page, n: int, *, shot_tag: str | None = None) -> None:
    print(f"\n=== deck_count={n} ===")
    # Fresh load avoids Streamlit widget-state drift across deck-count changes.
    wait_app(page)
    set_deck_count(page, n)
    rate_pod(page, expect_n=n)
    banners = page.locator(".deck-banner.clickable")
    assert banners.count() == n, (
        f"expected {n} banners, got {banners.count()}; "
        f"snippet={page.locator('body').inner_text()[:400]!r}"
    )

    for i in range(n):
        info = button_box_ok(page, i)
        print(f"  button_box[{i}]", info)
        assert info.get("ok"), f"button does not fill banner art for seat {i}: {info}"

    assert_no_details_buttons(page)
    # Rank-1 is selected by default (accent), even before any click.
    assert page.locator(".deck-banner.clickable.selected").count() >= 1, "default selected banner missing"

    # From Compare: center click every rank card
    open_compare(page)
    for i in range(n):
        open_compare(page)
        page.wait_for_timeout(350)
        click_banner_art(page, i, "center")
        assert_detail(page)
        print(f"  compare→center deck {i} OK")

    # From Deck detail: switch via another card's art (if n>=2)
    if n >= 2:
        open_compare(page)
        click_banner_art(page, 0, "center")
        assert_detail(page)
        # Still on detail workspace; click another banner's art
        click_banner_art(page, 1, "center")
        assert_detail(page)
        print("  detail→art switch OK")

    # Corner hits on first card (hover-zoom active)
    open_compare(page)
    for point in ("top-left", "top-right", "bot-left", "bot-right", "center"):
        open_compare(page)
        page.wait_for_timeout(250)
        click_banner_art(page, 0, point)
        assert_detail(page)
        print(f"  corner/point {point} OK")

    if shot_tag:
        open_compare(page)
        box = page.locator(".deck-banner.clickable").first.bounding_box()
        if box:
            page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            page.wait_for_timeout(350)
        save(page, f"banner-art-click-{shot_tag}.png")


def main() -> int:
    wait_health()
    failures = 0
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        # Full matrix on 1920; other viewports smoke-test 4 decks.
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        wait_app(page)
        try:
            for n in DECK_COUNTS:
                run_deck_count(page, n, shot_tag=f"{n}decks-1920" if n in (2, 4, 6) else None)
        except Exception as exc:
            print("FAIL 1920 matrix:", exc)
            save(page, "banner-art-click-FAIL-1920.png")
            failures += 1
        page.close()

        for w, h, tag in VIEWPORTS:
            page = browser.new_page(viewport={"width": w, "height": h})
            wait_app(page)
            try:
                set_deck_count(page, 4)
                rate_pod(page, expect_n=4)
                assert_no_details_buttons(page)
                for i in range(4):
                    info = button_box_ok(page, i)
                    assert info.get("ok"), info
                open_compare(page)
                # Hover affordance + hint
                box = page.locator(".deck-banner.clickable").nth(1).bounding_box()
                page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                page.wait_for_timeout(350)
                save(page, f"workspace-tabs-hover-{tag}.png")
                click_banner_art(page, 1, "center")
                assert_detail(page)
                save(page, f"workspace-tabs-detail-{tag}.png")
                # Tab switch back to Compare without Details buttons
                open_compare(page)
                page.wait_for_timeout(400)
                assert page.get_by_role("radio", name="Compare").first.get_attribute(
                    "aria-checked"
                ) == "true"
                save(page, f"workspace-tabs-compare-{tag}.png")
                print(f"viewport {tag} OK")
            except Exception as exc:
                print(f"FAIL viewport {tag}:", exc)
                save(page, f"workspace-tabs-FAIL-{tag}.png")
                failures += 1
            page.close()

        browser.close()

    if failures:
        print(f"DONE with {failures} failure(s)")
        return 1
    print("DONE all art-coordinate clicks + workspace tabs passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
