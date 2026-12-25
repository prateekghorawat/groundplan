import { useEffect, useRef, useState } from 'react'
import { type Sentence, type Who, listen } from './microphone'

type Props = {
  langfuse: boolean
  meetingId: string | null
  onStart: () => Promise<string>
  who: () => Who
  onWords: (live: Sentence | null) => void
  onSaid: (meetingId: string, sentence: Sentence) => void
  onProblem: (text: string) => void
}

export function Listen({ langfuse, meetingId, onStart, who, onWords, onSaid, onProblem }: Props) {
  const question = useRef<HTMLDialogElement>(null)
  const session = useRef<{ id: string; stop: () => void } | null>(null)
  const [state, setState] = useState<'off' | 'starting' | 'on'>('off')

  useEffect(() => {
    if (session.current && session.current.id !== meetingId) session.current.stop()
  }, [meetingId, state])
  useEffect(() => () => session.current?.stop(), [])

  async function start() {
    question.current!.close()
    setState('starting')
    try {
      let id = ''
      const stop = await listen(async () => (id = await onStart()), {
        who,
        onWords,
        onSaid: (sentence) => {
          onWords(null)
          if (sentence.text) onSaid(id, sentence)
        },
        onMissed: () => onProblem('One sentence could not be understood. Ask them to say it again, or type it.'),
        onEnd: (problem) => {
          session.current = null
          setState('off')
          onWords(null)
          if (problem) onProblem(problem)
        },
      })
      session.current = { id, stop }
      setState('on')
    } catch (e) {
      setState('off')
      onProblem((e as Error).message)
    }
  }

  return (
    <>
      <button
        className={`btn listen ${state}`}
        aria-disabled={state === 'starting'}
        onClick={() => {
          if (state === 'on') session.current?.stop()
          if (state !== 'off') return
          if (navigator.mediaDevices) question.current!.showModal()
          else onProblem('Listening works only on the computer that runs Groundplan. You can type here.')
        }}
      >
        {state === 'on' ? 'Stop listening' : state === 'starting' ? 'Starting...' : 'Listen'}
      </button>
      <dialog ref={question} aria-labelledby="ask-first">
        <h2 id="ask-first">Did everyone in the room agree?</h2>
        <p>
          The sound goes to OpenAI, which turns it into words. OpenAI may keep it for up to 30 days and does not train on
          it. Groundplan keeps only the words, never the sound.{langfuse && ' The words also go to Langfuse, a service that records what the AI was asked and answered.'}
        </p>
        <div className="row">
          <button className="btn main" onClick={start}>
            Everyone agreed, start
          </button>
          <button className="btn" onClick={() => question.current!.close()}>
            Not yet
          </button>
        </div>
      </dialog>
    </>
  )
}
