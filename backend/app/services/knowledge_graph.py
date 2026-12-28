from __future__ import annotations

import hashlib
import importlib.metadata
import importlib.util
import json
import os
import re
import sqlite3
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from html import unescape
from typing import Any

from app.services.library import DB_PATH, get_book


MAX_SOURCE_CHARS = 6000
MAX_GRAPH_SOURCES = 200
DEFAULT_SEMANTIC_MODEL = "qwen3:1.7b"
MIN_ENTITY_CONFIDENCE = 0.55
MIN_RELATION_CONFIDENCE = 0.75


class SemanticEngineUnavailable(RuntimeError):
    """Raised when a caller explicitly requires the local semantic model."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    return conn


def _stable_id(kind: str, value: str) -> str:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"canyet:{kind}:{value}").hex


def _normalise(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "").casefold()).strip()


def _concept_id(value: str) -> str:
    digest = hashlib.sha256(_normalise(value).encode("utf-8")).hexdigest()[:24]
    return f"kg-concept-{digest}"


# Semantic entity categories, not only conventional English NER categories.
_ALLOWED_ENTITY_TYPES = {
    "PERSON", "ORG", "ORGANIZATION", "GPE", "LOC", "LOCATION", "DATE",
    "TIME", "MONEY", "PERCENT", "QUANTITY", "CARDINAL", "ORDINAL", "FAC",
    "FACILITY", "PRODUCT", "EVENT", "WORK_OF_ART", "LAW", "LANGUAGE", "NORP",
    "CONCEPT", "THEORY", "METHOD", "PRINCIPLE", "TECHNOLOGY", "DISCIPLINE",
    "PROCESS", "SKILL", "TOPIC", "STRATEGY", "SYSTEM", "MODEL", "FRAMEWORK",
    "VALUE", "BELIEF", "IDEA", "PHENOMENON", "ORGANISM", "MATERIAL",
}

_GENERIC_ENTITY_LABELS = {
    "the", "a", "an", "this", "that", "these", "those", "he", "she", "it",
    "they", "we", "you", "i", "something", "anything", "everything",
}

# Constrained vocabulary for propositions extracted from source text.
# Board-authored links have a separate ontology and are not written here.
_ALLOWED_RELATION_TYPES = {
    "CAUSES", "INFLUENCES", "SHAPES", "AFFECTS", "LEADS_TO", "RESULTS_IN",
    "SUPPORTS", "CHALLENGES", "CONTRADICTS", "BUILDS_ON", "INSPIRED_BY",
    "APPLIED_TO", "USED_FOR", "PART_OF", "HAS_PROPERTY", "DEFINED_AS",
    "EXAMPLE_OF", "COMPARED_WITH", "REQUIRES", "PRECEDES", "OCCURS_DURING",
    "ENABLES", "LIMITS", "INCREASES", "DECREASES", "DEPENDS_ON", "CREATED_BY",
    "AUTHORED_BY", "PUBLISHED_BY", "WORKS_FOR", "EMPLOYED_BY", "MEMBER_OF",
    "LOCATED_IN", "FOUNDED_BY", "BORN_IN", "DIED_IN", "HAS_DATE", "PUBLISHED_IN",
    "USES", "PRODUCES", "DEVELOPS", "DEFINES", "REPRESENTS", "CONTAINS",
}

_GENERIC_RELATION_TYPES = {
    "RELATED_TO", "RELATES_TO", "ASSOCIATED_WITH", "CONNECTED_TO",
    "HAS_RELATIONSHIP_WITH", "CO_OCCURS_WITH",
}


def _is_valid_entity(label: str, entity_type: str) -> bool:
    label = str(label or "").strip()
    entity_type = str(entity_type or "").strip().upper()
    if not label or len(label) > 140 or entity_type not in _ALLOWED_ENTITY_TYPES:
        return False
    if _normalise(label) in _GENERIC_ENTITY_LABELS:
        return False
    if len(label) < 2:
        return False
    if not any(ch.isalpha() for ch in label) and entity_type != "DATE":
        return False
    return True


def _is_valid_relationship(
    relationship_type: str,
    confidence: float,
    extraction_method: str,
    *,
    require_llm: bool,
) -> bool:
    predicate = str(relationship_type or "").strip().upper()
    method = str(extraction_method or "").strip().casefold()
    if not predicate or predicate in _GENERIC_RELATION_TYPES:
        return False
    if predicate not in _ALLOWED_RELATION_TYPES or confidence < MIN_RELATION_CONFIDENCE:
        return False
    if require_llm and method not in {"llm", "llm_typed", "llm_extraction"}:
        return False
    if method.startswith("last_resort") or "adjacency" in method or "co_occurrence" in method:
        return False
    return True


def _json(value: Any) -> str:
    return json.dumps(value if value is not None else {}, ensure_ascii=False, default=str)


def initialize_graph_tables() -> None:
    with _connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS knowledge_graph_nodes (
                node_id TEXT PRIMARY KEY,
                book_id TEXT NOT NULL,
                node_type TEXT NOT NULL,
                label TEXT NOT NULL,
                page_number INTEGER,
                source_type TEXT,
                source_id TEXT,
                excerpt TEXT,
                extraction_method TEXT,
                confidence REAL,
                verification_status TEXT NOT NULL DEFAULT 'unreviewed',
                metadata_json TEXT NOT NULL DEFAULT '{}',
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS knowledge_graph_edges (
                edge_id TEXT PRIMARY KEY,
                book_id TEXT NOT NULL,
                source_node_id TEXT NOT NULL,
                target_node_id TEXT NOT NULL,
                relationship_type TEXT NOT NULL,
                source_type TEXT,
                source_id TEXT,
                page_number INTEGER,
                evidence_text TEXT,
                extraction_method TEXT,
                confidence REAL,
                verification_status TEXT NOT NULL DEFAULT 'suggested',
                metadata_json TEXT NOT NULL DEFAULT '{}',
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_kg_nodes_book_active ON knowledge_graph_nodes(book_id, active)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_kg_edges_book_active ON knowledge_graph_edges(book_id, active)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_kg_edges_source ON knowledge_graph_edges(source_node_id)")
        conn.commit()


def _upsert_node(conn: sqlite3.Connection, node: dict[str, Any]) -> None:
    now = _now()
    conn.execute("""
        INSERT INTO knowledge_graph_nodes (
            node_id, book_id, node_type, label, page_number, source_type, source_id,
            excerpt, extraction_method, confidence, verification_status, metadata_json,
            active, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
        ON CONFLICT(node_id) DO UPDATE SET
            book_id=excluded.book_id, node_type=excluded.node_type, label=excluded.label,
            page_number=excluded.page_number, source_type=excluded.source_type,
            source_id=excluded.source_id, excerpt=excluded.excerpt,
            extraction_method=excluded.extraction_method, confidence=excluded.confidence,
            verification_status=excluded.verification_status,
            metadata_json=excluded.metadata_json, active=1, updated_at=excluded.updated_at
    """, (
        node["node_id"], node["book_id"], node["node_type"], node["label"],
        node.get("page_number"), node.get("source_type"), node.get("source_id"),
        node.get("excerpt"), node.get("extraction_method"), node.get("confidence"),
        node.get("verification_status", "unreviewed"), _json(node.get("metadata")), now, now,
    ))


def _upsert_edge(conn: sqlite3.Connection, edge: dict[str, Any]) -> None:
    now = _now()
    conn.execute("""
        INSERT INTO knowledge_graph_edges (
            edge_id, book_id, source_node_id, target_node_id, relationship_type,
            source_type, source_id, page_number, evidence_text, extraction_method,
            confidence, verification_status, metadata_json, active, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
        ON CONFLICT(edge_id) DO UPDATE SET
            book_id=excluded.book_id, source_node_id=excluded.source_node_id,
            target_node_id=excluded.target_node_id, relationship_type=excluded.relationship_type,
            source_type=excluded.source_type, source_id=excluded.source_id,
            page_number=excluded.page_number, evidence_text=excluded.evidence_text,
            extraction_method=excluded.extraction_method, confidence=excluded.confidence,
            metadata_json=excluded.metadata_json, active=1, updated_at=excluded.updated_at
    """, (
        edge["edge_id"], edge["book_id"], edge["source_node_id"], edge["target_node_id"],
        edge["relationship_type"], edge.get("source_type"), edge.get("source_id"),
        edge.get("page_number"), edge.get("evidence_text"), edge.get("extraction_method"),
        edge.get("confidence"), edge.get("verification_status", "suggested"),
        _json(edge.get("metadata")), now, now,
    ))


def _semantic_settings() -> dict[str, Any]:
    """Read local Ollama and Sarvam configuration without making a generation call."""
    base_url = os.getenv("CANYET_OLLAMA_BASE_URL", os.getenv("OLLAMA_HOST", "http://localhost:11434"))
    base_url = str(base_url).strip().rstrip("/") or "http://localhost:11434"
    if not base_url.startswith(("http://", "https://")):
        base_url = f"http://{base_url}"
    model = os.getenv("CANYET_SEMANTIC_MODEL", DEFAULT_SEMANTIC_MODEL).strip() or DEFAULT_SEMANTIC_MODEL

    ollama_sdk_available = importlib.util.find_spec("ollama") is not None
    server_available = False
    model_names: list[str] = []
    server_error = None
    try:
        request = urllib.request.Request(f"{base_url}/api/tags", headers={"Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=1.5) as response:
            payload = json.loads(response.read().decode("utf-8"))
        server_available = True
        for item in payload.get("models", []) if isinstance(payload, dict) else []:
            if isinstance(item, dict):
                name = item.get("name") or item.get("model")
                if name:
                    model_names.append(str(name))
    except Exception as exc:
        server_error = f"{type(exc).__name__}: {exc}"

    model_available = any(name == model for name in model_names)
    if not model_available:
        # Ollama aliases may expose a tag-less name (e.g. qwen3 instead of qwen3:latest).
        model_available = any(name.split(":", 1)[0] == model.split(":", 1)[0] and model.endswith(":latest") for name in model_names)

    try:
        semantica_version = importlib.metadata.version("semantica")
    except Exception:
        semantica_version = "unknown"

    ready = bool(server_available and ollama_sdk_available and model_available)
    if ready:
        message = f"Local Semantica extraction is ready with {model}; it is available as the automatic fallback when hosted processing is not approved or unavailable."
    elif not server_available:
        message = "Ollama is not responding. Start the local Ollama service to enable semantic extraction."
    elif not ollama_sdk_available:
        message = "The Ollama Python client is missing from the CANYET virtual environment. Install the optional Semantica Ollama extra or the ollama package."
    else:
        message = f"Ollama is running, but model {model} is not installed. Pull the model locally before selecting local LLM mode."

    sarvam_api_key = os.getenv("SARVAM_API_KEY") or os.getenv("SARVAM_SUBSCRIPTION_KEY")
    sarvam_enabled = os.getenv("CANYET_ALLOW_SARVAM_KG", "").strip().casefold() in {"1", "true", "yes", "on"}
    sarvam_ready = bool(sarvam_api_key and sarvam_enabled)

    return {
        "provider": "ollama",
        "base_url": base_url,
        "selected_model": model,
        "sarvam_api_key_configured": bool(sarvam_api_key),
        "sarvam_hosted_processing_enabled": sarvam_enabled,
        "sarvam_ready": sarvam_ready,
        "sarvam_model": "sarvam-105b",
        "sarvam_base_url": "https://api.sarvam.ai/v2",
        "sarvam_message": (
            "Sarvam knowledge-graph extraction is enabled. Each build still requires reader confirmation."
            if sarvam_ready else (
                "SARVAM_API_KEY is configured, but hosted processing is disabled. Enable it explicitly with CANYET_ALLOW_SARVAM_KG=true."
                if sarvam_api_key else
                "Sarvam API credentials are not configured. Set SARVAM_API_KEY in the backend environment before enabling hosted processing."
            )
        ),
        "ollama_server_available": server_available,
        "ollama_sdk_available": ollama_sdk_available,
        "model_available": model_available,
        "available_models": model_names,
        "ready": ready,
        "message": message,
        "server_error": server_error,
        "semantica_version": semantica_version,
        "recommended_python_package": "ollama>=0.1.0",
        "recommended_model_command": f"ollama pull {model}",
    }


def get_semantic_engine_status() -> dict[str, Any]:
    status = _semantic_settings()
    status["default_mode"] = "auto"
    status["modes"] = ["auto", "sarvam_llm", "local_llm", "pattern"]
    status["pattern_mode_note"] = "Pattern mode is a deterministic fallback. It does not claim to understand Tamil semantics."
    status["sarvam_api_calls"] = 0
    status["sarvam_model_role"] = "primary_when_enabled_and_approved"
    status["local_model_role"] = "automatic_local_fallback"
    status["routing_policy"] = "sarvam_primary_with_qwen_local_fallback"
    status["local_fallback_ready"] = bool(status.get("ready"))
    status["local_fallback_model"] = status.get("selected_model")
    status["automatic_local_fallback_enabled"] = True
    status["provider_policy_message"] = (
        "Sarvam 105B is the primary provider after explicit reader approval; Qwen3 is the automatic local fallback."
        if status.get("sarvam_ready") and status.get("ready") else (
            "Sarvam 105B is enabled after explicit reader approval; local Qwen3 fallback is currently unavailable."
            if status.get("sarvam_ready") else
            "Sarvam is not enabled for hosted processing. Auto mode uses local Qwen3 when available; pattern mode is the final non-semantic fallback."
        )
    )
    return {"success": True, **status}


def _prepare_semantic_text(raw_text: str) -> tuple[str, str]:
    """Create a plain-text extraction view; never overwrite OCR in SQLite."""
    text = str(raw_text or "")
    text = re.sub(
        r"<tr\b[^>]*>([\s\S]*?)</tr>",
        lambda match: " | ".join(
            re.sub(r"<[^>]+>", " ", cell).strip()
            for cell in re.findall(r"<t[dh]\b[^>]*>([\s\S]*?)</t[dh]>", match.group(1), re.I)
            if re.sub(r"<[^>]+>", " ", cell).strip()
        ) + "\n",
        text,
        flags=re.I,
    )
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</(?:p|div|li|h[1-6]|section|article)>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n[ \t]+", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    try:
        from semantica.normalize import TextNormalizer
        normalized = TextNormalizer().normalize_text(text, unicode_form="NFC", case="preserve")
        if isinstance(normalized, str) and normalized.strip():
            return normalized.strip(), "semantica.TextNormalizer"
    except Exception:
        pass
    return text, "html_cleanup_fallback"


def _fallback_chunks(text: str, chunk_size: int = 1000, overlap: int = 100) -> list[dict[str, Any]]:
    """Paragraph/sentence aware deterministic fallback that retains offsets."""
    chunks: list[dict[str, Any]] = []
    cursor = 0
    length = len(text)
    while cursor < length:
        target = min(length, cursor + chunk_size)
        end = target
        if target < length:
            candidates = [text.rfind("\n\n", cursor, target), text.rfind("\n", cursor, target), text.rfind(". ", cursor, target), text.rfind("? ", cursor, target), text.rfind("! ", cursor, target), text.rfind(" ", cursor, target)]
            boundary = max(candidates)
            if boundary > cursor + int(chunk_size * 0.55):
                end = boundary + (2 if text[boundary:boundary + 2] in {"\n\n", ". ", "? ", "! "} else 1)
        value = text[cursor:end].strip()
        if value:
            actual_start = text.find(value, cursor, end)
            chunks.append({"text": value, "start_index": actual_start, "end_index": actual_start + len(value)})
        if end >= length:
            break
        cursor = max(cursor + 1, end - overlap)
    return chunks or [{"text": text[:chunk_size], "start_index": 0, "end_index": min(len(text), chunk_size)}]


def _semantic_chunks(text: str) -> tuple[list[dict[str, Any]], str]:
    """Use Semantica recursive splitting without its pattern-NER prepass."""
    try:
        from semantica.split import TextSplitter
        splitter = TextSplitter(method="recursive", chunk_size=1000, chunk_overlap=100)
        result = splitter.split(text)
        chunks: list[dict[str, Any]] = []
        search_from = 0
        for item in result or []:
            value = item if isinstance(item, str) else getattr(item, "text", None)
            if not value and isinstance(item, dict):
                value = item.get("text") or item.get("content")
            value = str(value or "").strip()
            if not value:
                continue
            start = getattr(item, "start_index", None)
            end = getattr(item, "end_index", None)
            if isinstance(item, dict):
                start = item.get("start_index", start)
                end = item.get("end_index", end)
            if not isinstance(start, int) or start < 0 or text[start:start + min(24, len(value))].strip() != value[:min(24, len(value))].strip():
                start = text.find(value, max(0, search_from - 100))
            if start < 0:
                start = max(0, search_from)
            if not isinstance(end, int) or end <= start:
                end = start + len(value)
            chunks.append({"text": value, "start_index": start, "end_index": min(len(text), end)})
            search_from = max(search_from, start + len(value))
        if chunks:
            return chunks, "semantica.TextSplitter(recursive)"
    except Exception:
        pass
    return _fallback_chunks(text), "paragraph_recursive_fallback"


def _contains_literal(text: str, phrase: str) -> bool:
    return bool(_normalise(phrase)) and _normalise(phrase) in _normalise(text)


def _find_mention_evidence(text: str, label: str, max_chars: int = 420) -> str | None:
    """Return a source substring containing the exact extracted entity surface form."""
    folded = str(text or "").casefold()
    term = str(label or "").strip()
    index = folded.find(term.casefold()) if term else -1
    if index < 0:
        # Whitespace-insensitive search for line-wrapped OCR, but return the
        # original source substring (never a rewritten/compacted evidence string).
        parts = [part for part in re.split(r"\s+", term.strip()) if part]
        if not parts:
            return None
        pattern = r"\s+".join(re.escape(part) for part in parts)
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if not match:
            return None
        index = match.start()
        end_index = match.end()
        left = max(text.rfind("\n\n", 0, index), text.rfind(". ", 0, index), text.rfind("? ", 0, index), text.rfind("! ", 0, index))
        right_candidates = [pos for pos in (text.find("\n\n", end_index), text.find(". ", end_index), text.find("? ", end_index), text.find("! ", end_index)) if pos >= 0]
        right = min(right_candidates) + 1 if right_candidates else len(text)
        return text[max(0, left + 1):right].strip()[:max_chars]
    left = max(text.rfind("\n\n", 0, index), text.rfind(". ", 0, index), text.rfind("? ", 0, index), text.rfind("! ", 0, index))
    right_candidates = [pos for pos in (text.find("\n\n", index), text.find(". ", index), text.find("? ", index), text.find("! ", index)) if pos >= 0]
    right = min(right_candidates) + 1 if right_candidates else len(text)
    snippet = text[max(0, left + 1):right].strip()
    if not snippet:
        snippet = text[max(0, index - 90):index + len(term) + 90].strip()
    return snippet[:max_chars]


def _find_relation_evidence(text: str, subject: str, object_: str, max_chars: int = 560) -> str | None:
    """Require both endpoints in one source sentence or paragraph before persisting a relation."""
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    for paragraph in paragraphs:
        sentences = [part.strip() for part in re.split(r"(?<=[.!?।])\s+", paragraph) if part.strip()]
        candidates = [part for part in sentences if _contains_literal(part, subject) and _contains_literal(part, object_)]
        if candidates:
            return min(candidates, key=len)[:max_chars]
        # OCR line wraps often remove terminal punctuation. A short window within
        # the same paragraph is still a traceable source span; never bridge paragraphs.
        if _contains_literal(paragraph, subject) and _contains_literal(paragraph, object_):
            folded = paragraph.casefold()
            si = folded.find(str(subject).casefold())
            oi = folded.find(str(object_).casefold())
            if si >= 0 and oi >= 0 and abs(si - oi) <= 260:
                between_start = min(si + len(subject), oi + len(object_))
                between_end = max(si, oi)
                between = paragraph[between_start:between_end]
                if re.search(r"[.!?।]", between):
                    continue
                left = max(0, min(si, oi) - 110)
                right = min(len(paragraph), max(si + len(subject), oi + len(object_)) + 110)
                excerpt = paragraph[left:right].strip()
                if _contains_literal(excerpt, subject) and _contains_literal(excerpt, object_):
                    return excerpt[:max_chars]
    return None


def _entity_occurrences(entity: Any, chunk: str) -> list[Any]:
    """Reject hallucinated entity strings and repair character spans against the source chunk."""
    from semantica.semantic_extract.types import Entity

    label = str(getattr(entity, "text", "") or "").strip()
    entity_type = str(getattr(entity, "label", "") or "").upper()
    confidence = getattr(entity, "confidence", None)
    if not _is_valid_entity(label, entity_type):
        return []
    try:
        confidence_value = float(confidence) if confidence is not None else None
    except (TypeError, ValueError):
        return []
    if confidence_value is not None and confidence_value < MIN_ENTITY_CONFIDENCE:
        return []
    start = chunk.casefold().find(label.casefold())
    if start < 0:
        return []
    metadata = dict(getattr(entity, "metadata", {}) or {})
    if metadata.get("synthetic"):
        return []
    if confidence_value is None:
        metadata["confidence_source"] = "unavailable"
    return [Entity(
        text=label,
        label=entity_type,
        start_char=start,
        end_char=start + len(label),
        confidence=confidence_value,
        metadata=metadata,
    )]


def _run_semantica_extraction(text: str, mode: str, settings: dict[str, Any]) -> dict[str, Any]:
    """Run Semantica normalization, splitting, extraction validation and graph assembly."""
    from semantica.semantic_extract import (
        NERExtractor, RelationExtractor, ExtractionValidator,
        ExtractionSchema, Predicate, SchemaValidator,
    )
    from semantica.semantic_extract.types import Entity
    from semantica.kg import GraphBuilder

    semantic_text, normalization_method = _prepare_semantic_text(text)
    chunks, chunk_method = _semantic_chunks(semantic_text)
    require_llm = mode in {"local_llm", "sarvam_llm"}
    provider = "openai" if mode == "sarvam_llm" else "ollama"
    model = "sarvam-105b" if mode == "sarvam_llm" else str(settings.get("selected_model") or DEFAULT_SEMANTIC_MODEL)
    base_url = "https://api.sarvam.ai/v2" if mode == "sarvam_llm" else str(settings.get("base_url") or "http://localhost:11434")
    api_key = (os.getenv("SARVAM_API_KEY") or os.getenv("SARVAM_SUBSCRIPTION_KEY")) if mode == "sarvam_llm" else None

    entity_validator = ExtractionValidator(min_confidence=MIN_ENTITY_CONFIDENCE)
    relation_validator = ExtractionValidator(min_confidence=MIN_RELATION_CONFIDENCE)
    schema = ExtractionSchema(
        concepts=frozenset(_ALLOWED_ENTITY_TYPES),
        predicates={name: Predicate(name=name) for name in _ALLOWED_RELATION_TYPES},
    )
    schema_validator = SchemaValidator(schema)

    if require_llm:
        ner = NERExtractor(
            method="llm",
            entity_types=sorted(_ALLOWED_ENTITY_TYPES),
            provider=provider,
            llm_model=model,
            base_url=base_url,
            **({"api_key": api_key} if api_key else {}),
            min_confidence=MIN_ENTITY_CONFIDENCE,
        )
        relation_extractor = RelationExtractor(
            method="llm",
            relation_types=sorted(_ALLOWED_RELATION_TYPES),
            confidence_threshold=0.55,
            provider=provider,
            llm_model=model,
            base_url=base_url,
            **({"api_key": api_key} if api_key else {}),
            validate=False,
        )
        # Stable publication dates are cheap to detect and useful for source chronology.
        date_ner = NERExtractor(method="pattern", entity_types=["DATE"])
    else:
        ner = NERExtractor(method="pattern")
        relation_extractor = None
        date_ner = None

    all_entities: list[Any] = []
    all_relations: list[Any] = []
    relation_evidence: dict[tuple[str, str, str], str] = {}
    rejection_counts = {"non_llm_fallback": 0, "low_confidence": 0, "predicate_outside_schema": 0, "ungrounded_evidence": 0, "invalid_endpoint": 0}
    extraction_methods: dict[str, int] = {}
    entity_types: dict[str, int] = {}
    relation_types: dict[str, int] = {}
    entity_seen: set[tuple[str, str]] = set()
    candidate_relations = 0
    model_calls = 0
    chunk_errors: list[str] = []

    for chunk_record in chunks:
        chunk = chunk_record["text"]
        try:
            if require_llm:
                model_calls += 1
                if mode == "sarvam_llm":
                    usage = settings.setdefault("_provider_usage", {})
                    usage["sarvam_api_calls"] = int(usage.get("sarvam_api_calls", 0)) + 1
                raw_entities = ner.extract(
                    chunk,
                    provider=provider,
                    llm_model=model,
                    base_url=base_url,
                    **({"api_key": api_key} if api_key else {}),
                    temperature=0.0,
                    max_tokens=750,
                    num_ctx=4096,
                    max_retries=1,
                    silent_fail=(mode != "sarvam_llm"),
                ) or []
            else:
                raw_entities = ner.extract(chunk) or []
        except TypeError:
            # Never retry a Sarvam call without its explicit provider configuration.
            if mode == "sarvam_llm":
                raise
            # Older Semantica 0.7.0 builds may not accept provider options on extract().
            try:
                raw_entities = ner.extract(chunk) or []
            except Exception as exc:
                raw_entities = []
                chunk_errors.append(f"NER {type(exc).__name__}: {str(exc)[:180]}")
        except Exception as exc:
            raw_entities = []
            chunk_errors.append(f"NER {type(exc).__name__}: {str(exc)[:180]}")

        # For local LLM mode, do not let an internal NER fallback masquerade as model output.
        if require_llm:
            model_entities = []
            for entity in raw_entities:
                metadata = getattr(entity, "metadata", {}) or {}
                method = str(metadata.get("extraction_method", "")).casefold()
                if method in {"llm", "llm_typed", "llm_extraction"}:
                    model_entities.append(entity)
            raw_entities = model_entities
            try:
                raw_entities.extend(date_ner.extract(chunk) or [])
            except Exception:
                pass

        validated_entities = entity_validator.filter_by_confidence(raw_entities, MIN_ENTITY_CONFIDENCE)
        validated_entities = schema_validator.filter_by_schema(validated_entities)
        chunk_entities: list[Any] = []
        for entity in validated_entities:
            for occurrence in _entity_occurrences(entity, chunk):
                key = (str(occurrence.label).upper(), _normalise(occurrence.text))
                if key in entity_seen:
                    # Keep an occurrence instance in this chunk when a relation uses it,
                    # but only one graph entity per normalized label/type will survive later.
                    chunk_entities.append(occurrence)
                else:
                    entity_seen.add(key)
                    chunk_entities.append(occurrence)
                    all_entities.append(occurrence)
                kind = str(occurrence.label).upper()
                entity_types[kind] = entity_types.get(kind, 0) + 1
                method = str((occurrence.metadata or {}).get("extraction_method", "unknown"))
                extraction_methods[method] = extraction_methods.get(method, 0) + 1

        if not require_llm or not chunk_entities:
            continue

        try:
            model_calls += 1
            if mode == "sarvam_llm":
                usage = settings.setdefault("_provider_usage", {})
                usage["sarvam_api_calls"] = int(usage.get("sarvam_api_calls", 0)) + 1
            raw_relations = relation_extractor.extract(
                chunk,
                entities=chunk_entities,
                provider=provider,
                llm_model=model,
                base_url=base_url,
                **({"api_key": api_key} if api_key else {}),
                temperature=0.0,
                max_tokens=900,
                num_ctx=4096,
                max_retries=1,
                silent_fail=(mode != "sarvam_llm"),
            ) or []
        except Exception as exc:
            raw_relations = []
            chunk_errors.append(f"Relation {type(exc).__name__}: {str(exc)[:180]}")

        candidate_relations += len(raw_relations)
        # The Semantica RelationExtractor can fall back to pattern/co-occurrence/
        # adjacency. Only accept the explicitly tagged LLM outputs.
        llm_relations = []
        for relation in raw_relations:
            metadata = dict(getattr(relation, "metadata", {}) or {})
            method = str(metadata.get("extraction_method", "")).casefold()
            if method not in {"llm", "llm_typed", "llm_extraction"}:
                rejection_counts["non_llm_fallback"] += 1
                continue
            try:
                confidence = float(getattr(relation, "confidence", 0.0) or 0.0)
            except (TypeError, ValueError):
                rejection_counts["low_confidence"] += 1
                continue
            if confidence < MIN_RELATION_CONFIDENCE:
                rejection_counts["low_confidence"] += 1
                continue
            predicate = str(getattr(relation, "predicate", "") or "").strip().upper()
            if predicate not in _ALLOWED_RELATION_TYPES:
                rejection_counts["predicate_outside_schema"] += 1
                continue
            subject = getattr(relation, "subject", None)
            object_ = getattr(relation, "object", None)
            subject_metadata = getattr(subject, "metadata", None) or {}
            object_metadata = getattr(object_, "metadata", None) or {}
            if not subject or not object_ or subject_metadata.get("synthetic") or object_metadata.get("synthetic"):
                rejection_counts["invalid_endpoint"] += 1
                continue
            subject_text = str(getattr(subject, "text", "") or "").strip()
            object_text = str(getattr(object_, "text", "") or "").strip()
            if not _contains_literal(chunk, subject_text) or not _contains_literal(chunk, object_text):
                rejection_counts["invalid_endpoint"] += 1
                continue
            evidence = _find_relation_evidence(chunk, subject_text, object_text)
            if not evidence:
                rejection_counts["ungrounded_evidence"] += 1
                continue
            try:
                relation.predicate = predicate
            except Exception:
                rejection_counts["predicate_outside_schema"] += 1
                continue
            llm_relations.append(relation)
            relation_evidence[(_normalise(subject_text), predicate, _normalise(object_text))] = evidence
            relation_types[predicate] = relation_types.get(predicate, 0) + 1

        # Apply Semantica's confidence and ontology validators before graph assembly.
        llm_relations = relation_validator.filter_relations_by_confidence(llm_relations, MIN_RELATION_CONFIDENCE)
        llm_relations = schema_validator.filter_relations_by_schema(llm_relations)
        all_relations.extend(llm_relations)

    # Use GraphBuilder as the graph-assembly layer after extraction and validation.
    # Entity merging is disabled to prevent unrelated homonyms from being merged.
    built = GraphBuilder(merge_entities=False, resolve_conflicts=False).build({
        "entities": all_entities,
        "relationships": all_relations,
    })
    built_entities = built.get("entities", []) if isinstance(built, dict) else []
    built_relations = built.get("relationships", []) if isinstance(built, dict) else []

    return {
        "entities": built_entities,
        "relationships": built_relations,
        "relation_evidence": relation_evidence,
        "metadata": built.get("metadata", {}) if isinstance(built, dict) else {},
        "diagnostics": {
            "engine": "semantica_sarvam_llm" if mode == "sarvam_llm" else ("semantica_local_llm" if require_llm else "semantica_pattern_fallback"),
            "provider": "sarvam" if mode == "sarvam_llm" else ("ollama" if require_llm else None),
            "model": model if require_llm else None,
            "model_calls": model_calls,
            "chunk_count": len(chunks),
            "chunking_method": chunk_method,
            "normalization_method": normalization_method,
            "entity_types": entity_types,
            "relation_types": relation_types,
            "candidate_relations": candidate_relations,
            "accepted_relations": len(built_relations),
            "rejected_relations": rejection_counts,
            "chunk_errors": chunk_errors[:10],
            "semantic_validator": "ExtractionValidator + SchemaValidator",
            "graph_assembler": "GraphBuilder(merge_entities=False, resolve_conflicts=False)",
        },
    }


def _collect_sources(
    conn: sqlite3.Connection,
    book_id: str,
    max_sources: int,
    include_notes: bool,
    include_bookmarks: bool,
) -> list[dict[str, Any]]:
    sources: list[dict[str, Any]] = []
    pages = conn.execute("""
        SELECT page_number, content FROM pages
        WHERE book_id = ? AND content IS NOT NULL AND TRIM(content) <> ''
        ORDER BY page_number
    """, (book_id,)).fetchall()
    for row in pages:
        text = str(row["content"] or "").strip()
        if text:
            sources.append({"source_type": "ocr_page", "source_id": str(row["page_number"]), "node_type": "passage", "label": f"Page {row['page_number']}", "page_number": int(row["page_number"]), "text": text[:MAX_SOURCE_CHARS]})

    if include_notes:
        try:
            notes = conn.execute("SELECT id, page_number, content FROM reader_notes WHERE book_id = ? ORDER BY id", (book_id,)).fetchall()
            for row in notes:
                text = str(row["content"] or "").strip()
                if text:
                    sources.append({"source_type": "reader_note", "source_id": str(row["id"]), "node_type": "note", "label": f"Reader note · Page {row['page_number']}", "page_number": int(row["page_number"]), "text": text[:MAX_SOURCE_CHARS]})
        except sqlite3.OperationalError:
            pass

    if include_bookmarks:
        try:
            bookmarks = conn.execute("SELECT id, page_number, selected_text FROM reader_bookmarks WHERE book_id = ? ORDER BY id", (book_id,)).fetchall()
            for row in bookmarks:
                text = str(row["selected_text"] or "").strip()
                if text:
                    sources.append({"source_type": "bookmark", "source_id": str(row["id"]), "node_type": "bookmark", "label": f"Bookmark · Page {row['page_number']}", "page_number": int(row["page_number"]), "text": text[:MAX_SOURCE_CHARS]})
        except sqlite3.OperationalError:
            pass
    return sources[:max_sources]


def _resolve_extraction_mode(
    requested_mode: str,
    runtime: dict[str, Any],
    allow_hosted_processing: bool,
) -> str:
    """Resolve auto mode without ever initiating hosted processing without consent."""
    if requested_mode == "auto":
        if runtime.get("sarvam_ready") and allow_hosted_processing:
            return "sarvam_llm"
        if runtime.get("ready"):
            return "local_llm"
        return "pattern"
    return requested_mode


def build_book_graph(
    book_id: str,
    max_sources: int = MAX_GRAPH_SOURCES,
    include_notes: bool = True,
    include_bookmarks: bool = True,
    extraction_mode: str = "auto",
    allow_hosted_processing: bool = False,
    allow_local_fallback: bool = True,
) -> dict[str, Any]:
    initialize_graph_tables()
    book = get_book(book_id)
    if not book:
        raise ValueError("Book not found.")
    if extraction_mode not in {"auto", "local_llm", "pattern", "sarvam_llm"}:
        raise ValueError("extraction_mode must be sarvam_llm, local_llm, auto or pattern.")

    runtime = _semantic_settings()
    runtime["_provider_usage"] = {"sarvam_api_calls": 0}
    if extraction_mode == "local_llm" and not runtime["ready"]:
        raise SemanticEngineUnavailable(runtime["message"])
    if extraction_mode == "sarvam_llm":
        if not allow_hosted_processing:
            raise SemanticEngineUnavailable("Hosted processing was not explicitly approved in this request.")
        if not runtime["sarvam_ready"]:
            raise SemanticEngineUnavailable(runtime["sarvam_message"])
    mode_used = _resolve_extraction_mode(extraction_mode, runtime, allow_hosted_processing)

    with _connect() as conn:
        sources = _collect_sources(conn, book_id, max_sources, include_notes, include_bookmarks)

    book_node_id = _stable_id("book", book_id)
    nodes: dict[str, dict[str, Any]] = {
        book_node_id: {
            "node_id": book_node_id, "book_id": book_id, "node_type": "book",
            "label": book["title"], "source_type": "library", "source_id": book_id,
            "verification_status": "source_grounded",
            "metadata": {"author": book.get("author"), "page_count": book.get("page_count")},
        }
    }
    edges: dict[str, dict[str, Any]] = {}
    warnings: list[str] = []
    if mode_used == "pattern" and extraction_mode == "auto":
        warnings.append(f"Neither approved Sarvam nor the local semantic model was available: {runtime['message']} Pattern mode was used; no semantic relationships were inferred.")

    processed_sources = 0
    extracted_entities_count = 0
    extracted_relationships_count = 0
    semantic_chunk_count = 0
    chunking_methods: dict[str, int] = {}
    normalization_methods: dict[str, int] = {}
    entity_type_counts: dict[str, int] = {}
    relation_type_counts: dict[str, int] = {}
    rejected_totals: dict[str, int] = {}
    relation_candidates = 0
    hosted_model_api_calls = 0
    sarvam_sources_attempted = 0
    local_fallback_sources = 0
    provider_used_counts = {"sarvam": 0, "ollama": 0, "pattern": 0}
    provider_models: set[str] = set()

    for source in sources:
        raw_text = source["text"].strip()
        if len(raw_text) < 12:
            continue
        source_node_id = _stable_id(source["source_type"], f"{book_id}:{source['source_id']}")
        nodes[source_node_id] = {
            "node_id": source_node_id, "book_id": book_id, "node_type": source["node_type"],
            "label": source["label"], "page_number": source["page_number"],
            "source_type": source["source_type"], "source_id": source["source_id"],
            "excerpt": raw_text[:1200], "verification_status": "source_grounded",
            "metadata": {"content_length": len(raw_text)},
        }
        contains_id = _stable_id("edge", f"{book_id}:{book_node_id}:{source_node_id}:CONTAINS")
        edges[contains_id] = {
            "edge_id": contains_id, "book_id": book_id, "source_node_id": book_node_id,
            "target_node_id": source_node_id, "relationship_type": "CONTAINS",
            "source_type": source["source_type"], "source_id": source["source_id"],
            "page_number": source["page_number"], "evidence_text": raw_text[:1200],
            "extraction_method": "direct_library_reference", "confidence": 1.0,
            "verification_status": "source_grounded",
        }

        source_mode_used = mode_used
        sarvam_diagnostics: dict[str, Any] | None = None
        try:
            if source_mode_used == "sarvam_llm":
                sarvam_sources_attempted += 1
            graph = _run_semantica_extraction(raw_text, source_mode_used, runtime)
            first_diag = graph.get("diagnostics", {}) or {}
            if source_mode_used == "sarvam_llm":
                sarvam_diagnostics = first_diag
                # Semantica can report per-chunk provider errors without raising. Retry
                # the complete source locally rather than mixing partial provider outputs.
                if first_diag.get("chunk_errors") and allow_local_fallback and runtime.get("ready"):
                    warnings.append(
                        f"{source['source_type']} {source['source_id']}: Sarvam reported extraction errors; retried this source with local {runtime.get('selected_model')} fallback."
                    )
                    try:
                        graph = _run_semantica_extraction(raw_text, "local_llm", runtime)
                    except Exception as fallback_exc:
                        warnings.append(
                            f"{source['source_type']} {source['source_id']}: local fallback also failed ({type(fallback_exc).__name__})."
                        )
                        processed_sources += 1
                        continue
                    source_mode_used = "local_llm"
                    local_fallback_sources += 1
        except Exception as exc:
            if source_mode_used == "sarvam_llm" and allow_local_fallback and runtime.get("ready"):
                warnings.append(
                    f"{source['source_type']} {source['source_id']}: Sarvam extraction failed ({type(exc).__name__}); retrying with local {runtime.get('selected_model')} fallback."
                )
                try:
                    graph = _run_semantica_extraction(raw_text, "local_llm", runtime)
                    source_mode_used = "local_llm"
                    local_fallback_sources += 1
                except Exception as fallback_exc:
                    warnings.append(
                        f"{source['source_type']} {source['source_id']}: local fallback also failed ({type(fallback_exc).__name__})."
                    )
                    processed_sources += 1
                    continue
            else:
                warnings.append(f"{source['source_type']} {source['source_id']}: Semantica extraction failed ({type(exc).__name__}).")
                processed_sources += 1
                continue

        diag = graph.get("diagnostics", {}) or {}
        actual_provider = "sarvam" if source_mode_used == "sarvam_llm" else ("ollama" if source_mode_used == "local_llm" else "pattern")
        provider_used_counts[actual_provider] += 1
        if source_mode_used == "sarvam_llm":
            provider_models.add("sarvam-105b")
        elif source_mode_used == "local_llm":
            provider_models.add(str(runtime.get("selected_model") or DEFAULT_SEMANTIC_MODEL))
        semantic_chunk_count += int(diag.get("chunk_count", 0))
        chunk_method = str(diag.get("chunking_method", "unknown"))
        chunking_methods[chunk_method] = chunking_methods.get(chunk_method, 0) + 1
        norm_method = str(diag.get("normalization_method", "unknown"))
        normalization_methods[norm_method] = normalization_methods.get(norm_method, 0) + 1
        relation_candidates += int(diag.get("candidate_relations", 0))
        for chunk_error in diag.get("chunk_errors", []) or []:
            warnings.append(f"{source['source_type']} {source['source_id']}: {chunk_error}")
        for key, count in (diag.get("entity_types", {}) or {}).items():
            entity_type_counts[key] = entity_type_counts.get(key, 0) + int(count)
        for key, count in (diag.get("relation_types", {}) or {}).items():
            relation_type_counts[key] = relation_type_counts.get(key, 0) + int(count)
        for key, count in (diag.get("rejected_relations", {}) or {}).items():
            rejected_totals[key] = rejected_totals.get(key, 0) + int(count)

        concept_ids_by_label: dict[str, set[str]] = {}
        for entity in graph["entities"]:
            label = str(entity.get("name") or entity.get("text") or entity.get("id") or "").strip()
            entity_type = str(entity.get("type") or "").strip().upper()
            if not _is_valid_entity(label, entity_type):
                continue
            metadata = entity.get("metadata") or {}
            extraction_method = str(metadata.get("extraction_method", "semantica_unknown"))
            confidence_raw = entity.get("confidence")
            confidence = float(confidence_raw) if confidence_raw is not None else None
            evidence = _find_mention_evidence(_prepare_semantic_text(raw_text)[0], label)
            if not evidence:
                continue

            concept_id = _concept_id(f"{book_id}:{entity_type}:{label}")
            concept_ids_by_label.setdefault(_normalise(label), set()).add(concept_id)
            nodes[concept_id] = {
                "node_id": concept_id, "book_id": book_id, "node_type": "concept",
                "label": label, "source_type": "semantica", "source_id": None,
                "extraction_method": extraction_method, "confidence": confidence,
                "verification_status": "suggested",
                "metadata": {
                    "entity_type": entity_type,
                    "semantica_metadata": metadata,
                    "provider": "sarvam" if source_mode_used == "sarvam_llm" else ("ollama" if source_mode_used == "local_llm" else "pattern"),
                    "semantic_model": "sarvam-105b" if source_mode_used == "sarvam_llm" else (runtime.get("selected_model") if source_mode_used == "local_llm" else None),
                },
            }
            mention_id = _stable_id("edge", f"{book_id}:{source_node_id}:{concept_id}:MENTIONS:{source['source_type']}:{source['source_id']}")
            edges[mention_id] = {
                "edge_id": mention_id, "book_id": book_id, "source_node_id": source_node_id,
                "target_node_id": concept_id, "relationship_type": "MENTIONS",
                "source_type": source["source_type"], "source_id": source["source_id"],
                "page_number": source["page_number"], "evidence_text": evidence,
                "extraction_method": extraction_method, "confidence": confidence,
                "verification_status": "source_grounded",
                "metadata": {
                    "entity_type": entity_type,
                    "literal_span_verified": True,
                    "provider": "sarvam" if source_mode_used == "sarvam_llm" else ("ollama" if source_mode_used == "local_llm" else "pattern"),
                    "semantic_model": "sarvam-105b" if source_mode_used == "sarvam_llm" else (runtime.get("selected_model") if source_mode_used == "local_llm" else None),
                },
            }
            extracted_entities_count += 1

        for relation in graph["relationships"]:
            source_label = str(relation.get("source") or "").strip()
            target_label = str(relation.get("target") or "").strip()
            source_ids = concept_ids_by_label.get(_normalise(source_label), set())
            target_ids = concept_ids_by_label.get(_normalise(target_label), set())
            if len(source_ids) != 1 or len(target_ids) != 1:
                continue
            source_concept = next(iter(source_ids))
            target_concept = next(iter(target_ids))
            if source_concept == target_concept:
                continue
            relation_type = str(relation.get("type") or "").upper()
            confidence = float(relation.get("confidence") or 0.0)
            metadata = relation.get("metadata") or {}
            extraction_method = str(metadata.get("extraction_method", "unknown"))
            if not _is_valid_relationship(relation_type, confidence, extraction_method, require_llm=(source_mode_used in {"local_llm", "sarvam_llm"})):
                continue
            evidence_map = graph.get("relation_evidence", {})
            evidence = evidence_map.get((_normalise(source_label), relation_type, _normalise(target_label)))
            if not evidence:
                continue
            edge_id = _stable_id("edge", f"{book_id}:{source_node_id}:{source_concept}:{target_concept}:{relation_type}:{source['source_type']}:{source['source_id']}")
            edges[edge_id] = {
                "edge_id": edge_id, "book_id": book_id, "source_node_id": source_concept,
                "target_node_id": target_concept, "relationship_type": relation_type,
                "source_type": source["source_type"], "source_id": source["source_id"],
                "page_number": source["page_number"], "evidence_text": evidence,
                "extraction_method": extraction_method, "confidence": confidence,
                "verification_status": "suggested",
                "metadata": {
                    **metadata,
                    "evidence_anchor_verified": True,
                    "subject_text": source_label,
                    "object_text": target_label,
                    "provider": "sarvam" if source_mode_used == "sarvam_llm" else "ollama",
                    "semantic_model": "sarvam-105b" if source_mode_used == "sarvam_llm" else runtime.get("selected_model"),
                },
            }
            extracted_relationships_count += 1

        processed_sources += 1

    with _connect() as conn:
        # Rebuild only replaces machine-generated suggestions. Reader-confirmed edges remain.
        conn.execute("""
            UPDATE knowledge_graph_edges SET active = 0, updated_at = ?
            WHERE book_id = ? AND verification_status <> 'user_confirmed'
        """, (_now(), book_id))
        conn.execute("""
            UPDATE knowledge_graph_nodes SET active = 0, updated_at = ?
            WHERE book_id = ? AND node_type <> 'book'
              AND node_id NOT IN (
                SELECT source_node_id FROM knowledge_graph_edges
                WHERE book_id = ? AND active = 1 AND verification_status = 'user_confirmed'
                UNION
                SELECT target_node_id FROM knowledge_graph_edges
                WHERE book_id = ? AND active = 1 AND verification_status = 'user_confirmed'
              )
        """, (_now(), book_id, book_id, book_id))
        for node in nodes.values():
            _upsert_node(conn, node)
        for edge in edges.values():
            _upsert_edge(conn, edge)
        conn.commit()

    current = get_graph(book_id)
    hosted_model_api_calls = int((runtime.get("_provider_usage") or {}).get("sarvam_api_calls", 0))
    return {
        "success": True,
        "book_id": book_id,
        "book_title": book["title"],
        "sources_available": len(sources),
        "sources_processed": processed_sources,
        "entities_extracted": extracted_entities_count,
        "relationship_candidates": relation_candidates,
        "relationships_extracted": extracted_relationships_count,
        "nodes_saved": len(current["nodes"]),
        "edges_saved": len(current["edges"]),
        "warnings": warnings[:30],
        "extraction_mode_requested": extraction_mode,
        "extraction_engine": (
            "Semantica provider routing: Sarvam primary with local Ollama fallback"
            if provider_used_counts["sarvam"] and provider_used_counts["ollama"]
            else ("Semantica NER + relation extraction via Sarvam 105B" if provider_used_counts["sarvam"]
            else ("Semantica local Ollama NER + relation extraction" if provider_used_counts["ollama"] else "Semantica pattern-only fallback"))
        ),
        "semantic_model": next(iter(provider_models)) if len(provider_models) == 1 else ("mixed" if provider_models else None),
        "provider": (next((key for key, count in provider_used_counts.items() if count), None)
                    if sum(1 for count in provider_used_counts.values() if count) == 1
                    else ("mixed" if any(provider_used_counts.values()) else None)),
        "provider_used_counts": provider_used_counts,
        "sarvam_sources_attempted": sarvam_sources_attempted,
        "local_fallback_sources": local_fallback_sources,
        "provider_routing_policy": "Sarvam 105B primary only after explicit approval; retry the complete source with local Qwen when Sarvam reports chunk errors or raises, provided local fallback is ready and enabled.",
        "semantic_chunks_processed": semantic_chunk_count,
        "chunking_methods": chunking_methods,
        "normalization_methods": normalization_methods,
        "entity_type_counts": entity_type_counts,
        "relation_type_counts": relation_type_counts,
        "rejected_relation_counts": rejected_totals,
        "relationship_policy": "Only provider-generated relations (explicitly approved Sarvam or local Ollama fallback) with an allowed predicate, confidence >= 0.75 and a literal source segment containing both endpoints are proposed. Pattern/co-occurrence/adjacency fallbacks are never persisted as semantic facts.",
        "sarvam_api_calls": hosted_model_api_calls,
        "hosted_model_api_calls": hosted_model_api_calls,
    }


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    raw = item.pop("metadata_json", "{}")
    try:
        item["metadata"] = json.loads(raw or "{}")
    except (TypeError, json.JSONDecodeError):
        item["metadata"] = {}
    return item


def get_graph(book_id: str | None = None) -> dict[str, Any]:
    initialize_graph_tables()
    with _connect() as conn:
        if book_id:
            edge_rows = conn.execute("SELECT * FROM knowledge_graph_edges WHERE book_id = ? AND active = 1 ORDER BY updated_at DESC", (book_id,)).fetchall()
            node_ids = {_stable_id("book", book_id)}
        else:
            edge_rows = conn.execute("SELECT * FROM knowledge_graph_edges WHERE active = 1 ORDER BY updated_at DESC").fetchall()
            node_ids = {row["node_id"] for row in conn.execute("SELECT node_id FROM knowledge_graph_nodes WHERE node_type = 'book' AND active = 1").fetchall()}
        for edge in edge_rows:
            node_ids.add(edge["source_node_id"])
            node_ids.add(edge["target_node_id"])
        if node_ids:
            placeholders = ",".join("?" for _ in node_ids)
            node_rows = conn.execute(f"SELECT * FROM knowledge_graph_nodes WHERE node_id IN ({placeholders})", tuple(node_ids)).fetchall()
        else:
            node_rows = []
    nodes = [_row_to_dict(row) for row in node_rows]
    edges = [_row_to_dict(row) for row in edge_rows]
    return {
        "nodes": nodes,
        "edges": edges,
        "stats": {
            "node_count": len(nodes),
            "edge_count": len(edges),
            "book_count": len({node["book_id"] for node in nodes if node["node_type"] == "book"}),
            "suggested_relationships": sum(1 for edge in edges if edge["verification_status"] == "suggested" and edge["relationship_type"] not in {"MENTIONS", "CONTAINS"}),
            "confirmed_relationships": sum(1 for edge in edges if edge["verification_status"] == "user_confirmed" and edge["relationship_type"] not in {"MENTIONS", "CONTAINS"}),
            "source_mentions": sum(1 for edge in edges if edge["relationship_type"] == "MENTIONS"),
            "structural_links": sum(1 for edge in edges if edge["relationship_type"] == "CONTAINS"),
        },
    }


def confirm_relationship(edge_id: str) -> bool:
    initialize_graph_tables()
    with _connect() as conn:
        cursor = conn.execute("UPDATE knowledge_graph_edges SET verification_status = 'user_confirmed', updated_at = ? WHERE edge_id = ? AND active = 1", (_now(), edge_id))
        conn.commit()
        return cursor.rowcount > 0


def delete_relationship(edge_id: str) -> bool:
    initialize_graph_tables()
    with _connect() as conn:
        cursor = conn.execute("UPDATE knowledge_graph_edges SET active = 0, updated_at = ? WHERE edge_id = ? AND active = 1", (_now(), edge_id))
        conn.commit()
        return cursor.rowcount > 0
