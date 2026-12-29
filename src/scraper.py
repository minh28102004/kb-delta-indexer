from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup
from markdownify import markdownify as md

logger = logging.getLogger(__name__)

NOISE_TAGS = ["script", "style", "nav", "header", "footer", "aside", "noscript", "form"]
NOISE_SELECTORS = [
    ".advertisement",
    ".ads",
    ".ad-banner",
    ".breadcrumbs",
    ".nav",
    ".cookie-banner",
]


@dataclass
class Article:
    article_id: str
    slug: str
    title: str
    url: str
    updated_at: str
    markdown: str
    content_hash: str


def slugify(text: str, article_id: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    clean = clean[:80] or "article"
    return f"{article_id}-{clean}"


def clean_html_to_markdown(html: str) -> str:
    soup = BeautifulSoup(html or "", "html.parser")

    for tag_name in NOISE_TAGS:
        for tag in soup.find_all(tag_name):
            tag.decompose()

    for selector in NOISE_SELECTORS:
        for tag in soup.select(selector):
            tag.decompose()

    # Ensure <pre> blocks wrap content in <code> so markdownify outputs fenced blocks
    for pre in soup.find_all("pre"):
        if not pre.find("code"):
            code_tag = soup.new_tag("code")
            code_tag.string = pre.get_text()
            pre.clear()
            pre.append(code_tag)

    raw_md = md(
        str(soup),
        heading_style="ATX",
        bullets="-",
        code_language="",
        strip=["img"],
    )

    lines = [line.rstrip() for line in raw_md.splitlines()]
    normalized = "\n".join(lines)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized).strip()
    return normalized


def build_article_markdown(title: str, url: str, updated_at: str, body_md: str) -> str:
    return (
        f"# {title}\n\n"
        f"Article URL: {url}\n"
        f"Last Updated: {updated_at}\n\n"
        f"---\n\n"
        f"{body_md}\n"
    )


def compute_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _parse_zendesk_article(item: dict[str, Any]) -> Article | None:
    if item.get("draft") or not item.get("body"):
        return None

    article_id = str(item["id"])
    title = (item.get("title") or "Untitled").strip()
    url = (item.get("html_url") or "").strip()
    updated_at = (item.get("updated_at") or "").strip()

    body_md = clean_html_to_markdown(item["body"])
    if not body_md:
        return None

    full_md = build_article_markdown(title, url, updated_at, body_md)
    return Article(
        article_id=article_id,
        slug=slugify(title, article_id),
        title=title,
        url=url,
        updated_at=updated_at,
        markdown=full_md,
        content_hash=compute_hash(full_md),
    )


def fetch_articles(base_url: str, max_articles: int = 40) -> list[Article]:
    session = requests.Session()
    session.headers.update({"User-Agent": "KB-Delta-Indexer/1.0"})

    collected: dict[str, Article] = {}

    # 1) Prefetch YouTube-related articles so key support workflows are always covered
    search_url = f"{base_url}/api/v2/help_center/articles/search.json"
    try:
        resp = session.get(
            search_url, params={"query": "youtube", "per_page": 10}, timeout=20
        )
        resp.raise_for_status()
        for item in resp.json().get("results", []):
            art = _parse_zendesk_article(item)
            if art:
                collected[art.article_id] = art
    except requests.RequestException as exc:
        logger.warning("YouTube search prefetch skipped: %s", exc)

    # 2) Paginate published Help Center articles ordered by most recently updated
    next_url: str | None = (
        f"{base_url}/api/v2/help_center/en-us/articles.json"
        f"?per_page=50&sort_by=updated_at&sort_order=desc"
    )
    while next_url and len(collected) < max_articles:
        resp = session.get(next_url, timeout=20)
        resp.raise_for_status()
        payload = resp.json()

        for item in payload.get("articles", []):
            if len(collected) >= max_articles:
                break
            art = _parse_zendesk_article(item)
            if art and art.article_id not in collected:
                collected[art.article_id] = art

        next_url = payload.get("next_page")

    articles = list(collected.values())[:max_articles]
    logger.info("Scraped and normalized %d articles from %s", len(articles), base_url)
    return articles


def save_articles_to_disk(articles: list[Article], output_dir: str) -> list[Path]:
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    for art in articles:
        file_path = out_path / f"{art.slug}.md"
        file_path.write_text(art.markdown, encoding="utf-8")
        saved.append(file_path)
    return saved
