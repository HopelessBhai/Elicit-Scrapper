# Elicit Paper Scraper

Automates literature discovery on [Elicit.com](https://elicit.com) by submitting a research question, scrolling through all returned rows, optionally visiting each paper for richer metadata, and exporting the results to `Elicit_Papers.csv`.

---

## Repository Contents & Git Tracking

`.gitignore` ensures local-only artifacts stay out of Git:

- **Ignored:** build outputs, `__pycache__/`, `.venv`, `.vscode/`, `auth.json`, `test_auth.py`, `test.ipynb`, `todo.md`, `references.bib`, and `Literature_Review.md`.
- **Tracked:** source (`elicit_scrapper.py`, `auth_setup.py`), dependency manifests (`pyproject.toml`, `requirements.txt`, `uv.lock`), documentation, and generated CSVs such as `Elicit_Papers.csv`. Delete CSVs before committing if they contain private results.

---

## Requirements

- Python ≥ 3.12  
- Dependencies specified in `requirements.txt`  
- Playwright Chromium binaries

### Install (uv preferred)

```bash
uv pip install -r requirements.txt
playwright install chromium
```

> Without `uv`, run `pip install -r requirements.txt`.

---

## Authentication Flow

1. **First run / expired session** – `elicit_scrapper.py` imports `setup_auth(force=True)` from `auth_setup.py`, opens a visible Chromium window, and prompts you to log in. Successful logins persist to `auth.json` (ignored by Git).
2. **Subsequent runs** – the scraper launches Chromium headless, injects cookies from `auth.json`, and proceeds without interaction.
3. **Auto-recovery** – if authentication fails mid-run, the script re-runs the setup routine, refreshes cookies, and resumes.

You can refresh credentials manually with `python auth_setup.py`. Treat `auth.json` as sensitive; it grants access to your Elicit account.

---

## Usage

```bash
# Default query ("Machine Learning in Healthcare"), 50 papers, metadata on
python elicit_scrapper.py

# Custom research question and limit (max-papers must be > 0)
python elicit_scrapper.py --query "Trajectory prediction for AVs" --max-papers 150

# Faster scrape without per-paper metadata visits
python elicit_scrapper.py --no-extract-metadata
```

### CLI Options

- `--query`, `-q` – Research question text (default: `"Machine Learning in Healthcare"`).
- `--max-papers`, `-m` – Maximum papers to collect (default = `50`).
- `--extract-metadata`, `-e / --no-extract-metadata` – Toggle per-paper visits that capture authors, venue/Journal, year, and citations (default: `True`).

---

## Pipeline Overview

1. **Session bootstrap** – Launch Chromium, validate authentication.
2. **Query submission** – Fill the search textarea, trigger the arrow button.
3. **Infinite-scroll harvesting** – Scroll the AG Grid viewport, click “Load More Papers,” deduplicate via `row-index`.
4. **Summary assurance** – Re-check rows until summaries populate (initial batch + subsequent loads).
5. **Metadata enrichment (optional)** – Visit each paper link, parse authors/journal/year/citations, and navigate back.
6. **Export** – Write `Elicit_Papers.csv` with columns `Paper`, `Summary`, `Link`, `Authors`, `Journal`, `Year`, `Citations`.

---

## Use Cases & Examples

Need additional scenarios? Let me know. Current examples:

- **Healthcare technology scans**  
  ```bash
  python elicit_scrapper.py --query "Generative AI for radiology diagnostics" --max-papers 80
  ```
- **Autonomous vehicle safety reviews**  
  ```bash
  python elicit_scrapper.py --query "Trajectory prediction for self-driving cars" --max-papers 120 --extract-metadata
  ```
- **Exploratory surveys (100 results, no metadata)**  
  ```bash
  python elicit_scrapper.py --query "Sustainability in supply chain" --max-papers 100 --no-extract-metadata
  ```

---

## Output

`Elicit_Papers.csv` (tracked) stores every harvested row. Remove or relocate it before committing if the contents should remain private.

> A sample `Elicit_Papers.csv` is included in the repo, generated with the default query (`"Machine Learning in Healthcare"`) and `--max-papers 50` to illustrate the output format.

---

## Troubleshooting

- **Authentication loop** – Delete `auth.json`, run `python auth_setup.py`, then re-run the scraper.
- **Playwright errors** – Ensure `playwright install chromium` completed and no other Playwright process is locking the temp profile.
- **Missing summaries** – The scraper already retries; if the issue persists, increase wait durations or rerun with a more stable connection.

- **Missing authors/journals** – Elicit may not provide complete metadata for all papers. The scraper will extract what's available, but some entries may have empty `Authors`, `Journal`, `Year`, or `Citations` fields if Elicit doesn't display this information on the paper's detail page.

Questions about new use cases, CI integration, or deployment? Happy to help.

