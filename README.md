# KB Delta Indexer

Automated Help Center scraper and delta-sync pipeline that normalizes support articles into clean Markdown and indexes changes into a Google Gemini File Search Store via API.

## Architecture & Delta Sync
1. **Scrape & Normalize (`src/scraper.py`)**: Pulls 40+ published articles via the Zendesk Help Center API, strips navigation/ads, preserves headings, code blocks, and relative links, and prepends `Article URL:` metadata so the assistant can cite exact sources.
2. **Stateless Delta Upload (`src/sync_store.py`)**: Stores `article_id` and SHA-256 `content_hash` in each Gemini Document's `custom_metadata`. On every run, the job computes the delta—uploading new files (`added`), deleting (`force=True`) and re-uploading modified files (`updated`), and bypassing unchanged files (`skipped`) without needing an external database.

## Chunking Strategy
- **Strategy**: `white_space_config` (`max_tokens_per_chunk=400`, `max_overlap_tokens=50`).
- **Rationale**: Fits comfortably within Gemini File Search's per-chunk token cap while keeping concise support steps intact and overlapping chunk boundaries. Estimated embedded chunk counts are logged via `tiktoken` (`cl100k_base`) with an offline word-count fallback.

## Setup & Local Run
```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.sample .env              # Add your GEMINI_API_KEY from Google AI Studio
python main.py
```

Run unit tests:
```bash
pytest -v
```

Run assistant sanity check:
```bash
python check_assistant.py
```

## Run with Docker
```bash
docker build -t kb-delta-indexer .
docker run --rm -e API_KEY="your-gemini-key" kb-delta-indexer
```
The container executes `main.py` once, logs `added / updated / skipped` plus embedded file/chunk counts, and exits with code `0`.

## Daily Job Deployment & Logs
- **Schedule**: Daily at `02:00 UTC` (`0 2 * * *`) via Docker on GitHub Actions (and optionally Railway Cron).
- **Public Job Logs / Last Run Artifact**: [Latest Run & Log Artifact](https://github.com/minh28102004/kb-delta-indexer/actions/runs/52477789441) ([All Daily Runs](https://github.com/minh28102004/kb-delta-indexer/actions/workflows/daily-sync.yml))

## Assistant Sanity Check
Tested with the required system prompt attached to the synced File Search Store.

![Assistant Sanity Check](screenshots/assistant_check.png)
