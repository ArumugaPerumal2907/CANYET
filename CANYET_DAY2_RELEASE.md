# CANYET — Day 2 Release

## Release objective

Day 2 establishes the first usable reading-engine workflow while preserving the existing CANYET workspace and Day 1 Sarvam Mentor integration.

## Included in the Day 2 candidate

- FastAPI book upload and library listing.
- PDF storage outside Git and a PDF reader entry point.
- OCR page retrieval for pages already imported into the local database.
- Reading progress persisted in SQLite.
- Reader bookmarks and personal notes persisted in SQLite.
- Page-aware Mentor request wiring for uploaded-book passages, subject to a successful live API check.
- Existing CANYET curated-book workspace remains available as a prototype experience.

## Pre-launch acceptance checks

1. `GET /` returns HTTP 200.
2. `GET /api/books` returns the uploaded book.
3. `GET /api/books/{book_id}/pages/3` returns the imported OCR page content.
4. `GET /api/reader/{book_id}/state` returns persisted progress, bookmarks and notes.
5. The browser can open the uploaded PDF and navigate to page 3.
6. Changing the reader page persists progress after refresh.
7. The frontend production build succeeds.
8. Runtime data, uploaded PDFs and secrets are excluded from Git.

## Explicit limitations — do not overstate these

- The sample curated-book passages are demonstration content, not verified full book text.
- The scanned sample PDF currently has OCR results imported for pages 1–5 only; pages 6–82 remain pending.
- No additional paid OCR request is part of this release.
- Reader-state persistence is currently a local prototype profile. User authentication and per-user ownership are not yet implemented.
- Knowledge Graph and Community are product placeholders until their data models and workflows are implemented.
- OCR output may contain recognition errors and should not be represented as perfect transcription.

## Release boundary

This is a Day 2 prototype milestone, not a public production launch. Do not include `backend/data/`, `backend/storage/`, `.env` files, API keys, or user-uploaded documents in the Git commit.
