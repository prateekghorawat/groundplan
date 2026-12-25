import { type FormEvent, useEffect, useRef, useState } from 'react'
import type { Ask, Change, Edit, Kind, Meeting, Part, View } from './api'
import type { Jobs } from './App'
import { useDraft } from './draft'
import { KINDS } from './kinds'

type Props = {
  meeting: Meeting
  view: View
  selected: string | null
  jobs: Jobs
  onSelect: (id: string | null) => void
  onHover: (parts: string[]) => void
  onEdit: (edit: Edit) => Promise<Meeting | null>
  onAsk: (question: string) => Promise<boolean>
  onCustomer: () => void
  onCheck: () => void
}

const drawsSomething = (c: Change) => c.parts.length + c.arrows.length + c.remove.length + c.unlink.length > 0
const partsOf = (c: Change) => [
  ...c.parts.map((p) => p.id),
  ...c.remove,
  ...c.arrows.flatMap((a) => [a.source, a.target]),
]

export function Changes(props: Props) {
  const drawing = props.view === 'engineer' ? props.meeting.design : props.meeting.customer
  const part = drawing?.parts.find((p) => p.id === props.selected)
  return (
    <section className="box grow" aria-label="Your changes">
      <div className="scroll">
        {part ? <PartForm key={part.id} {...props} part={part} /> : <Overview {...props} />}
      </div>
    </section>
  )
}

type Typed = Partial<Pick<Part, 'label' | 'tech' | 'where' | 'why' | 'kind' | 'area'>>
const NOTHING: Typed = {}

function PartForm({ meeting, view, part, onSelect, onEdit, onAsk, jobs }: Props & { part: Part }) {
  const drawing = (view === 'engineer' ? meeting.design : meeting.customer)!
  const [typed, setTyped] = useDraft(`${meeting.id} ${view} ${part.id}`, NOTHING)
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    heading.current!.focus({ preventScroll: true })
    heading.current!.scrollIntoView({ block: 'nearest' })
  }, [])
  const form = { ...part, ...typed }
  const [link, setLink] = useState({ way: 'to', other: '', label: '' })
  const details = useRef<HTMLInputElement>(null)
  const engineer = view === 'engineer'
  const name = (id: string) => drawing.parts.find((p) => p.id === id)?.label ?? id
  const arrows = drawing.arrows.filter((a) => a.source === part.id || a.target === part.id)
  const set = (field: Typed) => setTyped({ ...typed, ...field })

  async function save(): Promise<boolean> {
    const changed = Object.fromEntries(
      Object.entries(typed).filter(([key, value]) => value.trim() !== part[key as keyof typeof typed]),
    )
    if (Object.keys(changed).length && !(await onEdit({ op: 'set_part', view, id: part.id, ...changed }))) return false
    setTyped(NOTHING)
    return true
  }

  async function saveAndAsk() {
    if (!(await save())) return
    onSelect(null)
    const now = `${form.label}: ${form.tech}${form.where ? ` (${form.where})` : ''}`
    onAsk(
      form.tech === part.tech
        ? `I set ${now}. What else should change?`
        : `I changed ${part.label} from "${part.tech}" to ${now}. What else should change?`,
    )
  }

  async function addArrow(event: FormEvent) {
    event.preventDefault()
    const other = link.other || drawing.parts.find((p) => p.id !== part.id)?.id
    if (!other) return
    const [source, target] = link.way === 'to' ? [part.id, other] : [other, part.id]
    if (await onEdit({ op: 'add_arrow', view, source, target, label: link.label.trim() }))
      setLink({ ...link, label: '' })
  }

  return (
    <>
      <button className="link" onClick={() => onSelect(null)}>
        Back to the whole drawing
      </button>
      <form
        className="fields"
        aria-label={`Change ${part.label}`}
        onSubmit={async (event) => {
          event.preventDefault()
          if (await save()) onSelect(null)
        }}
      >
        <h2 ref={heading} tabIndex={-1}>
          {part.label}
        </h2>
        <label>
          Name
          <input required maxLength={60} value={form.label} onChange={(e) => set({ label: e.target.value })} />
        </label>
        <label>
          {engineer ? 'Runs on' : 'In a few words'}
          <input maxLength={160} value={form.tech} onChange={(e) => set({ tech: e.target.value })} />
        </label>
        {engineer && part.options.length > 0 && (
          <div className="chips" role="group" aria-label="Other tools for this job">
            {part.options.map((option) => (
              <button
                type="button"
                key={option}
                onClick={() => {
                  set({ tech: option })
                  details.current?.focus()
                }}
              >
                {option}
              </button>
            ))}
          </div>
        )}
        {engineer && (
          <>
            <label>
              Your details
              <input
                ref={details}
                maxLength={160}
                autoComplete="off"
                placeholder={part.fill}
                value={form.where}
                onChange={(e) => set({ where: e.target.value })}
              />
              <small>Names only. Never a password or a key.</small>
            </label>
            <label>
              What it does
              <textarea maxLength={1000} value={form.why} onChange={(e) => set({ why: e.target.value })} />
            </label>
          </>
        )}
        {part.added && (
          <label>
            Kind
            <select value={form.kind} onChange={(e) => set({ kind: e.target.value as Kind })}>
              {Object.entries(KINDS).map(([kind, { name }]) => (
                <option key={kind} value={kind}>
                  {name}
                </option>
              ))}
            </select>
          </label>
        )}
        <label>
          Area
          <select value={form.area} onChange={(e) => set({ area: e.target.value })}>
            {drawing.areas.map((area) => (
              <option key={area.id} value={area.id}>
                {area.label}
              </option>
            ))}
          </select>
        </label>
        <div className="row">
          <button className="btn main">Save</button>
          {engineer && (
            <button type="button" className="btn" disabled={jobs.ask} onClick={saveAndAsk}>
              Save and ask what else changes
            </button>
          )}
          <button
            type="button"
            className="btn"
            onClick={async () => {
              if (await onEdit({ op: 'remove_part', view, id: part.id })) onSelect(null)
            }}
          >
            Remove
          </button>
        </div>
      </form>

      <h3>Arrows</h3>
      {arrows.map((a) => (
        <p className="line" key={`${a.source}>${a.target}`}>
          <span>
            {a.source === part.id ? `To ${name(a.target)}` : `From ${name(a.source)}`}
            {a.label && `: ${a.label}`}
          </span>
          <button
            className="link"
            aria-label={`Remove the arrow from ${name(a.source)} to ${name(a.target)}`}
            onClick={() => onEdit({ op: 'remove_arrow', view, source: a.source, target: a.target })}
          >
            Remove
          </button>
        </p>
      ))}
      <form className="fields" aria-label="New arrow" onSubmit={addArrow}>
        <label>
          New arrow
          <span className="pair">
            <select
              aria-label="Direction"
              value={link.way}
              onChange={(e) => setLink({ ...link, way: e.target.value })}
            >
              <option value="to">to</option>
              <option value="from">from</option>
            </select>
            <select
              aria-label="Other part"
              value={link.other}
              onChange={(e) => setLink({ ...link, other: e.target.value })}
            >
              {drawing.parts
                .filter((p) => p.id !== part.id)
                .map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label}
                  </option>
                ))}
            </select>
          </span>
        </label>
        <label>
          What moves along it
          <input maxLength={40} value={link.label} onChange={(e) => setLink({ ...link, label: e.target.value })} />
        </label>
        <button className="btn">Add arrow</button>
      </form>
    </>
  )
}

const FILL_FIRST: Kind[] = ['data', 'service', 'ai', 'ext', 'app', 'guard', 'quality']

function Overview({ meeting, view, jobs, onSelect, onHover, onEdit, onAsk, onCustomer, onCheck }: Props) {
  const drawing = (view === 'engineer' ? meeting.design : meeting.customer)!
  const engineer = view === 'engineer'
  const check = meeting.asks.find((a) => a.id === meeting.check)
  const [adding, setAdding] = useState(false)
  const yours = drawing.parts.filter((p) => p.kind !== 'person')
  const open = yours
    .filter((p) => !p.mine)
    .sort((a, b) => FILL_FIRST.indexOf(a.kind) - FILL_FIRST.indexOf(b.kind))
  return (
    <>
      <p>Drag any block to move it, or select one to change it.</p>
      <div className="row">
        <button
          className="btn"
          disabled={adding}
          onClick={async () => {
            setAdding(true)
            const next = await onEdit({ op: 'add_part', view })
            setAdding(false)
            if (next) onSelect(next.touched[0])
          }}
        >
          Add a part
        </button>
        <button className="btn" disabled={!meeting.can_undo.includes(view)} onClick={() => onEdit({ op: 'undo', view })}>
          Undo
        </button>
        <button
          className="btn"
          disabled={!Object.keys(drawing.positions).length}
          onClick={() => onEdit({ op: 'tidy', view })}
        >
          Tidy up
        </button>
      </div>
      {!engineer && (
        <>
          <p className="quiet">This picture is written from the engineers’ design.</p>
          <button className="btn" disabled={jobs.customer} onClick={onCustomer}>
            {jobs.customer ? 'Writing...' : 'Write it again'}
          </button>
        </>
      )}
      {engineer && (
        <>
          {meeting.warnings.length > 0 && <h3>Check these</h3>}
          {meeting.warnings.map((warning) => (
            <p className="problem" key={warning}>
              {warning}
            </p>
          ))}
          <h3 id="safe" tabIndex={-1}>
            Is it safe to build?
          </h3>
          <p>
            {!check
              ? 'A second AI tries to break this drawing. The build file waits for it.'
              : meeting.open_holes.length
                ? 'No build file yet. Fix each serious hole, or accept its risk.'
                : check.serious.some((i) => meeting.risks.includes(`${check.id}.${i}`) && !meeting.accepted.includes(`${check.id}.${i}`))
                  ? 'Not fully: you accepted a serious risk. The build file is ready and names it.'
                  : 'The build file is ready.'}
          </p>
          {meeting.check_old && !jobs.review && <p className="problem">The drawing changed after this check.</p>}
          {check && <Answered ask={check} meeting={meeting} onHover={onHover} onEdit={onEdit} />}
          {(!check || meeting.check_old || jobs.review) && (
            <div className="row">
              <button className="btn" disabled={jobs.review} onClick={onCheck}>
                {jobs.review ? 'Checking...' : check ? 'Check again' : 'Check the design'}
              </button>
            </div>
          )}
          <AskForm draft={`${meeting.id} question`} busy={jobs.ask} onAsk={onAsk} />
          {meeting.asks
            .filter((ask) => !ask.checked)
            .reverse()
            .map((ask) => (
              <Answered key={ask.id} ask={ask} meeting={meeting} onHover={onHover} onEdit={onEdit} />
            ))}
          <h3>Your real setup</h3>
          <p>
            {yours.length - open.length} of {yours.length} parts are set by you.{open.length > 0 && ' Next:'}
          </p>
          <div className="chips">
            {open.slice(0, 4).map((p) => (
              <button key={p.id} onClick={() => onSelect(p.id)}>
                {p.label}
              </button>
            ))}
          </div>
          {meeting.todo.length > 0 && (
            <>
              <h3>To do</h3>
              <ul>
                {meeting.todo.map((t, i) => (
                  <li key={i}>
                    <b>{t.title}</b> {t.text}
                  </li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
      {meeting.changed.includes(view) && (
        <p className="end">
          <button className="link" onClick={() => onEdit({ op: 'reset', view })}>
            Remove all my changes
          </button>
        </p>
      )}
    </>
  )
}

function AskForm({ draft, busy, onAsk }: { draft: string; busy: boolean; onAsk: Props['onAsk'] }) {
  const [question, setQuestion] = useDraft(draft, '')
  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!question.trim()) return
    if (await onAsk(question)) setQuestion('')
  }
  return (
    <form className="fields" onSubmit={submit}>
      <h3>Ask what would change</h3>
      <textarea
        aria-label="Your question"
        placeholder="For example: what if we run all of this on Azure?"
        maxLength={2000}
        value={question}
        onChange={(e) => setQuestion(e.target.value)}
      />
      <div className="row">
        <button className="btn main" disabled={busy}>
          {busy ? 'Thinking...' : 'Ask'}
        </button>
      </div>
    </form>
  )
}

function Answered({ ask, meeting, onHover, onEdit }: { ask: Ask } & Pick<Props, 'meeting' | 'onHover' | 'onEdit'>) {
  const isDone = (i: number) => meeting.accepted.includes(`${ask.id}.${i}`)
  const isOpen = (i: number) => ask.id === meeting.check && meeting.open_holes.includes(i)
  const { answer, clash, changes } = ask.answer
  const open = changes.map((_, i) => i).filter((i) => !isDone(i))
  return (
    <article className="answer">
      {!ask.checked && <h3>{ask.question}</h3>}
      <p>{answer}</p>
      {clash.map((c) => (
        <p className="problem" key={c.quote}>
          <b>They said:</b> “{c.quote}” {c.text}
        </p>
      ))}
      {changes.length > 0 && !ask.checked && <h4>Change this too</h4>}
      {changes.map((change, i) => (
        <div
          className={`change ${isDone(i) ? 'done' : ''}`}
          key={i}
          onMouseEnter={() => onHover(partsOf(change))}
          onMouseLeave={() => onHover([])}
        >
          <div>
            {ask.id === meeting.check && ask.serious.includes(i) && !(isDone(i) && drawsSomething(change)) && <b className="serious">Serious</b>}
            <b>{change.title}</b>
            <p>{change.why}</p>
            {isOpen(i) && (
              <button className="link" onClick={() => onEdit({ op: 'accept_risk', ask: ask.id, change: i })}>
                Accept this risk
              </button>
            )}
            {meeting.risks.includes(`${ask.id}.${i}`) && !isDone(i) && <p className="quiet">You accepted this risk.</p>}
          </div>
          <button
            className="btn"
            disabled={isDone(i)}
            aria-label={`${change.title}: ${drawsSomething(change) ? 'do it' : 'add to the to-do list'}`}
            onClick={() => onEdit({ op: 'accept', ask: ask.id, changes: [i] })}
          >
            {isDone(i) ? (drawsSomething(change) ? 'Done' : 'Noted') : drawsSomething(change) ? 'Do it' : 'Note it'}
          </button>
        </div>
      ))}
      {open.length > 1 && (
        <button className="btn main" onClick={() => onEdit({ op: 'accept', ask: ask.id, changes: open })}>
          Accept all {open.length}
        </button>
      )}
    </article>
  )
}
