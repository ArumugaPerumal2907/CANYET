import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import type { Data } from './App'
import { askMentor } from './services/mentor'

type Note = { key: string; bookId: string; book: string; page: number; text: string; at: string }
type Node = { id: string; label: string; kind: 'book' | 'idea' | 'note'; x: number; y: number }

const stop = new Set('this that with from have they their there what when where which about into because would could should will been were being more most than then them these those some such also very just only other over after before your page book note people says like make makes'.split(' '))
const words = (t: string) => [...new Set(t.toLowerCase().match(/\p{L}[\p{L}\p{M}-]{3,}/gu) ?? [])].filter(w => !stop.has(w))
const tags = (t: string) => [...t.toLowerCase().matchAll(/#([\p{L}\p{M}\p{N}_-]+)/gu)].map(m => m[1])
const daysAgo = (at: string) => Math.round((new Date().setHours(0, 0, 0, 0) - new Date(at).setHours(0, 0, 0, 0)) / 864e5)
const ago = (days: number) => new Date(Date.now() - days * 864e5).toISOString()

const example: Note[] = ([
  ['Money', 'Small gains grow through #compounding and #patience', 1],
  ['Habits', 'Tiny habits repeated daily show #compounding', 1],
  ['Habits', 'Identity shapes behaviour more than goals #identity', 3],
  ['Focus', 'Deep focus needs #patience and fewer distractions', 0],
  ['Money', 'Our own experience shapes #behaviour with money #identity', 6],
] as const).map(([book, text, d], i) => ({ key: `x${i}`, bookId: book, book, page: i + 1, text, at: ago(d) }))

// Small force layout: nodes repel, links pull, everything drifts to the centre.
function layout(nodes: Node[], edges: [string, string][]) {
  const at = new Map(nodes.map((n, i) => [n.id, Object.assign(n, { x: Math.cos(i * 2.4) * (30 + i * 6), y: Math.sin(i * 2.4) * (30 + i * 6) })]))
  for (let step = 0; step < 250; step++) {
    const heat = 1 - step / 250
    const force = nodes.map(a => nodes.reduce((f, b) => {
      const dx = a.x - b.x, dy = a.y - b.y, d2 = Math.max(dx * dx + dy * dy, 40)
      return [f[0] + dx * 2500 / d2, f[1] + dy * 2500 / d2]
    }, [-a.x * .03, -a.y * .03]))
    edges.forEach(([s, t]) => {
      const a = nodes.indexOf(at.get(s)!), b = nodes.indexOf(at.get(t)!)
      const dx = nodes[b].x - nodes[a].x, dy = nodes[b].y - nodes[a].y
      const k = (Math.hypot(dx, dy) - 80) / (Math.hypot(dx, dy) || 1) * .08
      force[a][0] += dx * k; force[a][1] += dy * k; force[b][0] -= dx * k; force[b][1] -= dy * k
    })
    nodes.forEach((n, i) => { n.x += Math.max(-12, Math.min(12, force[i][0])) * heat; n.y += Math.max(-12, Math.min(12, force[i][1])) * heat })
  }
  return at
}

const load = (): Record<string, string[]> => { try { return JSON.parse(localStorage.getItem('canyet-ideas') ?? '{}') } catch { return {} } }

export default function Graph({ uploads, states }: Data) {
  const [demo, setDemo] = useState(false)
  const [when, setWhen] = useState(Infinity)
  const [picked, setPicked] = useState('')
  const [ai, setAi] = useState(load)
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)

  const real: Note[] = uploads.flatMap(b => [
    ...(states[b.id]?.notes ?? []).map(n => ({ key: `n${n.id}`, bookId: b.id, book: b.title, page: n.page_number, text: n.content, at: n.created_at })),
    ...(states[b.id]?.bookmarks ?? []).filter(m => m.selected_text).map(m => ({ key: `b${m.id}`, bookId: b.id, book: b.title, page: m.page_number, text: m.selected_text, at: m.created_at })),
  ])
  const all = demo ? example : real
  const notes = all.filter(n => when === 1 ? daysAgo(n.at) === 1 : daysAgo(n.at) <= when)
  const cacheKey = (n: Note) => `${n.key}:${n.at}`
  const count: Record<string, number> = {}
  all.forEach(n => words(n.text).forEach(w => { count[w] = (count[w] ?? 0) + 1 }))
  const ideasOf = (n: Note) => [...new Set([...tags(n.text), ...(!demo && ai[cacheKey(n)] || words(n.text).filter(w => count[w] > 1).slice(0, 3))])]

  const nodes: Node[] = [], edges: [string, string][] = []
  const add = (id: string, label: string, kind: Node['kind']) => { if (!nodes.some(n => n.id === id)) nodes.push({ id, label, kind, x: 0, y: 0 }) }
  notes.forEach(n => {
    add(n.key, '', 'note'); add(`book:${n.bookId}`, n.book, 'book'); edges.push([n.key, `book:${n.bookId}`])
    ideasOf(n).forEach(i => { add(`idea:${i}`, i, 'idea'); edges.push([n.key, `idea:${i}`]) })
  })
  const signature = JSON.stringify([nodes.map(n => n.id), edges])
  const at = useMemo(() => layout(nodes, edges), [signature])
  const points = [...at.values()]
  const xs = points.map(p => p.x), ys = points.map(p => p.y)
  const box = `${Math.min(...xs) - 70} ${Math.min(...ys) - 40} ${Math.max(...xs) - Math.min(...xs) + 140} ${Math.max(...ys) - Math.min(...ys) + 80}`

  // Notes reachable from the picked node, directly or as the note itself.
  const linked = new Set(edges.filter(e => e[1] === picked).map(e => e[0]).concat(picked))
  const shown = notes.filter(n => !picked || linked.has(n.key))
  const lit = (id: string) => !picked || id === picked || linked.has(id) || edges.some(([n, t]) => t === id && linked.has(n))

  async function findIdeas() {
    setBusy(true)
    const next = { ...ai }
    const todo = real.filter(n => !next[cacheKey(n)])
    try {
      for (const [i, n] of todo.entries()) {
        setStatus(`Reading note ${i + 1} of ${todo.length}…`)
        const known = [...new Set(Object.values(next).flat())].slice(0, 40).join(', ')
        const r = await askMentor({ book_title: n.book, chapter_title: `Page ${n.page}`, passage: n.text.slice(0, 12000), history: [], question: `Reply with only 1 to 3 short concept names for this passage, comma separated. Reuse these when they fit: ${known}`.slice(0, 2000) })
        next[cacheKey(n)] = r.answer.split(/[,\n]/).map(s => s.replace(/[*#.\d]/g, '').trim().toLowerCase()).filter(s => s && s.length < 30).slice(0, 3)
        setAi({ ...next })
        try { localStorage.setItem('canyet-ideas', JSON.stringify(next)) } catch { /* storage unavailable */ }
      }
      setStatus('Ideas are up to date.')
    } catch (e) { setStatus((e as Error).message) }
    setBusy(false)
  }

  return <>
    <h1>Knowledge graph</h1>
    <div className="row">
      {([['All', Infinity], ['Today', 0], ['Yesterday', 1], ['Last 7 days', 7]] as const).map(([l, v]) => <button key={l} aria-pressed={when === v} onClick={() => { setWhen(v); setPicked('') }}>{l}</button>)}
      {!demo && !!real.length && <button disabled={busy} onClick={() => void findIdeas()}>Find ideas with Sarvam</button>}
      <button aria-pressed={demo} onClick={() => { setDemo(!demo); setPicked('') }}>{demo ? 'Show my notes' : 'Show example'}</button>
    </div>
    <p role="status">{demo ? 'Example data, not your reading.' : status}</p>
    {!notes.length ? <p>Nothing here yet. Save a note or a highlight while reading and it will appear. Add #words to link ideas yourself.</p> : <>
      <svg className="graph" viewBox={box} role="group" aria-label="Your connected ideas">
        {edges.map(([s, t]) => <line key={s + t} x1={at.get(s)!.x} y1={at.get(s)!.y} x2={at.get(t)!.x} y2={at.get(t)!.y} opacity={linked.has(s) && picked ? 1 : .3} />)}
        {points.map(n => <g key={n.id} className={n.kind} transform={`translate(${n.x} ${n.y})`} opacity={lit(n.id) ? 1 : .2} tabIndex={0} role="button" aria-label={n.label || 'Note'} onClick={() => setPicked(picked === n.id ? '' : n.id)} onKeyDown={e => e.key === 'Enter' && setPicked(n.id)}>
          <circle r={n.kind === 'book' ? 18 : n.kind === 'idea' ? 12 : 7} /><text y={n.kind === 'book' ? 32 : 25}>{n.label}</text></g>)}
      </svg>
      <h2>Can you remember?</h2>
      {shown.map(n => <details key={n.key}><summary>What did you learn about {ideasOf(n)[0] ?? 'this page'} in {n.book}?</summary>
        <blockquote>{n.text}<footer>{demo ? <span>Example</span> : <Link to={`/read/${n.bookId}?page=${n.page}`}>Open page {n.page}</Link>}
          <button onClick={() => navigator.clipboard.writeText(`${n.text} (${n.book}, page ${n.page})`).then(() => setStatus('Copied. Paste it to a friend.'), () => setStatus('Could not copy.'))}>Share</button></footer></blockquote></details>)}
    </>}
  </>
}
