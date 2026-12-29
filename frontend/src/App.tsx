import { useCallback, useEffect, useState } from 'react'
import { HashRouter, NavLink, Route, Routes } from 'react-router-dom'
import { Home as H, Compass, Library, Bookmark, Upload, Network, Users, BrainCircuit } from 'lucide-react'
import { fetchLibrary, fetchReaderState } from './services/reader'
import type { LibraryBook, ReaderState } from './services/reader'
import { Home, Shelves, Saved, Publish, Soon } from './pages'
import Reader from './Reader'
import Graph from './Graph'
import ReadingMirror from './ReadingMirror'

export type Data = { uploads: LibraryBook[]; states: Record<string, ReaderState>; loading: boolean; error: string; refresh: () => Promise<void> }

const nav = [['/', 'Home', H], ['/explore', 'Explore books', Compass], ['/library', 'My library', Library], ['/saved', 'Saved passages', Bookmark], ['/publish', 'Publish a book', Upload], ['/mirror', 'Reading Mirror', BrainCircuit], ['/graph', 'Knowledge Blackboard', Network], ['/community', 'Community', Users]] as const

export default function App() {
  const [uploads, setUploads] = useState<LibraryBook[]>([])
  const [states, setStates] = useState<Data['states']>({})
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const refresh = useCallback(async () => {
    try {
      const list = await fetchLibrary()
      const res = await Promise.allSettled(list.map(b => fetchReaderState(b.id)))
      setUploads(list)
      setStates(Object.fromEntries(res.flatMap(r => r.status === 'fulfilled' ? [[r.value.book_id, r.value]] : [])))
      setError('')
    } catch (e) { setError((e as Error).message) }
    setLoading(false)
  }, [])
  useEffect(() => { void refresh() }, [refresh])
  const data: Data = { uploads, states, loading, error, refresh }
  return <HashRouter>
    <aside>
      <div className="brand">CANYET<small>You still can.</small></div>
      <nav>{nav.map(([to, label, Icon]) => <NavLink key={to} to={to} onClick={() => void refresh()}><Icon size={18} />{label}{to === '/community' && <i>Soon</i>}</NavLink>)}</nav>
    </aside>
    <main>
      {error && <p className="error">{error} <button onClick={() => void refresh()}>Try again</button></p>}
      <Routes>
        <Route path="/" element={<Home {...data} />} />
        <Route path="/explore" element={<Shelves key="e" {...data} mode="explore" />} />
        <Route path="/library" element={<Shelves key="l" {...data} mode="library" />} />
        <Route path="/saved" element={<Saved {...data} />} />
        <Route path="/publish" element={<Publish {...data} />} />
        <Route path="/mirror" element={<ReadingMirror {...data} />} />
        <Route path="/graph" element={<Graph {...data} />} />
        <Route path="/community" element={<Soon title="Community" text="Reading circles arrive after sign-in and social APIs are built." />} />
        <Route path="/read/:id" element={<Reader {...data} />} />
      </Routes>
    </main>
  </HashRouter>
}
