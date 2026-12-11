"""UI verification: Add-cards art grid click-matrix + contributor strip Add tile.

Requires Streamlit on BASE (default http://127.0.0.1:8502).
Screenshots at 1366 / 1920 / 2560.
Click-matrix: assert each sampled tile click toggles that tile's own card.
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
MAX_STRIP_H = 360
MIN_BLOCK_FRAC = 0.90
MIN_ADD_TILES = 8
CLICK_MATRIX_RUNS = 3
VIEWPORTS = ((1366, 768, "1366"), (1920, 1080, "1920"), (2560, 1440, "2560"))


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
    # Strip end-cap is a real st.button styled as a contributor tile.
    page.evaluate(
        """() => {
          const strip = document.querySelector(
            '[class*="st-key-contrib_strip_"] [data-testid="stHorizontalBlock"]'
          ) || document.querySelector('[class*="st-key-contrib_strip_"]');
          if (strip) strip.scrollLeft = strip.scrollWidth;
        }"""
    )
    page.wait_for_timeout(250)
    add_btn = page.locator('[class*="st-key-add_strip_"] button').first
    if page.locator('[class*="st-key-add_strip_"] button').count() == 0:
        add_btn = page.get_by_role("button", name=re.compile(r"Add cards", re.I))
    if add_btn.count() == 0:
        raise RuntimeError("Add cards trigger missing")
    add_btn.scroll_into_view_if_needed()
    page.wait_for_timeout(200)
    add_btn.click(force=True)
    page.wait_for_timeout(900)
    page.wait_for_selector(".add-tile", timeout=60000)


def dialog_metrics(page) -> dict:
    return page.evaluate(
        """() => {
          const tiles = [...document.querySelectorAll('.add-tile')];
          const imgs = [...document.querySelectorAll('.add-tile img.add-thumb')];
          const multi = document.querySelector('[data-baseweb="select"], [data-testid="stMultiSelect"]');
          const dialog = document.querySelector('[role="dialog"]') || document.body;
          const ws = tiles.map(t => t.getBoundingClientRect().width);
          const hs = tiles.map(t => t.getBoundingClientRect().height);
          return {
            tiles: tiles.length,
            imgs: imgs.length,
            hasMulti: !!multi,
            minW: ws.length ? Math.min(...ws) : 0,
            maxW: ws.length ? Math.max(...ws) : 0,
            minH: hs.length ? Math.min(...hs) : 0,
            maxH: hs.length ? Math.max(...hs) : 0,
            selected: document.querySelectorAll('.add-tile.selected').length,
            inCat: document.querySelectorAll('.add-tile.in-cat').length,
            dialogText: (dialog.innerText || '').slice(0, 200),
          };
        }"""
    )


def selectable_tiles(page) -> list[dict]:
    """Return selectable add-tiles with geometry + oid (skip in-category)."""
    return page.evaluate(
        """() => {
          const tiles = [...document.querySelectorAll('.add-tile:not(.in-cat)')];
          return tiles.map((t, i) => {
            const r = t.getBoundingClientRect();
            return {
              i,
              oid: t.getAttribute('data-oid') || '',
              name: t.getAttribute('data-name') || (t.querySelector('.name-cap')||{}).textContent || '',
              selected: t.classList.contains('selected'),
              x: r.x, y: r.y, w: r.width, h: r.height,
              cx: r.x + r.width / 2,
              cy: r.y + r.height / 2,
            };
          }).filter(t => t.oid && t.w > 20 && t.h > 20);
        }"""
    )


def selected_oids(page) -> set[str]:
    return set(
        page.evaluate(
            """() => [...document.querySelectorAll('.add-tile.selected')]
                 .map(t => t.getAttribute('data-oid') || '')
                 .filter(Boolean)"""
        )
    )


def sample_indices(n: int) -> list[int]:
    """First row, last row, and a mid sample — unique, in-bounds."""
    if n <= 0:
        return []
    cols = 6
    picks = set()
    # First row
    for i in range(min(cols, n)):
        picks.add(i)
    # Last row
    last_start = max(0, ((n - 1) // cols) * cols)
    for i in range(last_start, n):
        picks.add(i)
    # Mid
    picks.add(n // 2)
    picks.add(min(n - 1, cols + 1))
    return sorted(picks)


def _scroll_add_grid(page, top: float) -> None:
    page.evaluate(
        """(top) => {
          const roots = [
            ...document.querySelectorAll('[class*="st-key-add_cards_scroll"]'),
            ...document.querySelectorAll('[data-testid="stVerticalBlockBorderWrapper"]'),
          ];
          for (const root of roots) {
            const el = root.querySelector('[data-testid="stVerticalBlock"]') || root;
            if (el && el.scrollHeight > el.clientHeight + 20) {
              el.scrollTop = Math.max(0, top);
              return true;
            }
          }
          return false;
        }""",
        top,
    )


def tile_by_oid(page, oid: str) -> dict | None:
    tiles = selectable_tiles(page)
    for t in tiles:
        if t["oid"] == oid:
            return t
    return None


def ensure_tile_visible(page, oid: str) -> dict | None:
    """Scroll the add-grid so the tile's center is in the scrollport; return fresh geometry."""
    for _ in range(8):
        t = tile_by_oid(page, oid)
        if not t:
            return None
        vis = page.evaluate(
            """(oid) => {
              const tile = document.querySelector('.add-tile[data-oid=\"' + oid + '\"]');
              if (!tile) return {ok:false};
              const r = tile.getBoundingClientRect();
              let scrollParent = tile.parentElement;
              while (scrollParent && scrollParent !== document.body) {
                const st = getComputedStyle(scrollParent);
                if ((st.overflowY === 'auto' || st.overflowY === 'scroll')
                    && scrollParent.scrollHeight > scrollParent.clientHeight + 20) {
                  break;
                }
                scrollParent = scrollParent.parentElement;
              }
              if (!scrollParent || scrollParent === document.body) {
                return {ok: r.height > 20, cx: r.x + r.width/2, cy: r.y + r.height/2,
                        need: 0, scrollTop: 0};
              }
              const pr = scrollParent.getBoundingClientRect();
              const pad = 24;
              const fully = r.top >= pr.top + pad && r.bottom <= pr.bottom - pad;
              if (fully) {
                return {ok:true, cx: r.x + r.width/2, cy: r.y + r.height/2,
                        need: 0, scrollTop: scrollParent.scrollTop};
              }
              const delta = (r.top + r.height/2) - (pr.top + pr.height/2);
              const next = Math.max(0, scrollParent.scrollTop + delta);
              scrollParent.scrollTop = next;
              return {ok:false, need: next, scrollTop: scrollParent.scrollTop};
            }""",
            oid,
        )
        if vis.get("ok"):
            t = tile_by_oid(page, oid)
            if t:
                t["cx"] = vis.get("cx", t["cx"])
                t["cy"] = vis.get("cy", t["cy"])
            return t
        page.wait_for_timeout(80)
    return tile_by_oid(page, oid)


def click_tile_center(page, tile: dict) -> None:
    page.mouse.click(tile["cx"], tile["cy"])


def wait_selection_change(page, before: set[str], timeout_ms: float = 4000) -> set[str]:
    end = time.time() + timeout_ms / 1000
    while time.time() < end:
        # Dialog dismissed?
        if page.locator(".add-tile").count() == 0:
            return set()
        after = selected_oids(page)
        if after != before:
            return after
        page.wait_for_timeout(120)
    return selected_oids(page)


def assert_click_toggles_self(page, tile: dict, fails: list[str], tag: str) -> None:
    oid = tile["oid"]
    fresh = ensure_tile_visible(page, oid)
    if not fresh:
        fails.append(f"{tag} tile missing oid={oid[:8]}")
        return
    # Hit-test: element at center must belong to this tile's cell / toggle.
    hit = page.evaluate(
        """({x, y, oid}) => {
          const el = document.elementFromPoint(x, y);
          if (!el) return {ok:false, why:'no-el'};
          const tile = el.closest('.add-tile');
          const cell = el.closest('[class*="st-key-add_cell_"]');
          const btn = el.closest('button');
          const tid = tile && tile.getAttribute('data-oid');
          const cellOid = cell && ((cell.className || '').match(/add_cell_[^_]+_(.+)$/) || [])[1];
          const btnName = btn && (btn.innerText || btn.getAttribute('aria-label') || '');
          const ok = (tid === oid)
            || (cell && (cell.className || '').includes(oid))
            || (btnName && btnName.includes('Toggle'));
          return {ok: !!ok, tid, btnName: (btnName || '').slice(0, 40), tag: el.tagName};
        }""",
        {"x": fresh["cx"], "y": fresh["cy"], "oid": oid},
    )
    if not hit.get("ok"):
        # Still try the cell's Toggle button by role — proves widget identity.
        toggle = page.get_by_role(
            "button", name=re.compile(r"^Toggle " + re.escape(fresh.get("name") or ""), re.I)
        )
        if toggle.count() == 0:
            fails.append(f"{tag} hit-test miss + no toggle for {fresh.get('name')}")
            print("HIT-MISS", tag, fresh.get("name"), hit)
            return
        before = selected_oids(page)
        toggle.first.click(force=True)
        after = wait_selection_change(page, before)
    else:
        before = selected_oids(page)
        click_tile_center(page, fresh)
        after = wait_selection_change(page, before)

    if page.locator(".add-tile").count() == 0:
        fails.append(f"{tag} dialog closed after click {fresh.get('name')}")
        print("DIALOG-CLOSED", tag, fresh.get("name"))
        return

    delta = before.symmetric_difference(after)
    if delta != {oid}:
        fails.append(
            f"{tag} click '{fresh.get('name')}' oid={oid[:8]}… "
            f"delta={{{','.join(d[:8] for d in sorted(delta))}}} "
            f"before={len(before)} after={len(after)}"
        )
        print(
            "MISMATCH",
            tag,
            fresh.get("name"),
            "expected",
            oid[:12],
            "got",
            [d[:12] for d in delta],
        )
    else:
        print("ok-click", tag, fresh.get("name"), "sel" if oid in after else "unsel")


def _ensure_dialog(page, fails: list[str], tag: str) -> bool:
    if page.locator(".add-tile").count() > 0:
        return True
    try:
        page.keyboard.press("Escape")
        page.wait_for_timeout(250)
        open_detail(page)
        open_add_dialog(page)
        return page.locator(".add-tile").count() > 0
    except Exception as exc:
        fails.append(f"{tag} reopen failed: {exc}")
        return False


def run_click_matrix(page, fails: list[str], *, tag: str, run: int) -> None:
    if not _ensure_dialog(page, fails, f"{tag}/r{run}"):
        return
    # Let images settle so geometry is stable.
    page.wait_for_timeout(500)
    tiles = selectable_tiles(page)
    if len(tiles) < 3:
        fails.append(f"{tag} r{run} too few selectable {len(tiles)}")
        return

    # Snapshot oids to click (stable across rerenders); re-resolve each time.
    targets = [tiles[i]["oid"] for i in sample_indices(len(tiles))]

    # --- baseline sample (first/last/mid) ---
    for oid in targets:
        if not _ensure_dialog(page, fails, f"{tag}/r{run}/base"):
            return
        t = tile_by_oid(page, oid)
        if not t:
            continue
        assert_click_toggles_self(page, t, fails, f"{tag}/r{run}/base")

    # --- after search filter ---
    if not _ensure_dialog(page, fails, f"{tag}/r{run}/search"):
        return
    search = page.get_by_placeholder(re.compile(r"Search", re.I))
    if search.count():
        search.first.fill("a")
        page.wait_for_timeout(700)
        filtered = selectable_tiles(page)
        f_oids = [filtered[i]["oid"] for i in sample_indices(len(filtered))[:4]]
        for oid in f_oids:
            if not _ensure_dialog(page, fails, f"{tag}/r{run}/search"):
                return
            t = tile_by_oid(page, oid)
            if not t:
                continue
            assert_click_toggles_self(page, t, fails, f"{tag}/r{run}/search")
        if search.count():
            search.first.fill("")
            page.wait_for_timeout(600)

    # --- after scrolling the dialog grid ---
    if not _ensure_dialog(page, fails, f"{tag}/r{run}/scroll"):
        return
    page.evaluate(
        """() => {
          const roots = [
            ...document.querySelectorAll('[class*="st-key-add_cards_scroll"]'),
            ...document.querySelectorAll('[data-testid="stVerticalBlockBorderWrapper"]'),
          ];
          for (const root of roots) {
            const el = root.querySelector('[data-testid="stVerticalBlock"]') || root;
            if (el && el.scrollHeight > el.clientHeight + 20) {
              el.scrollTop = Math.min(el.scrollHeight, el.clientHeight + 280);
              return true;
            }
          }
          return false;
        }"""
    )
    page.wait_for_timeout(400)
    visible = page.evaluate(
        """() => {
          const tiles = [...document.querySelectorAll('.add-tile:not(.in-cat)')];
          return tiles.map((t) => {
            const r = t.getBoundingClientRect();
            let sp = t.parentElement;
            while (sp && sp !== document.body) {
              const st = getComputedStyle(sp);
              if ((st.overflowY === 'auto' || st.overflowY === 'scroll')
                  && sp.scrollHeight > sp.clientHeight + 20) break;
              sp = sp.parentElement;
            }
            const pr = sp && sp !== document.body
              ? sp.getBoundingClientRect()
              : (document.querySelector('[role="dialog"]') || document.body)
                  .getBoundingClientRect();
            const vis = r.bottom > pr.top + 40 && r.top < pr.bottom - 40
              && r.width > 20 && r.height > 20;
            return {
              oid: t.getAttribute('data-oid') || '',
              name: t.getAttribute('data-name') || '',
              selected: t.classList.contains('selected'),
              x: r.x, y: r.y, w: r.width, h: r.height,
              cx: r.x + r.width / 2,
              cy: r.y + r.height / 2,
              vis,
            };
          }).filter(t => t.vis && t.oid);
        }"""
    )
    picks = []
    if visible:
        picks.append(visible[0])
        picks.append(visible[-1])
        if len(visible) > 3:
            picks.append(visible[len(visible) // 2])
    for t in picks:
        if not _ensure_dialog(page, fails, f"{tag}/r{run}/scroll"):
            return
        assert_click_toggles_self(page, t, fails, f"{tag}/r{run}/scroll")


def strip_metrics(page) -> dict:
    return page.evaluate(
        """() => {
          const cards = [...document.querySelectorAll('.contrib-card')];
          const addBtn = document.querySelector('[class*="st-key-add_strip_"] button');
          const strip = document.querySelector('[class*="st-key-contrib_strip_"]');
          const ws = cards.map(c => c.getBoundingClientRect().width);
          const addBox = addBtn ? addBtn.getBoundingClientRect() : null;
          const cardBox = cards[0];
          const ref = cardBox ? cardBox.getBoundingClientRect() : null;
          return {
            n: cards.length + (addBtn ? 1 : 0),
            hasAdd: !!addBtn,
            minW: ws.length ? Math.min(...ws) : (addBox ? addBox.width : 0),
            maxW: ws.length ? Math.max(...ws) : (addBox ? addBox.width : 0),
            stripH: strip ? strip.getBoundingClientRect().height : 0,
            addW: addBox ? addBox.width : 0,
            addH: addBox ? addBox.height : 0,
            refW: ref ? ref.width : 0,
            refH: ref ? ref.height : 0,
            mainW: (document.querySelector('section.main') || document.body)
              .getBoundingClientRect().width,
            vw: window.innerWidth,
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

        # Strip Add tile must exist before opening dialog.
        sm0 = strip_metrics(page)
        print("strip-before", sm0)
        if not sm0.get("hasAdd"):
            fails.append("strip Add tile missing")
        open_add_dialog(page)

        m = dialog_metrics(page)
        print("dialog", m)
        if m["tiles"] < MIN_ADD_TILES:
            fails.append(f"too few tiles {m['tiles']}")
        if m["hasMulti"]:
            fails.append("multiselect still present")
        if m["imgs"] < MIN_ADD_TILES:
            fails.append(f"too few images {m['imgs']}")
        # Aspect stability: heights within ~12% across tiles (fixed aspect boxes).
        if m["minH"] and m["maxH"] and (m["maxH"] - m["minH"]) / m["maxH"] > 0.12:
            fails.append(f"tile height variance {m['minH']}-{m['maxH']}")

        save(page, "add_cards_dialog_1920.png")

        for w, h, tag in VIEWPORTS:
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(350)
            if page.locator(".add-tile").count() == 0:
                page.keyboard.press("Escape")
                page.wait_for_timeout(300)
                open_detail(page)
                open_add_dialog(page)

            for run in range(1, CLICK_MATRIX_RUNS + 1):
                print(f"=== click-matrix {tag} run {run} ===")
                run_click_matrix(page, fails, tag=tag, run=run)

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
            page.wait_for_timeout(400)
            open_detail(page)
            save(page, f"add_cards_detail_{tag}.png")
            metrics = strip_metrics(page)
            print("strip", tag, metrics)
            if not metrics.get("hasAdd"):
                fails.append(f"{tag} strip Add missing")
            if metrics.get("n", 0) > 0:
                if not (MIN_CONTRIB_CARD_W <= metrics["minW"] <= MAX_CONTRIB_CARD_W):
                    fails.append(f"{tag} contrib minW {metrics['minW']}")
                if metrics["stripH"] > MAX_STRIP_H:
                    fails.append(f"{tag} strip tall {metrics['stripH']}")
                # Add tile size should match a normal contributor card (±12%).
                if metrics.get("refW") and metrics.get("addW"):
                    if abs(metrics["addW"] - metrics["refW"]) / metrics["refW"] > 0.12:
                        fails.append(
                            f"{tag} addW {metrics['addW']} vs ref {metrics['refW']}"
                        )
                if metrics.get("refH") and metrics.get("addH"):
                    if abs(metrics["addH"] - metrics["refH"]) / metrics["refH"] > 0.18:
                        fails.append(
                            f"{tag} addH {metrics['addH']} vs ref {metrics['refH']}"
                        )
            if metrics.get("vw") and metrics.get("mainW"):
                if metrics["mainW"] / metrics["vw"] < MIN_BLOCK_FRAC:
                    fails.append(f"{tag} main narrow")

            # Re-open for next viewport's matrix (or leave closed; loop reopens).
            if tag != VIEWPORTS[-1][2]:
                open_add_dialog(page)

        browser.close()

    if fails:
        print("FAILS", fails)
        return 1
    print("ok click-matrix runs=", CLICK_MATRIX_RUNS, "viewports=", [t for *_, t in VIEWPORTS])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
