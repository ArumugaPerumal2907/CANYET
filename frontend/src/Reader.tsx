import { useEffect, useState } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'
import type { Data } from './App'
import { books, sampleText } from './catalogue'
import { addBookmark, addNote, fetchBookPage, pdfFileUrl, saveProgress } from './services/reader'
import { askMentor } from './services/mentor'
import type { MentorMessage } from './services/mentor'

export default function Reader(d: Data) {
  const { id = '' } = useParams()
  if (d.loading) return <p>Opening your book…</p>
  return <View key={id} id={id} {...d} />
}

function View({ id, uploads, states, refresh }: Data & { id: string }) {
  const [params] = useSearchParams()
  const own = uploads.find(b => b.id === id)
  const sample = books.find(b => String(b.id) === id)
  const total = own?.page_count ?? sample?.chapters.length ?? 0
  const [page, setPage] = useState(Number(params.get('page')) || states[id]?.progress.page_number || 1)
  const [text, setText] = useState('')
  const [notice, setNotice] = useState('')
  const [sel, setSel] = useState('')
  const [note, setNote] = useState('')
  const [q, setQ] = useState('')
  const [chat, setChat] = useState<MentorMessage[]>([])
  const [busy, setBusy] = useState(false)
  const isOwn = !!own
  useEffect(() => {
    let live = true
    setSel(''); setNotice(''); setText('')
    if (!isOwn) setText(sampleText[(page - 1) % sampleText.length])
    else fetchBookPage(id, page).then(p => live && setText(p.content)).catch(() => live && setNotice('No extracted text for this page yet. Read it in the PDF below.'))
    return () => { live = false }
  }, [id, page, isOwn])
  if (!own && !sample) return <p>That book isn’t in your library.</p>

  const fail = (e: Error) => setNotice(e.message)
  const turn = (n: number) => { setPage(n); if (own) saveProgress(id, n).then(refresh).catch(fail) }
  async function ask() {
    const question = q.trim()
    if (!question || busy) return
    const history = chat.slice(-8).map(m => ({ ...m, content: m.content.slice(0, 4000) }))
    setChat(c => [...c, { role: 'user', content: question }]); setQ(''); setBusy(true)
    try {
      const r = await askMentor({ book_title: (own ?? sample!).title, chapter_title: own ? `Page ${page}` : sample!.chapters[page - 1], passage: (sel || text).slice(0, 12000), question, history, book_id: own?.id, current_page: own ? page : undefined, interaction_id: own ? crypto.randomUUID() : undefined })
      const citations = r.sources_used?.length ? `\n\nRetrieved context pages: ${r.sources_used.map(n => `Page ${n}`).join(', ')}` : ''
      setChat(c => [...c, { role: 'assistant', content: `${r.answer}${citations}` }])
      if (own && r.graph_saved) setNotice('Your question and answer were saved to the reading knowledge graph.')
      else if (own && r.graph_status === 'graph_pending') setNotice('Your question and answer are stored; graph projection is pending. The answer is available without another Sarvam request.')
    } catch (e) { fail(e as Error) }
    setBusy(false)
  }
  const pick = () => setSel(window.getSelection()?.toString().trim() ?? '')

  return <div className="reader">
    <div>
      <h1>{(own ?? sample!).title}</h1>
      <div className="row"><button disabled={page <= 1} onClick={() => turn(page - 1)}>Previous</button><span>{own ? 'Page' : 'Chapter'} {page} of {total}</span><button disabled={page >= total} onClick={() => turn(page + 1)}>Next</button>
        {own && <button onClick={() => addBookmark(id, page, sel).then(refresh).then(() => setNotice('Saved')).catch(fail)}>{sel ? 'Save selection' : 'Bookmark page'}</button>}</div>
      {sample && <p>Demonstration passage, not the book’s real text.</p>}
      <p role="status">{notice}</p>
      <article onMouseUp={pick} onTouchEnd={pick}>{text}</article>
      {own && <iframe key={page} title="Original PDF" src={`${pdfFileUrl(id)}#page=${page}`} />}
    </div>
    <div className="side">
      <h2>Ask this book</h2>
      <p>Ask questions across this book. CANYET retrieves relevant pages and Sarvam helps connect the ideas with page evidence.</p>
      {chat.map((m, i) => <div key={i}><p className={m.role} style={{ whiteSpace: 'pre-wrap' }}>{m.content}</p>{own && m.role === 'assistant' && <button onClick={() => addNote(id, page, `${chat[i - 1]?.content}\n${m.content}`.slice(0, 5000)).then(refresh).then(() => setNotice('Saved as a reader note')).catch(fail)}>Save answer as note</button>}</div>)}
      {busy && <p>Thinking…</p>}
      {sel && <p>Asking about your selection.</p>}
      <form onSubmit={e => { e.preventDefault(); void ask() }}><input aria-label="Question" maxLength={2000} value={q} onChange={e => setQ(e.target.value)} placeholder="Ask a question about this book???" disabled={!text} /><button disabled={busy || !text}>Ask</button></form>
      {['Explain simply', 'Explain in Tamil', 'Give an example'].map(s => <button key={s} onClick={() => setQ(s)}>{s}</button>)}
      {own && <><h2>Notes</h2>
        {states[id]?.notes.filter(n => n.page_number === page).map(n => <p key={n.id}>{n.content}</p>)}
        <textarea aria-label="Note" maxLength={5000} value={note} onChange={e => setNote(e.target.value)} />
        <button disabled={!note.trim()} onClick={() => addNote(id, page, note.trim()).then(() => { setNote(''); return refresh() }).catch(fail)}>Save note</button></>}
    </div>
  </div>
}
