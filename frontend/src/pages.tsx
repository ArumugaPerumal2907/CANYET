import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import type { Data } from './App'
import { books } from './catalogue'
import { removeBookmark, removeNote, uploadPdf } from './services/reader'
import { searchCatalogue, type DiscoveredBook } from './services/discovery'

type Item = { id: string; title: string; author: string; tag: string; color: string; ink: string; progress: number }
const colors = ['#2f55d4', '#ffc53d', '#1f7a68', '#e4573d']
const mine = ({ uploads, states }: Data): Item[] => uploads.map((b, i) => ({ id: b.id, title: b.title, author: b.author || 'Unknown author', tag: 'Your PDF', color: colors[i % 4], ink: i % 4 === 1 ? '#1b2a4a' : '#fff', progress: states[b.id] ? Math.round(states[b.id].progress.page_number / Math.max(b.page_count, 1) * 100) : 0 }))
const curated: Item[] = books.map(b => ({ id: String(b.id), title: b.title, author: b.author, tag: b.category, color: b.color, ink: b.accent, progress: 0 }))

const Card = ({ b }: { b: Item }) => <Link className="card" to={`/read/${b.id}`}>
  <div className="cover" style={{ background: b.color, color: b.ink }}>{b.title}</div>
  <b>{b.title}</b><span>{b.author}</span><span>{b.progress ? `${b.progress}% read` : b.tag}</span>
</Link>

function DiscoveryCard({ work }: { work: DiscoveredBook }) {
  return <article className="discovery-card">
    <a className="discovery-cover-link" href={work.metadata_url} target="_blank" rel="noreferrer" aria-label={`Open ${work.title} in Open Library`}>
      {work.cover_url
        ? <img className="discovery-cover" src={work.cover_url} alt={`Cover of ${work.title}`} loading="lazy" />
        : <div className="discovery-cover discovery-cover-placeholder">{work.title}</div>}
    </a>
    <div className="discovery-card-body">
      <a className="discovery-title" href={work.metadata_url} target="_blank" rel="noreferrer">{work.title}</a>
      <span>{work.authors.length ? work.authors.join(', ') : 'Author not listed'}</span>
      <span>{work.first_publish_year ? `First published ${work.first_publish_year}` : 'Publication year unavailable'}{work.edition_count ? ` · ${work.edition_count} editions` : ''}</span>
      {work.languages.length > 0 && <span>Catalogue languages: {work.languages.slice(0, 4).join(', ')}</span>}
      <small className={work.public_scan_hint || work.has_fulltext_hint ? 'discovery-hint discovery-hint-check' : 'discovery-hint'}>{work.availability_note}</small>
      <a className="discovery-open" href={work.metadata_url} target="_blank" rel="noreferrer">Inspect edition and access ↗</a>
    </div>
  </article>
}

export function Home(d: Data) {
  const own = mine(d)
  const stamp = (id: string) => d.states[id]?.progress.updated_at || ''
  const last = own.filter(b => stamp(b.id)).sort((a, b) => stamp(b.id).localeCompare(stamp(a.id)))[0]
  return <>
    <h1>What will you read today?</h1>
    <div className="shelf">{[...own, ...curated].map((b, i) => <Link key={b.id} to={`/read/${b.id}`} className="spine" style={{ background: b.color, color: b.ink, height: 210 + (i * 37) % 60 }}>
      <em style={{ height: `${b.progress}%` }} /><span>{b.title}</span></Link>)}</div>
    {last ? <section className="resume"><div><h2>{last.title}</h2><p>Page {d.states[last.id].progress.page_number}, {last.progress}% read</p></div><Link className="btn" to={`/read/${last.id}`}>Continue reading</Link></section>
      : !d.loading && <section className="resume"><p>Add a PDF and your place will be saved here.</p><Link className="btn" to="/publish">Add a book</Link></section>}
    <p>{own.length} uploaded PDF(s), {curated.length} sample titles, {Object.values(d.states).reduce((n, s) => n + s.bookmarks.length + s.notes.length, 0)} saved items</p>
  </>
}

export function Shelves({ mode, ...d }: Data & { mode: 'explore' | 'library' }) {
  const [q, setQ] = useState('')
  const [remoteResults, setRemoteResults] = useState<DiscoveredBook[]>([])
  const [remoteTotal, setRemoteTotal] = useState(0)
  const [remoteLoading, setRemoteLoading] = useState(false)
  const [remoteError, setRemoteError] = useState('')
  const remoteSearch = mode === 'explore' && q.trim().length >= 2

  useEffect(() => {
    if (!remoteSearch) {
      setRemoteResults([])
      setRemoteTotal(0)
      setRemoteError('')
      setRemoteLoading(false)
      return
    }
    const controller = new AbortController()
    const timer = window.setTimeout(() => {
      setRemoteLoading(true)
      setRemoteError('')
      searchCatalogue(q.trim(), controller.signal)
        .then(result => {
          setRemoteResults(result.results)
          setRemoteTotal(result.total_results)
        })
        .catch(error => {
          if (!controller.signal.aborted) setRemoteError((error as Error).message)
        })
        .finally(() => {
          if (!controller.signal.aborted) setRemoteLoading(false)
        })
    }, 350)
    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [q, remoteSearch])

  const localList = useMemo(() => (mode === 'explore' ? curated : mine(d))
    .filter(b => `${b.title} ${b.author} ${b.tag}`.toLowerCase().includes(q.toLowerCase())), [mode, d.uploads, d.states, q])

  return <>
    <h1>{mode === 'explore' ? 'Discover books' : 'My library'}</h1>
    <input type="search" aria-label="Search books" placeholder={mode === 'explore' ? 'Search titles, authors or topics in Open Library…' : 'Search your uploaded books…'} value={q} onChange={e => setQ(e.target.value)} />
    {mode === 'explore' && !remoteSearch && <>
      <p>Search the wider catalogue by title or author. Results open on Open Library; catalogue metadata does not grant reading or reuse rights.</p>
      <h2>Curated examples</h2>
      <p>Demonstration titles. Their sample entries are not complete digitised books.</p>
      <div className="grid">{localList.map(b => <Card key={b.id} b={b} />)}</div>
    </>}
    {mode === 'explore' && remoteSearch && <section className="discovery-results" aria-live="polite">
      <div className="discovery-results-heading"><div><h2>Open Library results</h2><p>{remoteTotal.toLocaleString()} catalogue matches for “{q.trim()}”</p></div><span>Metadata search</span></div>
      {remoteLoading && <p>Searching the catalogue…</p>}
      {remoteError && <p className="error" role="alert">{remoteError}</p>}
      {!remoteLoading && !remoteError && remoteResults.length > 0 && <div className="discovery-list">{remoteResults.map(work => <DiscoveryCard key={work.key} work={work} />)}</div>}
      {!remoteLoading && !remoteError && remoteResults.length === 0 && <p>No catalogue results found. Try a different spelling or title.</p>}
      <p className="discovery-legal">Open Library is a third-party catalogue. Verify edition, availability, access terms and copyright before obtaining or uploading a file.</p>
    </section>}
    {mode === 'library' && <>
      <p>Private PDFs you have uploaded to this CANYET workspace.</p>
      <div className="grid">{localList.map(b => <Card key={b.id} b={b} />)}</div>
      {!localList.length && <p>{d.loading ? 'Loading your books…' : q ? 'No books match that search.' : <Link to="/publish">Upload your first PDF</Link>}</p>}
    </>}
  </>
}

export function Saved({ uploads, states, refresh }: Data) {
  const [error, setError] = useState('')
  const items = uploads.flatMap(b => [
    ...(states[b.id]?.bookmarks ?? []).map(m => ({ key: `b${m.id}`, b, page: m.page_number, text: m.selected_text || 'Bookmarked page', del: () => removeBookmark(m.id) })),
    ...(states[b.id]?.notes ?? []).map(n => ({ key: `n${n.id}`, b, page: n.page_number, text: n.content, del: () => removeNote(n.id) })),
  ])
  return <>
    <h1>Saved passages</h1>
    {error && <p className="error">{error}</p>}
    {!items.length && <p>Highlight a line while reading, then save it. It will appear here.</p>}
    {items.map(i => <blockquote key={i.key}>{i.text}<footer><Link to={`/read/${i.b.id}?page=${i.page}`}>{i.b.title}, page {i.page}</Link>
      <button onClick={() => i.del().then(refresh).catch(e => setError(e.message))}>Delete</button></footer></blockquote>)}
  </>
}

export function Publish({ refresh }: Data) {
  const go = useNavigate()
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  async function send(file?: File) {
    if (!file) return
    setBusy(true); setStatus(`Adding ${file.name}…`)
    try { const b = await uploadPdf(file); await refresh(); go(`/read/${b.id}`) }
    catch (e) { setStatus((e as Error).message) }
    setBusy(false)
  }
  return <>
    <h1>Upload to your library</h1>
    <label className="drop">Choose a PDF to add to your private library<input type="file" accept=".pdf,application/pdf" disabled={busy} onChange={e => void send(e.target.files?.[0])} /></label>
    <p role="status">{status}</p>
    <p>Current ingestion supports PDF files. Native text is extracted page by page where available; scanned pages require a separate OCR operation. Upload does not automatically trigger paid OCR, translation or AI processing.</p>
  </>
}

export const Soon = ({ title, text }: { title: string; text: string }) => <><h1>{title}</h1><p>{text}</p></>
