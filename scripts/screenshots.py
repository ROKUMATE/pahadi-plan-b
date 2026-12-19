#!/usr/bin/env python3
"""Screenshots of the deployed web app for docs/screenshots/ (Playwright, Chromium, 1280x720).

    pip install playwright && playwright install chromium
    python scripts/screenshots.py --url https://main.<id>.amplifyapp.com --out docs/screenshots

Steps: setup page after parsing the sample itinerary, the demo trip before a replay, then it
presses "Replay Dec 5 closure", waits for the agent's run to land and shoots again. Replay sends
a real Telegram alert to the demo chat. ``--create`` also presses "Create trip" and prints the new
trip id (delete it afterwards: it is a real trip).
"""

import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

SAMPLE = "Dec 26 drive Delhi to Manali, 27 Sissu snow day, 28 Solang, 29 back to Delhi"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--trip", default="fam-manali-dec26")
    ap.add_argument("--out", default="docs/screenshots", type=Path)
    ap.add_argument("--create", action="store_true", help="also create the parsed trip")
    ap.add_argument("--wait", type=int, default=150, help="seconds to wait for the replay run")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    base = args.url.rstrip("/")

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

        page.goto(f"{base}/setup", wait_until="networkidle")
        page.get_by_label("Paste your itinerary").fill(SAMPLE)
        page.get_by_role("button", name="Parse itinerary").click()
        page.wait_for_selector("text=Check what we understood", timeout=60_000)
        page.get_by_text("Check what we understood").scroll_into_view_if_needed()
        page.screenshot(path=str(args.out / "01-setup.png"))
        if args.create:
            page.get_by_role("button", name="Create trip").click()
            page.wait_for_url("**/trip/*", timeout=30_000)
            print("created", page.url.rsplit("/", 1)[-1])

        page.goto(f"{base}/trip/{args.trip}", wait_until="networkidle")
        page.wait_for_timeout(1500)  # map tiles
        page.screenshot(path=str(args.out / "02-dashboard-before-replay.png"))

        page.get_by_role("button", name="Replay Dec 5 closure").click()
        page.wait_for_selector("text=alert sent on Telegram", timeout=args.wait * 1000)
        page.wait_for_timeout(2500)  # map recolours, tiles settle
        page.screenshot(path=str(args.out / "03-dashboard-after-replay.png"))
        print("console errors:", errors or "none")
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
