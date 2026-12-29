"""Quick sanity-check script for querying the synced Gemini File Search Store."""

import os
import sys

from dotenv import load_dotenv
from google import genai
from google.genai import types

SYSTEM_PROMPT = (
    "You are OptiBot, the customer-support bot for OptiSigns.com.\n"
    "Tone: helpful, factual, concise.\n"
    "Only answer using the uploaded docs.\n"
    "Max 5 bullet points; else link to the doc.\n"
    'Cite up to 3 "Article URL:" lines per reply.'
)

DEFAULT_QUESTION = "How do I add a YouTube video?"


def main() -> int:
    load_dotenv()

    api_key = (
        os.getenv("GEMINI_API_KEY")
        or os.getenv("GOOGLE_API_KEY")
        or os.getenv("API_KEY")
    )
    store_name = os.getenv("FILE_SEARCH_STORE_NAME")
    model_name = os.getenv("GEMINI_MODEL")
    question = " ".join(sys.argv[1:]).strip() or DEFAULT_QUESTION

    if not api_key:
        print("Error: Missing GEMINI_API_KEY in .env.")
        return 1
    if not store_name:
        print("Error: Missing FILE_SEARCH_STORE_NAME in .env. Run `python main.py` first.")
        return 1

    client = genai.Client(api_key=api_key)

    if not model_name:
        print("Error: Missing GEMINI_MODEL in .env.")
        print("Set GEMINI_MODEL to a current Flash model ID available to your key.")
        try:
            flash_models = []
            for m in client.models.list():
                name = getattr(m, "name", "")
                actions = getattr(m, "supported_actions", None) or []
                if "flash" in name.lower() and (
                    not actions or "generateContent" in actions
                ):
                    flash_models.append(name.removeprefix("models/"))
            if flash_models:
                print("Available Flash models on your key:")
                for fm in flash_models[:10]:
                    print(f"  - {fm}")
        except Exception as exc:
            print(f"(Could not list models automatically: {exc})")
        return 1

    print(f"Model: {model_name}")
    print(f"Store: {store_name}")
    print(f"Question: {question}\n" + "-" * 60)

    response = client.models.generate_content(
        model=model_name,
        contents=question,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=[
                types.Tool(
                    file_search=types.FileSearch(
                        file_search_store_names=[store_name]
                    )
                )
            ],
        ),
    )
    print(response.text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
