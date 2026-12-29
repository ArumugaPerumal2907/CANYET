from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routes.mentor import router as mentor_router
from app.routes.books import router as books_router
from app.routes.ocr import router as ocr_router
from app.routes.reader import router as reader_router

from app.routes.knowledge_graph import router as knowledge_graph_router
from app.routes.knowledge_board import router as knowledge_board_router
from app.routes.discovery import router as discovery_router
from app.routes.reading_memory import router as reading_memory_router
app = FastAPI(
    title="CANYET API",
    description="Connected Digital Library and AI Knowledge Platform",
    version="0.2.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(mentor_router)
app.include_router(books_router)
app.include_router(ocr_router)
app.include_router(reader_router)
app.include_router(knowledge_graph_router)
app.include_router(knowledge_board_router)
app.include_router(discovery_router)
app.include_router(reading_memory_router)


@app.get("/")
def root():
    return {
        "project": "CANYET",
        "status": "running",
        "version": "0.2.0"
    }


@app.get("/health")
def health():
    return {"status": "healthy"}
