# CANYET Platform Baseline v0.4.0-rc1 (installer patch v3)

**Product:** CANYET â€” You still can.
**Release type:** Additive platform foundation / release candidate
**Target branch:** `day3-editorial-ui`
**Parent commit:** `db97828` (`feat(day3): integrate local Semantica semantic engine`)
**Date:** 28 December 2026

## Product lock

CANYET is a book-independent connected reading and personal knowledge platform. A book or document is an input to the platform, not the product's subject boundary. `Enangal` remains the first test document only.

The core product loop is:

**Discover or upload â†’ Read â†’ Ask â†’ Capture â†’ Connect â†’ Revisit.**

## Architecture decisions locked for this release candidate

1. **Preserve the existing backend and database.** The existing `books`, `pages`, reader-state, OCR, knowledge graph and knowledge-board tables remain the current persistence layer. Existing `/api/books`, `/api/reader`, `/api/knowledge-graph` and `/api/knowledge-board` contracts are retained. `book_id` continues to identify one uploaded PDF/document record in the current implementation. No table rename or destructive migration is part of v0.4.
2. **PDF is the only supported upload format in v0.4.** Native PDF text is extracted page by page at upload time when available. Scanned/image-only pages require an explicit OCR action. EPUB, DOCX, HTML, image bundles and other formats are future ingestion adapters, not current capabilities.
3. **Discovery is metadata, not access.** Explore uses the Open Library Search API through a small FastAPI proxy. Results link to Open Library edition/work records. A metadata result, `has_fulltext` hint or scan hint is not proof of free access, CANYET possession, or permission to redistribute a book.
4. **Knowledge Graph and Knowledge Blackboard are two views of the same records.** v0.4 uses React Flow for a full-screen navigable canvas, custom evidence/card nodes, edges, minimap, controls, optional inspector and saved node positions. Graph mode shows source-linked graph records; Blackboard mode reduces the view to concepts and personal learning records. It does not duplicate or migrate board data.
5. **Evidence and interpretation remain separate.** Extracted source records, model-proposed relationships and reader-created cards/links are labelled separately. Suggested AI relationships remain reviewable and unconfirmed until the reader confirms them. Personal connections require a rationale.
6. **Keep local Semantica + Ollama as the extraction baseline.** The current default configuration is Semantica 0.7.0 with local `qwen3:1.7b`. The engine status endpoint is diagnostic; it does not itself run inference. Graph extraction is explicitly triggered by the reader.
7. **Sarvam operations remain intentional.** The Mentor endpoint is called only when a reader submits a question. Existing OCR submission remains explicitly confirmed before paid work. v0.4 does not silently trigger OCR, translation, embeddings, TTS, STT or hosted graph extraction during upload or graph build.
8. **Single local reader only.** The existing fixed `local-reader` owner namespace is prototype-only. Authentication and `user_id` ownership are required before multi-user release. Do not advertise private multi-user isolation yet.

## v0.4 implementation scope

### Included in the patch

- Replace fixed-coordinate SVG board with a React Flow workspace.
- Provide `Knowledge graph` and `Blackboard` views over the same backend records.
- Provide pan, zoom, fit, minimap, draggable nodes and save position to the existing positions endpoint.
- Make the inspector optional and contextual so it no longer permanently consumes canvas width.
- Add a CSS full-screen workspace mode, including Escape-to-exit.
- Preserve add/edit/delete personal cards, saved relationship actions, source evidence review and contextual Mentor.
- Make local LLM mode the initial extraction selection and prevent a `local_llm` build when the semantic status is not ready.
- Add `/api/discovery/search` as an Open Library Search API proxy.
- Add remote book metadata search to Explore while keeping curated sample titles explicitly labelled.
- Explain in the upload UI that PDF upload does not automatically trigger paid OCR, translation or AI processing.
- Install React Flow using `npm install @xyflow/react --save-exact`, recording the exact resolved version in `package.json` and `package-lock.json` during installation.

### Explicitly not included / not claimed

- Automatic OCR for every scanned page. The existing OCR operation is separately invoked and may incur provider charges.
- Sarvam translation, document translation, embeddings, speech input, text-to-speech or voice agents in the reading UI.
- A cross-book canonical concept resolver or vector-backed retrieval index.
- General file ingestion beyond PDF.
- User authentication, per-user storage isolation, sharing permissions, community or public publishing.
- Automatic import/download of third-party catalogue search results.
- Full production readiness or measured Tamil semantic accuracy.

## Provider evaluation plan (not enabled automatically)

| Capability | Candidate | Intended use | Release status |
|---|---|---|---|
| Document OCR and structure | Sarvam Vision / Document AI | Scanned Tamil/Indic PDFs, tables and structured extraction | Existing OCR flow remains opt-in; broader integration pending |
| Translation | Mayura / Sarvam-Translate | Passage or document translation, retaining original text | Research candidate; not called by this patch |
| Multilingual reasoning | Sarvam 105B | Mentor reasoning and difficult multilingual questions | Existing Mentor integration; explicit user question only |
| Semantic retrieval | EmbeddingGemma 2 | Cross-passage and cross-book similarity search | Benchmark candidate; not enabled |
| Speech to text | Saaras v4 | Voice-based questions and reading interaction | Future |
| Text to speech | Bulbul v4 Flash | Listen to original/translated passages | Future |
| Local extraction | Semantica 0.7.0 + Ollama Qwen3 1.7B | Local entity and relation candidate extraction | Current configured baseline; quality must be evaluated |

All hosted provider work must have an explicit action, clear usage disclosure, error state, and no implicit billing triggered by opening a book.

## Acceptance checks before the version is locked as v0.4.0

1. Run the installer on the local `day3-editorial-ui` working tree.
2. `npm run build` passes and the exact React Flow dependency is recorded in the lockfile.
3. Backend `compileall` passes.
4. `GET /api/knowledge-graph/semantic-status` still reports the local model correctly.
5. `GET /api/discovery/search?q=ponniyin%20selvan` returns normalized metadata or a clear upstream error.
6. Search a Tamil and an English title in Explore; verify external results open Open Library, not the CANYET reader.
7. Open `/graph`; pan, zoom, fit view, use minimap, switch modes, open/close inspector and enter/exit full screen.
8. Move an existing node, refresh the page and verify its position persists.
9. Add a personal card, connect two items with a rationale, reload and verify both persist.
10. Rebuild the graph for the existing sample book and another uploaded PDF; verify counts and evidence are scoped to the correct document.
11. Confirm no new automatic Sarvam request occurs on upload, page open, discovery search or graph load.
12. Confirm no `.env`, SQLite database, uploaded PDF, OCR file or backup is staged.

Only after these checks should the release candidate be tagged/committed as `v0.4.0`. Do not merge into `main` just because the frontend build passes.

## Installation

Run `Apply-CANYET-Platform-v0.4.ps1 -ProjectRoot "E:\sarvam"` from an extracted patch folder. The installer backs up every changed source/package file, applies the additions, installs React Flow exactly, runs the frontend production build and Python syntax validation, and restores source/package files on validation failure. It does not access the user's `.env`, SQLite database, uploaded documents, OCR results or Git history.


## React Flow dependency baseline

- `@xyflow/react`: 13.1.0, exact-pinned.
- The `onNodesChange` and `onEdgesChange` handlers use React Flow 13 `NodeChangeset` / `EdgeChangeset` callback types.
