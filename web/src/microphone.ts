type Heard = { id: string; more?: string; said?: string; missed?: boolean } | { ready: true } | { error: string }
export type Who = 'customer' | 'engineer'
export type Sentence = { who: Who; text: string }
export type Ear = {
  who: () => Who
  onWords: (live: Sentence | null) => void
  onSaid: (sentence: Sentence) => void
  onMissed: () => void
  onEnd: (problem?: string) => void
}

export async function listen(meeting: () => Promise<string>, { who, onWords, onSaid, onMissed, onEnd }: Ear): Promise<() => void> {
  let context: AudioContext | undefined
  let microphone: MediaStream | undefined
  const quiet = () => {
    microphone?.getTracks().forEach((track) => track.stop())
    if (context && context.state !== 'closed') context.close()
  }
  let samples: AudioWorkletNode
  try {
    context = new AudioContext({ sampleRate: 24_000 })
    await context.audioWorklet.addModule('/pcm.js')
    microphone = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    })
    samples = new AudioWorkletNode(context, 'pcm')
    context.createMediaStreamSource(microphone).connect(samples).connect(context.destination)
  } catch (e) {
    quiet()
    const refused = ['NotAllowedError', 'NotFoundError', 'NotReadableError'].includes((e as Error).name)
    throw new Error(
      refused
        ? 'No microphone. Allow it next to the address, check that one is connected, and try again.'
        : 'Could not start listening. Check that the Groundplan server is running.',
    )
  }

  const meetingId = await meeting().catch((e) => {
    quiet()
    throw e
  })

  const server = `${location.protocol.replace('http', 'ws')}//${location.host}`
  const socket = new WebSocket(`${server}/api/meetings/${meetingId}/listen`)
  const sentences: Record<string, Sentence> = {}
  let problem: string | undefined
  let ready = false
  let stopped = false
  samples.port.onmessage = ({ data }) => ready && socket.readyState === WebSocket.OPEN && socket.send(data)
  socket.onopen = () => socket.send(JSON.stringify({ everyone_agreed: true }))
  socket.onmessage = ({ data }) => {
    const heard: Heard = JSON.parse(data)
    if ('ready' in heard) ready = true
    else if ('error' in heard) problem = heard.error
    else {
      const { who: speaker, text } = (sentences[heard.id] ??= { who: who(), text: '' })
      if (heard.missed) onMissed()
      if (heard.said !== undefined) return onSaid({ who: speaker, text: heard.said })
      sentences[heard.id] = { who: speaker, text: text + heard.more }
      if (!stopped) onWords(sentences[heard.id])
    }
  }
  socket.onclose = ({ code }) => {
    quiet()
    onEnd(problem ?? (code === 1000 ? undefined : 'Groundplan stopped listening. Check that its server is running.'))
  }
  return () => {
    stopped = true
    onWords(null)
    quiet()
    if (socket.readyState === WebSocket.OPEN) socket.send('stop')
    else socket.close()
  }
}
