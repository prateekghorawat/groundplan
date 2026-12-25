import { useState } from 'react'
import type { Drawing, Kind } from './api'
import { Canvas, type Lit } from './Canvas'

const step = (id: string, area: string, kind: Kind, label: string, tech: string) => ({
  id, area, kind, label, tech, why: '', where: '', options: [], fill: '', mine: false, added: false,
})

const HOW: Drawing = {
  areas: [
    { id: 'meet', label: 'In the meeting', column: 0, trust: 'ours' },
    { id: 'draw', label: 'Groundplan', column: 1, trust: 'ours' },
    { id: 'after', label: 'After it', column: 2, trust: 'ours' },
  ],
  parts: [
    step('talk', 'meet', 'person', 'You talk', 'You write down what they say'),
    step('ask', 'meet', 'quality', 'You ask better', 'The next question is on the screen'),
    step('ai', 'draw', 'ai', 'It designs', 'A drawing for this project only'),
    step('safe', 'draw', 'guard', 'It looks for holes', 'Who could break in, and what stops them'),
    step('you', 'after', 'app', 'You correct it', 'Drag, change, add your real setup'),
    step('file', 'after', 'data', 'You build it', 'One file with everything decided'),
  ],
  arrows: [
    { source: 'talk', target: 'ai', label: 'their words' },
    { source: 'ai', target: 'safe', label: '' },
    { source: 'safe', target: 'ask', label: 'what is missing' },
    { source: 'ask', target: 'talk', label: '' },
    { source: 'ai', target: 'you', label: 'the drawing' },
    { source: 'you', target: 'file', label: '' },
  ],
  positions: {},
}
const NOTHING: Lit = { parts: [], arrow: () => false, dim: false }

export function Welcome({ dim }: { dim: boolean }) {
  const [drawing, setDrawing] = useState(HOW)
  return (
    <div className={`welcome ${dim ? 'dim' : ''}`}>
    <Canvas
      drawing={drawing}
      view="engineer"
      lit={NOTHING}
      borders={false}
      whole
      selected={null}
      onSelect={() => {}}
      onMove={(id, positions, area) =>
        setDrawing((d) => ({ ...d, positions, parts: d.parts.map((p) => (p.id === id && area ? { ...p, area } : p)) }))
      }
    />
    </div>
  )
}
