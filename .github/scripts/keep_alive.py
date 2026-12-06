"""Keep the public Streamlit Community Cloud demo awake, and fail loudly if it's dead.

Opens LIVE_URL in a real browser (Playwright). If Streamlit shows its "app is asleep" page, clicks
"Yes, get this app back up!" and waits. Succeeds only when the Renewal Desk sign-in page has rendered,
with the hosted demo-accounts panel. Exits 1 otherwise (and saves keep-alive-failure.png), so a dead
link shows up as a failed GitHub Actions run.

    LIVE_URL=https://<your-app>.streamlit.app python .github/scripts/keep_alive.py

Optional: KEEP_ALIVE_TIMEOUT (seconds, default 300); PLAYWRIGHT_CHANNEL=chrome to use an installed Chrome.
"""
from __future__ import annotations

import os
import re
import sys
import time

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

WAKE_BUTTON = re.compile(r"get this app back up", re.IGNORECASE)
SIGN_IN_MARKERS = ("Ledgerline Renewal Desk", "Work email")   # the sign-in page has rendered
HOSTED_MARKER = "Demo accounts"   # the panel's heading, shown only in hosted mode (LEDGERLINE_HOSTED=1); the
                                  # local sign-in page also says "Demo accounts are listed...", so match the heading


def _frame_has(frame, text: str) -> bool:
    try:
        return frame.get_by_text(text, exact=False).count() > 0
    except PlaywrightError:     # frame navigated or detached mid-check
        return False


def _frame_has_heading(frame, text: str) -> bool:
    try:
        return frame.get_by_role("heading", name=text, exact=True).count() > 0
    except PlaywrightError:
        return False


def main() -> int:
    url = os.environ.get("LIVE_URL", "").strip()
    if not url:
        print("LIVE_URL is not set. Add a repository variable LIVE_URL with the app's public URL.")
        return 1
    timeout = float(os.environ.get("KEEP_ALIVE_TIMEOUT", "300"))
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=os.environ.get("PLAYWRIGHT_CHANNEL") or None)
        page = browser.new_page(viewport={"width": 1400, "height": 1000})
        print(f"Opening {url}")
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=120_000)
        except PlaywrightError as e:
            print(f"FAIL: couldn't open {url}: {str(e).splitlines()[0]}")
            browser.close()
            return 1
        deadline, woke, signed_in_page_at = time.time() + timeout, False, None
        while time.time() < deadline:
            frames = page.frames                    # Streamlit Cloud draws the app in an iframe
            if any(all(_frame_has(f, m) for m in SIGN_IN_MARKERS) for f in frames):
                if any(_frame_has_heading(f, HOSTED_MARKER) for f in frames):
                    print(f"OK: sign-in page rendered with the demo accounts ({'after waking' if woke else 'awake'}).")
                    browser.close()
                    return 0
                signed_in_page_at = signed_in_page_at or time.time()
                if time.time() - signed_in_page_at > 20:
                    print("FAIL: the sign-in page rendered without the Demo accounts panel. "
                          "LEDGERLINE_HOSTED is probably not set in the app's secrets, so visitors would share "
                          "approvals. Set LEDGERLINE_HOSTED = \"1\" under the app's Settings → Secrets.")
                    break
            try:
                wake = page.get_by_role("button", name=WAKE_BUTTON)
                if not woke and wake.count():
                    print("App is asleep: clicking 'Yes, get this app back up!'")
                    wake.first.click()
                    woke = True
            except PlaywrightError:
                pass
            page.wait_for_timeout(3000)
        else:
            print(f"FAIL: the sign-in page didn't render within {timeout:.0f} s"
                  + (" after clicking the wake-up button." if woke else "."))
        page.screenshot(path="keep-alive-failure.png", full_page=True)
        print("Saved keep-alive-failure.png")
        browser.close()
        return 1


if __name__ == "__main__":
    sys.exit(main())
