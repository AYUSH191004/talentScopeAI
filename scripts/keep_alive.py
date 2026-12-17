"""Visit the deployed app like a real user, waking it if it is asleep.

A plain HTTP request is not enough: Streamlit's sign-in handshake needs cookies,
and the app only starts when a browser runs the page.
"""
import os
import re
import sys
import time

from playwright.sync_api import sync_playwright

URL = os.getenv("APP_URL", "https://talent-scope-ai.streamlit.app/")
TIMEOUT_SECONDS = 300  # a sleeping app can take a few minutes to start


def main() -> int:
    with sync_playwright() as p:
        # BROWSER_CHANNEL=msedge uses an installed browser when testing locally.
        browser = p.chromium.launch(channel=os.getenv("BROWSER_CHANNEL") or None)
        page = browser.new_page()
        page.goto(URL, timeout=60_000)

        wake = page.get_by_role("button", name=re.compile("get this app back up", re.I))
        # Community Cloud serves the app inside an iframe.
        title = page.frame_locator('iframe[title="streamlitApp"]').get_by_role(
            "heading", name=re.compile("TalentScopeAI|Talent Market Scout"), level=1)

        deadline = time.monotonic() + TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            if title.is_visible():
                page.wait_for_timeout(10_000)  # keep the session open long enough to count
                print("App is awake.")
                browser.close()
                return 0
            if wake.is_visible():
                print("App was asleep; pressing the wake-up button.")
                wake.click()
            page.wait_for_timeout(5_000)

        page.screenshot(path="keep-alive-failure.png", full_page=True)
        print(f"App did not load within {TIMEOUT_SECONDS} seconds.")
        browser.close()
        return 1


if __name__ == "__main__":
    sys.exit(main())
