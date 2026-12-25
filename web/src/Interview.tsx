import { type FormEvent, useEffect, useRef, useState } from 'react'
import type { Meeting } from './api'
import type { Jobs } from './App'
import { useDraft } from './draft'
import type { Sentence, Who } from './microphone'

const EXAMPLES = [
  'We inspect welds from photos and miss too many cracks. Each missed one costs us a recall.',
  'We sell pneumatic fittings. Big companies send us tenders with 300 lines, and each quotation takes us two days.',
  'Our lawyers spend hours looking for how we handled something before. Nobody may see another client’s case.',
]

const plain = (text: string) => text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ')

type Props = {
  id: string | null
  meeting: Meeting | null
  jobs: Jobs
  live: Sentence | null
  who: Who
  onWho: (who: Who) => void
  onSay: (who: Who, text: string) => Promise<boolean>
  onDraw: () => void
  onForget: (quote: string) => void
}

export function Interview({ id, meeting, jobs, live, who, onWho, onSay, onDraw, onForget }: Props) {
  const [text, setText] = useDraft(`${id ?? 'new'} said`, '')
  const [saving, setSaving] = useState(false)
  const box = useRef<HTMLTextAreaElement>(null)
  const list = useRef<HTMLDivElement>(null)
  const turns = meeting?.turns ?? []
  const facts = [...(meeting?.design?.facts ?? []), ...(meeting?.heard ?? [])]
  const settled = meeting && !meeting.due && meeting.heard_turns >= turns.length
  const waiting = turns.length - (meeting?.drawn_turns ?? 0)
  const questions = meeting?.design?.questions ?? []

  const atEnd = useRef(true)
  useEffect(() => {
    if (atEnd.current && (turns.length || live)) list.current?.scrollTo({ top: list.current.scrollHeight })
  }, [turns.length, live, facts.length])

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (saving) return
    if (!text.trim()) return box.current?.focus()
    setSaving(true)
    const saved = await onSay(who, text)
    setSaving(false)
    if (saved) setText('')
    box.current?.focus()
  }

  return (
    <>
      <section className="box talked" aria-label="Conversation">
        <div
          className="scroll"
          ref={list}
          onScroll={({ currentTarget: l }) => (atEnd.current = l.scrollHeight - l.scrollTop - l.clientHeight < 30)}
        >
          {!!meeting?.earlier.length && (
            <div className="earlier">
              <h3>From earlier meetings</h3>
              {meeting.earlier.map((f) => (
                <p key={f.quote} title={f.quote}>
                  <mark>{f.text}</mark>
                  <button className="link" aria-label={`Forget: ${f.text}`} onClick={() => onForget(f.quote)}>
                    Forget
                  </button>
                </p>
              ))}
            </div>
          )}
          {turns.map((turn, i) => (
            <p className="turn" key={i}>
              <b>{turn.who === 'customer' ? 'Customer' : 'You'}</b>
              {turn.text}
              {facts
                .filter((f) => plain(turn.text).includes(plain(f.quote)))
                .map((f) => (
                  <mark key={f.text}>{f.text}</mark>
                ))}
            </p>
          ))}
          {live && (
            <p className="turn live">
              <b>{live.who === 'customer' ? 'Customer' : 'You'}</b>
              {live.text}
            </p>
          )}
          {!turns.length && !live && (
            <>
              <p>Write down what the customer says, in their words. The drawing {meeting?.design ? 'follows' : 'appears next to it'}.</p>
              {!meeting?.design && (
                <>
                  <h3>Or start with an example</h3>
                  <div className="links">
                    {EXAMPLES.map((example) => (
                      <button key={example} onClick={() => (setText(example), box.current?.focus())}>
                        {example}
                      </button>
                    ))}
                  </div>
                </>
              )}
            </>
          )}
        </div>
        {waiting > 0 && !jobs.design && !jobs.heard && meeting && (
          <p className="notice">
            {settled
              ? 'The last words change nothing in the drawing.'
              : `${waiting === 1 ? 'The last thing said is' : `The last ${waiting} things said are`} not in the drawing yet.`}{' '}
            <button className="link" onClick={onDraw}>
              {settled ? 'Draw anyway' : 'Draw now'}
            </button>
          </p>
        )}
        <form className="fields" onSubmit={submit}>
          <label>
            {who === 'customer' ? 'What did the customer say?' : 'What did you say?'}
            <textarea
              ref={box}
              value={text}
              maxLength={20000}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) e.currentTarget.form!.requestSubmit()
              }}
            />
          </label>
          <div className="row">
            <button className="btn main" disabled={saving}>
              {jobs.design ? 'Add this too' : meeting?.design ? 'Update the drawing' : 'Draw it'}
            </button>
            <button type="button" className="link" onClick={() => onWho(who === 'customer' ? 'engineer' : 'customer')}>
              {who === 'customer' ? 'Switch to me' : 'Switch to the customer'}
            </button>
          </div>
        </form>
      </section>
      <section className="box next" aria-label="Questions to ask next">
        <h2>Ask next</h2>
        <div className="scroll">
          {questions.map((q) => (
            <div className="question" key={q.ask}>
              <b>{q.ask}</b>
              <span>{q.why}</span>
            </div>
          ))}
          {!questions.length && <p className="quiet">The most useful questions appear here after the first drawing.</p>}
        </div>
      </section>
    </>
  )
}
