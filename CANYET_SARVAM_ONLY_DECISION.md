# CANYET Sarvam-only inference decision

**Target branch:** `feature/sarvam-only-knowledge-workspace`  
**Required local checkpoint:** `e910675` (`checkpoint: preserve pre-Sarvam-only development work`)  
**Provider policy:** Sarvam-hosted AI inference only.

## Provider boundary

- AI Mentor and Knowledge Graph extraction use the Sarvam V2 Chat Completions API.
- Document OCR uses Sarvam Document AI. No local language model is used for OCR or other inference paths.
- Knowledge Graph extraction uses model ID `sarvam-105b`.
- The Knowledge Graph route has no `auto`, `local_llm`, `pattern`, or local-fallback request parameters.
- The graph persistence module retains deterministic text cleanup, evidence anchoring, SQLite operations and relationship review, but removes its Ollama/Qwen/Semantica inference entry points.
- Cross-book exact-surface indexing remains deterministic. It compares normalized labels and entity types; it does not perform model inference or claim synonym, translation, or semantic equivalence.
- A Sarvam error stops the build. There are no retry loops or automatic provider switches.

## Request and credit controls

A graph build submits one request per eligible source passage. The default maximum is 25 passages per document per build; the API accepts an explicit limit up to 100. Eligible sources include page OCR/native text, saved reader notes and bookmarked excerpts. The frontend discloses that this text will be sent to Sarvam (the PDF binary itself is not uploaded by graph extraction), asks for confirmation before submission and displays the maximum number of potential API requests across the selected documents.

The status endpoint reports whether `SARVAM_API_KEY` is configured. It does not send a paid probe request and does not claim the remote service is healthy. Actual availability is verified only when the user starts extraction.

The key is read at request time. A process environment variable takes precedence; otherwise the service loads `backend/.env` without overriding existing environment variables. The key is never returned to the frontend.

## Evidence and persistence

- Sarvam proposes entities and relationships in a structured JSON response.
- Entity labels must be anchored to literal source text.
- Relationship endpoints must be among the validated entities and co-occur in one source sentence or a bounded same-paragraph OCR span.
- Only allow-listed predicates and minimum confidence thresholds are accepted.
- Model confidence is recorded as self-assessment, not a calibrated probability.
- New graph data is persisted only after all requested Sarvam calls complete successfully. Missing source text, malformed output, provider errors, timeouts, and rate limits leave the previously persisted graph unchanged.
- Suggested relationships remain reviewable. User-confirmed relationships and Blackboard records are preserved.

## Features preserved

- Existing Knowledge Graph database tables and source provenance.
- Existing reader pages, OCR data, bookmarks and notes.
- Existing Blackboard cards, personal links and saved positions.
- Cross-book exact-match routes, index service and review candidates.
- Existing OCR utilities and the separate UI reference directory.

The installer does not edit `.env`, SQLite databases, uploaded PDFs, OCR output files, virtual environments, or the `_ui_reference` directory.

## Acceptance checks

1. Backend modules compile.
2. Backend tests pass, including cross-book behaviour, Sarvam structured-output validation, no-retry behaviour, and transaction preservation after an API failure.
3. Frontend TypeScript compilation and production build pass.
4. `GET /api/knowledge-graph/semantic-status` reports `provider = sarvam` and `selected_model = sarvam-105b` without making an API request.
5. Graph build requests cannot select a local provider.
6. With the Ollama process stopped, the graph's only AI extraction provider remains Sarvam.
7. Existing user-confirmed graph relationships and Blackboard content remain intact.

## Apply and commit policy

The installer requires the exact feature branch and checkpoint, and a clean working tree. It creates a timestamped backup, modifies only the listed source/test/documentation files, runs tests and the frontend build, and restores the previous files automatically if validation fails. It does not commit, push, or merge. Review `git diff` and manually test the browser workflow before committing.


## Additional safeguards after v3 audit

- The graph-build API requires `confirm_sarvam_processing: true`; requests that omit it are rejected before any Sarvam call. The frontend sends this field only after its explicit confirmation dialog is accepted.
- The AI Mentor retains `reasoning_effort: none`, matching its pre-migration configuration and avoiding an unintentional change to Mentor reasoning-token usage. Graph extraction currently leaves Sarvam-105B reasoning enabled.
- **Known cost limitation:** graph extraction does not yet cache successful per-source responses. If a later source fails after earlier requests succeeded, the graph remains unchanged, but manually retrying the build will submit those earlier sources again and may consume additional credits. Use small source limits for initial testing; add content-hash caching before repeated large-document runs.
