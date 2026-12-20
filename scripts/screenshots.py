#!/usr/bin/env python3
"""Screenshots of the deployed web app for docs/screenshots/ (Playwright, Chromium, 1280x720).

    pip install playwright && playwright install chromium
    python scripts/screenshots.py --url https://main.<id>.amplifyapp.com --out docs/screenshots

Shots: home; the setup wizard's three steps (Paste → Review → Watch) on the sample itinerary;
the demo trip's dashboard before a replay (empty when the trip has no runs yet: reset it first);
the replay in progress; the dashboard after the agent's run lands; the Telegram preview.
Replay sends a real Telegram alert to the demo chat. ``--create`` also presses "Start watching"
(shoots the armed state) and prints the new trip id: delete it afterwards, it is a real trip.
"""

import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

SAMPLE = "Dec 26 drive Delhi to Manali\nDec 27 Sissu snow day\nDec 28 Solang\nDec 29 back to Delhi"
PARTIAL = (
    "26 Dec drive Delhi to Manali\n27 Dec day trip to Sissu\n28-29 Dec stay in Manali\n"
    "30 Dec Manali to Shimla\n31 Dec stay in Shimla"
)
NOT_COVERED = (
    "20 Dec Gwalior to Dehradun\n21 Dec Dehradun to Mussoorie\n23 Dec Mussoorie to Gwalior"
)
OLD = ["01-setup.png", "02-dashboard-before-replay.png", "03-dashboard-after-replay.png"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--trip", default="fam-manali-dec26")
    ap.add_argument("--out", default="docs/screenshots", type=Path)
    ap.add_argument("--create", action="store_true", help="also create the parsed trip")
    ap.add_argument("--wait", type=int, default=150, help="seconds to wait for the replay run")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for name in OLD:  # shots from the first web app, replaced by the ones below
        (args.out / name).unlink(missing_ok=True)
    base = args.url.rstrip("/")

    def shot(name: str) -> None:
        page.screenshot(path=str(args.out / name))
        print("saved", args.out / name)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))

        page.goto(base, wait_until="networkidle")
        page.wait_for_timeout(1500)  # hero animation
        shot("01-home.png")

        page.goto(f"{base}/new", wait_until="networkidle")
        page.get_by_label("Your plan, in your own words").fill(SAMPLE)
        page.wait_for_timeout(400)
        shot("02-setup-paste.png")
        page.get_by_role("button", name="Read itinerary").click()
        page.wait_for_selector("text=Check what we understood", timeout=60_000)
        page.wait_for_timeout(600)
        shot("03-setup-review.png")
        page.get_by_role("button", name="Continue").click()
        page.wait_for_selector("text=Ready to watch")
        page.wait_for_timeout(600)
        shot("04-setup-watch.png")
        if args.create:
            page.get_by_role("button", name="Start watching").click()
            page.wait_for_selector("text=Agent armed.", timeout=30_000)
            page.wait_for_timeout(1500)
            shot("04b-setup-armed.png")
            page.wait_for_url("**/trip/*", timeout=15_000)
            print("created", page.url.rsplit("/", 1)[-1])

        # A partly covered plan (days off the corridor greyed out) and one that is not covered.
        page.goto(f"{base}/new", wait_until="networkidle")
        page.get_by_label("Your plan, in your own words").fill(PARTIAL)
        page.get_by_role("button", name="Read itinerary").click()
        page.wait_for_selector("text=Check what we understood", timeout=60_000)
        page.wait_for_timeout(600)
        shot("09-setup-partial.png")
        page.goto(f"{base}/new", wait_until="networkidle")
        page.get_by_label("Your plan, in your own words").fill(NOT_COVERED)
        page.get_by_role("button", name="Read itinerary").click()
        page.wait_for_selector("text=This route isn’t covered yet", timeout=60_000)
        page.wait_for_timeout(600)
        shot("10-setup-not-covered.png")

        page.goto(f"{base}/trip/{args.trip}", wait_until="networkidle")
        page.wait_for_timeout(2000)  # map tiles
        shot("05-dashboard-before-replay.png")

        page.get_by_role("button", name="Replay Dec 5 closure").first.click()
        page.wait_for_selector("text=Agent is checking the corridor")
        page.wait_for_timeout(800)
        shot("06-dashboard-replaying.png")
        page.wait_for_selector("text=Alert sent on Telegram", timeout=args.wait * 1000)
        page.wait_for_timeout(7000)  # card animates in, map recolours, the toast clears
        shot("07-dashboard-after-replay.png")

        page.get_by_role("button", name="Telegram preview").click()
        page.wait_for_timeout(500)
        shot("08-telegram-preview.png")
        print("console errors:", errors or "none")
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
