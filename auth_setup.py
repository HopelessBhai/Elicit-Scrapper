from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
import time
import os
import json
import tempfile

ELICIT_SEARCH_URL = "https://elicit.com/"

def setup_auth(force=False):
    """Setup authentication for Elicit by logging in and saving auth.json

    Args:
        force (bool): If True, overwrite existing auth.json without prompting
    """
    with sync_playwright() as p:
        temp_profile = os.path.join(tempfile.gettempdir(), "playwright_elicit_auth")

        print("🔐 Setting up Elicit authentication...")

        # Check if auth already exists
        if os.path.exists("auth.json") and not force:
            print("⚠️  auth.json already exists. This will overwrite it.")
            response = input("Continue? (y/N): ")
            if response.lower() != 'y':
                print("❌ Setup cancelled.")
                return False

        # Launch visible browser for authentication
        context = p.chromium.launch_persistent_context(
            user_data_dir=temp_profile,
            headless=False
        )

        page = context.new_page()
        page.goto(ELICIT_SEARCH_URL)
        time.sleep(3)

        print("🔐 Authentication required")
        print("1. Complete login in the browser window")
        print("2. Once you're logged in and see the search page, press Enter here")
        input("Press Enter after you have successfully logged in...")

        print("⏳ Waiting for Elicit to finish redirecting after login...")

        logged_in = False
        try:
            # Wait for and click the "Find papers" button
            find_papers_button = page.wait_for_selector('button:has-text("Find papers")', timeout=60000)
            logged_in = True
            print("✅ Detected Elicit search page after login.")
        except PlaywrightTimeoutError:
            print("ℹ️ Search page not detected automatically, attempting manual reload...")

        if not logged_in:
            try:
                page.goto(ELICIT_SEARCH_URL, wait_until="load")
                logged_in = True
            except Exception as e:
                if "interrupted by another navigation" in str(e):
                    print("ℹ️ Login redirect already in progress, continuing without manual reload.")
                    logged_in = True
                else:
                    raise

        time.sleep(2)

        if page.query_selector('textarea[placeholder*="Ask a research question"]'):
            print("✅ Authentication successful!")

            try:
                context.storage_state(path="auth.json")
                print("✅ Authentication saved to auth.json")
                # print("ℹ️  You can now run the scraper: python elicit_scrapper.py")
            except Exception as e:
                print(f"⚠️  Could not save auth: {e}")
                return False
        else:
            print("❌ Authentication failed - could not verify login")
            context.close()
            return False

        context.close()
        return True

if __name__ == "__main__":
    setup_auth()
