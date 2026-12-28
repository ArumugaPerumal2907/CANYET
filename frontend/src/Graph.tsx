import {
  Background,
  BackgroundVariant,
  Controls,
  Handle,
  MarkerType,
  MiniMap,
  Panel,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  type Edge,
  type EdgeChangeset,
  type Node,
  type NodeChangeset,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/style.css";
import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type CSSProperties,
  type FormEvent,
  type MouseEvent as ReactMouseEvent,
  type TouchEvent as ReactTouchEvent,
} from "react";
import { Link } from "react-router-dom";
import { askMentor, type MentorMessage } from "./services/mentor";
import {
  buildKnowledgeGraph,
  confirmKnowledgeRelationship,
  fetchSemanticEngineStatus,
  removeKnowledgeRelationship,
  type KnowledgeEdge,
  type KnowledgeNode,
  type SemanticEngineStatus,
  type SemanticExtractionMode,
} from "./services/knowledgeGraph";
import {
  createBoardCard,
  createBoardConnection,
  deleteBoardCard,
  deleteBoardConnection,
  fetchKnowledgeBoard,
  saveBoardPosition,
  updateBoardCard,
  type BoardCard,
  type BoardCardType,
  type BoardColor,
  type BoardLink,
  type BoardRelation,
  type KnowledgeBoard,
} from "./services/knowledgeBoard";
import type { Data } from "./App";
import { rebuildCrossBookConceptIndex } from "./services/crossBookGraph";
import "./knowledge-blackboard.css";

type CanvasMode = "graph" | "blackboard";
type BoardNodeData = {
  ref: string;
  kind: "source" | "card";
  itemType: string;
  title: string;
  preview: string;
  color: string;
  sourceLabel: string;
  bookId: string | null;
  pageNumber: number | null;
  sourceNodeId: string | null;
  node?: KnowledgeNode;
  card?: BoardCard;
};
type BoardFlowNode = Node<BoardNodeData, "canyet">;
type BoardFlowEdge = Edge<{ relationship: string; status: string; rationale?: string }>;
type MentorContext = { passage: string; pageNumber: number | null; sourceLabel: string; bookId: string | null };

const cardTypes: { value: BoardCardType; label: string }[] = [
  { value: "note", label: "Note" },
  { value: "question", label: "Question" },
  { value: "insight", label: "Insight" },
  { value: "hypothesis", label: "Hypothesis" },
  { value: "concept", label: "Concept" },
  { value: "project", label: "Project" },
  { value: "decision", label: "Decision" },
];
const relations: { value: BoardRelation; label: string }[] = [
  { value: "BUILDS_ON", label: "Builds on" },
  { value: "SUPPORTS", label: "Supports" },
  { value: "CHALLENGES", label: "Challenges" },
  { value: "CONTRADICTS", label: "Contradicts" },
  { value: "INSPIRED_BY", label: "Inspired by" },
  { value: "APPLIED_TO", label: "Applied to" },
  { value: "REVISITS", label: "Revisits" },
  { value: "RELATED_TO", label: "Related to" },
];

function cleanPassage(raw: string): string {
  return String(raw || "")
    .replace(/<tr\b[^>]*>([\s\S]*?)<\/tr>/gi, (_match, row: string) => {
      const cells = [...row.matchAll(/<t[dh]\b[^>]*>([\s\S]*?)<\/t[dh]>/gi)];
      const values = cells.map((cell) => cell[1].replace(/<[^>]*>/g, " ").trim()).filter(Boolean);
      return values.length ? `${values.join(" | ")}\n` : "";
    })
    .replace(/<br\s*\/?\s*>/gi, "\n")
    .replace(/<\/(?:p|div|li|h[1-6]|section|article)>/gi, "\n")
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/gi, " ").replace(/&amp;/gi, "&")
    .replace(/&lt;/gi, "<").replace(/&gt;/gi, ">")
    .replace(/&quot;/gi, '"').replace(/&#39;/gi, "'")
    .replace(/[ \t]+\n/g, "\n").replace(/\n{3,}/g, "\n\n").trim();
}

function nodeColor(type: string, cardColor?: string): string {
  if (cardColor) return cardColor;
  if (type === "book") return "forest";
  if (type === "passage") return "stone";
  if (type === "concept") return "copper";
  if (type === "cross_book_concept") return "lavender";
  if (type === "question") return "blue";
  if (type === "insight") return "sage";
  if (type === "hypothesis") return "lavender";
  if (type === "decision") return "rose";
  return "cream";
}

function defaultPosition(index: number) {
  const column = index % 4;
  const row = Math.floor(index / 4);
  return { x: 70 + column * 300, y: 70 + row * 210 };
}

function makeNodes(board: KnowledgeBoard, mode: CanvasMode): BoardFlowNode[] {
  const nodes: BoardFlowNode[] = [];
  const sourceNodes = board.nodes ?? [];
  sourceNodes.forEach((node, index) => {
    if (mode === "blackboard" && !["concept", "note", "bookmark"].includes(node.node_type)) return;
    const ref = `kg:${node.node_id}`;
    const position = board.positions?.[ref] ?? defaultPosition(index);
    nodes.push({
      id: ref,
      type: "canyet",
      position,
      draggable: true,
      data: {
        ref,
        kind: "source",
        itemType: node.node_type,
        title: node.label,
        preview: node.excerpt || "Source-linked record. Select to inspect its provenance and evidence.",
        color: nodeColor(node.node_type),
        sourceLabel: node.node_type === "cross_book_concept" ? "Cross-book candidate" : (node.source_type || "Book source"),
        bookId: node.book_id === "__cross_book__" ? null : node.book_id,
        pageNumber: node.page_number,
        sourceNodeId: node.node_id,
        node,
      },
    });
  });
  const cardOffset = nodes.length;
  (board.cards ?? []).forEach((card, index) => {
    const ref = `card:${card.card_id}`;
    const position = board.positions?.[ref] ?? {
      x: Number(card.x) || defaultPosition(cardOffset + index).x,
      y: Number(card.y) || defaultPosition(cardOffset + index).y,
    };
    nodes.push({
      id: ref,
      type: "canyet",
      position,
      draggable: true,
      data: {
        ref,
        kind: "card",
        itemType: card.card_type,
        title: card.title,
        preview: card.content || "Personal learning card. Add details to capture your thinking.",
        color: nodeColor(card.card_type, card.color),
        sourceLabel: "Reader-created card",
        bookId: card.book_id,
        pageNumber: card.page_number,
        sourceNodeId: card.source_node_id,
        card,
      },
    });
  });
  return nodes;
}

function makeEdges(board: KnowledgeBoard, visibleNodeIds: Set<string>): BoardFlowEdge[] {
  const edges: BoardFlowEdge[] = [];
  (board.edges ?? []).forEach((edge) => {
    if (edge.relationship_type === "CONTAINS") return;
    const source = `kg:${edge.source_node_id}`;
    const target = `kg:${edge.target_node_id}`;
    if (!visibleNodeIds.has(source) || !visibleNodeIds.has(target)) return;
    const confirmed = edge.verification_status === "user_confirmed";
    edges.push({
      id: edge.edge_id,
      source,
      target,
      type: "smoothstep",
      label: edge.relationship_type.replaceAll("_", " "),
      animated: false,
      markerEnd: { type: MarkerType.ArrowClosed, color: confirmed ? "#526f5d" : "#b7a98f" },
      style: confirmed
        ? { stroke: "#526f5d", strokeWidth: 2.2 }
        : { stroke: "#b7a98f", strokeWidth: 1.4, strokeDasharray: "5 5" },
      labelStyle: { fill: "#666b62", fontSize: 10, fontWeight: 600 },
      labelBgStyle: { fill: "#fbfaf6", fillOpacity: 0.92 },
      data: { relationship: edge.relationship_type, status: edge.verification_status },
    });
  });
  (board.board_links ?? []).forEach((link) => {
    if (!visibleNodeIds.has(link.source_ref) || !visibleNodeIds.has(link.target_ref)) return;
    edges.push({
      id: link.link_id,
      source: link.source_ref,
      target: link.target_ref,
      type: "smoothstep",
      label: link.relationship_type.replaceAll("_", " "),
      markerEnd: { type: MarkerType.ArrowClosed, color: "#315a48" },
      style: { stroke: "#315a48", strokeWidth: 2.3 },
      labelStyle: { fill: "#315a48", fontSize: 10, fontWeight: 700 },
      labelBgStyle: { fill: "#f4f3ec", fillOpacity: 0.96 },
      data: { relationship: link.relationship_type, status: link.verification_status, rationale: link.rationale },
    });
  });
  return edges;
}

function KnowledgeCardNode({ data, selected }: NodeProps<BoardFlowNode>) {
  const style = { "--node-accent": nodeAccent(data.color) } as CSSProperties;
  return (
    <div className={`kb-flow-node kb-node-${data.color} ${selected ? "is-selected" : ""}`} style={style}>
      <Handle type="target" position={Position.Left} />
      <div className="kb-flow-node-top">
        <span>{data.kind === "source" ? data.sourceLabel : data.itemType}</span>
        {data.pageNumber ? <small>p. {data.pageNumber}</small> : null}
      </div>
      <strong>{data.title}</strong>
      <p>{data.preview.slice(0, 128)}{data.preview.length > 128 ? "…" : ""}</p>
      <div className="kb-flow-node-bottom">
        <span>{data.kind === "source" ? "Source record" : "Personal card"}</span>
        {data.node?.verification_status && <small>{data.node.verification_status}</small>}
      </div>
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

function nodeAccent(color: string): string {
  const colors: Record<string, string> = {
    forest: "#315b48", stone: "#9a9b91", copper: "#b7834f", blue: "#698da0",
    sage: "#81947a", lavender: "#9587ad", rose: "#bd8580", cream: "#c7b995",
    yellow: "#c8a34e",
  };
  return colors[color] || "#81947a";
}

const nodeTypes = { canyet: KnowledgeCardNode };

function Canvas({
  nodes,
  edges,
  onNodesChange,
  onEdgesChange,
  onNodeClick,
  onPaneClick,
  onNodeDragStop,
  mode,
}: {
  nodes: BoardFlowNode[];
  edges: BoardFlowEdge[];
  onNodesChange: (changes: NodeChangeset<BoardFlowNode>) => void;
  onEdgesChange: (changes: EdgeChangeset<BoardFlowEdge>) => void;
  onNodeClick: (event: ReactMouseEvent | ReactTouchEvent, node: BoardFlowNode) => void;
  onPaneClick: () => void;
  onNodeDragStop: (event: unknown, node: BoardFlowNode) => void;
  mode: CanvasMode;
}) {
  return (
    <ReactFlowProvider>
      <div className="kb-flow-viewport">
        <ReactFlow<BoardFlowNode, BoardFlowEdge>
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          onNodeClick={onNodeClick}
          onPaneClick={onPaneClick}
          onNodeDragStop={onNodeDragStop}
          fitView
          fitViewOptions={{ padding: 0.22, maxZoom: 1.05 }}
          minZoom={0.12}
          maxZoom={1.8}
          nodesConnectable={false}
          edgesReconnectable={false}
          deleteKeyCode={null}
          panOnDrag={true}
          multiSelectionKeyCode="Shift"
          proOptions={{ hideAttribution: true }}
          defaultEdgeOptions={{ type: "smoothstep" }}
        >
          <Background variant={BackgroundVariant.Dots} gap={22} size={1} color="#deded3" />
          <Controls position="bottom-left" showInteractive={false} />
          <MiniMap pannable zoomable position="bottom-right" nodeColor={(node) => nodeAccent((node.data as BoardNodeData).color)} />
          <Panel position="top-left" className="kb-flow-mode-label">
            {mode === "graph" ? "Knowledge graph · sources and relationships" : "Blackboard · your notes and ideas"}
          </Panel>
        </ReactFlow>
      </div>
    </ReactFlowProvider>
  );
}

export default function Graph({ uploads, loading }: Data) {
  const [board, setBoard] = useState<KnowledgeBoard | null>(null);
  const [nodes, setNodes, onNodesChange] = useNodesState<BoardFlowNode>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<BoardFlowEdge>([]);
  const [mode, setMode] = useState<CanvasMode>("graph");
  const [bookFilter, setBookFilter] = useState("all");
  const [selectedRef, setSelectedRef] = useState("");
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [fullScreen, setFullScreen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [connectMode, setConnectMode] = useState(false);
  const [connectFrom, setConnectFrom] = useState("");
  const [relation, setRelation] = useState<BoardRelation>("BUILDS_ON");
  const [connectRationale, setConnectRationale] = useState("");
  const [showComposer, setShowComposer] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newContent, setNewContent] = useState("");
  const [newType, setNewType] = useState<BoardCardType>("note");
  const [newColor, setNewColor] = useState<BoardColor>("yellow");
  const [savingCard, setSavingCard] = useState(false);
  const [editingCard, setEditingCard] = useState(false);
  const [editTitle, setEditTitle] = useState("");
  const [editContent, setEditContent] = useState("");
  const [mentorQuestion, setMentorQuestion] = useState("");
  const [mentorMessages, setMentorMessages] = useState<MentorMessage[]>([]);
  const [mentorBusy, setMentorBusy] = useState(false);
  const [mentorError, setMentorError] = useState("");
  const [mentorModel, setMentorModel] = useState("");
  const [semanticStatus, setSemanticStatus] = useState<SemanticEngineStatus | null>(null);
  const [semanticStatusError, setSemanticStatusError] = useState("");
  const [extractionMode, setExtractionMode] = useState<SemanticExtractionMode>("auto");

  const load = useCallback(async () => {
    setError("");
    try {
      const result = await fetchKnowledgeBoard(bookFilter === "all" ? undefined : bookFilter);
      setBoard(result);
      const flowNodes = makeNodes(result, mode);
      setNodes(flowNodes);
      setEdges(makeEdges(result, new Set(flowNodes.map((node) => node.id))));
    } catch (caught) {
      setError((caught as Error).message);
    }
  }, [bookFilter, mode, setEdges, setNodes]);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    let active = true;
    fetchSemanticEngineStatus()
      .then((result) => { if (active) { setSemanticStatus(result); setSemanticStatusError(""); } })
      .catch((caught) => { if (active) setSemanticStatusError((caught as Error).message); });
    return () => { active = false; };
  }, []);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setFullScreen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => {
    setMentorQuestion(""); setMentorMessages([]); setMentorError(""); setMentorModel("");
  }, [selectedRef]);

  const chosen = useMemo(() => nodes.find((node) => node.id === selectedRef), [nodes, selectedRef]);
  const chosenData = chosen?.data;
  const selectedSourceNode = useMemo(() => {
    if (!board || !chosenData) return undefined;
    if (chosenData.node) return chosenData.node;
    if (chosenData.sourceNodeId) return board.nodes.find((node) => node.node_id === chosenData.sourceNodeId);
    return undefined;
  }, [board, chosenData]);
  const uploadTitle = (bookId: string | null) => bookId
    ? uploads.find((book) => book.id === bookId)?.title
      || board?.nodes.find((node) => node.node_type === "book" && node.book_id === bookId)?.label
      || "Selected document"
    : "Personal learning space";
  const bookTitle = uploadTitle(chosenData?.bookId ?? null);

  const mentorContext: MentorContext | null = useMemo(() => {
    if (!chosenData) return null;
    if (selectedSourceNode?.node_type === "cross_book_concept") return null;
    if (chosenData.kind === "card" && chosenData.card) {
      const source = chosenData.sourceNodeId
        ? board?.nodes.find((node) => node.node_id === chosenData.sourceNodeId)
        : undefined;
      const passage = source?.excerpt || chosenData.preview || chosenData.card.content;
      return passage.trim() ? {
        passage: `Reader-created ${chosenData.itemType}: ${chosenData.title}\n${chosenData.card.content}\n\nSource evidence:\n${passage}`,
        pageNumber: source?.page_number ?? chosenData.pageNumber,
        sourceLabel: source?.source_type || "Reader-created card",
        bookId: source?.book_id ?? chosenData.bookId,
      } : null;
    }
    if (selectedSourceNode?.node_type === "concept" && board) {
      const mention = board.edges.find((edge) => edge.relationship_type === "MENTIONS"
        && (edge.source_node_id === selectedSourceNode.node_id || edge.target_node_id === selectedSourceNode.node_id));
      if (mention) {
        const otherId = mention.source_node_id === selectedSourceNode.node_id ? mention.target_node_id : mention.source_node_id;
        const passageNode = board.nodes.find((node) => node.node_id === otherId);
        const passage = passageNode?.excerpt || mention.evidence_text || "";
        if (passage.trim()) return {
          passage, pageNumber: passageNode?.page_number ?? mention.page_number,
          sourceLabel: passageNode?.source_type || mention.source_type || "Source passage",
          bookId: passageNode?.book_id ?? selectedSourceNode.book_id,
        };
      }
    }
    const passage = selectedSourceNode?.excerpt || chosenData.preview;
    if (!passage.trim()) return null;
    return {
      passage,
      pageNumber: selectedSourceNode?.page_number ?? chosenData.pageNumber,
      sourceLabel: selectedSourceNode?.source_type || chosenData.sourceLabel,
      bookId: selectedSourceNode?.book_id ?? chosenData.bookId,
    };
  }, [board, chosenData, selectedSourceNode]);

  const selectedGraphEdges = useMemo(() => {
    if (!selectedSourceNode || !board) return [];
    return board.edges.filter((edge) => edge.source_node_id === selectedSourceNode.node_id || edge.target_node_id === selectedSourceNode.node_id);
  }, [board, selectedSourceNode]);
  const selectedUserLinks = useMemo(() => (board?.board_links ?? []).filter((link) => link.source_ref === selectedRef || link.target_ref === selectedRef), [board, selectedRef]);
  const selectedConnections = useMemo(() => {
    const links = selectedUserLinks.map((link) => ({
      id: link.link_id,
      relationship: link.relationship_type,
      otherRef: link.source_ref === selectedRef ? link.target_ref : link.source_ref,
      rationale: link.rationale,
      link,
    }));
    return links;
  }, [selectedUserLinks, selectedRef]);

  const handleNodeClick = async (_event: ReactMouseEvent | ReactTouchEvent, node: BoardFlowNode) => {
    if (connectMode) {
      if (!connectFrom) {
        setConnectFrom(node.id);
        setSelectedRef(node.id);
        setInspectorOpen(true);
        setStatus(`Starting point selected: ${node.data.title}. Now choose the destination item.`);
        return;
      }
      if (connectFrom === node.id) {
        setConnectFrom("");
        setStatus("Connection start cleared.");
        return;
      }
      if (connectRationale.trim().length < 5) {
        setError("Add a short explanation (at least five characters) before saving this connection.");
        return;
      }
      try {
        await createBoardConnection({
          source_ref: connectFrom,
          target_ref: node.id,
          relationship_type: relation,
          rationale: connectRationale.trim(),
        });
        setConnectFrom(""); setConnectRationale(""); setConnectMode(false);
        setSelectedRef(node.id); setStatus("Reader-confirmed connection saved.");
        await load();
      } catch (caught) { setError((caught as Error).message); }
      return;
    }
    setSelectedRef(node.id);
    setInspectorOpen(true);
  };

  const handleBuild = async () => {
    const targets = bookFilter === "all" ? uploads : uploads.filter((book) => book.id === bookFilter);
    if (!targets.length) {
      setStatus("Upload a PDF first. Discovery results are catalogue metadata and are not automatically imported as readable files.");
      return;
    }
    let allowHostedProcessing = false;
    if (extractionMode === "sarvam_llm") {
      if (!semanticStatus?.sarvam_ready) {
        setError(semanticStatus?.sarvam_message || "Sarvam hosted extraction is not enabled. Configure the backend key and explicit hosted-processing switch.");
        return;
      }
      allowHostedProcessing = window.confirm(
        "CANYET will send the source text from the selected document(s) to Sarvam 105B. This uses your Sarvam API credits and may incur charges. If Sarvam extraction fails, CANYET will retry locally with Qwen3 when available. Continue?"
      );
      if (!allowHostedProcessing) return;
    } else if (extractionMode === "auto" && semanticStatus?.sarvam_ready) {
      allowHostedProcessing = window.confirm(
        "Recommended routing will use Sarvam 105B first and Qwen3 locally if Sarvam fails. Source text will be sent to Sarvam and this may consume API credits. Choose OK to approve hosted processing. Choose Cancel to avoid hosted processing; auto will use local Qwen3 when ready, otherwise pattern-only fallback."
      );
    }    if (extractionMode === "local_llm" && !semanticStatus?.ready) {
      setError("The required local Semantica model is not ready. Check the semantic engine status before building.");
      return;
    }
    setBusy(true); setError(""); setStatus("");
    try {
      const results = [] as Awaited<ReturnType<typeof buildKnowledgeGraph>>[];
      for (const book of targets) {
        setStatus(`Analysing available text in ${book.title} with ${extractionMode} extraction…`);
        results.push(await buildKnowledgeGraph(book.id, extractionMode, allowHostedProcessing, true));
      }
      await load();
      const entities = results.reduce((sum, result) => sum + Number(result.entities_extracted || 0), 0);
      const relationships = results.reduce((sum, result) => sum + Number(result.relationships_extracted || 0), 0);
      const chunks = results.reduce((sum, result) => sum + Number(result.semantic_chunks_processed || 0), 0);
      const warnings = results.reduce((sum, result) => sum + (result.warnings?.length || 0), 0);
      const sarvamSources = results.reduce((sum, result) => sum + Number(result.provider_used_counts?.sarvam || 0), 0);
      const qwenSources = results.reduce((sum, result) => sum + Number(result.provider_used_counts?.ollama || 0), 0);
      const patternSources = results.reduce((sum, result) => sum + Number(result.provider_used_counts?.pattern || 0), 0);
      const fallbacks = results.reduce((sum, result) => sum + Number(result.local_fallback_sources || 0), 0);
      const providerSummary = [
        sarvamSources ? `Sarvam ${sarvamSources} source(s)` : "",
        qwenSources ? `Qwen ${qwenSources} source(s)` : "",
        patternSources ? `pattern ${patternSources} source(s)` : "",
      ].filter(Boolean).join(" / ") || "no provider completed extraction";
      setStatus(`${results.length} document(s) processed · ${entities} extracted entities · ${relationships} accepted relationships · ${chunks} chunks · ${warnings} warning(s) · ${providerSummary} · ${fallbacks} local fallback(s).`);
    } catch (caught) { setError((caught as Error).message); }
    finally { setBusy(false); }
  };

  const handleCrossBookResolution = async () => {
    if (bookFilter !== "all") {
      setError("Select All my documents before finding cross-book matches.");
      return;
    }
    if (uploads.length < 2) {
      setStatus("Upload at least two PDFs before checking cross-book matches.");
      return;
    }
    setBusy(true); setError(""); setStatus("Checking exact concept labels across uploaded documents…");
    try {
      const result = await rebuildCrossBookConceptIndex();
      await load();
      setStatus(
        `${result.candidate_groups_written} exact-match group(s) · ` +
        `${result.active_candidate_links_written} candidate link(s) · ` +
        `${result.documents_scanned} document(s) scanned. Review each suggestion. ` +
        `No LLM, Sarvam or hosted-model calls were made.`
      );
    } catch (caught) { setError((caught as Error).message); }
    finally { setBusy(false); }
  };
  const handleAddCard = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!newTitle.trim() || savingCard) return;
    setSavingCard(true); setError("");
    const count = (board?.cards.length ?? 0) + (board?.nodes.length ?? 0);
    try {
      const result = await createBoardCard({
        title: newTitle.trim(), content: newContent.trim(), card_type: newType, color: newColor,
        book_id: chosenData?.bookId ?? null,
        source_node_id: selectedSourceNode?.node_id ?? chosenData?.sourceNodeId ?? null,
        page_number: selectedSourceNode?.page_number ?? chosenData?.pageNumber ?? null,
        x: 70 + (count % 4) * 300, y: 70 + Math.floor(count / 4) * 210,
      });
      setNewTitle(""); setNewContent(""); setShowComposer(false);
      await load(); setSelectedRef(`card:${result.card.card_id}`); setInspectorOpen(true);
      setStatus("Your card has been saved to the personal Knowledge Blackboard.");
    } catch (caught) { setError((caught as Error).message); }
    finally { setSavingCard(false); }
  };

  const handleEditCard = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!chosenData?.card || !editTitle.trim()) return;
    try {
      await updateBoardCard(chosenData.card.card_id, { title: editTitle.trim(), content: editContent });
      setEditingCard(false); await load(); setStatus("Card updated.");
    } catch (caught) { setError((caught as Error).message); }
  };

  const handleDeleteCard = async () => {
    if (!chosenData?.card || !window.confirm("Delete this card and its personal connections?")) return;
    try {
      await deleteBoardCard(chosenData.card.card_id);
      setSelectedRef(""); setInspectorOpen(false); await load(); setStatus("Card deleted.");
    } catch (caught) { setError((caught as Error).message); }
  };

  const handleAskMentor = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const question = mentorQuestion.trim();
    if (!question || !mentorContext || mentorBusy || !chosenData) return;
    const history = mentorMessages.slice(-8).map((message) => ({ ...message, content: message.content.slice(0, 4000) }));
    setMentorMessages((current) => [...current, { role: "user", content: question }]);
    setMentorQuestion(""); setMentorBusy(true); setMentorError("");
    try {
      const context = [
        `Selected item: ${chosenData.title} (${chosenData.itemType}).`,
        `Document: ${bookTitle}. Source: ${mentorContext.pageNumber ? `page ${mentorContext.pageNumber}` : mentorContext.sourceLabel}.`,
        "Use the evidence below. Distinguish the source's statements from your interpretation:",
        cleanPassage(mentorContext.passage),
      ].join("\n\n").slice(0, 12000);
      const answer = await askMentor({
        book_title: bookTitle,
        chapter_title: mentorContext.pageNumber ? `Page ${mentorContext.pageNumber} · ${chosenData.title}` : chosenData.title,
        passage: context,
        question,
        history,
      });
      setMentorMessages((current) => [...current, { role: "assistant", content: answer.answer }]);
      setMentorModel(answer.model || "Sarvam");
    } catch (caught) { setMentorError((caught as Error).message); }
    finally { setMentorBusy(false); }
  };

  const reviewRelationship = async (edge: KnowledgeEdge, action: "confirm" | "dismiss") => {
    try {
      if (action === "confirm") await confirmKnowledgeRelationship(edge.edge_id);
      else await removeKnowledgeRelationship(edge.edge_id);
      await load(); setStatus(action === "confirm" ? "Relationship confirmed." : "Suggestion dismissed.");
    } catch (caught) { setError((caught as Error).message); }
  };

  const removeUserLink = async (link: BoardLink) => {
    try { await deleteBoardConnection(link.link_id); await load(); setStatus("Personal connection removed."); }
    catch (caught) { setError((caught as Error).message); }
  };

  const onNodeDragStop = async (_event: unknown, node: BoardFlowNode) => {
    try { await saveBoardPosition(node.id, node.position.x, node.position.y); }
    catch (caught) { setError((caught as Error).message); }
  };

  const itemCount = nodes.length;
  const semanticEdgeCount = (board?.edges ?? []).filter((edge) => !["CONTAINS", "MENTIONS"].includes(edge.relationship_type)).length;
  const currentUpload = uploads.find((book) => book.id === bookFilter);

  return (
    <section className={`kb-page ${fullScreen ? "kb-fullscreen" : ""}`}>
      <header className="kb-header">
        <div className="kb-heading">
          <p className="kb-eyebrow">CANYET / YOUR THINKING SPACE</p>
          <h1>Knowledge workspace</h1>
          <p className="kb-intro">Explore evidence in graph mode. Arrange your own questions, notes and insights on the blackboard.</p>
        </div>
        <div className="kb-header-actions">
          <button type="button" onClick={() => { void load(); void fetchSemanticEngineStatus().then(setSemanticStatus).catch((caught) => setSemanticStatusError((caught as Error).message)); }} disabled={busy}>Refresh</button>
          <button type="button" onClick={() => setShowComposer((value) => !value)}>+ Add card</button>
          <button type="button" className="kb-primary" onClick={() => void handleBuild()} disabled={busy || loading || !uploads.length}>{busy ? "Analysing…" : "Build from reading"}</button>
          <button type="button" onClick={() => void handleCrossBookResolution()} disabled={busy || loading || uploads.length < 2 || bookFilter !== "all"} title="Exact normalized labels and matching entity types only; suggestions require review.">Find cross-book matches</button>
          <button type="button" onClick={() => setFullScreen((value) => !value)}>{fullScreen ? "Exit full screen" : "Full screen"}</button>
        </div>
      </header>

      <div className="kb-status-row">
        <div className="kb-stats">
          <span><strong>{itemCount}</strong> visible items</span>
          <span><strong>{semanticEdgeCount + (board?.board_links.length ?? 0)}</strong> semantic / personal links</span>
          <span><strong>{board?.stats.source_mentions ?? 0}</strong> source mentions</span>
        </div>
        <div className={`kb-engine-state ${semanticStatus?.ready || semanticStatus?.sarvam_ready ? "ready" : "warning"}`} title={semanticStatus?.message || semanticStatusError}>
          <i />{semanticStatus?.sarvam_ready ? `Sarvam primary · Qwen ${semanticStatus.ready ? "fallback ready" : "fallback unavailable"}` : semanticStatus?.ready ? `${semanticStatus.selected_model} fallback ready` : semanticStatusError ? "Semantic engine unavailable" : "Checking semantic engine"}
        </div>
      </div>

      {error && <p className="kb-error" role="alert">{error}</p>}
      {status && <p className="kb-status-message" role="status">{status}</p>}

      {showComposer && (
        <form className="kb-composer" onSubmit={(event) => void handleAddCard(event)}>
          <div className="kb-composer-heading"><div><span className="kb-eyebrow">CAPTURE AN IDEA</span><h2>New blackboard card</h2></div><button type="button" onClick={() => setShowComposer(false)}>Close</button></div>
          <div className="kb-composer-fields">
            <label>Title<input value={newTitle} onChange={(event) => setNewTitle(event.target.value)} maxLength={120} placeholder="Name the idea or question" required /></label>
            <label>Type<select value={newType} onChange={(event) => setNewType(event.target.value as BoardCardType)}>{cardTypes.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}</select></label>
            <label>Colour<select value={newColor} onChange={(event) => setNewColor(event.target.value as BoardColor)}><option value="yellow">Yellow</option><option value="sage">Sage</option><option value="cream">Cream</option><option value="blue">Blue</option><option value="lavender">Lavender</option><option value="rose">Rose</option></select></label>
          </div>
          <label className="kb-composer-content">Details<textarea value={newContent} onChange={(event) => setNewContent(event.target.value)} maxLength={6000} rows={3} placeholder="Capture your interpretation, question, hypothesis or next step…" /></label>
          {chosenData && <p className="kb-muted">This card will be linked to the selected item: <strong>{chosenData.title}</strong>.</p>}
          <div className="kb-form-actions"><button type="submit" className="kb-primary" disabled={!newTitle.trim() || savingCard}>{savingCard ? "Saving…" : "Save card"}</button></div>
        </form>
      )}

      <div className={`kb-workspace ${inspectorOpen ? "inspector-open" : ""}`}>
        <div className="kb-canvas-column">
          <div className="kb-canvas-toolbar">
            <div className="kb-mode-switch" role="group" aria-label="Workspace mode">
              <button type="button" className={mode === "graph" ? "active" : ""} aria-pressed={mode === "graph"} onClick={() => { setMode("graph"); setSelectedRef(""); setInspectorOpen(false); }}>Knowledge graph</button>
              <button type="button" className={mode === "blackboard" ? "active" : ""} aria-pressed={mode === "blackboard"} onClick={() => { setMode("blackboard"); setSelectedRef(""); setInspectorOpen(false); }}>Blackboard</button>
            </div>
            <label className="kb-scope">Scope
              <select value={bookFilter} onChange={(event) => { setBookFilter(event.target.value); setSelectedRef(""); setInspectorOpen(false); }}>
                <option value="all">All my documents</option>
                {uploads.map((book) => <option key={book.id} value={book.id}>{book.title}</option>)}
              </select>
            </label>
            <label className="kb-extraction">Extraction
              <select value={extractionMode} onChange={(event) => setExtractionMode(event.target.value as SemanticExtractionMode)}>
                <option value="sarvam_llm">Sarvam 105B - hosted (approval required)</option>
                <option value="local_llm">Require local model</option>
                <option value="auto">Recommended · Sarvam primary + Qwen fallback</option>
                <option value="pattern">Pattern only</option>
              </select>
            </label>
            <button type="button" className={connectMode ? "active" : ""} onClick={() => { setConnectMode((value) => !value); setConnectFrom(""); }} disabled={nodes.length < 2}>{connectMode ? "Cancel connection" : "Connect two items"}</button>
            <button type="button" onClick={() => setInspectorOpen((value) => !value)}>{inspectorOpen ? "Hide details" : "Show details"}</button>
          </div>
          {connectMode && (
            <div className="kb-connect-bar">
              <label>Relationship<select value={relation} onChange={(event) => setRelation(event.target.value as BoardRelation)}>{relations.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}</select></label>
              <label className="kb-rationale">Why are these connected?<input value={connectRationale} onChange={(event) => setConnectRationale(event.target.value)} maxLength={1000} placeholder="Explain the relationship (required)" /></label>
              <span>{connectFrom ? "Now select the destination item on the canvas." : "Select the first item, then the second item."}</span>
            </div>
          )}
          <div className="kb-flow-frame">
            <Canvas
              nodes={nodes}
              edges={edges}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onNodeClick={(event, node) => void handleNodeClick(event, node)}
              onPaneClick={() => { if (!connectMode) { setSelectedRef(""); setInspectorOpen(false); } }}
              onNodeDragStop={(event, node) => void onNodeDragStop(event, node)}
              mode={mode}
            />
            {nodes.length === 0 && (
              <div className="kb-empty-overlay">
                <strong>{mode === "graph" ? "Your knowledge canvas is ready" : "Your blackboard is clear"}</strong>
                <p>{uploads.length ? "Build from available reading text, or add a personal card to start arranging your ideas." : "Upload a PDF to create source records, or add a personal card to start."}</p>
                <div><button type="button" className="kb-primary" onClick={() => setShowComposer(true)}>Add your first card</button>{uploads.length > 0 && <button type="button" onClick={() => void handleBuild()}>Build from reading</button>}</div>
              </div>
            )}
          </div>
          <p className="kb-canvas-note">Drag nodes to arrange them · scroll or pinch to zoom · drag the canvas to pan · use the minimap to navigate larger workspaces.</p>
        </div>

        {inspectorOpen && (
          <aside className="kb-inspector">
            <div className="kb-inspector-top"><span className="kb-eyebrow">ITEM INSPECTOR</span><button type="button" onClick={() => { setInspectorOpen(false); setSelectedRef(""); }}>Close</button></div>
            {chosenData ? <>
              <span className="kb-inspector-type">{chosenData.itemType.replaceAll("_", " ")}</span>
              <h2>{chosenData.title}</h2>
              <p className="kb-inspector-meta">{chosenData.sourceLabel}{chosenData.pageNumber ? ` · Page ${chosenData.pageNumber}` : ""}</p>
              <div className="kb-inspector-evidence">{cleanPassage(chosenData.preview)}</div>
              {chosenData.bookId && chosenData.pageNumber && <Link className="kb-source-link" to={`/read/${chosenData.bookId}?page=${chosenData.pageNumber}`}>Open original page {chosenData.pageNumber} ↗</Link>}

              <section className="kb-inspector-section">
                <h3>Evidence and provenance</h3>
                {selectedSourceNode ? <>
                  <p><strong>Source type:</strong> {selectedSourceNode.source_type || "Uploaded document"}</p>
                  <p><strong>Extraction:</strong> {selectedSourceNode.extraction_method || "Source record"}</p>
                  <p><strong>Verification:</strong> {selectedSourceNode.verification_status}</p>
                  {selectedSourceNode.confidence !== null && <p><strong>Confidence:</strong> {selectedSourceNode.confidence.toFixed(2)}</p>}
                </> : <p className="kb-muted">This is a reader-created record. It is not presented as a statement extracted from the source.</p>}
              </section>

              <section className="kb-inspector-section">
                <h3>Connections</h3>
                {selectedConnections.map((item) => {
                  const other = nodes.find((node) => node.id === item.otherRef);
                  return <div className="kb-connection-row" key={item.id}><strong>{item.relationship.replaceAll("_", " ")}</strong><span>{other?.data.title || "Connected item"}</span><small>{item.rationale}</small><button type="button" onClick={() => void removeUserLink(item.link)}>Remove connection</button></div>;
                })}
                {selectedGraphEdges.filter((edge) => edge.relationship_type !== "CONTAINS").map((edge) => {
                  const otherId = edge.source_node_id === selectedSourceNode?.node_id ? edge.target_node_id : edge.source_node_id;
                  const other = board?.nodes.find((node) => node.node_id === otherId);
                  return <div className="kb-connection-row" key={edge.edge_id}><strong>{edge.relationship_type.replaceAll("_", " ")}</strong><span>{other?.label || "Related source"}</span><small>{typeof edge.metadata?.member_book_title === "string" ? `${edge.metadata.member_book_title} · ` : ""}{edge.extraction_method || "Semantica"} · {edge.confidence?.toFixed(2) ?? "n/a"} · {edge.verification_status}</small>{edge.evidence_text && <p>{cleanPassage(edge.evidence_text).slice(0, 240)}</p>}{edge.verification_status === "suggested" && <div className="kb-review-actions"><button type="button" onClick={() => void reviewRelationship(edge, "confirm")}>Confirm</button><button type="button" onClick={() => void reviewRelationship(edge, "dismiss")}>Dismiss</button></div>}</div>;
                })}
                {selectedConnections.length === 0 && selectedGraphEdges.length === 0 && <p className="kb-muted">No relationships are recorded for this item yet.</p>}
              </section>

              {chosenData.card && <div className="kb-card-actions"><button type="button" onClick={() => { setEditTitle(chosenData.card?.title || ""); setEditContent(chosenData.card?.content || ""); setEditingCard(true); }}>Edit card</button><button type="button" onClick={() => void handleDeleteCard()}>Delete card</button></div>}
              {editingCard && chosenData.card && <form className="kb-edit-form" onSubmit={(event) => void handleEditCard(event)}><label>Title<input value={editTitle} onChange={(event) => setEditTitle(event.target.value)} maxLength={120} required /></label><label>Details<textarea value={editContent} onChange={(event) => setEditContent(event.target.value)} maxLength={6000} rows={4} /></label><div><button type="submit" className="kb-primary">Save</button><button type="button" onClick={() => setEditingCard(false)}>Cancel</button></div></form>}

              <section className="kb-mentor">
                <p className="kb-eyebrow">CONTEXTUAL AI MENTOR</p>
                <h3>Question this evidence</h3>
                {mentorContext ? <div className="kb-context-source"><strong>Context attached</strong><span>{mentorContext.sourceLabel}{mentorContext.pageNumber ? ` · Page ${mentorContext.pageNumber}` : ""}</span><p>{cleanPassage(mentorContext.passage).slice(0, 300)}{mentorContext.passage.length > 300 ? "…" : ""}</p></div> : <p className="kb-muted">No source passage is attached. Add evidence to the card before asking a source-grounded question.</p>}
                {mentorMessages.length > 0 && <div className="kb-chat-log">{mentorMessages.map((message, index) => <div className={`kb-chat-message ${message.role}`} key={`${index}-${message.role}`}><strong>{message.role === "user" ? "You" : "CANYET Mentor"}</strong><p>{message.content}</p></div>)}{mentorModel && <small>Model: {mentorModel}</small>}</div>}
                {mentorBusy && <p className="kb-muted">Mentor is processing the selected evidence…</p>}
                {mentorError && <p className="kb-error" role="alert">{mentorError}</p>}
                <form className="kb-mentor-form" onSubmit={(event) => void handleAskMentor(event)}><textarea value={mentorQuestion} onChange={(event) => setMentorQuestion(event.target.value)} placeholder={`Ask about ${chosenData.title}…`} rows={3} disabled={!mentorContext || mentorBusy} /><button type="submit" className="kb-primary" disabled={!mentorQuestion.trim() || !mentorContext || mentorBusy}>{mentorBusy ? "Thinking…" : "Ask Mentor"}</button></form>
              </section>
            </> : <>
              <h2>Select a canvas item</h2>
              <p className="kb-muted">The inspector opens only when an item is selected. Your canvas remains full width when it is closed.</p>
              <section className="kb-inspector-section"><h3>Semantic engine</h3>{semanticStatus ? <><p className={semanticStatus.ready || semanticStatus.sarvam_ready ? "kb-engine-ready" : "kb-engine-warning"}>{semanticStatus.provider_policy_message || semanticStatus.message}</p><small>Semantica {semanticStatus.semantica_version} · Sarvam {semanticStatus.sarvam_ready ? "enabled" : "disabled"} · Qwen {semanticStatus.ollama_server_available && semanticStatus.model_available ? "ready" : "unavailable"} · {semanticStatus.selected_model}</small></> : <p>{semanticStatusError || "Checking engine…"}</p>}</section>
              <section className="kb-inspector-section"><h3>Current scope</h3><p>{bookFilter === "all" ? "All uploaded documents and personal learning records." : currentUpload?.title || "Selected document"}</p><p className="kb-muted">The original document remains separate from extracted suggestions and reader-created interpretations.</p></section>
            </>}
          </aside>
        )}
      </div>

      <footer className="kb-footer">Source records retain page provenance. Extracted relationships remain suggestions until reviewed; personal connections require an explanation. Cross-book candidates use exact normalized labels and matching entity types only; no synonyms, translations or semantic equivalence are inferred. OCR and translation remain separate processing steps.</footer>
    </section>
  );
}
