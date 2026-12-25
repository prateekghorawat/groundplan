import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { type Edit, type Health, type Job, type Listed, type Meeting, type Point, type View, api } from './api'
import { Canvas, type Lit, STACKED } from './Canvas'
import { Changes } from './Changes'
import { moveDraft } from './draft'
import { Interview } from './Interview'
import { KINDS, TRUST } from './kinds'
import { Listen } from './Listen'
import type { Sentence, Who } from './microphone'
import { Panel, type Highlight } from './Panel'
import { Welcome } from './Welcome'

export type Jobs = Record<Job, boolean>
const IDLE: Jobs = { design: false, research: false, customer: false, ask: false, heard: false, review: false }
const BUSY: Record<Exclude<Job, 'heard'>, string> = {
  design: 'Drawing. This takes about 40 seconds.',
  customer: 'Writing the customer’s picture. This takes about half a minute.',
  research: 'Reading up on this kind of project.',
  ask: 'Working out what else changes.',
  review: 'Trying to break this design. This takes about half a minute.',
}

const JOBS = Object.keys(IDLE) as Job[]
const SHOWN = Object.keys(BUSY) as (keyof typeof BUSY)[]

function focusBlock(id: string) {
  const block = document.querySelector<HTMLElement>(`.react-flow [data-part="${CSS.escape(id)}"]`)
  const target = block ?? document.querySelector<HTMLElement>('.pane:not([hidden]) button')
  if (document.activeElement === document.body) target?.focus({ preventScroll: true })
}

const when = (time: string) =>
  new Date(time).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
const idFromUrl = () => location.hash.match(/^#\/([\w-]+)$/)?.[1] ?? null
const message = (error: unknown) => (error instanceof Error ? error.message : String(error))

export function App() {
  const [id, setId] = useState(idFromUrl)
  const [meeting, setMeeting] = useState<Meeting | null>(null)
  const [meetings, setMeetings] = useState<Listed[]>([])
  const [health, setHealth] = useState<Health | null>(null)
  const [jobsById, setJobsById] = useState<Record<string, Jobs>>({})
  const [error, setError] = useState('')
  const [view, setView] = useState<View>('engineer')
  const [side, setSide] = useState<'interview' | 'changes'>('interview')
  const [selected, setSelected] = useState<string | null>(null)
  const [highlight, setHighlight] = useState<Highlight | null>(null)
  const [borders, setBorders] = useState(false)
  const [wide, setWide] = useState(false)
  const [leaving, setLeaving] = useState(false)
  const [who, setWho] = useState<Who>('customer')
  const [live, setLive] = useState<Sentence | null>(null)
  const speaker = useRef(who)
  speaker.current = who
  const current = useRef(id)
  const seen = useRef(view)
  seen.current = view
  const saving = useRef(Promise.resolve())
  const drawn = useRef(new Set<string>())
  const own = (id && jobsById[id]) || IDLE
  const elsewhere = meeting?.running ?? []
  const jobs = Object.fromEntries(JOBS.map((job) => [job, own[job] || elsewhere.includes(job)])) as Jobs

  const refresh = useCallback(() => {
    api.health().then(setHealth, (e) => setError(message(e)))
    api.list().then(setMeetings, () => {})
  }, [])

  const show = useCallback((next: Meeting) => {
    if (next.id === current.current) setMeeting((old) => (old?.id === next.id && old.version > next.version ? old : next))
  }, [])

  useEffect(() => {
    refresh()
    const follow = () => {
      setId(idFromUrl())
      setWho('customer')
    }
    addEventListener('hashchange', follow)
    return () => removeEventListener('hashchange', follow)
  }, [refresh])

  const waiting = elsewhere.length > 0 && !JOBS.some((job) => own[job])
  useEffect(() => {
    if (!id || !waiting) return
    const again = setInterval(() => api.get(id).then(show, () => {}), 2000)
    return () => clearInterval(again)
  }, [id, waiting, show])

  useEffect(() => {
    current.current = id
    setMeeting((old) => (old?.id === id ? old : null))
    setSelected(null)
    setHighlight(null)
    setError('')
    setView('engineer')
    setWide(false)
    if (!id) return
    api.get(id).then(show, (e) => id === current.current && setError(message(e)))
  }, [id, show])

  async function run(job: Job, meetingId: string, call: () => Promise<Meeting>, quietly = false) {
    const set = (busy: boolean) =>
      setJobsById((all) => ({ ...all, [meetingId]: { ...(all[meetingId] ?? IDLE), [job]: busy } }))
    set(true)
    if (meetingId === current.current && !quietly) setError('')
    try {
      const next = await call()
      show(next)
      return next
    } catch (e) {
      if (meetingId === current.current) setError(message(e))
      await api.get(meetingId).then(show, () => {})
      return null
    } finally {
      set(false)
      refresh()
    }
  }

  async function draw(meetingId: string, quietly = false) {
    if (drawn.current.has(meetingId)) return
    drawn.current.add(meetingId)
    const next = await run('design', meetingId, () => api.draw(meetingId), quietly)
    drawn.current.delete(meetingId)
    if (!next) return
    if (meetingId === current.current) {
      setHighlight((old) => (old?.row ? old : { parts: next.touched, dim: false }))
      if (!next.research && !next.running.includes('research')) run('research', meetingId, () => api.research(meetingId), true)
    }
    if (next.due) draw(meetingId, true)
  }

  function enter(meetingId: string) {
    current.current = meetingId
    setId(meetingId)
    history.pushState(null, '', `#/${meetingId}`)
  }

  async function say(who: Who, text: string) {
    try {
      setError('')
      const meetingId = id ?? (await api.create()).id
      const next = await api.say(meetingId, who, text).catch((e) => {
        if (!id) api.remove(meetingId).catch(() => {})
        throw e
      })
      if (!id) {
        if (current.current) return true
        enter(meetingId)
      }
      show(next)
      if (drawn.current.has(meetingId) || next.running.includes('design')) note(meetingId)
      else draw(meetingId)
      return true
    } catch (e) {
      setError(message(e))
      return false
    }
  }

  async function note(meetingId: string) {
    const next = await run('heard', meetingId, () => api.heard(meetingId), true)
    if (next?.due) draw(meetingId, true)
  }

  function hear(meetingId: string, { who, text }: Sentence) {
    saving.current = saving.current.then(async () => {
      try {
        show(await api.say(meetingId, who, text))
      } catch (e) {
        return setError(`${message(e)} This was not saved: “${text}”`)
      }
      note(meetingId)
    })
  }

  async function start() {
    setError('')
    if (current.current) return current.current
    const made = (await api.create()).id
    moveDraft('new said', `${made} said`)
    enter(made)
    return made
  }

  const edit = useCallback(
    async (change: Edit) => {
      if (!id) return null
      try {
        const next = await api.edit(id, change)
        show(next)
        setError('')
        if (change.op !== 'move') setHighlight(next.touched.length ? { parts: next.touched, dim: false } : null)
        return next
      } catch (e) {
        setError(message(e))
        api.get(id).then(show, () => {})
        return null
      }
    },
    [id, show],
  )

  const move = useCallback(
    async (part: string, positions: Record<string, Point>, area?: string) => {
      const key = view === 'engineer' ? 'design' : 'customer'
      const before = meeting
      setMeeting((m) => {
        const drawing = m?.[key]
        if (!m || !drawing) return m
        const parts = area ? drawing.parts.map((p) => (p.id === part ? { ...p, area } : p)) : drawing.parts
        return { ...m, [key]: { ...drawing, parts, positions } }
      })
      const saved = await edit({ op: 'move', view, id: part, positions, area })
      if (!saved && before) setMeeting((m) => (m?.id === before.id && m.version === before.version ? structuredClone(before) : m))
    },
    [edit, meeting, view],
  )

  async function next() {
    if (!meeting) return
    setLeaving(true)
    try {
      const made = await api.next(meeting.id)
      if (meeting.id === current.current) {
        setSide('interview')
        location.hash = `/${made.id}`
      }
      refresh()
    } catch (e) {
      setError(message(e))
    }
    setLeaving(false)
  }

  async function leave() {
    await api.signOut().then(
      () => location.assign('/'),
      (e) => setError(message(e)),
    )
  }

  async function remove() {
    if (!meeting || !confirm(`Delete "${meeting.title}" and everything in it? This can't be undone.`)) return
    try {
      await api.remove(meeting.id)
      location.hash = ''
      refresh()
    } catch (e) {
      setError(message(e))
    }
  }

  async function build() {
    if (!meeting) return
    let next = await api.get(meeting.id).catch((e) => setError(message(e)))
    if (next && !next.check) next = (await check()) ?? undefined
    if (!next || next.id !== current.current) return
    show(next)
    if (!next.check) return setError('The drawing changed during the check. Press "Build file" again.')
    if (!next.open_holes.length) {
      const link = document.createElement('a')
      link.href = `/api/meetings/${next.id}/build-file`
      link.download = ''
      return link.click()
    }
    setSide('changes')
    if (seen.current === 'customer') return
    select(null)
    setWide(false)
    setTimeout(() => document.getElementById('safe')?.focus())
  }
  const check = async () => meeting && run('review', meeting.id, () => api.review(meeting.id))

  const writeCustomer = () => {
    if (meeting) run('customer', meeting.id, () => api.customer(meeting.id))
  }

  function open(next: View) {
    setView(next)
    setSelected(null)
    setHighlight(null)
    setWide(next === 'customer')
    if (next === 'customer' && meeting && !meeting.customer && !jobs.customer)
      writeCustomer()
  }

  const select = useCallback((part: string | null) => {
    setSelected((old) => {
      if (old && !part) setTimeout(() => focusBlock(old))
      return part
    })
    setHighlight(null)
    if (!part) return
    setSide('changes')
    setTimeout(() => STACKED.matches && document.querySelector('.talk')?.scrollIntoView())
    setWide(false)
  }, [])
  const hover = useCallback((parts: string[]) => setHighlight(parts.length ? { parts, dim: true } : null), [])
  const lit = useMemo<Lit>(() => {
    const parts = highlight?.parts ?? (selected ? [selected] : [])
    const on = new Set(parts)
    const arrow = highlight
      ? (s: string, t: string) => highlight.dim && on.has(s) && on.has(t)
      : (s: string, t: string) => on.has(s) || on.has(t)
    return { parts, arrow, dim: !!highlight?.dim }
  }, [highlight, selected])

  const drawing = view === 'engineer' ? meeting?.design : meeting?.customer
  const busy = SHOWN.find((job) => jobs[job] && (view === 'engineer' || job === 'customer' || job === 'ask'))
  const kinds = [...new Set(drawing?.parts.map((p) => p.kind))]
  const old = view === 'customer' && meeting?.customer_old
  const legend =
    view === 'customer'
      ? null
      : borders
        ? Object.entries(TRUST).map(([trust, name]) => (
            <span key={trust}>
              <i className={`t-${trust}`} />
              {name}
            </span>
          ))
        : kinds.map((kind) => (
            <span key={kind}>
              <i className={`k-${kind}`} />
              {KINDS[kind].name}
            </span>
          ))

  return (
    <div className={`page ${wide && (drawing || view === 'customer') ? 'wide' : ''} ${drawing ? '' : 'blank'} ${view}`}>
      <header className="top">
        <h1>
          <a href="#">Groundplan</a>
        </h1>
        <select
          aria-label="Meeting"
          value={id ?? ''}
          onChange={(e) => (location.hash = e.target.value ? `/${e.target.value}` : '')}
        >
          <option value="">New meeting</option>
          {id && !meetings.some((m) => m.id === id) && <option value={id}>{meeting?.title ?? 'This meeting'}</option>}
          {meetings.map((m) => (
            <option key={m.id} value={m.id}>
              {m.title}, {when(m.created_at)}
            </option>
          ))}
        </select>
        {meeting && (
          <button className="link" onClick={remove}>
            Delete
          </button>
        )}
        {view === 'engineer' && meeting?.design && !!meeting.turns.length && (
          <button
            className="link"
            title={jobs.design ? 'Wait for the drawing first.' : 'Starts with this drawing and what you know so far.'}
            disabled={jobs.design || leaving}
            onClick={next}
          >
            Next meeting
          </button>
        )}
        <Listen langfuse={!!health?.langfuse} meetingId={id} onStart={start} who={() => speaker.current} onWords={setLive} onSaid={hear} onProblem={setError} />
        <div className="switch" role="group" aria-label="Who is it for">
          <button
            aria-pressed={view === 'customer'}
            aria-disabled={!meeting?.design}
            onClick={() =>
              meeting?.design
                ? open('customer')
                : setError('There is no drawing to show the customer yet. Make one first, or open an older meeting at the top.')
            }
          >
            For the customer
          </button>
          <button aria-pressed={view === 'engineer'} onClick={() => open('engineer')}>
            For engineers
          </button>
        </div>
        <button className="link out" title={health?.person ? `You are signed in as ${health.person}.` : undefined} onClick={leave}>
          Sign out
        </button>
      </header>

      {health && !health.key && (
        <p className="banner">
          There is no OpenAI key yet. Put yours in the file <code>.env</code> next to the readme, save it, and restart
          the server.
        </p>
      )}
      {error && (
        <p className="banner bad" role="alert">
          {error}{' '}
          <button className="link" onClick={() => setError('')}>
            Close
          </button>
        </p>
      )}

      <main className="app">
        <div className="talk">
          <div className="tabs" role="tablist" aria-label="Left side">
            <button role="tab" aria-selected={side === 'interview'} onClick={() => setSide('interview')}>
              Interview
            </button>
            <button
              role="tab"
              className={meeting?.open_holes.length ? 'alarm' : ''}
              aria-selected={side === 'changes'}
              onClick={() => setSide('changes')}
            >
              Your changes
            </button>
          </div>
          <div className="pane" hidden={side !== 'interview'}>
            <Interview
              key={id ?? 'new'}
              id={id}
              meeting={meeting}
              jobs={jobs}
              live={live}
              who={who}
              onWho={setWho}
              onSay={say}
              onDraw={() => id && draw(id)}
              onForget={(quote) => edit({ op: 'forget', quote })}
            />
          </div>
          <div className="pane" hidden={side !== 'changes'}>
            {meeting && drawing ? (
              <Changes
                key={`${meeting.id} ${view}`}
                meeting={meeting}
                view={view}
                selected={selected}
                jobs={jobs}
                onSelect={select}
                onHover={hover}
                onEdit={edit}
                onAsk={async (question) => !!(await run('ask', meeting.id, () => api.ask(meeting.id, question)))}
                onCustomer={writeCustomer}
                onCheck={check}
              />
            ) : (
              <section className="box grow">
                <p className="quiet">Draw something first. Then you can change every part of it here.</p>
              </section>
            )}
          </div>
        </div>

        <div className="stage">
          {drawing && meeting && (
            <div className="bar">
              {view === 'customer' ? (
                <p className="promise">{meeting.customer!.promise}</p>
              ) : (
                <p className="changed" role="status" title={meeting.design!.changed}>
                  {meeting.earlier.length && !meeting.turns.length ? 'This is the drawing from the last meeting.' : meeting.design!.changed}
                </p>
              )}
              {old && !jobs.customer && (
                <button className="btn" title="The design has changed since this was written." onClick={writeCustomer}>
                  Update this picture
                </button>
              )}
              {view === 'engineer' && (
                <button className="btn" disabled={jobs.review} onClick={build}>
                  {jobs.review ? 'Checking...' : 'Build file'}
                </button>
              )}
              <button className="btn widen" aria-pressed={wide} onClick={() => setWide(!wide)}>
                {wide ? 'Show notes' : 'Full width'}
              </button>
            </div>
          )}
          <div className="mat">
            {drawing && meeting ? (
              <Canvas
                key={`${meeting.id} ${view}`}
                drawing={drawing}
                view={view}
                lit={lit}
                borders={borders && view === 'engineer'}
                selected={selected}
                onSelect={select}
                onMove={move}
                legend={legend}
              />
            ) : view === 'customer' ? (
              !busy && (
                <p className="empty">
                  The customer’s picture appears here.
                  <button className="btn main" onClick={() => open('customer')}>
                    Write it
                  </button>
                </p>
              )
            ) : (
              <Welcome dim={!!id} />
            )}
            {!drawing && view === 'engineer' && !busy && !!meeting?.turns.length && (
              <p className="empty over">
                There is no drawing yet.
                <button className="btn main" onClick={() => draw(meeting.id)}>
                  Draw now
                </button>
              </p>
            )}
            {busy && (
              <p className="busy" role="status">
                {BUSY[busy]}
              </p>
            )}
          </div>
          {drawing && meeting && (
            <Panel
              key={`${meeting.id} ${view}`}
              meeting={meeting}
              view={view}
              jobs={jobs}
              health={health}
              highlight={highlight}
              onHighlight={setHighlight}
              onBorders={setBorders}
              onResearch={() => run('research', meeting.id, () => api.research(meeting.id))}
            />
          )}
        </div>
      </main>
    </div>
  )
}
