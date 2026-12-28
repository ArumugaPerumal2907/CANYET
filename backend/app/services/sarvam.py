from __future__ import annotations

import os
from pathlib import Path

import httpx
from dotenv import dotenv_values

BACKEND_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
SARVAM_URL = "https://api.sarvam.ai/v2/chat/completions"


def get_backend_setting(name: str, default: str = "") -> str:
    """Resolve one backend setting: process environment first, then backend/.env."""
    process_value = os.getenv(name)
    if process_value is not None and str(process_value).strip():
        return str(process_value).strip()
    file_value = dotenv_values(BACKEND_ENV_FILE).get(name)
    if file_value is not None and str(file_value).strip():
        return str(file_value).strip()
    return default


def get_sarvam_api_key() -> str:
    """Read the Sarvam key at call time; process env takes precedence over backend/.env."""
    key = get_backend_setting("SARVAM_API_KEY")
    if not key:
        raise RuntimeError("SARVAM_API_KEY is not configured.")
    return key

async def ask_reading_mentor(
    book_title: str,
    chapter_title: str,
    passage: str,
    question: str,
    history: list | None = None,
):
    api_key = get_sarvam_api_key()

    system_prompt = f"""
You are CANYET Mentor, an intelligent and patient digital librarian.

Your purpose is to help readers understand books, CANYET ideas,
and learn through familiar explanations.

BOOK: {book_title}
CHAPTER: {chapter_title}

SELECTED BOOK PASSAGE:
---
{passage}
---

YOUR RESPONSIBILITIES:

1. Explain concepts clearly and naturally.
2. Use familiar real-world examples and analogies.
3. Support Tamil, English and natural Tanglish.
4. Connect ideas to relevant everyday experiences.
5. Distinguish the author's ideas from your interpretation.
6. Never invent quotations or page references.
7. If the passage lacks sufficient evidence, acknowledge it.
8. Keep conversational answers concise but meaningful.
9. Act like an experienced librarian guiding a curious reader.
10. Encourage further exploration when appropriate.
"""

    messages = [{"role": "system", "content": system_prompt}]
    for item in (history or [])[-8:]:
        if item.get("role") in ("user", "assistant"):
            messages.append({
                "role": item["role"],
                "content": str(item.get("content", ""))[:4000],
            })
    messages.append({"role": "user", "content": question})

    payload = {
        "model": "sarvam-105b",
        "messages": messages,
        "temperature": 0.6,
        "reasoning_effort": "none",
        "max_tokens": 1200,
        "stream": False,
    }
    headers = {
        "api-subscription-key": api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    async with httpx.AsyncClient(timeout=90.0) as client:
        response = await client.post(SARVAM_URL, headers=headers, json=payload)

    if not response.is_success:
        raise httpx.HTTPStatusError(
            f"Sarvam API returned {response.status_code}",
            request=response.request,
            response=response,
        )

    data = response.json()
    choices = data.get("choices", [])
    if not choices:
        raise RuntimeError("Sarvam returned no completion choices.")

    choice = choices[0]
    answer = (choice.get("message") or {}).get("content")
    if not answer or not str(answer).strip():
        raise RuntimeError(
            "Sarvam returned an empty answer. "
            f"Finish reason: {choice.get('finish_reason')}. "
            "Check token limits and response metadata."
        )

    return {
        "answer": answer,
        "model": data.get("model", "sarvam-105b"),
        "finish_reason": choice.get("finish_reason"),
        "usage": data.get("usage", {}),
    }
