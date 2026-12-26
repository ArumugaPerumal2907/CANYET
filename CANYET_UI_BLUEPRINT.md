# CANYET — Product UI Blueprint

**Version:** 1.0  
**Date:** 26 December 2026  
**Product line:** *You still can.*  
**Supporting line:** *Read. Question. Connect. Discover.*

## 1. Purpose and product principles

CANYET is a connected digital library and knowledge platform. It is not simply a PDF viewer with an AI chat panel. The primary loop is:

**Discover a book → Read a passage → Ask a question → Save an insight → Connect ideas → Share with readers.**

The UI must make this journey understandable without forcing every capability onto one screen.

Product principles:

1. **One library, two content origins.** Curated catalogue entries and user-uploaded documents appear in the same library, but their source and reading capabilities are explicit. A curated placeholder/sample chapter must never be presented as a real digitised book.
2. **Reader first.** Opening a book launches a dedicated reading workspace. Reading controls belong to the reader, not to the general dashboard.
3. **Context follows the passage.** A selected passage retains its book, page, source and selection range when sent to Mentor, saved as a note, or shared.
4. **Features have honest states.** A control is either functional, a clearly labelled prototype, or visibly planned. No dead-end buttons and no implied functionality.
5. **Progressive complexity.** The first screen offers the common actions. Advanced filters and settings appear when needed.
6. **Responsive by design.** The sidebar, book grids, reader panels and activity feed adapt to tablet and mobile rather than merely shrinking.

## 2. Reference products and how CANYET should use them

| Reference | Use as a pattern library for | Do not copy blindly |
|---|---|---|
| [BookOrbit](https://github.com/bookorbit/bookorbit) · [Dashboard](https://bookorbit.app/dashboard) · [Book details](https://bookorbit.app/book-details) | Dashboard cards and shelves, grid/list/table library views, book-detail tabs, reader settings, reading analytics and annotation hub | It is a Vue application and uses a dark, self-hosted-library visual identity. CANYET remains React + TypeScript with its own editorial identity. Its repository is AGPL-3.0; do not transplant code without an explicit licence decision. |
| [ThinkRead](https://github.com/nikunjsingh93/thinkread-ebook-reader) | Reader typography, themes, margins, font controls, reading position and responsive reading layouts | It is primarily an EPUB reader, not a full connected library/community platform. |
| [BookWyrm](https://www.joinbookwyrm.com/) · [Documentation](https://docs.joinbookwyrm.com/) | Reading status, reviews, quote posts, replies, custom shelves, reading groups and privacy controls | Its repository was archived on 14 December 2026. Use its documented product concepts, not its code as a new foundation. |
| [Library UI](https://github.com/library-fullstack/library-frontend) | React component patterns for profiles, forum/discussion screens, admin and responsive layouts | It is a library-management UI rather than a connected knowledge-reading experience. |

### Design reference captures

- [BookOrbit dashboard](https://bookorbit.app/images/dashboard/dashboard-overview.webp)
- [BookOrbit book details](https://bookorbit.app/images/book-details/details-overview.webp)
- [BookOrbit collections](https://bookorbit.app/images/collections/collection-detail.webp)
- [BookOrbit reader settings](https://bookorbit.app/images/reader/ebook-layout-theme.webp)
- [BookOrbit file formats](https://bookorbit.app/images/book-details/files-tab.webp)

## 3. Information architecture

### Primary sidebar

**WORKSPACE**
- Home
- Discover

**YOUR READING**
- My Library
- Saved Passages

**INTELLIGENCE**
- AI Mentor
- Knowledge Graph *(Planned until graph data and workflows exist)*

**COMMUNITY**
- Community *(Planned until social APIs and user identity exist)*
- Publish a Book *(Upload workflow can be functional for private uploads; public publishing is a separate future capability)*

**ACCOUNT**
- Profile
- Settings

The reader is a focused route/workspace, not a permanent sidebar section. A reader can return to the previous library or book-details screen.

### Global top bar

- Breadcrumb showing the current location.
- Global search for books, authors and (later) saved passages/ideas.
- Keyboard shortcut hint `Ctrl/Cmd + K` only when the command palette is implemented.
- Notifications icon only when notifications exist; otherwise omit it rather than leave a decorative control.
- Profile/avatar menu for Profile, Settings and Sign out (sign-out requires authentication).

## 4. Screen specifications

### 4.1 Home — `/`

**Purpose:** Answer “What should I continue or explore next?”

Content order:
1. Compact welcome header and one primary action: **Find a book**.
2. Continue Reading shelf, rendered only when at least one real reading-progress record exists.
3. Recently Added shelf for user uploads and available curated catalogue records, with origin labels.
4. Saved recently / recent notes preview (only when real saved items exist).
5. Discover Something New, with real catalogue-backed results when catalogue integration exists. Until then, show a clear curated-demo label.
6. Reading activity summary after user-level reading events are implemented.

Actions: Continue reading, view all library books, discover a book, upload a document.

States: loading skeleton; first-use empty state with Upload PDF and Explore catalogue; API error with Retry; populated state. Do not use invented counters such as a fixed “6 books” or “1 connected idea”.

### 4.2 Discover — `/discover`

**Purpose:** Find books and inspect whether a usable digital edition exists.

Toolbar: search by title/author/keyword; category; language; author; sort (relevance, title A–Z, newest); grid/list toggle. Filters should be displayed as chips with a visible Clear all action.

Book card: cover, title, author, publication metadata when known, category, availability/source badge and one primary action. Missing covers use a typographic cover placeholder, not a broken image.

Book detail opens from a card and includes: cover, title, author, description, publication metadata, categories, source/provenance, availability, formats if known, Add to My Library and Read/Open actions only when a readable source exists.

Copyright/availability states: Available in CANYET; user-uploaded/private document; external authorised reader; metadata-only/not available online. Never imply that metadata-only books can be read in CANYET.

### 4.3 My Library — `/library`

**Purpose:** Manage books the reader has saved or uploaded.

Tabs/filters: All; Currently Reading; Want to Read; Completed; Uploaded by Me; Collections. Status tabs become meaningful once shelf/status data is persisted. The first prototype may offer All and Uploaded by Me only.

Toolbar: search in library; status; source; format; sort; Grid/List toggle; Upload PDF.

Book card: cover/placeholder, title, author or “Unknown author”, source badge (Curated / Uploaded), page count when known, reading progress only when persisted, and overflow menu for supported actions.

Empty states: no books; no search results; no uploaded books. Each state needs a relevant next action.

### 4.4 Book details — `/library/:bookId`

A dedicated detail page between a card and reader. Use tabs:
- Overview: cover, title, author, summary, source/provenance, reading status and progress.
- Content: chapters or page availability. For an OCR-backed PDF, show page count and OCR completion status.
- Files: original uploaded file, format, size and upload date; download only if implemented.
- Highlights & Notes: saved items from this book.
- Reading Activity: reading history once it is persisted.

Primary actions: Read/Continue; status selector; Add to collection; Edit metadata for owned uploads. Avoid displaying unsupported sharing/review controls.

### 4.5 Reader — `/reader/:bookId?page=:page&mode=:mode&panel=:panel`

**Purpose:** A calm, dedicated reading workspace.

Layout:
- **Top reader bar:** Back; book title; current page/total; progress; bookmark; display mode; reader settings; full screen.
- **Left rail (collapsible):** table of contents for chapter-based books; page thumbnails/page navigator for PDFs; bookmark list.
- **Center canvas:** document/PDF or OCR text. Preserve page number and current position across refresh.
- **Right utility panel (collapsible):** tabs Mentor, Notes and Highlights. The user can close this panel for distraction-free reading.
- **Bottom/inline navigation:** previous/next page and progress slider where applicable.

PDF-specific behaviour:
- Keep the original PDF as the source-of-record.
- Offer PDF view and OCR Text view as clearly named modes.
- Synchronise selected page between PDF and OCR text modes.
- Since native browser PDF viewers do not expose reliable text-range selection to the app, passage capture should happen in the OCR text view until a dedicated PDF rendering/selection layer is adopted.
- Indicate page OCR status: Available; Pending; Failed; Low confidence/needs review. Do not display blank pages as successful OCR.

Mentor panel:
- Show the active book and page/passage as context chips.
- Use the selected passage when available; otherwise use the current OCR page content.
- Show the source page in each response where applicable.
- Show error, loading and empty states. Do not silently send sample text for an uploaded PDF.

Notes/highlights:
- Bookmark page; highlight selected text; add a personal note; remove an existing item with confirmation where appropriate.
- Keep source book/page information visible for each saved item.

### 4.6 Saved Passages — `/saved`

**Purpose:** Personal knowledge shelf across books.

Toolbar: search saved text/notes; filter by book; filter by tag; sort newest/oldest; toggle Highlights and Notes.

Each item shows: selected text, book title, page number, date saved, note preview and tags. Actions: Open in Reader at source page; Ask Mentor about this passage; edit note; copy; delete. Share is reserved until user identity and privacy rules exist.

Empty state explains how to select text in the OCR reading view and save it.

### 4.7 AI Mentor — `/mentor`

**Purpose:** A dedicated conversation workspace for questions grounded in reading material.

Layout: conversation history list; main chat; context selector (book/page/passage); suggested prompts; response source references.

Modes: Ask about current passage; ask about a book/page; general question. Clearly label when no book context is attached. Provide a way to start a new conversation and revisit previous sessions after history persistence exists.

Citations must point to the actual book/page/passage used. No citation should be fabricated from a sample book.

### 4.8 Knowledge Graph — `/knowledge`

**Status:** Planned.

Future screen: graph canvas with filters for Books, Passages, Concepts, Authors and Topics; search; zoom/reset; right-hand detail panel when a node is selected; source references for every edge.

First implementation should begin with explicit relationships from saved passages and tagged concepts. Do not invent graph nodes or show a decorative graph as if it were generated from reader data.

### 4.9 Community — `/community`

**Status:** Planned.

Future tabs: Feed; Reviews; Discussions; Reading Groups; Shared Lists. Post types: reading status update, quote, review and discussion. Include author identity, timestamp, book context, replies and privacy visibility. Add report/block/moderation flows before public launch.

Do not expose empty or nonfunctional reaction/comment/share controls before backend support exists.

### 4.10 Publish a Book — `/publish`

Distinguish **private upload to My Library** from **public publishing/distribution**.

Private upload flow:
1. Select or drop PDF; validate type, size and page count.
2. Upload and show progress.
3. Review title/author metadata.
4. Show text extraction/OCR availability by page.
5. Finish and open the uploaded book in My Library.

OCR is a separately controlled operation. Show estimated page count and cost only when a current provider price is verified. Require explicit confirmation before any paid OCR job. Never submit a paid request automatically during upload.

Public publishing is a future workflow requiring copyright declaration, rights/permission confirmation, metadata, visibility and moderation. It must not be implied by the existing PDF upload endpoint.

### 4.11 Profile and Settings — `/profile`, `/settings`

Profile: display name, bio, reading interests and public reading profile (only after user identity exists).

Settings sections: Appearance; Reader preferences; Language; Notifications; Privacy; Account. Initial release may expose Appearance and Reader preferences locally. Do not show authentication or notification toggles that are not backed by services.

## 5. Visual system

### Direction

**Editorial reading room:** warm, clear, understated, content-led. Use CANYET’s existing light sage/forest palette and serif editorial headings. Do not reproduce BookOrbit's dark visual skin.

### Core tokens

| Token | Value | Usage |
|---|---|---|
| `--canvas` | `#F8F8F5` | Main application background |
| `--surface` | `#FFFFFF` | Cards, panels and overlays |
| `--surface-muted` | `#F1F3ED` | Secondary surface and hover area |
| `--ink` | `#292D2A` | Primary text |
| `--ink-muted` | `#777C75` | Secondary text |
| `--forest` | `#263C32` | Primary action, brand mark, active emphasis |
| `--sage-wash` | `#EEF2ED` | Active navigation and selected filters |
| `--sage` | `#81947A` | Secondary accent |
| `--copper` | `#B7834F` | Small brand accent/highlight only |
| `--border` | `#E7E9E2` | Dividers and card boundaries |
| `--danger` | `#B85450` | Destructive/error states |

### Typography

- UI/body: Inter or system sans-serif.
- Editorial page headings and book/chapter titles: Georgia or another available serif.
- Body text: 14–16 px; reading text: 18–20 px default with adjustable line height.
- Page title: 28–36 px; section title: 20–24 px; card title: 15–17 px.
- Metadata labels: 11–12 px, never the primary way to communicate an important action.
- Avoid the current very small 9–10 px body and control text for the primary application UI.

### Layout and spacing

- Sidebar: 248 px expanded; 72 px collapsed; sticky on desktop.
- Top bar: 64–72 px.
- Main content max width: 1280 px; desktop padding 32–48 px.
- Spacing scale: 4, 8, 12, 16, 24, 32, 40, 48 px.
- Card radius: 10–14 px; controls 8–10 px; subtle borders; restrained shadows.
- Book covers retain consistent 2:3 ratio and never stretch.
- Use consistent vertical rhythm across every screen.

### Responsive rules

- Desktop >= 1200 px: full sidebar; 3–5 book columns depending on available width; reader can show left rail, center canvas and right panel.
- Tablet 768–1199 px: collapsible sidebar; 2–3 book columns; reader panels open as drawers.
- Mobile < 768 px: bottom navigation or compact drawer; 2-column book grid when comfortable, otherwise 1 column; reader panels become full-height sheets; sticky page navigation and touch-sized controls.
- Minimum touch target: 44 × 44 px.

### Interaction rules

- Every button must cause a real action or be visibly disabled with an explanation.
- Use clear hover, focus-visible, selected, loading, success and error states.
- Confirm destructive deletes. Do not confirm routine navigation.
- Keep labels visible for primary actions; icon-only actions require accessible names/tooltips.
- Use skeletons for initial loading, empty states for zero data and retry states for errors.
- Avoid global alerts for routine success; use small contextual confirmation.

## 6. Frontend architecture proposal

Keep React 19, TypeScript, Vite, Tailwind and `react-router-dom` already present in the frontend package. Use feature-oriented components instead of extending one large `App.tsx`.

Suggested structure:

```text
frontend/src/
  app/
    App.tsx
    router.tsx
    AppShell.tsx
  components/
    layout/          # Sidebar, Topbar, PageHeader, ResponsiveDrawer
    books/           # BookCard, BookCover, BookStatus, BookGrid
    feedback/        # EmptyState, ErrorState, Skeleton, Toast
    controls/        # SearchInput, FilterBar, ViewToggle
  features/
    home/
    discover/
    library/
    book-detail/
    reader/
    saved/
    mentor/
    knowledge/
    community/
    publish/
    profile/
    settings/
  services/
    api.ts
    books.ts
    reader.ts
    mentor.ts
  types/
```

Use route-level page components and a shared shell. Keep PDF view, OCR transcript, selected passage and Mentor panel as reader subcomponents. Keep service functions out of visual components. Add a shared API client for base URL, JSON parsing and consistent errors; keep existing endpoint contracts unchanged until verified.

## 7. Existing implementation map and honesty labels

This table reflects the current local project context as of 26 December 2026, not the older public `main` branch. Verify the local branch before applying code changes.

| Capability | State | UI treatment |
|---|---|---|
| FastAPI + React/Vite foundation | Implemented | Core app shell |
| Curated sample catalogue and sample chapter text | Prototype data | Label as curated demo/sample; never present sample text as the actual book |
| PDF upload and local file storage | Implemented | Upload PDF and show private-upload badge |
| PDF page count and native-text extraction | Implemented | Show page count and extraction status |
| Sarvam OCR for scanned pages | Partially implemented; pages 1–5 imported for the current sample upload | Show per-page OCR state; 6–82 pending for that sample |
| Page text retrieval | Implemented for imported pages | OCR text mode |
| Persistent reading progress | Implemented in local SQLite prototype | Resume reading |
| Persistent bookmarks and notes | Implemented in local SQLite prototype | Reader and Saved Passages; currently not user-authenticated |
| Sarvam AI Mentor endpoint | Implemented | Use real passage/page context; label responses with source when available |
| Knowledge Graph UI/data | Not implemented | Planned state; no fake graph |
| Community/social interactions | Not implemented | Planned state; no dead controls |
| User authentication and individual profiles | Not implemented in current prototype | Single local prototype profile only; do not imply multi-user privacy |
| Public publishing/distribution | Not implemented | Separate future capability from private upload |

## 8. Data and API alignment

Existing local prototype endpoints to preserve and wire:

- `POST /api/books/upload`
- `GET /api/books`
- `GET /api/books/{book_id}`
- `GET /api/books/{book_id}/pages/{page_number}`
- `GET /api/reader/{book_id}/state`
- `PUT /api/reader/{book_id}/progress`
- `POST /api/reader/{book_id}/bookmarks`
- `DELETE /api/reader/bookmarks/{bookmark_id}`
- `POST /api/reader/{book_id}/notes`
- `DELETE /api/reader/notes/{note_id}`
- `POST /api/mentor/chat`
- OCR preview/submit/status/import endpoints already described in the backend implementation notes. Paid submission must remain opt-in and disabled unless deliberately enabled.

Data rule for any saved passage/highlight: persist `book_id`, `page_number`, exact selected text, text offset/range when available, source type (OCR/native/curated) and timestamps. Add `user_id` when authentication is introduced. Until then, treat the current SQLite data as one local prototype reader, not multi-user data.

Future API families, not yet implemented:

- Discovery/catalogue search and book metadata providers.
- Reading shelves/status and custom collections.
- Mentor conversation history and source citation records.
- Knowledge graph nodes/edges, with provenance back to book/page/passage.
- Community posts, comments, reading groups, lists, follows, moderation and privacy.
- User profile, authentication and notification preferences.

## 9. Implementation sequence

### Phase A — shell and screen structure
1. Create route-level pages and the shared responsive shell.
2. Implement active navigation, breadcrumbs and mobile navigation.
3. Establish design tokens, typography, buttons, cards, inputs, chips, badges, loading/empty/error states.
4. Replace static dashboard counts with actual backend data or remove them.

### Phase B — library and reading
1. My Library with uploaded PDF records and truthful source labels.
2. Book details page for uploaded documents.
3. Dedicated PDF/OCR reader with page navigation and progress restoration.
4. Reader right panel with Mentor, Notes and Highlights tabs.
5. Saved Passages page wired to persistent notes/bookmarks.

### Phase C — discover and Mentor
1. Catalogue integration and book availability states.
2. Search, filters, sorting and detail metadata.
3. Dedicated Mentor history/context experience and source references.

### Phase D — knowledge and social platform
1. Knowledge graph backed by saved passages and explicit relations.
2. Authentication and ownership model.
3. Community feed, reviews, discussions and reading groups with privacy/moderation.
4. Public publishing only after rights and moderation workflows exist.

## 10. Definition of done

A screen is ready only when:

- Its route works on direct load, browser refresh and back/forward navigation.
- Every visible control has a working action or a disabled/planned explanation.
- Loading, empty, error and success states exist.
- Data is sourced from the API or explicitly marked sample/demo.
- Responsive desktop, tablet and mobile layouts have been checked.
- Keyboard navigation and visible focus work.
- No private database, uploaded PDF, OCR payload, API key or environment file is committed.
- The existing reader/OCR/progress/notes functionality remains intact after the UI refactor.

## Sources

- BookOrbit project: https://github.com/bookorbit/bookorbit
- BookOrbit feature overview: https://bookorbit.app/
- BookOrbit dashboard documentation: https://bookorbit.app/dashboard
- BookOrbit book details: https://bookorbit.app/book-details
- BookOrbit reader preferences: https://bookorbit.app/reader
- ThinkRead reader: https://github.com/nikunjsingh93/thinkread-ebook-reader
- BookWyrm product: https://www.joinbookwyrm.com/
- BookWyrm documentation: https://docs.joinbookwyrm.com/
- BookWyrm repository archive notice: https://github.com/bookwyrm-social/bookwyrm
- React library UI reference: https://github.com/library-fullstack/library-frontend
- CANYET repository (public `main` reference): https://github.com/ArumugaPerumal2907/CANYET
