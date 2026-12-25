import os
import httpx
from dotenv import load_dotenv

load_dotenv("backend/.env", override=True)

SARVAM_API_KEY = os.getenv("SARVAM_API_KEY")
SARVAM_URL = "https://api.sarvam.ai/v2/chat/completions"


async def ask_reading_mentor(
    book_title: str,
    chapter_title: str,
    passage: str,
    question: str,
    history: list | None = None,
):
    if not SARVAM_API_KEY:
        raise RuntimeError("SARVAM_API_KEY is not configured.")

    system_prompt = f"""
You are CONNECT Mentor, an intelligent and patient digital librarian.

Your purpose is to help readers understand books, connect ideas,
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

    messages = [
        {
            "role": "system",
            "content": system_prompt
        }
    ]

    for item in (history or [])[-8:]:
        if item.get("role") in ("user", "assistant"):
            messages.append({
                "role": item["role"],
                "content": str(item.get("content", ""))[:4000]
            })

    messages.append({
        "role": "user",
        "content": question
    })

    payload = {
        "model": "sarvam-105b",
        "messages": messages,
        "temperature": 0.6,
        "reasoning_effort": "none",
        "max_tokens": 1200,
        "stream": False
    }

    headers = {
        "api-subscription-key": SARVAM_API_KEY,
        "Content-Type": "application/json"
    }

    async with httpx.AsyncClient(timeout=90.0) as client:
        response = await client.post(
            SARVAM_URL,
            headers=headers,
            json=payload
        )

    if response.status_code != 200:
        raise httpx.HTTPStatusError(
            f"Sarvam API returned {response.status_code}",
            request=response.request,
            response=response
        )

    data = response.json()

    choices = data.get("choices", [])

    if not choices:
        raise RuntimeError("Sarvam returned no completion choices.")

    choice = choices[0]
    message = choice.get("message", {})
    answer = message.get("content")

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
        "usage": data.get("usage", {})
    }
