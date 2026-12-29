import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str
    file_search_store_name: str | None
    file_search_store_display_name: str
    zendesk_base_url: str
    max_articles: int
    output_dir: str
    chunk_max_tokens: int
    chunk_overlap_tokens: int

    @classmethod
    def from_env(cls) -> "Settings":
        api_key = (
            os.getenv("GEMINI_API_KEY")
            or os.getenv("GOOGLE_API_KEY")
            or os.getenv("API_KEY")
        )
        if not api_key:
            raise ValueError(
                "Missing GEMINI_API_KEY (or GOOGLE_API_KEY / API_KEY) environment variable."
            )

        return cls(
            gemini_api_key=api_key,
            file_search_store_name=os.getenv("FILE_SEARCH_STORE_NAME") or None,
            file_search_store_display_name=os.getenv(
                "FILE_SEARCH_STORE_DISPLAY_NAME", "kb-support-docs"
            ),
            zendesk_base_url=os.getenv(
                "ZENDESK_BASE_URL", "https://support.optisigns.com"
            ).rstrip("/"),
            max_articles=int(os.getenv("MAX_ARTICLES", "40")),
            output_dir=os.getenv("OUTPUT_DIR", "data/articles"),
            chunk_max_tokens=int(os.getenv("CHUNK_MAX_TOKENS", "400")),
            chunk_overlap_tokens=int(os.getenv("CHUNK_OVERLAP_TOKENS", "50")),
        )
