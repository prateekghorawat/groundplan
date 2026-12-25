import { type ReactNode, useEffect, useState } from 'react'
import { type Call, type Customer, type Design, type Health, type Meeting, type Note, type Row, type View, api } from './api'
import type { Jobs } from './App'

export type Highlight = { parts: string[]; dim: boolean; row?: string }
type Props = {
  meeting: Meeting
  view: View
  jobs: Jobs
  health: Health | null
  highlight: Highlight | null
  onHighlight: (highlight: Highlight | null) => void
  onBorders: (on: boolean) => void
  onResearch: () => void
}

const ENGINEER = {
  steps: 'Step by step',
  security: 'Security',
  memory: 'Memory',
  evals: 'Evals',
  tracing: 'Tracing',
  breaks: 'If it breaks',
  facts: 'What we heard',
  log: 'What changed',
  research: 'Research',
  left: 'Left out',
  cost: 'AI cost',
}
const CUSTOMER = {
  look: 'First look',
  result: 'What you get',
  plan: 'The plan',
  money: 'Costs',
  safe: 'Safety',
  need: 'What we need',
}

export function Panel(props: Props) {
  const { meeting, view, highlight, onHighlight, onBorders } = props
  const tabs = view === 'engineer' ? ENGINEER : CUSTOMER
  const [tab, setTab] = useState(Object.keys(tabs)[0])
  const picked = highlight?.row ?? null

  useEffect(() => {
    onBorders(tab === 'security')
    return () => onBorders(false)
  }, [tab, onBorders])

  const pick = (row: string, parts: string[]) => onHighlight(picked === row ? null : { parts, dim: true, row })
  const open = (next: string) => {
    setTab(next)
    onHighlight(null)
  }

  return (
    <section className="under" aria-label="Look closer">
      <div className="tabs" role="tablist" aria-label="Look closer">
        {Object.entries(tabs).map(([key, name]) => (
          <button key={key} role="tab" aria-selected={tab === key} onClick={() => open(key)}>
            {name}
          </button>
        ))}
      </div>
      <div className="panel" role="tabpanel" aria-label={tabs[tab as keyof typeof tabs]}>
        {view === 'engineer' ? (
          <Engineer {...props} design={meeting.design!} tab={tab as keyof typeof ENGINEER} picked={picked} pick={pick} />
        ) : (
          <ForCustomer customer={meeting.customer!} tab={tab as keyof typeof CUSTOMER} />
        )}
      </div>
    </section>
  )
}

type Pick = { picked: string | null; pick: (name: string, parts: string[]) => void }

const Pickable = ({ name, parts, picked, pick, children }: Pick & { name: string; parts: string[]; children: ReactNode }) =>
  parts.length ? (
    <button className="pick" aria-pressed={picked === name} onClick={() => pick(name, parts)}>
      {children}
    </button>
  ) : (
    <b>{children}</b>
  )

const Rows = ({ rows, ...pick }: Pick & { rows: Row[] }) => (
  <div className="rows">
    {rows.map((row) => (
      <div key={row.title}>
        <Pickable name={row.title} parts={row.parts} {...pick}>
          {row.title}
        </Pickable>
        <p>{row.text}</p>
      </div>
    ))}
    {!rows.length && <p>Nothing here yet.</p>}
  </div>
)

const Notes = ({ notes }: { notes: Note[] }) => (
  <div className="rows">
    {notes.map((note) => (
      <div key={note.title}>
        <b>{note.title}</b>
        <p>{note.text}</p>
      </div>
    ))}
    {!notes.length && <p>Nothing here yet.</p>}
  </div>
)

function Engineer({ design, tab, meeting, jobs, health, onResearch, ...pick }: Props & Pick & { design: Design; tab: keyof typeof ENGINEER }) {
  switch (tab) {
    case 'steps':
      return <Steps flow={design.flow} pick={pick.pick} picked={pick.picked} />
    case 'security':
      return (
        <div className="scroll-x">
          <table>
            <thead>
              <tr>
                <th>What an attacker tries</th>
                <th>What stops it</th>
                <th>How we test it</th>
              </tr>
            </thead>
            <tbody>
              {design.security.map((s) => (
                <tr key={s.attack} className={pick.picked === s.attack ? 'on' : ''}>
                  <td>
                    <Pickable name={s.attack} parts={s.parts} {...pick}>
                      {s.attack}
                    </Pickable>
                    <p>{s.how}</p>
                  </td>
                  <td data-label="What stops it">{s.stop}</td>
                  <td data-label="How we test it">{s.test}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )
    case 'facts':
      return (
        <div className="rows">
          {design.facts.map((f) => (
            <div key={f.text}>
              <b>{f.text}</b>
              <p className="quote">“{f.quote}”</p>
            </div>
          ))}
          {!design.facts.length && <p>Nothing the customer said has been turned into a fact yet.</p>}
        </div>
      )
    case 'log':
      return (
        <div className="rows">
          {meeting.log.toReversed().map(({ changed, since, until }) => (
            <div key={`${until} ${changed}`}>
              <b>{changed}</b>
              {meeting.turns.slice(since, until).map((turn, i) => (
                <p className="quote" key={i}>
                  “{turn.text.length > 200 ? `${turn.text.slice(0, 200)}...` : turn.text}”
                </p>
              ))}
            </div>
          ))}
          {!meeting.log.length && <p>Every new drawing is listed here, with the words that caused it.</p>}
        </div>
      )
    case 'research':
      return (
        <>
          <div className="rows">
            {meeting.research?.map((r) => (
              <div key={r.url + r.title}>
                <Pickable name={r.title} parts={r.parts} {...pick}>
                  {r.title}
                </Pickable>
                <p>{r.text}</p>
                <a href={r.url} target="_blank" rel="noreferrer">
                  {new URL(r.url).hostname.replace(/^www\./, '')}
                </a>
              </div>
            ))}
          </div>
          {meeting.research?.length === 0 && <p>The search found nothing it could back up with a page.</p>}
          <button className="btn after" disabled={jobs.research} onClick={onResearch}>
            {jobs.research ? 'Reading...' : meeting.research ? 'Look again' : 'Look for good practice'}
          </button>
        </>
      )
    case 'left':
      return <Notes notes={design.left_out} />
    case 'cost':
      return <Cost meeting={meeting} health={health} />
    default:
      return <Rows rows={design[tab]} {...pick} />
  }
}

function Steps({ flow, picked, pick }: Pick & { flow: Design['flow'] }) {
  if (!flow.length) return <p>Nothing here yet.</p>
  return (
    <ol className="steps">
      {flow.map((step, i) => (
        <li key={i}>
          {step.parts.length ? (
            <button className="pick" aria-pressed={picked === `step ${i}`} onClick={() => pick(`step ${i}`, step.parts)}>
              {step.text}
            </button>
          ) : (
            step.text
          )}
        </li>
      ))}
    </ol>
  )
}

const JOBS: Record<string, string> = {
  design: 'Drawing',
  customer: 'Customer’s picture',
  research: 'Research',
  ask: 'What would change',
  listen: 'Listening',
  heard: 'Taking notes',
  review: 'Security check',
}

function Cost({ meeting, health }: { meeting: Meeting; health: Health | null }) {
  const [calls, setCalls] = useState<Call[] | null>(null)
  const [problem, setProblem] = useState('')
  useEffect(() => {
    api.calls(meeting.id).then(setCalls, (e: Error) => setProblem(e.message))
  }, [meeting.id, meeting.spent_usd])
  if (problem) return <p>{problem}</p>
  if (!calls) return <p>Loading...</p>
  return (
    <>
      <p>
        This meeting has cost ${meeting.spent_usd.toFixed(2)}.
        {health && ` All meetings today: $${health.spent_today_usd.toFixed(2)} of your $${health.daily_limit_usd} limit.`}
      </p>
      <div className="scroll-x">
        <table>
          <thead>
            <tr>
              <th>Call</th>
              <th>Model</th>
              <th className="n">Read</th>
              <th className="n">Wrote</th>
              <th className="n">Time</th>
              <th className="n">Cost</th>
            </tr>
          </thead>
          <tbody>
            {[...calls].reverse().map((c, i) => (
              <tr key={i}>
                <td>
                  <b>{JOBS[c.job] ?? c.job}</b>
                  {c.error && <p className="problem">{c.error}</p>}
                </td>
                <td data-label="Model">{c.model}</td>
                <td className="n" data-label="Read">
                  {c.input_tokens.toLocaleString('en')} tokens
                </td>
                <td className="n" data-label="Wrote">
                  {c.output_tokens.toLocaleString('en')} tokens
                </td>
                <td className="n" data-label="Time">
                  {(c.ms / 1000).toFixed(0)} s
                </td>
                <td className="n" data-label="Cost">
                  ${c.usd.toFixed(3)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}

function ForCustomer({ customer, tab }: { customer: Customer; tab: keyof typeof CUSTOMER }) {
  switch (tab) {
    case 'look':
      return <FirstLook customer={customer} />
    case 'result':
      return (
        <div className="scroll-x">
          <table>
            <thead>
              <tr>
                <th>What changes for you</th>
                <th>Today</th>
                <th>Our goal</th>
              </tr>
            </thead>
            <tbody>
              {customer.result.map((r) => (
                <tr key={r.what}>
                  <td>
                    <b>{r.what}</b>
                  </td>
                  <td data-label="Today">{r.today}</td>
                  <td data-label="Our goal">
                    <b>{r.goal}</b>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )
    case 'plan':
      return (
        <div className="rows">
          {customer.plan.map((p) => (
            <div key={p.when}>
              <b>{p.when}</b>
              <p>{p.what}</p>
              <p className="quote">You see: {p.see}</p>
            </div>
          ))}
        </div>
      )
    default:
      return <Notes notes={customer[tab]} />
  }
}

function FirstLook({ customer }: { customer: Customer }) {
  const { screen, features } = customer
  const list = (first: boolean) => features.filter((f) => f.first_version === first)
  return (
    <div className="look">
      <div className={`mock ${screen.device}`}>
        <b className="mock-title">{screen.title}</b>
        {screen.blocks.map((b, i) =>
          b.kind === 'buttons' ? (
            <div className="mock-buttons" key={i}>
              {b.text.split('|').map((t) => (
                <span key={t}>{t}</span>
              ))}
            </div>
          ) : (
            <p className={`mock-${b.kind}`} key={i}>
              {b.text}
            </p>
          ),
        )}
      </div>
      <div>
        <h3>What it can do in the first version</h3>
        <Notes notes={list(true)} />
        {list(false).length > 0 && (
          <>
            <h3>Later</h3>
            <Notes notes={list(false)} />
          </>
        )}
      </div>
    </div>
  )
}
