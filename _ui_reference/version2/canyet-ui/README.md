# CANYET frontend

## Tech stack
React 19, TypeScript, Vite 8, React Router 7, lucide-react, plain CSS (Tailwind 4 plugin still configured).
Backend (your repo, unchanged): FastAPI, SQLite, Sarvam AI.

## Run
1. Replace your repo's `frontend/` with this folder (use the `day2-reading-engine` backend).
2. Start the backend on port 8000.
3. `npm install && npm run dev`, then open http://localhost:5173

## Wiring
| Screen | API |
|---|---|
| Home, library | GET /api/books, GET /api/reader/{id}/state |
| Publish | POST /api/books/upload |
| Reader | GET pages and file, PUT progress, POST bookmarks and notes |
| Mentor | POST /api/mentor/chat |
| Saved passages | DELETE bookmarks and notes |

Explore uses the sample catalogue. Knowledge graph is built in the browser from your notes and highlights; "Find ideas with Sarvam" uses one mentor call per new note and caches results locally. Community is marked "Soon". OCR submission is not in the UI.
