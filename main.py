import logging
import sys

from google import genai

from src.config import Settings
from src.scraper import fetch_articles, save_articles_to_disk
from src.sync_store import FileSearchStoreSyncer

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger(__name__)


def main() -> int:
    settings = Settings.from_env()
    articles = fetch_articles(
        base_url=settings.zendesk_base_url,
        max_articles=settings.max_articles,
    )
    save_articles_to_disk(articles, settings.output_dir)

    client = genai.Client(api_key=settings.gemini_api_key)
    syncer = FileSearchStoreSyncer(
        client=client,
        file_search_store_name=settings.file_search_store_name,
        display_name=settings.file_search_store_display_name,
        chunk_max_tokens=settings.chunk_max_tokens,
        chunk_overlap_tokens=settings.chunk_overlap_tokens,
    )
    stats = syncer.sync(articles)

    logger.info(
        "SYNC COMPLETE | file_search_store=%s | added=%d updated=%d skipped=%d | "
        "files_embedded=%d chunks_embedded=%d",
        stats.store_name,
        stats.added,
        stats.updated,
        stats.skipped,
        stats.files_embedded,
        stats.chunks_embedded,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
