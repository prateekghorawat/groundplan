import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { Drawing } from './api.ts'
import { layout, overlaps } from './layout.ts'
import { route } from './route.ts'

let seed = 7
const random = (n: number) => {
  seed = (seed * 48271) % 2147483647
  return seed % n
}

function drawing(size: number): Drawing {
  const areas = Array.from({ length: 5 }, (_, i) => ({
    id: `a${i}`,
    label: `Area number ${i}`,
    column: i % 4,
    trust: 'ours' as const,
  }))
  const parts = Array.from({ length: size }, (_, i) => ({
    id: `p${i}`, label: '', tech: '', kind: 'data' as const, area: `a${random(5)}`, why: '', where: '',
    options: [], fill: '', mine: false, added: false,
  }))
  const pairs = new Set(parts.slice(1).map((p, i) => `p${random(i + 1)}>${p.id}`))
  for (let i = 0; i < 6; i++) pairs.add(`p${random(size)}>p${random(size)}`)
  const arrows = [...pairs]
    .map((pair) => pair.split('>'))
    .filter(([a, b]) => a !== b)
    .map(([source, target]) => ({ source, target, label: 'a label' }))
  return { areas, parts, arrows, positions: {} }
}

function check(d: Drawing, heights: Record<string, number>, width: number, last?: string) {
  const l = layout(d, heights, width, last)
  const boxes = Object.entries(l.boxes)
  boxes.forEach(([a, box], i) =>
    boxes.slice(i + 1).forEach(([b, other]) => assert(!overlaps(box, other), `${a} overlaps ${b}`)),
  )
  const routes = route(l, d.arrows)
  assert.equal(routes.length, d.arrows.length, 'an arrow is missing')
  for (const r of routes)
    for (let i = 1; i < r.points.length; i++) {
      const [p, q] = [r.points[i - 1], r.points[i]]
      const line = { x: Math.min(p.x, q.x), y: Math.min(p.y, q.y), w: Math.abs(p.x - q.x), h: Math.abs(p.y - q.y) }
      for (const [id, box] of boxes)
        if (id !== r.source && id !== r.target) assert(!overlaps(line, box), `${r.source}>${r.target} crosses ${id}`)
    }
  return l
}

for (const width of [190, 230])
  test(`blocks of ${width} px, from 2 to 20 parts, dragged anywhere`, () => {
    for (const size of [2, 8, 14, 20]) {
      const d = drawing(size)
      const heights = Object.fromEntries(d.parts.map((p) => [p.id, 58 + random(60)]))
      let l = check(d, heights, width)
      for (let i = 0; i < 12; i++) {
        d.positions = Object.fromEntries(Object.entries(l.boxes).map(([id, b]) => [id, { x: b.x, y: b.y }]))
        const id = `p${random(size)}`
        d.positions[id] = { x: random(1400) - 100, y: random(900) - 100 }
        if (i % 4 === 3) delete d.positions[`p${random(size)}`]
        l = check(d, heights, width, id)
      }
    }
  })

test('moving one block leaves the others where they are', () => {
  const d = drawing(12)
  const heights = Object.fromEntries(d.parts.map((p) => [p.id, 60]))
  const before = layout(d, heights, 190)
  d.positions = Object.fromEntries(Object.entries(before.boxes).map(([id, b]) => [id, { x: b.x, y: b.y }]))
  d.positions.p3 = { x: 100, y: before.height + 200 }
  const after = layout(d, heights, 190, 'p3')
  for (const id of Object.keys(before.boxes))
    if (id !== 'p3') assert.deepEqual(after.boxes[id], before.boxes[id])
})
