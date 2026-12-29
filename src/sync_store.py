from __future__ import annotations

import logging
import math
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.scraper import Article

logger = logging.getLogger(__name__)


@dataclass
class SyncStats:
    store_name: str
    added: int = 0
    updated: int = 0
    skipped: int = 0
    files_embedded: int = 0
    chunks_embedded: int = 0


def estimate_chunks(text: str, max_tokens: int = 400, overlap_tokens: int = 50) -> int:
    if not text.strip():
        return 0

    try:
        import tiktoken

        enc = tiktoken.get_encoding("cl100k_base")
        total_tokens = len(enc.encode(text))
    except Exception:
        # Safe offline fallback (~1.3 tokens per whitespace-delimited word)
        total_tokens = math.ceil(len(text.split()) * 1.3)

    if total_tokens <= max_tokens:
        return 1
    step = max(1, max_tokens - overlap_tokens)
    return 1 + math.ceil((total_tokens - max_tokens) / step)


def _extract_metadata(doc: Any) -> dict[str, str]:
    """Extract string custom_metadata entries from a Gemini Document object."""
    meta: dict[str, str] = {}
    items = getattr(doc, "custom_metadata", None) or []
    for item in items:
        if isinstance(item, dict):
            key = item.get("key")
            value = item.get("string_value")
        else:
            key = getattr(item, "key", None)
            value = getattr(item, "string_value", None)
        if key is not None and value is not None:
            meta[str(key)] = str(value)
    return meta


class FileSearchStoreSyncer:
    def __init__(
        self,
        client: Any,
        file_search_store_name: str | None = None,
        display_name: str = "kb-support-docs",
        chunk_max_tokens: int = 400,
        chunk_overlap_tokens: int = 50,
        poll_interval: float = 2.0,
        poll_timeout: float = 180.0,
    ) -> None:
        self.client = client
        self.file_search_store_name = file_search_store_name
        self.display_name = display_name
        self.chunk_max_tokens = chunk_max_tokens
        self.chunk_overlap_tokens = chunk_overlap_tokens
        self.poll_interval = poll_interval
        self.poll_timeout = poll_timeout

        if self.chunk_max_tokens > 512:
            logger.warning(
                "CHUNK_MAX_TOKENS=%d may exceed Gemini File Search white_space_config limits "
                "(commonly capped around 512 tokens). Consider lowering it in .env.",
                self.chunk_max_tokens,
            )

    def resolve_store_name(self) -> str:
        if self.file_search_store_name:
            return self.file_search_store_name

        # Reuse existing File Search store by display_name for idempotency across runs
        for store in self.client.file_search_stores.list():
            if getattr(store, "display_name", None) == self.display_name:
                self.file_search_store_name = store.name
                logger.info(
                    "Using existing File Search Store: %s (%s)",
                    store.display_name,
                    store.name,
                )
                return store.name

        created = self.client.file_search_stores.create(
            config={"display_name": self.display_name}
        )
        self.file_search_store_name = created.name
        logger.info(
            "Created new File Search Store: %s (%s)",
            getattr(created, "display_name", self.display_name),
            created.name,
        )
        return created.name

    def fetch_remote_index(self, store_name: str) -> dict[str, tuple[str, str]]:
        """Return {article_id: (document_name, content_hash)} from Document metadata."""
        index: dict[str, tuple[str, str]] = {}

        for doc in self.client.file_search_stores.documents.list(parent=store_name):
            meta = _extract_metadata(doc)
            article_id = meta.get("article_id")
            content_hash = meta.get("content_hash")
            if article_id and content_hash:
                index[article_id] = (doc.name, content_hash)

        return index

    def _upload_and_attach(self, store_name: str, article: Article) -> str:
        tmp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                suffix=".md",
                encoding="utf-8",
                delete=False,
            ) as tmp:
                tmp.write(article.markdown)
                tmp_path = tmp.name

            operation = self.client.file_search_stores.upload_to_file_search_store(
                file=tmp_path,
                file_search_store_name=store_name,
                config={
                    "display_name": f"{article.slug}.md",
                    "mime_type": "text/markdown",
                    "custom_metadata": [
                        {"key": "article_id", "string_value": article.article_id},
                        {"key": "content_hash", "string_value": article.content_hash},
                        {"key": "slug", "string_value": article.slug[:120]},
                        {"key": "url", "string_value": article.url[:250]},
                    ],
                    "chunking_config": {
                        "white_space_config": {
                            "max_tokens_per_chunk": self.chunk_max_tokens,
                            "max_overlap_tokens": self.chunk_overlap_tokens,
                        }
                    },
                },
            )

            deadline = time.monotonic() + self.poll_timeout
            while not getattr(operation, "done", False):
                if time.monotonic() > deadline:
                    raise TimeoutError(
                        f"Timed out waiting for indexing of {article.slug}"
                    )
                time.sleep(self.poll_interval)
                operation = self.client.operations.get(operation)

            error = getattr(operation, "error", None)
            if error:
                raise RuntimeError(f"Indexing failed for {article.slug}: {error}")

            response = getattr(operation, "response", None)
            return getattr(response, "document_name", None) or article.slug
        finally:
            if tmp_path:
                Path(tmp_path).unlink(missing_ok=True)

    def _delete_remote_document(self, doc_name: str) -> None:
        # force=True is required to remove documents that already contain indexed chunks
        self.client.file_search_stores.documents.delete(
            name=doc_name,
            config={"force": True},
        )

    def sync(self, articles: list[Article]) -> SyncStats:
        store_name = self.resolve_store_name()
        remote_index = self.fetch_remote_index(store_name)
        stats = SyncStats(store_name=store_name)

        for article in articles:
            existing = remote_index.get(article.article_id)

            if existing and existing[1] == article.content_hash:
                stats.skipped += 1
                continue

            if existing:
                old_doc_name = existing[0]
                logger.info(
                    "Updating article %s (replacing %s)", article.slug, old_doc_name
                )
                self._delete_remote_document(old_doc_name)
                self._upload_and_attach(store_name, article)
                stats.updated += 1
            else:
                logger.info("Adding new article %s", article.slug)
                self._upload_and_attach(store_name, article)
                stats.added += 1

            stats.files_embedded += 1
            stats.chunks_embedded += estimate_chunks(
                article.markdown,
                max_tokens=self.chunk_max_tokens,
                overlap_tokens=self.chunk_overlap_tokens,
            )

        return stats
