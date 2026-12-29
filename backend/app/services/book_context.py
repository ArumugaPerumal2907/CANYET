from __future__ import annotations

import math
import re
import sqlite3
from collections import Counter
from typing import Any

from app.services.library import DB_PATH, get_book

_TOKEN = re.compile(r"[^\W_]{2,}", re.UNICODE)
_STOP = {
    "the", "and", "for", "are", "but", "not", "you", "your", "this", "that",
    "with", "from", "what", "when", "where", "which", "who", "why", "how",
    "does", "did", "was", "were", "can", "could", "would", "should", "have",
    "has", "had", "into", "about", "there", "their", "them", "they", "then",
    "than", "also", "some", "any", "all", "its", "our", "out", "use", "using",
}


def _tokens(text: str) -> list[str]:
    return [token.casefold() for token in _TOKEN.findall(text or "") if token.casefold() not in _STOP]


def retrieve_related_pages(
    book_id: str,
    question: str,
    current_page: int | None = None,
    limit: int = 4,
    max_chars: int = 7600,
) -> dict[str, Any]:
    """Retrieve same-book page excerpts with deterministic BM25 lexical ranking.

    This is ordinary text retrieval, not an LLM, embedding model, NER system,
    or semantic fallback. The current page is supplied separately by the reader.
    """
    if not get_book(book_id):
        raise ValueError("Book not found.")

    with sqlite3.connect(DB_PATH, timeout=15) as conn:
        rows = conn.execute(
            "SELECT page_number, content FROM pages WHERE book_id = ? AND TRIM(content) <> '' ORDER BY page_number",
            (book_id,),
        ).fetchall()

    documents = [
        {"page": int(row[0]), "content": str(row[1] or "").strip(), "tokens": _tokens(str(row[1] or ""))}
        for row in rows
        if str(row[1] or "").strip()
    ]
    documents = [doc for doc in documents if doc["page"] != current_page]
    if not documents or limit < 1:
        return {"passage": "", "page_numbers": []}

    query_terms = _tokens(question)
    scores: dict[int, float] = {}
    if query_terms:
        n = len(documents)
        lengths = [len(doc["tokens"]) for doc in documents]
        avg_len = sum(lengths) / max(n, 1)
        document_frequency: Counter[str] = Counter()
        for doc in documents:
            document_frequency.update(set(doc["tokens"]))
        for doc in documents:
            counts = Counter(doc["tokens"])
            doc_len = len(doc["tokens"])
            score = 0.0
            for term in query_terms:
                tf = counts.get(term, 0)
                if not tf:
                    continue
                df = document_frequency.get(term, 0)
                idf = math.log(1.0 + (n - df + 0.5) / (df + 0.5))
                denominator = tf + 1.5 * (1.0 - 0.75 + 0.75 * doc_len / max(avg_len, 1.0))
                score += idf * (tf * 2.5) / denominator
            scores[doc["page"]] = score

    if not query_terms or not any(score > 0 for score in scores.values()):
        documents.sort(key=lambda doc: (abs(doc["page"] - current_page) if current_page else doc["page"], doc["page"]))
    else:
        documents.sort(key=lambda doc: (-scores.get(doc["page"], 0.0), doc["page"]))

    selected = documents[:limit]
    blocks: list[str] = []
    page_numbers: list[int] = []
    used = 0
    for doc in selected:
        remaining = max_chars - used
        if remaining < 250:
            break
        allowance = min(2100, remaining - 40)
        content = doc["content"]
        if len(content) > allowance:
            lower = content.casefold()
            hits = [lower.find(term) for term in query_terms if lower.find(term) >= 0]
            start = max(0, (min(hits) - allowance // 3)) if hits else 0
            content = content[start:start + allowance]
            if start:
                content = "???" + content
            if start + allowance < len(doc["content"]):
                content += "???"
        block = f"[Page {doc['page']}]\n{content}"
        blocks.append(block)
        page_numbers.append(doc["page"])
        used += len(block)

    return {"passage": "\n\n".join(blocks), "page_numbers": page_numbers}
