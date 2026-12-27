import {
  useCallback, useEffect, useMemo, useRef, useState,
  type FormEvent, type PointerEvent as ReactPointerEvent,
} from "react";
import { Link } from "react-router-dom";
import { askMentor, type MentorMessage } from "./services/mentor";
import {
  buildKnowledgeGraph, confirmKnowledgeRelationship, removeKnowledgeRelationship,
  fetchSemanticEngineStatus,
  type KnowledgeEdge, type KnowledgeNode,
  type SemanticEngineStatus, type SemanticExtractionMode,
} from "./services/knowledgeGraph";
import {
  createBoardCard, createBoardConnection, deleteBoardCard, deleteBoardConnection,
  fetchKnowledgeBoard, saveBoardPosition, updateBoardCard, type BoardCard, type BoardCardType,
  type BoardColor, type BoardLink, type BoardRelation, type KnowledgeBoard,
} from "./services/knowledgeBoard";
import type { Data } from "./App";
import "./knowledge-blackboard.css";

type CanvasItem = {
  ref: string;
  kind: "graph" | "card";
  type: string;
  title: string;
  content: string;
  bookId: string | null;
  pageNumber: number | null;
  sourceNodeId: string | null;
  color: string;
  x: number;
  y: number;
  node?: KnowledgeNode;
  card?: BoardCard;
};

type DragState = { ref: string; dx: number; dy: number; startX: number; startY: number; x: number; y: number; moved: boolean };
type MentorContext = { passage: string; pageNumber: number | null; sourceLabel: string; bookId: string | null };

const relationOptions: { value: BoardRelation; label: string }[] = [
  { value: "BUILDS_ON", label: "Builds on" },
  { value: "SUPPORTS", label: "Supports" },
  { value: "CHALLENGES", label: "Challenges" },
  { value: "CONTRADICTS", label: "Contradicts" },
  { value: "INSPIRED_BY", label: "Inspired by" },
  { value: "APPLIED_TO", label: "Applied to" },
  { value: "REVISITS", label: "Revisits" },
  { value: "RELATED_TO", label: "Related to" },
];

const cardTypeOptions: { value: BoardCardType; label: string }[] = [
  { value: "note", label: "Note" }, { value: "question", label: "Question" },
  { value: "insight", label: "Insight" }, { value: "hypothesis", label: "Hypothesis" },
  { value: "concept", label: "Concept" }, { value: "project", label: "Project" },
  { value: "decision", label: "Decision" },
];

function cleanPassage(raw: string): string {
  return raw
    .replace(/<tr\b[^>]*>([\s\S]*?)<\/tr>/gi, (_match, row: string) => {
      const cells = [...row.matchAll(/<t[dh]\b[^>]*>([\s\S]*?)<\/t[dh]>/gi)];
      const values = cells.map((cell) => cell[1].replace(/<[^>]*>/g, " ").trim()).filter(Boolean);
      return values.length ? `${values.join(" | ")}\n` : "";
    })
    .replace(/<br\s*\/?\s*>/gi, "\n")
    .replace(/<\/(?:p|div|li)>/gi, "\n")
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/gi, " ").replace(/&amp;/gi, "&")
    .replace(/&lt;/gi, "<").replace(/&gt;/gi, ">")
    .replace(/&quot;/gi, '"').replace(/&#39;/gi, "'")
    .replace(/[ \t]+\n/g, "\n").replace(/\n{3,}/g, "\n\n").trim();
}

function defaultPosition(index: number) {
  return { x: 34 + (index % 5) * 276, y: 34 + Math.floor(index / 5) * 190 };
}

function itemColor(type: string): string {
  if (type === "book" || type === "passage" || type === "bookmark") return "source";
  if (type === "concept") return "concept";
  if (type === "question") return "question";
  if (type === "insight") return "insight";
  if (type === "hypothesis") return "hypothesis";
  if (type === "project") return "project";
  if (type === "decision") return "decision";
  return "note";
}

function getItemLabel(item: CanvasItem): string {
  if (item.kind === "graph" && item.type === "passage") return item.title;
  if (item.kind === "graph" && item.type === "book") return "Book source";
  return item.type;
}

export default function Graph({ uploads, loading }: Data) {
  const [board, setBoard] = useState<KnowledgeBoard | null>(null);
  const [bookFilter, setBookFilter] = useState("all");
  const [selectedRef, setSelectedRef] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [connectMode, setConnectMode] = useState(false);
  const [connectFrom, setConnectFrom] = useState("");
  const [relation, setRelation] = useState<BoardRelation>("BUILDS_ON");
  const [connectRationale, setConnectRationale] = useState("");
  const [showComposer, setShowComposer] = useState(false);
  const [editingCard, setEditingCard] = useState(false);
  const [editTitle, setEditTitle] = useState("");
  const [editContent, setEditContent] = useState("");
  const [newTitle, setNewTitle] = useState("");
  const [newContent, setNewContent] = useState("");
  const [newType, setNewType] = useState<BoardCardType>("note");
  const [newColor, setNewColor] = useState<BoardColor>("yellow");
  const [savingCard, setSavingCard] = useState(false);
  const [mentorQuestion, setMentorQuestion] = useState("");
  const [mentorMessages, setMentorMessages] = useState<MentorMessage[]>([]);
  const [mentorBusy, setMentorBusy] = useState(false);
  const [mentorError, setMentorError] = useState("");
  const [mentorModel, setMentorModel] = useState("");
  const [semanticStatus, setSemanticStatus] = useState<SemanticEngineStatus | null>(null);
  const [extractionMode, setExtractionMode] = useState<SemanticExtractionMode>("auto");
  const [semanticStatusError, setSemanticStatusError] = useState("");
  const [localPositions, setLocalPositions] = useState<Record<string, { x: number; y: number }>>({});
  const boardRef = useRef<HTMLDivElement>(null);
  const dragRef = useRef<DragState | null>(null);
  const draggedClickRef = useRef(false);

  const load = useCallback(async () => {
    setError("");
    try {
      const result = await fetchKnowledgeBoard(bookFilter === "all" ? undefined : bookFilter);
      setBoard(result);
      setLocalPositions({});
    } catch (e) {
      setError((e as Error).message);
    }
  }, [bookFilter]);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    let active = true;
    fetchSemanticEngineStatus()
      .then((result) => { if (active) { setSemanticStatus(result); setSemanticStatusError(""); } })
      .catch((e) => { if (active) setSemanticStatusError((e as Error).message); });
    return () => { active = false; };
  }, []);
  useEffect(() => {
    setMentorQuestion(""); setMentorMessages([]); setMentorError(""); setMentorModel("");
  }, [selectedRef]);
  useEffect(() => {
    if (!connectMode) setConnectFrom("");
  }, [connectMode]);

  const items: CanvasItem[] = useMemo(() => {
    if (!board) return [];
    const result: CanvasItem[] = [];
    const rawNodes = board.nodes ?? [];
    rawNodes.forEach((node, index) => {
      const ref = `kg:${node.node_id}`;
      const pos = localPositions[ref] ?? board.positions[ref] ?? defaultPosition(index);
      result.push({
        ref, kind: "graph", type: node.node_type, title: node.label,
        content: node.excerpt ?? "", bookId: node.book_id, pageNumber: node.page_number,
        sourceNodeId: node.node_id, color: itemColor(node.node_type), x: pos.x, y: pos.y, node,
      });
    });
    const cardOffset = result.length;
    (board.cards ?? []).forEach((card, index) => {
      const ref = `card:${card.card_id}`;
      const pos = localPositions[ref] ?? board.positions[ref] ?? { x: card.x || defaultPosition(cardOffset + index).x, y: card.y || defaultPosition(cardOffset + index).y };
      result.push({
        ref, kind: "card", type: card.card_type, title: card.title, content: card.content,
        bookId: card.book_id, pageNumber: card.page_number, sourceNodeId: card.source_node_id,
        color: card.color, x: pos.x, y: pos.y, card,
      });
    });
    return result;
  }, [board, localPositions]);

  const itemMap = useMemo(() => new Map(items.map((item) => [item.ref, item])), [items]);
  const graphNodeMap = useMemo(() => new Map((board?.nodes ?? []).map((node) => [node.node_id, node])), [board]);
  const chosen = itemMap.get(selectedRef);
  const chosenNode = chosen?.kind === "graph" ? chosen.node : chosen?.sourceNodeId ? graphNodeMap.get(chosen.sourceNodeId) : undefined;
  const selectedGraphEdges = (board?.edges ?? []).filter((edge) =>
    chosenNode && (edge.source_node_id === chosenNode.node_id || edge.target_node_id === chosenNode.node_id)
  );
  const selectedMentionEdges = selectedGraphEdges.filter((edge) => edge.relationship_type === "MENTIONS");

  const mentorContext: MentorContext | null = useMemo(() => {
    if (!chosen) return null;
    const node = chosen.node ?? (chosen.sourceNodeId ? graphNodeMap.get(chosen.sourceNodeId) : undefined);
    const withCardNote = (context: MentorContext): MentorContext => chosen.kind === "card" && chosen.content.trim()
      ? { ...context, passage: `Reader's saved ${chosen.type}: ${chosen.title}\n${chosen.content}\n\nOriginal source evidence:\n${context.passage}` }
      : context;
    if (node?.node_type === "passage" && node.excerpt?.trim()) {
      return withCardNote({ passage: node.excerpt, pageNumber: node.page_number, sourceLabel: node.source_type || "Book passage", bookId: node.book_id });
    }
    if (node?.node_type === "concept") {
      const mention = (board?.edges ?? []).find((edge) =>
        edge.relationship_type === "MENTIONS" &&
        (edge.source_node_id === node.node_id || edge.target_node_id === node.node_id)
      );
      if (mention) {
        const passageNodeId = mention.source_node_id === node.node_id ? mention.target_node_id : mention.source_node_id;
        const passageNode = graphNodeMap.get(passageNodeId);
        const passage = passageNode?.excerpt || mention.evidence_text || "";
        if (passage.trim()) return withCardNote({
          passage, pageNumber: passageNode?.page_number ?? mention.page_number,
          sourceLabel: passageNode?.source_type || mention.source_type || "Source passage",
          bookId: passageNode?.book_id ?? node.book_id,
        });
      }
    }
    if (node?.excerpt?.trim()) return withCardNote({ passage: node.excerpt, pageNumber: node.page_number, sourceLabel: node.source_type || node.node_type, bookId: node.book_id });
    if (chosen.content.trim()) return { passage: chosen.content, pageNumber: chosen.pageNumber, sourceLabel: chosen.kind === "card" ? "Reader-created blackboard card" : chosen.type, bookId: chosen.bookId };
    return null;
  }, [chosen, board?.edges, graphNodeMap]);

  const bookTitle = chosen?.bookId
    ? uploads.find((book) => book.id === chosen.bookId)?.title
      || (board?.nodes ?? []).find((node) => node.node_type === "book" && node.book_id === chosen.bookId)?.label
      || "Selected book"
    : "Personal learning board";

  const links = useMemo(() => {
    const resolved: { id: string; source: string; target: string; label: string; status: string; userCreated: boolean; rationale?: string }[] = [];
    for (const edge of board?.edges ?? []) {
      // Book-to-page CONTAINS links remain in the data model and inspector,
      // but are hidden from the canvas to avoid a dense book-spoke diagram.
      if (edge.relationship_type === "CONTAINS") continue;
      resolved.push({
        id: edge.edge_id, source: `kg:${edge.source_node_id}`, target: `kg:${edge.target_node_id}`,
        label: edge.relationship_type, status: edge.verification_status, userCreated: false,
      });
    }
    for (const link of board?.board_links ?? []) {
      resolved.push({
        id: link.link_id, source: link.source_ref, target: link.target_ref,
        label: link.relationship_type, status: link.verification_status,
        userCreated: true, rationale: link.rationale,
      });
    }
    return resolved.filter((edge) => itemMap.has(edge.source) && itemMap.has(edge.target));
  }, [board?.edges, board?.board_links, itemMap]);

  const canvasHeight = Math.max(850, ...items.map((item) => item.y + 190));

  const build = async () => {
    const targets = bookFilter === "all" ? uploads : uploads.filter((book) => book.id === bookFilter);
    if (!targets.length) { setStatus("Upload a PDF or create your first personal card to begin."); return; }
    setBusy(true); setError(""); setStatus("");
    try {
      const results: Array<{ book: (typeof targets)[number]; result: Awaited<ReturnType<typeof buildKnowledgeGraph>> }> = [];
      for (const book of targets) {
        setStatus(`Semantica is analysing available passages in ${book.title} using ${extractionMode} mode…`);
        results.push({ book, result: await buildKnowledgeGraph(book.id, extractionMode) });
      }
      await load();
      const entityCount = results.reduce((sum, item) => sum + Number(item.result.entities_extracted ?? 0), 0);
      const relationCount = results.reduce((sum, item) => sum + Number(item.result.relationships_extracted ?? 0), 0);
      const chunkCount = results.reduce((sum, item) => sum + Number(item.result.semantic_chunks_processed ?? 0), 0);
      const engines = [...new Set(results.map((item) => item.result.extraction_engine))];
      const warningCount = results.reduce((sum, item) => sum + (item.result.warnings?.length ?? 0), 0);
      setStatus(`${results.length} source document(s): ${entityCount} evidence-linked concepts, ${relationCount} accepted semantic relationships, ${chunkCount} Semantica chunks. Engine: ${engines.join(" / ")}. ${warningCount ? `${warningCount} warning(s). ` : ""}Sarvam API calls: 0.`);
      void fetchSemanticEngineStatus().then(setSemanticStatus).catch(() => undefined);
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  };

  const onItemClick = async (item: CanvasItem) => {
    if (draggedClickRef.current) { draggedClickRef.current = false; return; }
    if (connectMode) {
      if (!connectFrom) { setConnectFrom(item.ref); setStatus(`Connection starts at “${item.title}”. Choose the destination card.`); return; }
      if (connectFrom === item.ref) { setConnectFrom(""); setStatus("Connection start cleared."); return; }
      if (connectRationale.trim().length < 5) {
        setError("Write at least five characters explaining why these items are connected.");
        return;
      }
      try {
        await createBoardConnection({ source_ref: connectFrom, target_ref: item.ref, relationship_type: relation, rationale: connectRationale.trim() });
        setConnectFrom(""); setConnectRationale(""); setStatus(`Created “${relation.replaceAll("_", " ").toLowerCase()}” connection.`);
        await load();
      } catch (e) { setError((e as Error).message); }
      return;
    }
    setSelectedRef(item.ref);
  };

  const startDrag = (event: ReactPointerEvent<HTMLButtonElement>, item: CanvasItem) => {
    if (connectMode || !boardRef.current) return;
    const rect = boardRef.current.getBoundingClientRect();
    const viewport = boardRef.current.parentElement;
    const pointerX = event.clientX - rect.left + (viewport?.scrollLeft ?? 0);
    const pointerY = event.clientY - rect.top + (viewport?.scrollTop ?? 0);
    dragRef.current = { ref: item.ref, dx: pointerX - item.x, dy: pointerY - item.y, startX: item.x, startY: item.y, x: item.x, y: item.y, moved: false };
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const moveDrag = (event: ReactPointerEvent<HTMLButtonElement>) => {
    const drag = dragRef.current;
    if (!drag || !boardRef.current) return;
    const rect = boardRef.current.getBoundingClientRect();
    const viewport = boardRef.current.parentElement;
    const x = Math.max(8, event.clientX - rect.left + (viewport?.scrollLeft ?? 0) - drag.dx);
    const y = Math.max(8, event.clientY - rect.top + (viewport?.scrollTop ?? 0) - drag.dy);
    if (Math.abs(x - drag.startX) + Math.abs(y - drag.startY) > 4) drag.moved = true;
    if (drag.moved) {
      drag.x = x;
      drag.y = y;
      setLocalPositions((current) => ({ ...current, [drag.ref]: { x, y } }));
    }
  };

  const endDrag = async () => {
    const drag = dragRef.current;
    dragRef.current = null;
    if (!drag?.moved) return;
    draggedClickRef.current = true;
    try { await saveBoardPosition(drag.ref, drag.x, drag.y); }
    catch (e) { setError((e as Error).message); }
  };

  const addCard = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!newTitle.trim() || savingCard) return;
    setSavingCard(true); setError("");
    const index = (board?.cards.length ?? 0) + (board?.nodes.length ?? 0);
    const sourceNode = chosen?.node ?? (chosen?.sourceNodeId ? graphNodeMap.get(chosen.sourceNodeId) : undefined);
    try {
      const result = await createBoardCard({
        title: newTitle.trim(), content: newContent.trim(), card_type: newType, color: newColor,
        book_id: sourceNode?.book_id ?? chosen?.bookId ?? null,
        source_node_id: sourceNode?.node_id ?? null,
        page_number: sourceNode?.page_number ?? chosen?.pageNumber ?? null,
        x: 40 + (index % 5) * 276, y: 40 + Math.floor(index / 5) * 190,
      });
      setNewTitle(""); setNewContent(""); setShowComposer(false);
      await load(); setSelectedRef(`card:${result.card.card_id}`);
      setStatus("Your card is saved to the Knowledge Blackboard.");
    } catch (e) { setError((e as Error).message); }
    finally { setSavingCard(false); }
  };

  const beginEditCard = () => {
    if (!chosen?.card) return;
    setEditTitle(chosen.card.title);
    setEditContent(chosen.card.content);
    setEditingCard(true);
  };

  const saveCardEdits = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!chosen?.card || !editTitle.trim()) return;
    try {
      await updateBoardCard(chosen.card.card_id, { title: editTitle.trim(), content: editContent });
      setEditingCard(false);
      await load();
      setStatus("Blackboard card updated.");
    } catch (e) { setError((e as Error).message); }
  };

  const deleteSelected = async () => {
    if (!chosen || chosen.kind !== "card" || !chosen.card) return;
    if (!window.confirm("Delete this blackboard card and its user-created connections?")) return;
    try { await deleteBoardCard(chosen.card.card_id); setSelectedRef(""); await load(); setStatus("Card deleted."); }
    catch (e) { setError((e as Error).message); }
  };

  const askSelected = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const question = mentorQuestion.trim();
    if (!question || !chosen || !mentorContext || mentorBusy) return;
    const history = mentorMessages.slice(-8).map((message) => ({ ...message, content: message.content.slice(0, 4000) }));
    setMentorMessages((current) => [...current, { role: "user", content: question }]);
    setMentorQuestion(""); setMentorBusy(true); setMentorError("");
    try {
      const clean = cleanPassage(mentorContext.passage);
      const contextualPassage = [
        `Selected blackboard item: ${chosen.title} (${chosen.type}).`,
        `Book: ${bookTitle}. Source: ${mentorContext.pageNumber ? `Page ${mentorContext.pageNumber}` : mentorContext.sourceLabel}.`,
        "Use the source evidence below. Distinguish what the evidence states from any interpretation:", clean,
      ].join("\n\n").slice(0, 12000);
      const result = await askMentor({
        book_title: bookTitle,
        chapter_title: mentorContext.pageNumber ? `Page ${mentorContext.pageNumber} · ${chosen.title}` : chosen.title,
        passage: contextualPassage,
        question,
        history,
      });
      setMentorMessages((current) => [...current, { role: "assistant", content: result.answer }]);
      setMentorModel(result.model || "Sarvam");
    } catch (e) { setMentorError((e as Error).message); }
    finally { setMentorBusy(false); }
  };

  const reviewEdge = async (edge: KnowledgeEdge, action: "confirm" | "dismiss") => {
    try {
      if (action === "confirm") await confirmKnowledgeRelationship(edge.edge_id);
      else await removeKnowledgeRelationship(edge.edge_id);
      await load(); setStatus(action === "confirm" ? "Semantic relationship confirmed." : "Candidate dismissed.");
    } catch (e) { setError((e as Error).message); }
  };

  const removeUserLink = async (link: BoardLink) => {
    try { await deleteBoardConnection(link.link_id); await load(); setStatus("Board connection removed."); }
    catch (e) { setError((e as Error).message); }
  };

  const selectedConnections = links.filter((link) =>
    link.userCreated && (link.source === selectedRef || link.target === selectedRef)
  );
  return (
    <section className="kb-page">
      <header className="kb-header">
        <div>
          <p className="kb-eyebrow">CANYET / YOUR THINKING SPACE</p>
          <h1>Knowledge Blackboard</h1>
          <p className="kb-intro">Collect ideas, connect evidence, challenge assumptions and return to what you explored.</p>
        </div>
        <div className="kb-header-actions">
          <button type="button" onClick={() => { void load(); void fetchSemanticEngineStatus().then(setSemanticStatus).catch((e) => setSemanticStatusError((e as Error).message)); }} disabled={busy}>Refresh</button>
          <button type="button" onClick={() => setShowComposer((value) => !value)}>+ Add card</button>
          <button type="button" className="kb-primary" onClick={() => void build()} disabled={busy || loading || !uploads.length}>{busy ? "Analysing…" : "Build from reading"}</button>
        </div>
      </header>

      <div className="kb-control-row">
        <label className="kb-filter">Scope
          <select value={bookFilter} onChange={(event) => { setBookFilter(event.target.value); setSelectedRef(""); }}>
            <option value="all">My learning space</option>
            {uploads.map((book) => <option key={book.id} value={book.id}>{book.title}</option>)}
          </select>
        </label>
        <label className="kb-filter">Semantic engine
          <select value={extractionMode} onChange={(event) => setExtractionMode(event.target.value as SemanticExtractionMode)}>
            <option value="auto">Auto · local {semanticStatus?.selected_model || "model"} when ready</option>
            <option value="local_llm">Require local {semanticStatus?.selected_model || "model"}</option>
            <option value="pattern">Pattern-only fallback · no semantic relations</option>
          </select>
        </label>
        <div className="kb-metrics">
          <span><strong>{items.length}</strong> items</span>
          <span><strong>{(board?.edges ?? []).filter((edge) => edge.relationship_type !== "CONTAINS" && edge.relationship_type !== "MENTIONS").length + (board?.board_links.length ?? 0)}</strong> meaningful connections</span>
          <span><strong>{board?.stats.source_mentions ?? 0}</strong> source mentions</span>
        </div>
      </div>

      {semanticStatus && <div className={`kb-engine-strip ${semanticStatus.ready ? "ready" : "warning"}`}><strong>Semantica:</strong> {semanticStatus.message}</div>}
      {semanticStatusError && <div className="kb-engine-strip warning">Semantic engine status unavailable: {semanticStatusError}</div>}
      {error && <p className="kb-error" role="alert">{error}</p>}
      {status && <p className="kb-status" role="status">{status}</p>}

      {showComposer && (
        <form className="kb-composer" onSubmit={(event) => void addCard(event)}>
          <div className="kb-composer-heading"><div><span className="kb-eyebrow">CAPTURE AN IDEA</span><h2>New blackboard card</h2></div><button type="button" onClick={() => setShowComposer(false)}>Close</button></div>
          <div className="kb-composer-fields">
            <label>Title<input value={newTitle} onChange={(event) => setNewTitle(event.target.value)} maxLength={120} placeholder="Name the idea or question" required /></label>
            <label>Card type<select value={newType} onChange={(event) => setNewType(event.target.value as BoardCardType)}>{cardTypeOptions.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}</select></label>
            <label>Colour<select value={newColor} onChange={(event) => setNewColor(event.target.value as BoardColor)}><option value="yellow">Yellow</option><option value="sage">Sage</option><option value="blue">Blue</option><option value="lavender">Lavender</option><option value="rose">Rose</option><option value="cream">Cream</option></select></label>
          </div>
          <label className="kb-composer-content">Details<textarea value={newContent} onChange={(event) => setNewContent(event.target.value)} maxLength={6000} rows={3} placeholder="Write your own observation, question, hypothesis or next step…" /></label>
          {chosen && <p className="kb-muted">This card will reference the selected item: <strong>{chosen.title}</strong>.</p>}
          <div className="kb-form-actions"><button type="submit" className="kb-primary" disabled={!newTitle.trim() || savingCard}>{savingCard ? "Saving…" : "Save card"}</button></div>
        </form>
      )}

      <div className="kb-workspace">
        <div className="kb-board-column">
          <div className="kb-board-toolbar">
            <div className="kb-legend"><span><i className="kb-dot source"/> Source</span><span><i className="kb-dot concept"/> Concept</span><span><i className="kb-dot note"/> Note / insight</span><span><i className="kb-dot question"/> Question</span></div>
            <div className="kb-connect-tools">
              <select aria-label="Connection meaning" value={relation} onChange={(event) => setRelation(event.target.value as BoardRelation)}>
                {relationOptions.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
              </select>
              <input className="kb-connect-rationale" aria-label="Why are these items connected?" value={connectRationale} onChange={(event) => setConnectRationale(event.target.value)} placeholder="Why connect? (required)" maxLength={1000} />
              <button type="button" className={connectMode ? "kb-mode-active" : ""} onClick={() => { setConnectMode((value) => !value); setConnectFrom(""); }}>{connectMode ? "Exit connect mode" : "Connect items"}</button>
            </div>
          </div>
          {connectMode && <div className="kb-connect-hint">Select a starting card, then its destination. Add a short explanation of why they belong together; the connection is saved as your confirmed interpretation.</div>}
          <div className="kb-board-viewport">
            <div className="kb-board" ref={boardRef} style={{ height: `${canvasHeight}px` }}>
              <svg className="kb-edges" width="1480" height={canvasHeight} aria-hidden="true">
                <defs><marker id="kb-arrow" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L0,6 L6,3 z" /></marker></defs>
                {links.map((link) => {
                  const from = itemMap.get(link.source); const to = itemMap.get(link.target);
                  if (!from || !to) return null;
                  const x1 = from.x + 104; const y1 = from.y + 70; const x2 = to.x + 104; const y2 = to.y + 70;
                  return <g key={link.id} className={`kb-link ${link.userCreated ? "user" : link.status === "user_confirmed" ? "confirmed" : "evidence"}`}>
                    <line x1={x1} y1={y1} x2={x2} y2={y2} markerEnd="url(#kb-arrow)" />
                    <text x={(x1 + x2) / 2} y={(y1 + y2) / 2 - 7}>{link.label.replaceAll("_", " ")}</text>
                  </g>;
                })}
              </svg>
              {items.map((item) => {
                const active = selectedRef === item.ref;
                const connecting = connectFrom === item.ref;
                const detail = item.kind === "graph" ? `${item.pageNumber ? `Page ${item.pageNumber}` : item.type} · ${item.node?.verification_status ?? "source"}` : item.pageNumber ? `Reader card · Page ${item.pageNumber}` : "Personal learning card";
                return <button
                  key={item.ref}
                  type="button"
                  className={`kb-card kb-${item.color} ${active ? "selected" : ""} ${connecting ? "connecting" : ""} ${connectMode ? "connect-ready" : ""}`}
                  style={{ left: `${item.x}px`, top: `${item.y}px` }}
                  onClick={() => void onItemClick(item)}
                  onPointerDown={(event) => startDrag(event, item)}
                  onPointerMove={moveDrag}
                  onPointerUp={() => void endDrag()}
                  onPointerCancel={() => { dragRef.current = null; }}
                  aria-pressed={active}
                >
                  <span className="kb-card-type">{getItemLabel(item)}</span>
                  <strong>{item.title}</strong>
                  <span className="kb-card-body">{(item.content || (item.kind === "graph" ? "Source-linked item. Open to inspect its evidence and connections." : "Add details to this card.")).slice(0, 150)}{(item.content || "").length > 150 ? "…" : ""}</span>
                  <span className="kb-card-footer">{detail}</span>
                </button>;
              })}
              {items.length === 0 && <div className="kb-board-empty"><strong>Your board is ready.</strong><p>Add a thought, question or hypothesis, or build a source graph from a book with available OCR.</p></div>}
            </div>
          </div>
          <p className="kb-board-footnote">Drag cards to arrange your thinking space. Source nodes are generated from available reading records; sticky cards and connections are your own saved work.</p>
        </div>

        <aside className="kb-inspector">
          {chosen ? <>
            <div className="kb-inspector-head"><span className="kb-eyebrow">{chosen.kind === "card" ? chosen.type.toUpperCase() : chosen.type.toUpperCase()}</span><button type="button" onClick={() => setSelectedRef("")}>Clear</button></div>
            <h2>{chosen.title}</h2>
            <p className="kb-inspector-meta">{chosen.kind === "graph" ? `${chosen.node?.source_type ?? "Semantica"} · ${chosen.node?.verification_status ?? "source"}` : "Reader-created card · saved locally"}</p>
            {(chosen.content || chosen.node?.excerpt || mentorContext?.passage) && <div className="kb-inspector-evidence">{chosen.content || chosen.node?.excerpt || cleanPassage(mentorContext?.passage ?? "")}</div>}
            {(chosen.pageNumber ?? mentorContext?.pageNumber) && (chosen.bookId ?? mentorContext?.bookId) && <Link className="kb-source-link" to={`/read/${chosen.bookId ?? mentorContext?.bookId}?page=${chosen.pageNumber ?? mentorContext?.pageNumber}`}>Open source page {chosen.pageNumber ?? mentorContext?.pageNumber} ↗</Link>}
            <section className="kb-inspector-section">
              <h3>Connections</h3>
              {selectedConnections.length === 0 && selectedGraphEdges.length === 0 && <p className="kb-muted">No connections yet. Use “Connect items” to create one with a clear meaning.</p>}
              {selectedConnections.map((link) => <div className="kb-connection-row" key={link.id}><strong>{link.label.replaceAll("_", " ")}</strong><span>{itemMap.get(link.source === selectedRef ? link.target : link.source)?.title ?? "Connected item"}</span>{link.rationale && <small>{link.rationale}</small>}<button type="button" onClick={() => { const saved = board?.board_links.find((item) => item.link_id === link.id); if (saved) void removeUserLink(saved); }}>Remove</button></div>)}
              {selectedMentionEdges.map((edge) => {
                const otherId = edge.source_node_id === chosenNode?.node_id ? edge.target_node_id : edge.source_node_id;
                const other = graphNodeMap.get(otherId);
                return <div className="kb-connection-row" key={edge.edge_id}><strong>Source mention</strong><span>{other?.label ?? "Extracted concept"}{edge.page_number ? ` · Page ${edge.page_number}` : ""}</span><small>{edge.verification_status} · {edge.metadata?.literal_match === true ? "Exact text match" : "Candidate mention"}</small></div>;
              })}
              {selectedGraphEdges.filter((edge) => edge.relationship_type !== "CONTAINS" && edge.relationship_type !== "MENTIONS").map((edge) => <div className="kb-connection-row" key={edge.edge_id}><strong>{edge.relationship_type.replaceAll("_", " ")}</strong><span>{edge.evidence_text?.slice(0, 150) || "Candidate extracted relationship"}</span><small>{edge.extraction_method ?? "Semantica"} · {edge.confidence?.toFixed(2) ?? "n/a"} · {edge.verification_status}</small>{edge.verification_status === "suggested" && <div className="kb-review-actions"><button type="button" onClick={() => void reviewEdge(edge, "confirm")}>Confirm</button><button type="button" onClick={() => void reviewEdge(edge, "dismiss")}>Dismiss</button></div>}</div>)}
            </section>
            {chosen.kind === "card" && <div className="kb-card-actions"><button type="button" onClick={beginEditCard}>Edit card</button><button type="button" onClick={() => setShowComposer(true)}>Add another card</button><button type="button" onClick={() => void deleteSelected()}>Delete card</button></div>}
            {editingCard && chosen.kind === "card" && <form className="kb-edit-card" onSubmit={(event) => void saveCardEdits(event)}><label>Title<input value={editTitle} onChange={(event) => setEditTitle(event.target.value)} maxLength={120} required /></label><label>Details<textarea value={editContent} onChange={(event) => setEditContent(event.target.value)} maxLength={6000} rows={4} /></label><div><button type="submit" className="kb-primary">Save changes</button><button type="button" onClick={() => setEditingCard(false)}>Cancel</button></div></form>}
            <section className="kb-mentor">
              <p className="kb-eyebrow">CONTEXTUAL AI MENTOR</p>
              <h3>Explore this with Sarvam</h3>
              {mentorContext ? <div className="kb-context-source"><strong>Evidence attached</strong><span>{mentorContext.sourceLabel}{mentorContext.pageNumber ? ` · Page ${mentorContext.pageNumber}` : ""}</span><p>{cleanPassage(mentorContext.passage).slice(0, 280)}{cleanPassage(mentorContext.passage).length > 280 ? "…" : ""}</p></div> : <p className="kb-muted">Add evidence or details to this card before asking the Mentor.</p>}
              {mentorMessages.length > 0 && <div className="kb-chat-log">{mentorMessages.map((message, index) => <div className={`kb-chat-message ${message.role}`} key={`${index}-${message.role}`}><strong>{message.role === "user" ? "You" : "CANYET Mentor"}</strong><p>{message.content}</p></div>)}{mentorModel && <small>Model: {mentorModel}</small>}</div>}
              {mentorBusy && <p className="kb-muted">Sarvam is considering the selected evidence…</p>}
              {mentorError && <p className="kb-error" role="alert">{mentorError}</p>}
              <form className="kb-mentor-form" onSubmit={(event) => void askSelected(event)}>
                <textarea value={mentorQuestion} onChange={(event) => setMentorQuestion(event.target.value)} placeholder={`Ask about ${chosen.title}…`} rows={3} disabled={!mentorContext || mentorBusy} />
                <button type="submit" className="kb-primary" disabled={!mentorQuestion.trim() || !mentorContext || mentorBusy}>{mentorBusy ? "Thinking…" : "Ask Sarvam about this"}</button>
              </form>
            </section>
          </> : <>
            <p className="kb-eyebrow">BOARD INSPECTOR</p><h2>Choose an item</h2>
            <p className="kb-muted">Select a source or sticky card to inspect its evidence, connections and available Mentor context.</p>
            <div className="kb-inspector-tip"><strong>How to work here</strong><ol><li>Add a question, insight or hypothesis.</li><li>Choose “Connect items”.</li><li>Select two cards and give the relationship a meaning.</li><li>Drag cards to organise your board.</li></ol></div>
            <div className="kb-semantic-note">
              <strong>Semantica semantic engine</strong>
              {semanticStatus ? <>
                <p className={semanticStatus.ready ? "kb-engine-ready" : "kb-engine-warning"}>{semanticStatus.message}</p>
                <p>Semantica {semanticStatus.semantica_version} · Ollama server: {semanticStatus.ollama_server_available ? "ready" : "offline"} · Python SDK: {semanticStatus.ollama_sdk_available ? "installed" : "missing"} · {semanticStatus.selected_model}: {semanticStatus.model_available ? "available" : "not installed"}.</p>
                <p>Auto mode uses local LLM extraction only when the server, Python client and selected model are all ready. Otherwise it falls back to pattern-only entity extraction; it never labels pattern or adjacency fallbacks as semantic facts.</p>
                {!semanticStatus.ready && <p>Local setup: install the SDK with <code>backend\.venv\Scripts\python.exe -m pip install "ollama&gt;=0.1.0"</code> when it is missing, then run <code>{semanticStatus.recommended_model_command}</code> in a terminal with Ollama installed.</p>}
              </> : <p>{semanticStatusError || "Checking local Ollama and Semantica availability…"}</p>}
              <p>Graph builds run locally. Sarvam is called only when you submit a Mentor question.</p>
            </div>
          </>}
        </aside>
      </div>
      <footer className="kb-footer">Knowledge sources remain traceable. Reader-created connections are explicitly marked as user-confirmed; Semantica candidates remain reviewable suggestions.</footer>
    </section>
  );
}
