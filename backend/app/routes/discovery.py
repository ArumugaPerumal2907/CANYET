from __future__ import annotations

from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Query

router = APIRouter(prefix="/api/discovery", tags=["Book Discovery"])

OPEN_LIBRARY_SEARCH = "https://openlibrary.org/search.json"
FIELDS = ",".join(
    [
        "key",
        "title",
        "author_name",
        "first_publish_year",
        "edition_count",
        "cover_i",
        "isbn",
        "language",
        "has_fulltext",
        "public_scan_b",
        "ia",
    ]
)


def _normalise_work(item: dict[str, Any]) -> dict[str, Any] | None:
    key = item.get("key")
    title = item.get("title")
    if not isinstance(key, str) or not key.startswith("/works/") or not isinstance(title, str):
        return None

    cover_id = item.get("cover_i")
    authors = item.get("author_name") or []
    if not isinstance(authors, list):
        authors = []

    # Availability indicators are catalogue hints only. They are not proof
    # that CANYET may reproduce or distribute the work.
    has_scan_hint = bool(item.get("public_scan_b") or item.get("ia"))
    return {
        "key": key,
        "title": title,
        "authors": [str(author) for author in authors[:5]],
        "first_publish_year": item.get("first_publish_year"),
        "edition_count": item.get("edition_count"),
        "cover_id": cover_id if isinstance(cover_id, int) else None,
        "languages": [str(code) for code in (item.get("language") or [])[:12]],
        "has_fulltext_hint": bool(item.get("has_fulltext")),
        "public_scan_hint": has_scan_hint,
        "metadata_url": f"https://openlibrary.org{key}",
        "cover_url": (
            f"https://covers.openlibrary.org/b/id/{cover_id}-M.jpg"
            if isinstance(cover_id, int)
            else None
        ),
        "availability_note": (
            "An Open Library scan/availability indicator exists. Check the specific edition and its access terms."
            if has_scan_hint
            else "Catalogue metadata only. CANYET does not have the book file from this result."
        ),
    }


@router.get("/search")
async def search_books(
    q: str = Query(..., min_length=2, max_length=120),
    page: int = Query(1, ge=1, le=50),
    limit: int = Query(12, ge=1, le=20),
):
    query = q.strip()
    if len(query) < 2:
        raise HTTPException(status_code=422, detail="Enter at least two characters to search the catalogue.")

    params = {
        "q": query,
        "page": page,
        "limit": limit,
        "fields": FIELDS,
    }
    headers = {"User-Agent": "CANYET/0.4 (book-discovery; https://github.com/ArumugaPerumal2907/CANYET)"}

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(12.0, connect=5.0), headers=headers) as client:
            response = await client.get(OPEN_LIBRARY_SEARCH, params=params)
        response.raise_for_status()
        payload = response.json()
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="Open Library search timed out. Try again.")
    except httpx.HTTPStatusError as error:
        raise HTTPException(
            status_code=502,
            detail=f"Open Library returned HTTP {error.response.status_code}.",
        )
    except (httpx.HTTPError, ValueError):
        raise HTTPException(status_code=502, detail="Open Library is temporarily unavailable.")

    raw_docs = payload.get("docs", []) if isinstance(payload, dict) else []
    works = [
        work
        for raw in raw_docs
        if isinstance(raw, dict)
        if (work := _normalise_work(raw)) is not None
    ]
    total = payload.get("num_found", payload.get("numFound", 0)) if isinstance(payload, dict) else 0

    return {
        "success": True,
        "query": query,
        "page": page,
        "limit": limit,
        "total_results": int(total or 0),
        "provider": "Open Library Search API",
        "results": works,
        "notice": "Search results are bibliographic metadata. Availability and reuse rights must be checked for each edition.",
    }
