"""UI check in a real browser (Playwright + Chromium), run against a server filled with demo data.

    pip install playwright && playwright install chromium
    python scripts/demo_data.py http://127.0.0.1:8000 <token>
    python scripts/e2e_check.py http://127.0.0.1:8000 <token>
"""
from __future__ import annotations

import os
import sys

from playwright.sync_api import Page, sync_playwright


def click_and_wait(pg: Page, selector: str, ms: int = 600) -> None:
    pg.click(selector)
    pg.wait_for_timeout(ms)


def run(url: str, token: str) -> list[tuple[str, bool, object]]:
    res = []
    with sync_playwright() as p:
        # CHROME_PATH lets you use an installed Chrome instead of Playwright's Chromium
        browser = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH") or None)
        pg = browser.new_page()
        errors: list[str] = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(url)

        pg.fill("#token", "zly-token-000000000000")
        click_and_wait(pg, "#saveToken")
        msg = pg.inner_text("#msg")
        res.append(("M1 zły token", pg.is_visible("#login") and "token" in msg.lower(), msg))

        pg.fill("#token", token)
        click_and_wait(pg, "#saveToken", 900)
        tiles = pg.locator(".tile").count()
        res.append(("M2 logowanie", pg.is_visible("#range") and tiles == 9, f"{tiles} kafelków"))

        click_and_wait(pg, "[data-days='30']", 900)
        bars = pg.locator(".chart .col").count()
        res.append(("M3 zakres 30 dni", bars > 0, f"{bars} słupków"))

        for field, value in {"#o_payout": "24", "#o_pkm": "2.5", "#o_pmin": "6",
                             "#o_tkm": "11", "#o_tmin": "22"}.items():
            pg.fill(field, value)
        click_and_wait(pg, "#offer button")
        text = pg.inner_text("#offerResult").replace("\n", " ")
        res.append(("M4 ocena oferty", "nie opłaca się" in text and "13,25" in text, text))

        pg.fill("#set_red_per_km", "5")
        click_and_wait(pg, "#settings button")
        msg = pg.inner_text("#msg")
        res.append(("M5 złe progi", "czerwony" in msg, msg))

        pg.click("#logout")
        pg.reload()
        pg.wait_for_timeout(300)
        res.append(("M6 wylogowanie", pg.is_visible("#login"), ""))
        res.append(("M7 brak błędów JS", not errors, errors))
        browser.close()
    return res


if __name__ == "__main__":
    results = run(sys.argv[1].rstrip("/") + "/", sys.argv[2])
    for name, ok, info in results:
        print("OK  " if ok else "FAIL", name, "|", info)
    sys.exit(0 if all(ok for _, ok, _ in results) else 1)
