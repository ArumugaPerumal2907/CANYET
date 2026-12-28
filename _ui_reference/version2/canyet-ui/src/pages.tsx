import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import type { Data } from './App'
import { books } from './catalogue'
import { removeBookmark, removeNote, uploadPdf } from './services/reader'

type Item = { id: string; title: string; author: string; tag: string; color: string; ink: string; progress: number }
const colors = ['#2f55d4', '#ffc53d', '#1f7a68', '#e4573d']
const mine = ({ uploads, states }: Data): Item[] => uploads.map((b, i) => ({ id: b.id, title: b.title, author: b.author || 'Unknown author', tag: 'Your PDF', color: colors[i % 4], ink: i % 4 === 1 ? '#1b2a4a' : '#fff', progress: states[b.id] ? Math.round(states[b.id].progress.page_number / Math.max(b.page_count, 1) * 100) : 0 }))
const curated: Item[] = books.map(b => ({ id: String(b.id), title: b.title, author: b.author, tag: b.category, color: b.color, ink: b.accent, progress: 0 }))

const Card = ({ b }: { b: Item }) => <Link className="card" to={`/read/${b.id}`}>
  <div className="cover" style={{ background: b.color, color: b.ink }}>{b.title}</div>
  <b>{b.title}</b><span>{b.author}</span><span>{b.progress ? `${b.progress}% read` : b.tag}</span>
</Link>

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
    <p>{own.length} of your books, {curated.length} sample titles, {Object.values(d.states).reduce((n, s) => n + s.bookmarks.length + s.notes.length, 0)} saved items</p>
  </>
}

export function Shelves({ mode, ...d }: Data & { mode: 'explore' | 'library' }) {
  const [q, setQ] = useState('')
  const list = (mode === 'explore' ? curated : mine(d)).filter(b => `${b.title} ${b.author} ${b.tag}`.toLowerCase().includes(q.toLowerCase()))
  return <>
    <h1>{mode === 'explore' ? 'Explore books' : 'My library'}</h1>
    <input type="search" aria-label="Search books" placeholder="Search by title, author or topic" value={q} onChange={e => setQ(e.target.value)} />
    {mode === 'explore' && <p>These are sample titles with demonstration text.</p>}
    <div className="grid">{list.map(b => <Card key={b.id} b={b} />)}</div>
    {!list.length && <p>{d.loading ? 'Loading your books…' : q ? 'No books match that search.' : <Link to="/publish">Add your first PDF</Link>}</p>}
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
    <h1>Publish a book</h1>
    <label className="drop">Choose a PDF to add to your private library<input type="file" accept=".pdf" disabled={busy} onChange={e => void send(e.target.files?.[0])} /></label>
    <p role="status">{status}</p>
  </>
}

export const Soon = ({ title, text }: { title: string; text: string }) => <><h1>{title}</h1><p>{text}</p></>
