from numpy import True_
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
import pandas as pd
import time
import os
import json
import tempfile
import argparse
from auth_setup import setup_auth

ELICIT_SEARCH_URL = "https://elicit.com/"


def parse_arguments():
    """Parse command line arguments"""
    parser = argparse.ArgumentParser(description="Scrape academic papers from Elicit.com")

    parser.add_argument(
        "--query", "-q",
        type=str,
        default="Machine Learning in Healthcare",
        help="Research question to search for (default: Trajectory Prediction for Autonomous Vehicles using Neural Networks)"
    )

    parser.add_argument(
        "--max-papers", "-m",
        type=int,
        default=50,
        help="Maximum number of papers to collect (default: 50, use 0 for all papers)"
    )

    parser.add_argument(
        "--extract-metadata", "-e",
        action="store_true",
        default=True,
        help="Extract additional metadata (authors, journal, citations) from individual paper pages (default: enabled, slower)"
    )

    args = parser.parse_args()

    # Convert 0 to None (meaning collect all papers)
    if args.max_papers == 0:
        args.max_papers = None

    return args

    # return parser.parse_args()


def extract_paper_metadata(context, papers_data):
    """Extract additional metadata from individual paper pages"""
    page = context.pages[0]  # Use the existing page

    for i, paper in enumerate(papers_data):
        if not paper.get('link'):
            print(f"⚠️  Skipping paper {i+1}: No link available")
            continue

        try:
            if (i + 1) % 10 == 0 or i == 0:
                print(f"📄 Extraction Progress: {i+1}/{len(papers_data)}")

            # Navigate to paper page
            page.goto(paper['link'], wait_until="load")
            time.sleep(10)

            # Wait for the metadata element to appear
            try:
                page.wait_for_selector('div.flex.justify-between.items-start.mb-3', timeout=10000)
                time.sleep(5)  # Extra time for content to load
            except:
                print(f"   ⚠️  Metadata element not found for paper {i+1}")
                # Continue anyway, the extraction will handle missing elements

            # Extract metadata from the specific HTML structure
            metadata = page.evaluate("""
                () => {
                    const metadataDiv = document.querySelector('div.flex.justify-between.items-start.mb-3');

                    if (!metadataDiv) {
                        console.log('Metadata div not found');
                        return { authors: '', journal: '', year: '', citations: '' };
                    }

                    // Extract author names - more specific selector
                    const authorSpan = metadataDiv.querySelector('span.flex-1.font-sans.text-sm.text-sand-400.line-clamp-2');
                    const authors = authorSpan ? authorSpan.textContent.trim() : '';

                    // Extract journal, year, and citations from the metadata spans
                    // These are in the flex-wrap container
                    const flexWrapDiv = metadataDiv.querySelector('div.flex.flex-wrap.items-center.gap-1.font-sans.text-sm.text-sand-400');
                    let journal = '', year = '', citations = '';

                    if (flexWrapDiv) {
                        const metadataSpans = Array.from(flexWrapDiv.querySelectorAll('span')).filter(span => {
                            const cls = span.className || '';
                            return cls.includes('max-w-') && cls.includes('truncate');
                        });

                        // Extract metadata more robustly by checking content patterns
                        metadataSpans.forEach(span => {
                            const text = span.textContent.trim();
                            
                            // Check if it's a year (4 digits)
                            if (/^\\d{4}$/.test(text)) {
                                year = text;
                            }
                            // Check if it's citations (contains "citation" or "cited")
                            else if (text.toLowerCase().includes('citation') || text.toLowerCase().includes('cited')) {
                                citations = text;
                            }
                            // Otherwise assume it's journal/venue (if we don't have one yet)
                            else if (!journal && text.length > 0 && text !== '.') {
                                journal = text;
                            }
                        });
                    } else {
                        console.log('Flex wrap div not found');
                    }

                    // console.log('Extracted metadata:', { authors, journal, year, citations });

                    return {
                        authors: authors,
                        journal: journal,
                        year: year,
                        citations: citations
                    };
                }
            """)

            # Add metadata to paper
            paper['authors'] = metadata.get('authors', '')
            paper['journal'] = metadata.get('journal', '')
            paper['year'] = metadata.get('year', '')
            paper['citations'] = metadata.get('citations', '')

            # Debug: Check if we got any data
            if not any(metadata.values()):
                print(f"   ⚠️  No metadata extracted - checking page content...")
                # Debug: Get some page content to see what's there
                page_content = page.evaluate("""
                    () => {
                        const metadataDiv = document.querySelector('div.flex.justify-between.items-start.mb-3');
                        if (metadataDiv) {
                            return {
                                found: true,
                                outerHTML: metadataDiv.outerHTML.substring(0, 500) + '...',
                                allSpans: Array.from(metadataDiv.querySelectorAll('span')).map(s => ({
                                    class: s.className,
                                    text: s.textContent.trim().substring(0, 50)
                                })).slice(0, 10)
                            };
                        } else {
                            return {
                                found: false,
                                bodyText: document.body.textContent.substring(0, 200) + '...',
                                allDivs: Array.from(document.querySelectorAll('div')).filter(d =>
                                    d.className && d.className.includes('flex')
                                ).map(d => d.className).slice(0, 5)
                            };
                        }
                    }
                """)
                print(f"   Debug info: {page_content}")

        except Exception as e:
            print(f"⚠️  Error extracting metadata for paper {i+1}: {e}")
            # Add empty metadata on error
            paper['authors'] = ''
            paper['journal'] = ''
            paper['year'] = ''
            paper['citations'] = ''

        # Go back to the main search page
        try:
            page.go_back(wait_until="load")
            time.sleep(1)
        except Exception as e:
            print(f"⚠️  Error going back to main page: {e}")
            # If go_back fails, navigate back to the search URL
            try:
                page.goto(ELICIT_SEARCH_URL, wait_until="load")
                time.sleep(2)
            except Exception as e2:
                print(f"❌ Critical error: Could not return to main page: {e2}")
                break

    return papers_data


def main(problem_statement, max_papers, extract_metadata=True):
    print("🔄 Starting Elicit scraper...")

    # Check authentication
    auth_valid = False
    if os.path.exists("auth.json"):
        print("📁 Found existing auth.json, validating...")
        # Quick validation by checking if we can load the JSON
        try:
            with open("auth.json", "r") as f:
                auth_data = json.load(f)
            auth_valid = True
            print("✅ Auth file exists and is valid")
        except Exception as e:
            print(f"⚠️  Auth file corrupted: {e}")

    if not auth_valid:
        print("🔐 Authentication required")
        if not setup_auth(force=True):
            print("❌ Authentication setup failed")
            return
        # print("✅ Authentication setup complete")

    # Now proceed with scraping (always headless)
    with sync_playwright() as p:
        temp_profile = os.path.join(tempfile.gettempdir(), "playwright_elicit")

        context = p.chromium.launch_persistent_context(
            user_data_dir=temp_profile,
            headless=True
        )

        page = context.new_page()
        page.goto(ELICIT_SEARCH_URL)
        time.sleep(3)
        
        # Load authentication
        # print("📁 Loading authentication...")
        try:
            with open("auth.json", "r") as f:
                auth_data = json.load(f)
                context.add_cookies(auth_data.get("cookies", []))
                page.goto(ELICIT_SEARCH_URL)
                time.sleep(2)

                if page.query_selector('textarea[placeholder*="Ask a research question"]'):
                    pass
                    # print("✅ Authentication loaded - ready to scrape!")
                else:
                    print("❌ Authentication verification failed")
                    print("🔄 Re-running auth setup...")
                    context.close()
                    if setup_auth(force=True):
                        # Try again after re-auth
                        context = p.chromium.launch_persistent_context(
                            user_data_dir=temp_profile,
                            headless=True
                        )
                        page = context.new_page()
                        page.goto(ELICIT_SEARCH_URL)
                        time.sleep(3)

                        with open("auth.json", "r") as f:
                            auth_data = json.load(f)
                            context.add_cookies(auth_data.get("cookies", []))
                            page.goto(ELICIT_SEARCH_URL)
                            time.sleep(2)

                            if not page.query_selector('textarea[placeholder*="Ask a research question"]'):
                                print("❌ Authentication still failed after retry")
                                context.close()
                                return
                        print("✅ Authentication loaded after retry - ready to scrape!")
                    else:
                        return
        except Exception as e:
            print(f"⚠️  Error loading auth: {e}")
            context.close()
            return
        
        # print("✅ Navigated to search page.")
        
        # Wait for the textarea to be available
        textarea_selector = 'textarea[placeholder*="Ask a research question"]'
        page.wait_for_selector(textarea_selector, timeout=30000)
        
        # Fill in the problem statement
        textarea = page.query_selector(textarea_selector)
        if textarea:
            textarea.fill(problem_statement)
            print(f"✅ Entered problem statement: {problem_statement}")
            time.sleep(2)
        
        # Click the search button (arrow button)
        search_button = page.query_selector('button[aria-label="Search"]')
        if search_button:
            search_button.click()
            # print("✅ Clicked search button.")
        else:
            # Fallback: try to find button by SVG path
            search_button = page.query_selector('button:has(svg path[d*="M224.49,136.49"])')
            if search_button:
                search_button.click()
                # print("✅ Clicked search button (fallback).")
        
        # Wait for URL to change and results to load
        page.wait_for_url("**/find-papers/**", timeout=60000)
        page.wait_for_selector('div[role="row"]', timeout=60000)
        # print("✅ Page loaded and papers visible.")
        time.sleep(5)  # Wait for initial papers to fully load



        # quick safety check: bail if we somehow hit a sign-in gate
        content = page.content().lower()
        if "sign in" in content or "signin" in page.url.lower():
            print("❌ Still seeing a sign-in screen. Please log in and try again.")
            context.close()
            return

        # ---- scroll until all rows load (ag-grid virtualized table) ----
        # print("🔄 Scrolling to load all papers...")

        # this selector targets the ag-grid scrollable viewport
        selector = '[class*="ag-body-viewport"]'
        page.wait_for_selector(selector, timeout=15000)
        
        # Configuration for scrolling behavior
        scroll_step = 200  # Pixels to scroll down each step (controls how much content loads at once)
        
        def click_load_more_button():
            """Try to find and click the 'Load More Papers' button"""
            try:
                # Try Playwright's get_by_text first (most reliable)
                try:
                    button = page.get_by_text("Load More Papers", exact=True).first
                    if button:
                        button.scroll_into_view_if_needed()
                        time.sleep(0.5)
                        if button.is_visible(timeout=2000):
                            button.click()
                            # print("✅ Clicked 'Load More Papers' button")
                            time.sleep(5)  # Wait for new papers to load
                            return True
                except:
                    pass

                # Try targeting the specific HTML structure
                button_selectors = [
                    'button.chakra-button:has-text("Load More Papers")',
                    'button[type="button"]:has-text("Load More Papers")',
                    'button:has-text("Load More Papers")',
                    '.flex.items-center.justify-center.h-full.my-auto button',  # Target the parent div structure
                    'div[class*="flex"][class*="items-center"][class*="justify-center"] button',  # More flexible selector
                ]

                for selector in button_selectors:
                    try:
                        button = page.query_selector(selector)
                        if button:
                            # Scroll button into view and wait for it to be visible
                            button.scroll_into_view_if_needed()
                            time.sleep(0.5)
                            if button.is_visible():
                                button.click()
                                # print("✅ Clicked 'Load More Papers' button")
                                time.sleep(5)
                                return True
                    except:
                        continue

                # Fallback: search by text content using JavaScript with more specific targeting
                load_more_clicked = page.evaluate(
                    """() => {
                        // First try to find buttons with the specific class from the HTML
                        const emotionButtons = Array.from(document.querySelectorAll('button.emotion-css-cache-1raqoxm'));
                        for (const btn of emotionButtons) {
                            const text = btn.textContent.trim();
                            if (text === 'Load More Papers') {
                                if (btn.offsetParent !== null && !btn.disabled) {
                                    btn.scrollIntoView({ behavior: 'smooth', block: 'center' });
                                    setTimeout(() => btn.click(), 100);
                                    return true;
                                }
                            }
                        }

                        // Fallback to broader search
                        const buttons = Array.from(document.querySelectorAll('button.chakra-button, button[type="button"]'));
                        for (const btn of buttons) {
                            const text = btn.textContent.trim();
                            if (text === 'Load More Papers') {
                                if (btn.offsetParent !== null && !btn.disabled) {
                                    btn.scrollIntoView({ behavior: 'smooth', block: 'center' });
                                    setTimeout(() => btn.click(), 100);
                                    return true;
                                }
                            }
                        }
                        return false;
                    }"""
                )

                if load_more_clicked:
                    # print("✅ Clicked 'Load More Papers' button")
                    time.sleep(5)
                    return True

            except Exception as e:
                print(f"⚠️  Error clicking Load More button: {e}")
            return False
        
        def extract_papers():
            papers = page.evaluate(
                """() => {
                    const rows = document.querySelectorAll('div[role="row"]');
                    const papers = [];
                    rows.forEach(row => {
                        const rowIndex = parseInt(row.getAttribute('row-index') || '0');

                        const cells = row.querySelectorAll('div[role="gridcell"]');
                        if (cells.length > 0) {
                            const firstCell = cells[0];

                            // Extract title - look for nested span structure
                            const titleEl = firstCell.querySelector('a span.font-medium span') ||
                                          firstCell.querySelector('a span span') ||
                                          firstCell.querySelector('a span');
                            const linkEl = firstCell.querySelector('a[href]');

                            // Extract summary from dedicated summary column
                            let summary = '';
                            let summaryCell = row.querySelector('div[role="gridcell"][col-id="summary_column_slot"]');
                            if (!summaryCell && cells.length > 1) {
                                summaryCell = cells[1];
                            }
                            if (summaryCell) {
                                const summaryDiv = summaryCell.querySelector('.whitespace-pre-line');

                                if (summaryDiv) {
                                    const summaryClone = summaryDiv.cloneNode(true);
                                    const iconSpans = summaryClone.querySelectorAll('span.hidden, span[class*="inline-flex"]');
                                    iconSpans.forEach(span => span.remove());
                                    summary = summaryClone.textContent.trim();
                                } else {
                                    summary = summaryCell.textContent.trim();
                                }
                            }

                            if (titleEl || linkEl) {
                                const title = titleEl ? titleEl.textContent.trim() : '';
                                const link = linkEl ? linkEl.href : '';

                                // Only add if we have at least a title
                                if (title) {
                                    papers.push({
                                        row_index: rowIndex,
                                        title: title,
                                        link: link,
                                        summary: summary
                                    });
                                }
                            }
                        }
                    });
                    return papers;
                }"""
            )
            
            # Check for papers with empty summaries and print warning
            for paper in papers:
                if not paper.get('summary', ''):
                    print(f"⚠️  Empty summary for paper: {paper.get('title', 'Unknown title')}")
                
            return papers
            

        if max_papers==0:
            raise ValueError("max_papers cannot be 0 - use a positive integer")

        # Initial extraction after papers load
        time.sleep(5)
        initial_papers = extract_papers()

        # Ensure summaries are loaded for the initial batch
        summary_retry_count = 0
        max_summary_retries = 3
        while any(paper.get('title') and not paper.get('summary', '').strip() for paper in initial_papers) and summary_retry_count < max_summary_retries:
            wait_time = 10
            print(f"📝 Initial summaries not fully loaded, waiting {wait_time} seconds (attempt {summary_retry_count + 1}/{max_summary_retries})...")
            time.sleep(wait_time)
            initial_papers = extract_papers()
            summary_retry_count += 1

        # Track papers by row_index to avoid duplicates and ensure we get all papers
        max_row_index = -1
        papers_by_row_index = {}  # row_index -> paper data

        for paper in initial_papers:
            row_index = paper.get('row_index', 0)
            if row_index > max_row_index:
                max_row_index = row_index
            if row_index not in papers_by_row_index:
                papers_by_row_index[row_index] = paper

        all_papers_data = list(papers_by_row_index.values())
        print(f"Initial: {len(all_papers_data)} papers" + (f" (target: {max_papers})" if max_papers else ""))

        # If we already have enough papers, skip scrolling
        if max_papers is not None and len(all_papers_data) >= max_papers:
            print(f"✅ Already reached target of {max_papers} papers")
        else:
            # Keep collecting papers by scrolling and tracking row_index
            load_more_attempts = 0
            max_load_more_attempts = 10
            scroll_attempts = 0
            max_scroll_attempts = 100
            consecutive_no_new = 0

            while len(all_papers_data) < max_papers if max_papers else True:
                papers_before = len(all_papers_data)

                # Scroll down in small steps to load more papers
                if scroll_attempts < max_scroll_attempts:
                    page.evaluate(
                        f"""() => {{
                            const el = document.querySelector('{selector}');
                            if (el) {{
                                el.scrollTop += {scroll_step};
                            }}
                        }}"""
                    )
                    time.sleep(1)  # wait for lazy loading
                    scroll_attempts += 1

                # Extract current papers and check for new row_indices
                current_papers = extract_papers()
                new_papers_added = 0

                for paper in current_papers:
                    row_index = paper.get('row_index', 0)
                    # Only add if this row_index is new (higher than our max)
                    if row_index > max_row_index:
                        if row_index not in papers_by_row_index:
                            papers_by_row_index[row_index] = paper
                            all_papers_data.append(paper)
                            new_papers_added += 1
                            max_row_index = max(max_row_index, row_index)

                # Check if we found truly new papers (higher row indices)
                if new_papers_added > 0:
                    consecutive_no_new = 0
                    if scroll_attempts % 5 == 0:  # Less frequent logging
                        max_info = f" / {max_papers}" if max_papers else ""
                        print(f"Collected: {len(all_papers_data)}{max_info} papers")
                else:
                    consecutive_no_new += 1

                # If we haven't found new papers for several scroll attempts, try Load More button
                if consecutive_no_new >= 3 and load_more_attempts < max_load_more_attempts:
                    # Scroll to bottom to ensure button is visible
                    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                    time.sleep(1)

                    if click_load_more_button():
                        load_more_attempts += 1
                        consecutive_no_new = 0  # Reset counter

                        # Wait for new papers to load
                        time.sleep(3)

                        # Extract papers and check if summaries are loaded
                        new_loaded_papers = extract_papers()

                        # Check if any papers have titles but empty summaries (indicating summaries not loaded yet)
                        has_empty_summaries = any(paper.get('title') and not paper.get('summary', '').strip() for paper in new_loaded_papers)

                        if has_empty_summaries:
                            print("📝 Summaries not loaded yet, waiting additional 10 seconds...")
                            time.sleep(10)
                            # Extract again with summaries
                            new_loaded_papers = extract_papers()

                        # Add new papers by row_index
                        for paper in new_loaded_papers:
                            row_index = paper.get('row_index', 0)
                            if row_index > max_row_index:
                                if row_index not in papers_by_row_index:
                                    papers_by_row_index[row_index] = paper
                                    all_papers_data.append(paper)
                                    max_row_index = max(max_row_index, row_index)

                        # print(f"After loading more: {len(all_papers_data)} papers (max row-index: {max_row_index})")
                        continue
                    else:
                        print("ℹ️  No 'Load More Papers' button found or no more papers to load")
                        break

                # If we've reached max_papers, stop
                if max_papers is not None and len(all_papers_data) >= max_papers:
                    break

                # If we've exhausted scroll attempts and load more attempts, break
                if scroll_attempts >= max_scroll_attempts and load_more_attempts >= max_load_more_attempts:
                    print("ℹ️  Reached maximum attempts, stopping collection")
                    break

            if max_papers is not None and len(all_papers_data) >= max_papers:
                print(f"✅ Reached target of {max_papers} papers")
            else:
                print(f"✅ Collected {len(all_papers_data)} papers")
        
        # Limit to max_papers if specified
        if max_papers is not None and len(all_papers_data) > max_papers:
            all_papers_data = all_papers_data[:max_papers]

        print(f"✅ Collected {len(all_papers_data)} unique papers")

        # Extract additional metadata from individual paper pages
        if extract_metadata:
            print("🔍 Extracting additional metadata from paper pages...")
            all_papers_data = extract_paper_metadata(context, all_papers_data)
        else:
            print("ℹ️  Skipping metadata extraction (use --extract-metadata to enable)")

        context.close()

    # Convert collected data to DataFrame format
    papers = []
    for paper_data in all_papers_data:
            papers.append({
            "Paper": paper_data["title"],
            "Summary": paper_data["summary"],
            "Link": paper_data["link"],
            "Authors": paper_data.get("authors", ""),
            "Journal": paper_data.get("journal", ""),
            "Year": paper_data.get("year", ""),
            "Citations": paper_data.get("citations", "")
            })

    df = pd.DataFrame(papers)
    df.to_csv("Elicit_Papers.csv", index=False)
    max_msg = f" (max: {max_papers})" if max_papers else ""
    print(f"✅ Extracted {len(df)} papers{max_msg} and saved to 'Elicit_Papers.csv'")

if __name__ == "__main__":
    args = parse_arguments()
    main(args.query, args.max_papers, args.extract_metadata)
