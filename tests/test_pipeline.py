from types import SimpleNamespace
from unittest.mock import MagicMock

from src.scraper import (
    Article,
    build_article_markdown,
    clean_html_to_markdown,
    compute_hash,
    slugify,
)
from src.sync_store import FileSearchStoreSyncer, estimate_chunks


def test_clean_html_preserves_headings_code_relative_links_and_strips_noise():
    raw_html = """
    <nav>Menu Home Login</nav>
    <div class="ads">Buy Now!</div>
    <h2>Add YouTube</h2>
    <p>See <a href="/hc/en-us/articles/123">Setup Guide</a>.</p>
    <pre><code>npm run start</code></pre>
    <footer>Copyright 2026</footer>
    """
    result = clean_html_to_markdown(raw_html)

    assert "## Add YouTube" in result
    assert "[Setup Guide](/hc/en-us/articles/123)" in result
    assert "npm run start" in result
    assert "Menu Home Login" not in result
    assert "Buy Now!" not in result
    assert "Copyright 2026" not in result


def test_build_article_markdown_embeds_article_url():
    md = build_article_markdown(
        title="How to Add YouTube",
        url="https://support.example.com/hc/en-us/articles/42",
        updated_at="2026-12-01T00:00:00Z",
        body_md="Step 1: Open Apps.",
    )
    assert "# How to Add YouTube" in md
    assert "Article URL: https://support.example.com/hc/en-us/articles/42" in md
    assert "Step 1: Open Apps." in md


def test_slugify_generates_safe_filename():
    assert (
        slugify("How to Add a YouTube Video?!", "12345")
        == "12345-how-to-add-a-youtube-video"
    )


def test_estimate_chunks_respects_overlap():
    short_text = "Hello world " * 20
    long_text = "word " * 1000
    assert estimate_chunks("", 400, 50) == 0
    assert estimate_chunks(short_text, 400, 50) == 1
    assert estimate_chunks(long_text, 400, 50) >= 3


def test_delta_sync_handles_added_updated_skipped():
    a_skip = Article(
        "1", "1-skip", "Skip", "https://u/1", "2026-01-01", "same", compute_hash("same")
    )
    a_upd = Article(
        "2",
        "2-upd",
        "Upd",
        "https://u/2",
        "2026-01-02",
        "new body",
        compute_hash("new body"),
    )
    a_add = Article(
        "3",
        "3-add",
        "Add",
        "https://u/3",
        "2026-01-03",
        "brand new",
        compute_hash("brand new"),
    )

    mock_client = MagicMock()
    mock_client.file_search_stores.documents.list.return_value = [
        SimpleNamespace(
            name="fileSearchStores/test/documents/doc_1",
            custom_metadata=[
                SimpleNamespace(key="article_id", string_value="1"),
                SimpleNamespace(key="content_hash", string_value=a_skip.content_hash),
            ],
        ),
        SimpleNamespace(
            name="fileSearchStores/test/documents/doc_2",
            custom_metadata=[
                {"key": "article_id", "string_value": "2"},
                {"key": "content_hash", "string_value": "old_hash"},
            ],
        ),
    ]
    mock_client.file_search_stores.upload_to_file_search_store.side_effect = [
        SimpleNamespace(
            done=True,
            error=None,
            response=SimpleNamespace(
                document_name="fileSearchStores/test/documents/doc_2_new"
            ),
        ),
        SimpleNamespace(
            done=True,
            error=None,
            response=SimpleNamespace(
                document_name="fileSearchStores/test/documents/doc_3_new"
            ),
        ),
    ]

    syncer = FileSearchStoreSyncer(
        client=mock_client,
        file_search_store_name="fileSearchStores/test",
        poll_interval=0.0,
    )
    stats = syncer.sync([a_skip, a_upd, a_add])

    assert stats.skipped == 1
    assert stats.updated == 1
    assert stats.added == 1
    assert stats.files_embedded == 2
    assert stats.chunks_embedded >= 2
    mock_client.file_search_stores.documents.delete.assert_called_once_with(
        name="fileSearchStores/test/documents/doc_2",
        config={"force": True},
    )


def test_resolve_store_name_reuses_existing_or_creates():
    mock_client = MagicMock()
    mock_client.file_search_stores.list.return_value = [
        SimpleNamespace(
            name="fileSearchStores/existing123", display_name="kb-support-docs"
        )
    ]

    syncer = FileSearchStoreSyncer(client=mock_client, display_name="kb-support-docs")
    assert syncer.resolve_store_name() == "fileSearchStores/existing123"
    mock_client.file_search_stores.create.assert_not_called()

    mock_client.file_search_stores.list.return_value = []
    mock_client.file_search_stores.create.return_value = SimpleNamespace(
        name="fileSearchStores/new456", display_name="kb-support-docs"
    )
    syncer2 = FileSearchStoreSyncer(client=mock_client, display_name="kb-support-docs")
    assert syncer2.resolve_store_name() == "fileSearchStores/new456"
    mock_client.file_search_stores.create.assert_called_once()
