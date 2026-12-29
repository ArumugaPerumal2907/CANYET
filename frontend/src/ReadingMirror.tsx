import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { BookOpen, CalendarDays, Clock3, GitBranch, RefreshCw, Sparkles } from 'lucide-react'
import type { Data } from './App'
import { confirmKnowledgeRelationship, fetchKnowledgeGraph, removeKnowledgeRelationship, type KnowledgeEdge, type KnowledgeGraph } from './services/knowledgeGraph'
import { fetchCrossBookConceptIndex, rebuildCrossBookConceptIndex, type CrossBookIndex } from './services/crossBookGraph'
import './reading-mirror.css'
import './daily-reflection.css'
import './knowledge-evolution.css'

type Evidence = { page_number: number; quote: string }
type CapturedConcept = {
  name: string
  origin?: string
  category?: string
  description?: string
  evidence?: Evidence[]
}
type CapturedInsight = { text: string; evidence?: Evidence[] }
type CapturedConnection = {
  source: string
  target: string
  relationship_type?: string
  classification?: string
  explanation?: string
  evidence?: Evidence[]
}
type KnowledgeCapture = {
  concepts?: CapturedConcept[]
  insights?: CapturedInsight[]
  connections?: CapturedConnection[]
}
type Interaction = {
  interaction_id: string
  session_date: string
  current_page: number | null
  question: string
  answer: string
  context_pages: number[]
  knowledge_capture: KnowledgeCapture
  status: string
  created_at: string
  updated_at?: string
}
type MemoryResponse = {
  success: boolean
  book_id: string
  interaction_count: number
  interactions: Interaction[]
}


type DailyReflectionContent = {
  title: string
  summary: string
  learning_progression: string
  themes: { name: string; description: string; page_numbers: number[]; interaction_numbers: number[] }[]
  connections: { source: string; relationship_type: string; target: string; classification: string; explanation: string; page_numbers: number[]; interaction_numbers: number[] }[]
  unresolved_questions: string[]
  next_reading_prompts: string[]
  closing_reflection: string
}
type DailyReflectionRecord = {
  reflection_id: string
  book_id: string
  session_date: string
  reflection: DailyReflectionContent
  model: string
  source_interaction_count: number
  source_updated_at: string
  graph_status: string
  created_at: string
  updated_at: string
}
type DailyReflectionResponse = {
  success: boolean
  book_id: string
  session_date: string
  reflection: DailyReflectionRecord | null
  is_stale: boolean
  current_interaction_count: number
}

type ConnectionView = {
  edge: KnowledgeEdge
  source: string
  target: string
  classification: string
  explanation: string
  interactionId: string
}

const API_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '')
const CONNECTION_TYPES = new Set(['BUILDS_ON', 'SUPPORTS', 'CHALLENGES', 'CONTRADICTS', 'INSPIRED_BY', 'APPLIED_TO', 'REVISITS', 'RELATED_TO'])

async function fetchMemory(bookId: string): Promise<MemoryResponse> {
  const response = await fetch(`${API_URL}/api/reading-memory/${encodeURIComponent(bookId)}?limit=250`, {
    headers: { Accept: 'application/json' },
  })
  const payload = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(payload.detail || `Reading Memory API error (${response.status})`)
  return payload as MemoryResponse
}


async function fetchDailyReflection(bookId: string, sessionDate: string): Promise<DailyReflectionResponse> {
  const response = await fetch(`${API_URL}/api/reading-memory/${encodeURIComponent(bookId)}/reflection?session_date=${encodeURIComponent(sessionDate)}`, {
    headers: { Accept: 'application/json' },
  })
  const payload = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(payload.detail || `Daily Reflection API error (${response.status})`)
  return payload as DailyReflectionResponse
}

async function generateDailyReflection(bookId: string, sessionDate: string): Promise<{ success: boolean; cached: boolean; sarvam_api_calls: number; reflection: DailyReflectionRecord }> {
  const response = await fetch(`${API_URL}/api/reading-memory/${encodeURIComponent(bookId)}/reflection`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({ session_date: sessionDate }),
  })
  const payload = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(payload.detail || `Daily Reflection API error (${response.status})`)
  return payload
}

function formatTime(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

function formatDate(value: string): string {
  const date = new Date(`${value}T00:00:00`)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString([], { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })
}

function pagesLabel(pages: number[]): string {
  return [...new Set(pages)].sort((a, b) => a - b).map(page => `p. ${page}`).join(' · ')
}

export default function ReadingMirror({ uploads, loading }: Data) {
  const [bookId, setBookId] = useState('')
  const [dateFilter, setDateFilter] = useState('all')
  const [memory, setMemory] = useState<MemoryResponse | null>(null)
  const [graph, setGraph] = useState<KnowledgeGraph | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [reflection, setReflection] = useState<DailyReflectionRecord | null>(null)
  const [reflectionStale, setReflectionStale] = useState(false)
  const [reflectionCurrentCount, setReflectionCurrentCount] = useState(0)
  const [reflectionLoading, setReflectionLoading] = useState(false)
  const [reflectionBusy, setReflectionBusy] = useState(false)
  const [reflectionError, setReflectionError] = useState('')
  const [scope, setScope] = useState<'book' | 'library'>('book')
  const [crossIndex, setCrossIndex] = useState<CrossBookIndex | null>(null)
  const [crossGraph, setCrossGraph] = useState<KnowledgeGraph | null>(null)
  const [crossBusy, setCrossBusy] = useState(false)
  const [crossError, setCrossError] = useState('')
  const [crossStatus, setCrossStatus] = useState('')

  useEffect(() => {
    if (!bookId && uploads.length) setBookId(uploads[0].id)
  }, [uploads, bookId])

  async function refresh() {
    if (!bookId) return
    setBusy(true)
    setError('')
    try {
      const [trail, graphData] = await Promise.all([
        fetchMemory(bookId),
        fetchKnowledgeGraph(bookId),
      ])
      setMemory(trail)
      setGraph(graphData)
    } catch (e) {
      setError((e as Error).message || 'Could not load the reading mirror.')
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => {
    if (bookId) void refresh()
    // refresh intentionally follows the selected book only.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bookId])

  async function refreshCrossBook() {
    setCrossBusy(true)
    setCrossError('')
    try {
      const [index, graphData] = await Promise.all([
        fetchCrossBookConceptIndex(),
        fetchKnowledgeGraph(),
      ])
      setCrossIndex(index)
      setCrossGraph(graphData)
    } catch (caught) {
      setCrossError((caught as Error).message || 'Could not load cross-book knowledge.')
    } finally {
      setCrossBusy(false)
    }
  }

  useEffect(() => {
    if (scope === 'library') void refreshCrossBook()
    // Scope changes are the only trigger; explicit refresh actions are handled by the buttons.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scope])

  async function onRebuildExactMatches() {
    setCrossBusy(true)
    setCrossError('')
    setCrossStatus('Scanning source-grounded concepts. This uses no Sarvam request.')
    try {
      const result = await rebuildCrossBookConceptIndex()
      const [index, graphData] = await Promise.all([fetchCrossBookConceptIndex(), fetchKnowledgeGraph()])
      setCrossIndex(index)
      setCrossGraph(graphData)
      setCrossStatus(`Exact-match scan complete · ${result.candidate_groups_written} groups · 0 Sarvam calls.`)
    } catch (caught) {
      setCrossError((caught as Error).message || 'Exact matching failed.')
      setCrossStatus('')
    } finally {
      setCrossBusy(false)
    }
  }

  async function onDiscoverSemanticLinks() {
    setCrossBusy(true)
    setCrossError('')
    setCrossStatus('Sending one explicit semantic-discovery request to Sarvam 105B…')
    try {
      const response = await fetch(`${API_URL}/api/knowledge-graph/cross-book/semantic-discover`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ max_concepts: 48 }),
      })
      const payload = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(payload.detail || `Semantic discovery failed (${response.status})`)
      const graphData = await fetchKnowledgeGraph()
      setCrossGraph(graphData)
      setCrossStatus(`Sarvam call complete · ${payload.proposals_saved ?? 0} evidence-checked proposals saved · ${payload.sarvam_api_calls ?? 1} API call.`)
    } catch (caught) {
      setCrossError((caught as Error).message || 'Semantic discovery failed.')
      setCrossStatus('')
    } finally {
      setCrossBusy(false)
    }
  }

  async function reviewCrossBookLink(edgeId: string, approve: boolean) {
    setCrossBusy(true)
    setCrossError('')
    try {
      if (approve) await confirmKnowledgeRelationship(edgeId)
      else await removeKnowledgeRelationship(edgeId)
      const graphData = await fetchKnowledgeGraph()
      setCrossGraph(graphData)
      setCrossStatus(approve ? 'Connection approved and saved to the knowledge graph.' : 'Suggestion rejected and removed from the active view.')
    } catch (caught) {
      setCrossError((caught as Error).message || 'Could not update the connection.')
    } finally {
      setCrossBusy(false)
    }
  }

  const semanticEdges = useMemo(() => (crossGraph?.edges ?? [])
    .filter(edge => edge.source_type === 'cross_book_semantic')
    .slice().reverse(), [crossGraph])
  const crossNodeLabels = useMemo(() => new Map((crossGraph?.nodes ?? []).map(node => [node.node_id, node])), [crossGraph])

  const interactions = useMemo(() => {
    const items = [...(memory?.interactions ?? [])]
      .filter(item => dateFilter === 'all' || item.session_date === dateFilter)
      .sort((a, b) => a.created_at.localeCompare(b.created_at))
    return items
  }, [memory, dateFilter])

  const dates = useMemo(() => [...new Set((memory?.interactions ?? []).map(item => item.session_date))].sort().reverse(), [memory])
  const reflectionDate = dateFilter === 'all' ? (dates[0] ?? '') : dateFilter
  const reflectionSourceVersion = (memory?.interactions ?? []).map(item => `${item.interaction_id}:${item.updated_at ?? ''}`).join('|')
  const nodeLabels = useMemo(() => new Map((graph?.nodes ?? []).map(node => [node.node_id, node.label])), [graph])

  const connectionViews = useMemo<ConnectionView[]>(() => {
    return (graph?.edges ?? [])
      .filter(edge => CONNECTION_TYPES.has(edge.relationship_type))
      .map(edge => {
        const metadata = edge.metadata ?? {}
        return {
          edge,
          source: nodeLabels.get(edge.source_node_id) || 'Earlier idea',
          target: nodeLabels.get(edge.target_node_id) || 'New idea',
          classification: String(metadata.classification || (edge.verification_status === 'user_confirmed' ? 'READER CONFIRMED' : 'SUGGESTED')),
          explanation: String(metadata.explanation || edge.evidence_text || ''),
          interactionId: String(metadata.interaction_id || edge.source_id || ''),
        }
      })
      .filter(item => item.interactionId && interactions.some(interaction => interaction.interaction_id === item.interactionId))
      .reverse()
  }, [graph, interactions, nodeLabels])

  const concepts = useMemo(() => {
    const unique = new Map<string, { name: string; origin: string; pages: number[] }>()
    for (const interaction of interactions) {
      for (const concept of interaction.knowledge_capture?.concepts ?? []) {
        const key = concept.name.trim().toLocaleLowerCase()
        if (!key) continue
        const existing = unique.get(key)
        const pages = (concept.evidence ?? []).map(item => item.page_number)
        unique.set(key, {
          name: concept.name,
          origin: concept.origin || existing?.origin || 'captured idea',
          pages: [...new Set([...(existing?.pages ?? []), ...pages])].sort((a, b) => a - b),
        })
      }
    }
    return [...unique.values()]
  }, [interactions])

  const pageCount = useMemo(() => new Set(interactions.flatMap(item => [
    ...(item.current_page ? [item.current_page] : []),
    ...(item.context_pages ?? []),
  ])).size, [interactions])
  const readingDays = new Set((memory?.interactions ?? []).map(item => item.session_date)).size
  const selectedBook = uploads.find(book => book.id === bookId)

  useEffect(() => {
    if (!bookId || !reflectionDate) {
      setReflection(null)
      setReflectionStale(false)
      setReflectionCurrentCount(0)
      setReflectionError('')
      return
    }
    let active = true
    setReflectionLoading(true)
    setReflectionError('')
    fetchDailyReflection(bookId, reflectionDate)
      .then(result => {
        if (!active) return
        setReflection(result.reflection)
        setReflectionStale(result.is_stale)
        setReflectionCurrentCount(result.current_interaction_count)
      })
      .catch(error => {
        if (active) setReflectionError((error as Error).message || 'Could not load the saved reflection.')
      })
      .finally(() => { if (active) setReflectionLoading(false) })
    return () => { active = false }
  }, [bookId, reflectionDate, reflectionSourceVersion])

  async function onGenerateReflection() {
    if (!bookId || !reflectionDate || reflectionBusy) return
    setReflectionBusy(true)
    setReflectionError('')
    try {
      const result = await generateDailyReflection(bookId, reflectionDate)
      setReflection(result.reflection)
      setReflectionStale(false)
      setReflectionCurrentCount(result.reflection.source_interaction_count)
    } catch (error) {
      setReflectionError((error as Error).message || 'Could not generate the daily reflection.')
    } finally {
      setReflectionBusy(false)
    }
  }

  return (
    <div className="mirror-shell">
      <header className="mirror-header">
        <div>
          <p className="mirror-eyebrow">YOUR PERSONAL KNOWLEDGE TRAIL</p>
          <h1>Reading Mirror</h1>
          <p className="mirror-subtitle">A record of what you asked, what you explored, and how your ideas connect over time.</p>
        </div>
        <button className="mirror-refresh" onClick={() => void (scope === 'book' ? refresh() : refreshCrossBook())} disabled={scope === 'book' ? (!bookId || busy) : crossBusy}>
          <RefreshCw size={15} className={(scope === 'book' ? busy : crossBusy) ? 'mirror-spin' : ''} /> Refresh
        </button>
      </header>

      <div className="mirror-scope-tabs" role="group" aria-label="Knowledge evolution scope">
        <button type="button" className={scope === 'book' ? 'is-active' : ''} aria-pressed={scope === 'book'} onClick={() => setScope('book')}>This book</button>
        <button type="button" className={scope === 'library' ? 'is-active' : ''} aria-pressed={scope === 'library'} onClick={() => setScope('library')}>Across my books <span>{uploads.length}</span></button>
      </div>

      {scope === 'book' && <section className="mirror-toolbar">
        <label>
          <span><BookOpen size={14} /> Book</span>
          <select value={bookId} onChange={event => { setBookId(event.target.value); setDateFilter('all') }} disabled={loading || uploads.length === 0}>
            {uploads.length === 0 && <option value="">No uploaded books yet</option>}
            {uploads.map(book => <option key={book.id} value={book.id}>{book.title}</option>)}
          </select>
        </label>
        <label>
          <span><CalendarDays size={14} /> Reading day</span>
          <select value={dateFilter} onChange={event => setDateFilter(event.target.value)} disabled={!dates.length}>
            <option value="all">All reading days</option>
            {dates.map(date => <option key={date} value={date}>{formatDate(date)}</option>)}
          </select>
        </label>
        {selectedBook && <span className="mirror-book-meta">{selectedBook.page_count} pages · {selectedBook.author || 'Author not listed'}</span>}
      </section>}

      {scope === 'book' && <>
      {error && <div className="mirror-error" role="alert">{error}</div>}

      <section className="mirror-stats">
        <div><strong>{interactions.length}</strong><span>Questions captured</span></div>
        <div><strong>{concepts.length}</strong><span>Distinct ideas captured</span></div>
        <div><strong>{connectionViews.length}</strong><span>Connections in this view</span></div>
        <div><strong>{pageCount}</strong><span>Pages touched or retrieved</span></div>
      </section>

      {!bookId && !loading && <div className="mirror-empty"><BookOpen size={26} /><h2>Your reading trail starts with a book</h2><p>Upload a book and ask questions in Reader. CANYET will build this trail as you read.</p><Link to="/library">Open your library</Link></div>}
      {bookId && busy && !memory && <div className="mirror-loading">Loading your reading history…</div>}
      {bookId && memory && memory.interaction_count === 0 && <div className="mirror-empty"><Sparkles size={26} /><h2>No reading interactions yet</h2><p>Open this book in Reader and ask your first question. Your question, answer and extracted ideas will appear here automatically.</p><Link to={`/read/${bookId}`}>Continue reading</Link></div>}

      {memory && memory.interaction_count > 0 && reflectionDate && (
        <section className="mirror-reflection-panel">
          <div className="mirror-reflection-header">
            <div>
              <p className="mirror-eyebrow">DAILY READING REFLECTION</p>
              <h2>{formatDate(reflectionDate)}</h2>
              <p className="mirror-muted">Generated only when you request it. Uses saved questions, answers, ideas and relationships from this reading day. {dateFilter === 'all' ? 'All days is selected, so this panel targets your most recent reading day; choose a specific date above to reflect another day.' : 'This reflection is limited to the selected reading day.'}</p>
            </div>
            <button className="mirror-reflection-button" onClick={() => void onGenerateReflection()} disabled={reflectionBusy || reflectionLoading || reflectionCurrentCount === 0 || (!!reflection && !reflectionStale)}>
              <Sparkles size={15} className={reflectionBusy ? 'mirror-spin' : ''} />
              {reflectionBusy ? 'Generating…' : reflection ? (reflectionStale ? 'Update reflection' : 'Reflection saved') : 'Generate my reflection'}
            </button>
          </div>
          {reflectionLoading && <p className="mirror-muted">Checking for a saved reflection…</p>}
          {reflectionError && <div className="mirror-error" role="alert">{reflectionError}</div>}
          {reflection && (
            <div className="mirror-reflection-content">
              <div className="mirror-reflection-summary">
                <div className="mirror-reflection-kicker">YOUR READING DAY IN REVIEW</div>
                <h3>{reflection.reflection.title}</h3>
                <p>{reflection.reflection.summary}</p>
                <small>{reflection.source_interaction_count} saved interactions · {reflection.model} · {reflection.graph_status.replaceAll('_', ' ')}</small>
              </div>
              {!!reflection.reflection.learning_progression && (
                <div className="mirror-reflection-section">
                  <h3>How your exploration developed</h3>
                  <p>{reflection.reflection.learning_progression}</p>
                </div>
              )}
              {!!reflection.reflection.themes.length && (
                <div className="mirror-reflection-section">
                  <h3>Themes that emerged</h3>
                  <div className="mirror-reflection-theme-grid">
                    {reflection.reflection.themes.map((theme, index) => (
                      <article key={`${theme.name}-${index}`}>
                        <strong>{theme.name}</strong>
                        <p>{theme.description}</p>
                        <small>{theme.page_numbers.length ? pagesLabel(theme.page_numbers) : 'No page citation attached'}{theme.interaction_numbers.length ? ` · Interactions ${theme.interaction_numbers.join(', ')}` : ''}</small>
                      </article>
                    ))}
                  </div>
                </div>
              )}
              {!!reflection.reflection.connections.length && (
                <div className="mirror-reflection-section">
                  <h3>Connections across your questions</h3>
                  <div className="mirror-reflection-edges">
                    {reflection.reflection.connections.map((connection, index) => (
                      <article key={`${connection.source}-${connection.target}-${index}`}>
                        <div className="mirror-mini-edge"><span>{connection.source}</span><b>{connection.relationship_type.replaceAll('_', ' ')}</b><span>{connection.target}</span></div>
                        <small>{connection.classification} · {connection.page_numbers.length ? pagesLabel(connection.page_numbers) : 'No page citation attached'}</small>
                        <p>{connection.explanation}</p>
                      </article>
                    ))}
                  </div>
                </div>
              )}
              <div className="mirror-reflection-bottom-grid">
                {!!reflection.reflection.unresolved_questions.length && (
                  <div className="mirror-reflection-section">
                    <h3>Questions still open</h3>
                    <ul>{reflection.reflection.unresolved_questions.map((item, index) => <li key={index}>{item}</li>)}</ul>
                  </div>
                )}
                {!!reflection.reflection.next_reading_prompts.length && (
                  <div className="mirror-reflection-section">
                    <h3>Possible next questions</h3>
                    <ul>{reflection.reflection.next_reading_prompts.map((item, index) => <li key={index}>{item}</li>)}</ul>
                  </div>
                )}
              </div>
              {!!reflection.reflection.closing_reflection && <p className="mirror-reflection-closing">{reflection.reflection.closing_reflection}</p>}
              {reflectionStale && <p className="mirror-reflection-stale">New reading interactions have been saved since this reflection. Select “Update reflection” to include them.</p>}
            </div>
          )}
          {!reflection && !reflectionLoading && !reflectionError && <p className="mirror-muted">No reflection has been generated for this day yet. Generating one uses a single Sarvam request and saves the result for later viewing.</p>}
        </section>
      )}

      {memory && memory.interaction_count > 0 && (
        <div className="mirror-columns">
          <section className="mirror-timeline-section">
            <div className="mirror-section-heading">
              <div><p className="mirror-eyebrow">THE READING JOURNEY</p><h2>Questions & reflections</h2></div>
              <span>{interactions.length} shown</span>
            </div>
            <div className="mirror-timeline">
              {interactions.map((item, index) => {
                const conceptsForTurn = item.knowledge_capture?.concepts ?? []
                const insightsForTurn = item.knowledge_capture?.insights ?? []
                const turnConnections = connectionViews.filter(connection => connection.interactionId === item.interaction_id)
                const pages = [...new Set([...(item.context_pages ?? []), ...(item.current_page ? [item.current_page] : [])])].sort((a, b) => a - b)
                return (
                  <article className="mirror-interaction" key={item.interaction_id}>
                    <div className="mirror-timeline-marker"><span>{index + 1}</span></div>
                    <div className="mirror-interaction-card">
                      <div className="mirror-interaction-meta">
                        <span><Clock3 size={13} /> {formatTime(item.created_at)}</span>
                        <span>{item.current_page ? `Reading page ${item.current_page}` : 'Reading page not recorded'}</span>
                        <span className={`mirror-status ${item.status === 'graph_saved' ? 'is-saved' : 'is-pending'}`}>{item.status === 'graph_saved' ? 'Saved to graph' : item.status.replaceAll('_', ' ')}</span>
                      </div>
                      <h3>{item.question}</h3>
                      <div className="mirror-answer"><p>{item.answer}</p></div>
                      <div className="mirror-page-tags">
                        {pages.map(page => <span key={page}>{page === item.current_page ? `Read · p. ${page}` : `Context · p. ${page}`}</span>)}
                      </div>
                      {!!conceptsForTurn.length && <div className="mirror-captured-block"><strong>Ideas captured</strong><div className="mirror-chips">{conceptsForTurn.map((concept, i) => <span key={`${concept.name}-${i}`}>{concept.name}</span>)}</div></div>}
                      {!!insightsForTurn.length && <div className="mirror-captured-block"><strong>Insights</strong>{insightsForTurn.map((insight, i) => <p className="mirror-insight" key={i}>{insight.text}</p>)}</div>}
                      {!!turnConnections.length && <div className="mirror-captured-block"><strong><GitBranch size={13} /> Connections made in this interaction</strong>{turnConnections.map((connection, i) => <div className="mirror-mini-edge" key={`${connection.edge.edge_id}-${i}`}><span>{connection.source}</span><b>{connection.edge.relationship_type.replaceAll('_', ' ')}</b><span>{connection.target}</span><small>{connection.classification}</small></div>)}</div>}
                      <footer className="mirror-card-footer"><span>Interaction {item.interaction_id.slice(0, 8)}</span><Link to={`/read/${bookId}?page=${item.current_page || 1}`}>Return to this page</Link></footer>
                    </div>
                  </article>
                )
              })}
            </div>
          </section>

          <aside className="mirror-side-column">
            <section className="mirror-panel">
              <p className="mirror-eyebrow">CONNECTING DOTS</p>
              <h2>Ideas linked across your trail</h2>
              {connectionViews.length === 0 && <p className="mirror-muted">Connections will appear here as CANYET links the ideas from your reading interactions.</p>}
              {connectionViews.slice(0, 12).map((connection, index) => (
                <div className="mirror-connection" key={`${connection.edge.edge_id}-${index}`}>
                  <div className="mirror-connection-nodes"><span>{connection.source}</span><i>{connection.edge.relationship_type.replaceAll('_', ' ')}</i><span>{connection.target}</span></div>
                  <div className="mirror-connection-meta"><span>{connection.classification}</span><span>{connection.edge.verification_status}</span></div>
                  {connection.explanation && <p>{connection.explanation}</p>}
                </div>
              ))}
              <Link className="mirror-text-link" to="/graph">Open full knowledge graph <GitBranch size={14} /></Link>
            </section>

            <section className="mirror-panel">
              <p className="mirror-eyebrow">YOUR CONCEPTS</p>
              <h2>Ideas encountered</h2>
              {concepts.length === 0 && <p className="mirror-muted">Captured concepts will collect here.</p>}
              <div className="mirror-concept-list">
                {concepts.slice(0, 24).map(concept => <div key={concept.name}><strong>{concept.name}</strong><small>{concept.origin.replaceAll('_', ' ')}{concept.pages.length ? ` · ${pagesLabel(concept.pages)}` : ''}</small></div>)}
              </div>
            </section>

            <section className="mirror-panel mirror-session-panel">
              <p className="mirror-eyebrow">READING RHYTHM</p>
              <h2>Your reading days</h2>
              <strong className="mirror-day-count">{readingDays}</strong>
              <p>{readingDays === 1 ? 'day with recorded questions' : 'days with recorded questions'} across this book.</p>
              <p className="mirror-muted">Your trail is organised by the local calendar date of each reading interaction.</p>
            </section>
          </aside>
        </div>
      )}
      </>}

      {scope === 'library' && (
        <div className="mirror-crossbook-view">
          <section className="mirror-crossbook-intro">
            <div>
              <p className="mirror-eyebrow">KNOWLEDGE EVOLUTION · LIBRARY-WIDE</p>
              <h2>How ideas connect across your books</h2>
              <p className="mirror-muted">Exact phrase matches are generated locally. Semantic connections are proposed only when you request a Sarvam scan; every proposal needs your approval.</p>
            </div>
            <div className="mirror-crossbook-actions">
              <button type="button" className="mirror-secondary-action" onClick={() => void onRebuildExactMatches()} disabled={crossBusy}>Refresh exact matches · No AI</button>
              <button type="button" className="mirror-reflection-button" onClick={() => void onDiscoverSemanticLinks()} disabled={crossBusy || uploads.length < 2}><Sparkles size={15} className={crossBusy ? 'mirror-spin' : ''} /> {crossBusy ? 'Working…' : 'Discover semantic links · 1 Sarvam call'}</button>
            </div>
          </section>
          {crossError && <div className="mirror-error" role="alert">{crossError}</div>}
          {crossStatus && <p className="mirror-crossbook-status" role="status">{crossStatus}</p>}
          {uploads.length < 2 && <div className="mirror-empty"><BookOpen size={24} /><h2>Add another book to compare ideas</h2><p>Cross-book discovery needs at least two books with captured, source-grounded concepts. Open a book in Reader and ask questions to build its knowledge trail.</p><Link to="/library">Open your library</Link></div>}
          <section className="mirror-crossbook-section">
            <div className="mirror-section-heading"><div><p className="mirror-eyebrow">DETERMINISTIC MATCHING</p><h2>Repeated concepts</h2></div><span>{crossIndex?.groups.length ?? 0} groups</span></div>
            <p className="mirror-muted">Same normalized label and entity type only. These are candidate matches, not proof that two books mean exactly the same thing.</p>
            {crossBusy && !crossIndex && <p className="mirror-loading">Loading cross-book index…</p>}
            {!crossBusy && (crossIndex?.groups.length ?? 0) === 0 && <p className="mirror-muted">No exact cross-book matches are indexed yet. Refresh the index after adding reading interactions to more than one book.</p>}
            <div className="mirror-crossbook-grid">
              {(crossIndex?.groups ?? []).map(group => (
                <article className="mirror-crossbook-card" key={group.node_id}>
                  <div className="mirror-crossbook-card-head"><strong>{group.label}</strong><span>{group.book_count} books</span></div>
                  <small>{group.entity_type || 'CONCEPT'} · exact label match · review required</small>
                  {group.members.map(member => (
                    <div className="mirror-crossbook-member" key={member.node_id}>
                      <div><b>{member.book_title}</b><span>{member.label}</span></div>
                      {(member.evidence ?? []).slice(0, 2).map((item, index) => <blockquote key={index}>{item.evidence_text || 'No excerpt available'}{item.page_number ? <small>p. {item.page_number}</small> : null}</blockquote>)}
                    </div>
                  ))}
                </article>
              ))}
            </div>
          </section>
          <section className="mirror-crossbook-section">
            <div className="mirror-section-heading"><div><p className="mirror-eyebrow">SARVAM-ASSISTED INTERPRETATIONS</p><h2>Proposed connections</h2></div><span>{semanticEdges.length} saved proposals</span></div>
            <p className="mirror-muted">Every proposal below is an interpretation. Both quotations were checked against source-grounded evidence before saving. Approval is a separate action.</p>
            {!semanticEdges.length && <p className="mirror-muted">No semantic proposals yet. Use “Discover semantic links” to make one explicit Sarvam request.</p>}
            <div className="mirror-semantic-list">
              {semanticEdges.map(edge => {
                const source = crossNodeLabels.get(edge.source_node_id)
                const target = crossNodeLabels.get(edge.target_node_id)
                const meta = edge.metadata ?? {}
                const sourceBook = String(meta.source_book_title || 'Source book')
                const targetBook = String(meta.target_book_title || 'Target book')
                const sourcePage = meta.source_page_number ? ` · p. ${String(meta.source_page_number)}` : ''
                const targetPage = meta.target_page_number ? ` · p. ${String(meta.target_page_number)}` : ''
                return (
                  <article className="mirror-semantic-card" key={edge.edge_id}>
                    <div className="mirror-semantic-title"><strong>{source?.label || 'Concept'} <span>{edge.relationship_type.replaceAll('_', ' ')}</span> {target?.label || 'Concept'}</strong><small>{edge.verification_status === 'user_confirmed' ? 'APPROVED' : 'PENDING YOUR REVIEW'} · INTERPRETATION</small></div>
                    <p className="mirror-semantic-books">{sourceBook}{sourcePage} ↔ {targetBook}{targetPage}</p>
                    <div className="mirror-semantic-evidence"><blockquote>“{String(meta.source_quote || '')}”</blockquote><blockquote>“{String(meta.target_quote || '')}”</blockquote></div>
                    <p>{String(meta.explanation || edge.evidence_text || '')}</p>
                    {edge.verification_status === 'suggested' && <div className="mirror-semantic-actions"><button type="button" onClick={() => void reviewCrossBookLink(edge.edge_id, true)} disabled={crossBusy}>Approve connection</button><button type="button" className="mirror-secondary-action" onClick={() => void reviewCrossBookLink(edge.edge_id, false)} disabled={crossBusy}>Reject</button></div>}
                  </article>
                )
              })}
            </div>
          </section>
          <p className="mirror-muted">Sarvam is used only after you press the semantic-discovery button. Exact matching, loading and review actions do not call an AI model.</p>
          <Link className="mirror-text-link" to="/graph">Open full knowledge graph <GitBranch size={14} /></Link>
        </div>
      )}
    </div>
  )
}
