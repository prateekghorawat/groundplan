import type { Arrow, Point } from './api.ts'
import { GRID, type Box, type Layout } from './layout.ts'

export type Route = Arrow & { points: Point[]; lines: string[]; labelAt: Point; roomy: boolean }

export const LINE = 17
const LETTER = 7.6

const BEND = 7
const SHARED = 14
const CROSSING = 3
const OVER_TITLE = 40
const DX = [1, 0, -1, 0]
const DY = [0, 1, 0, -1]

type Cells = { x0: number; y0: number; x1: number; y1: number }
const cells = (b: Box): Cells => ({
  x0: b.x / GRID,
  y0: b.y / GRID,
  x1: (b.x + b.w) / GRID,
  y1: (b.y + b.h) / GRID,
})
const offCentre = (at: number, from: number, to: number) => Math.abs(at - (from + to) / 2) * 0.25

export function route(layout: Layout, arrows: Arrow[]): Route[] {
  const w = Math.ceil(layout.width / GRID) + 1
  const h = Math.ceil(layout.height / GRID) + 1
  const owner: string[] = Array(w * h).fill('')
  for (const [id, box] of Object.entries(layout.boxes)) {
    const c = cells(box)
    for (let y = c.y0; y <= c.y1; y++) for (let x = c.x0; x <= c.x1; x++) owner[y * w + x] = id
  }
  const title = new Uint8Array(w * h)
  for (const area of layout.areas) {
    const row = Math.floor(area.y / GRID)
    const end = Math.min(w, (area.x + area.label.length * 9) / GRID)
    for (let y = row; y <= row + 3; y++) for (let x = area.x / GRID; x < end; x++) title[y * w + x] = 1
  }
  const used = new Uint8Array(w * h * 2)

  const length = (arrow: Arrow) => {
    const [a, b] = [layout.boxes[arrow.source], layout.boxes[arrow.target]]
    return Math.abs(a.x - b.x) + Math.abs(a.y - b.y)
  }
  const routes: Route[] = []
  for (const arrow of [...arrows].sort((a, b) => length(a) - length(b))) {
    const points = search(arrow)
    if (points) routes.push({ ...arrow, points, lines: [], labelAt: points[0], roomy: false })
  }
  placeLabels(layout, routes)
  return routes

  function search(arrow: Arrow): Point[] | null {
    const from = cells(layout.boxes[arrow.source])
    const to = cells(layout.boxes[arrow.target])
    const cost = new Float64Array(w * h * 4).fill(Infinity)
    const previous = new Int32Array(w * h * 4).fill(-1)
    const open = new Heap()
    const guess = (x: number, y: number) =>
      Math.max(to.x0 - x, 0, x - to.x1) + Math.max(to.y0 - y, 0, y - to.y1)

    const start = (x: number, y: number, direction: number, price: number) => {
      const state = (y * w + x) * 4 + direction
      price += used[(y * w + x) * 2 + (direction & 1)] * 30
      if (price < cost[state]) {
        cost[state] = price
        open.push(price + guess(x, y), state)
      }
    }
    for (let y = from.y0 + 1; y < from.y1; y++) {
      start(from.x1, y, 0, offCentre(y, from.y0, from.y1))
      start(from.x0, y, 2, offCentre(y, from.y0, from.y1))
    }
    for (let x = from.x0 + 2; x < from.x1 - 1; x++) {
      start(x, from.y1, 1, offCentre(x, from.x0, from.x1))
      start(x, from.y0, 3, offCentre(x, from.x0, from.x1))
    }

    let end = -1
    while (open.size) {
      const [estimate, state] = open.pop()
      const direction = state & 3
      const cell = state >> 2
      const x = cell % w
      const y = Math.floor(cell / w)
      if (owner[cell] === arrow.target) {
        end = state
        break
      }
      if (estimate > cost[state] + guess(x, y) + 1e-6) continue
      for (let turn = 0; turn < 4; turn++) {
        if (turn === ((direction + 2) & 3)) continue
        if (owner[cell] === arrow.source && turn !== direction) continue
        const nx = x + DX[turn]
        const ny = y + DY[turn]
        if (nx < 0 || ny < 0 || nx >= w || ny >= h) continue
        const next = ny * w + nx
        const arrives = owner[next] === arrow.target
        if (owner[next] && !arrives) continue
        const vertical = turn & 1
        const shared = used[next * 2 + vertical]
        let price = cost[state] + 1 + (turn !== direction ? BEND : 0) + shared * SHARED
        price += used[next * 2 + 1 - vertical] * CROSSING + title[next] * OVER_TITLE
        if (arrives) {
          const onSide = vertical ? nx > to.x0 + 1 && nx < to.x1 - 1 : ny > to.y0 && ny < to.y1
          if (!onSide) continue
          price += (vertical ? offCentre(nx, to.x0, to.x1) : offCentre(ny, to.y0, to.y1)) + shared * 16
        }
        const nextState = next * 4 + turn
        if (price < cost[nextState]) {
          cost[nextState] = price
          previous[nextState] = state
          open.push(price + guess(nx, ny), nextState)
        }
      }
    }
    if (end < 0) return null

    const path: Point[] = []
    for (let state = end; state >= 0; state = previous[state]) {
      const cell = state >> 2
      path.unshift({ x: (cell % w) * GRID, y: Math.floor(cell / w) * GRID })
      used[cell * 2 + (state & 1)]++
    }
    return path.filter((p, i) => {
      const [before, after] = [path[i - 1], path[i + 1]]
      return !before || !after || !((before.x === p.x && p.x === after.x) || (before.y === p.y && p.y === after.y))
    })
  }
}

export function placeLabels(layout: Layout, routes: Route[]) {
  type Rect = [x0: number, y0: number, x1: number, y1: number]
  const hits = (a: Rect, b: Rect) => a[0] < b[2] && a[2] > b[0] && a[1] < b[3] && a[3] > b[1]
  const taken: Rect[] = [
    ...Object.values(layout.boxes).map((b): Rect => [b.x - 2, b.y - 2, b.x + b.w + 2, b.y + b.h + 2]),
    ...layout.areas.map((a): Rect => [a.x, a.y, a.x + 20 + a.label.length * 9, a.y + 30]),
  ]
  const lines = routes.flatMap((r) =>
    r.points.slice(1).map((b, i) => {
      const a = r.points[i]
      const rect: Rect = [Math.min(a.x, b.x) - 1, Math.min(a.y, b.y) - 1, Math.max(a.x, b.x) + 1, Math.max(a.y, b.y) + 1]
      return { route: r, rect }
    }),
  )
  for (const r of routes) {
    if (!r.label) continue
    let best = Infinity
    for (const text of wraps(r.label)) {
      const width = Math.max(...text.map((line) => line.length)) * LETTER + 8
      const height = text.length * LINE + 2
      for (let i = 1; i < r.points.length; i++) {
        const [a, b] = [r.points[i - 1], r.points[i]]
        const flat = a.y === b.y
        const long = Math.abs(a.x - b.x) + Math.abs(a.y - b.y)
        const spots = Math.max(2, Math.round(long / GRID))
        for (let step = 1; step < spots; step++) {
          const f = step / spots
          const at = { x: a.x + (b.x - a.x) * f, y: a.y + (b.y - a.y) * f }
          const rect: Rect = [at.x - width / 2, at.y - height / 2, at.x + width / 2, at.y + height / 2]
          const inTheWay = taken.filter((t) => hits(rect, t)).length + (rect[0] < 0 || rect[2] > layout.width ? 1 : 0)
          const crossed = lines.filter((l) => l.route !== r && hits(rect, l.rect)).length
          const tight = flat && long < width + 16 ? 30 : 0
          const price =
            inTheWay * 1000 + (flat ? 0 : 25) + text.length * 12 - Math.min(long, 160) * 0.4 +
            tight + crossed * 45 + Math.abs(f - 0.5) * 20
          if (price < best) {
            best = price
            Object.assign(r, { labelAt: at, lines: text, roomy: !inTheWay })
          }
        }
      }
    }
    if (r.roomy) {
      const width = Math.max(...r.lines.map((line) => line.length)) * LETTER + 8
      const height = r.lines.length * LINE + 2
      const { x, y } = r.labelAt
      taken.push([x - width / 2, y - height / 2, x + width / 2, y + height / 2])
    }
  }
}

function wraps(label: string): string[][] {
  const words = label.split(' ')
  const pairs = words.slice(1).map((_, i) => [words.slice(0, i + 1).join(' '), words.slice(i + 1).join(' ')])
  const longest = (pair: string[]) => Math.max(...pair.map((line) => line.length))
  return [[label], ...pairs.sort((a, b) => longest(a) - longest(b)).slice(0, 1)]
}

class Heap {
  private items: [number, number][] = []
  get size() {
    return this.items.length
  }
  push(price: number, state: number) {
    const items = this.items
    let i = items.push([price, state]) - 1
    while (i) {
      const parent = (i - 1) >> 1
      if (items[parent][0] <= price) break
      ;[items[parent], items[i]] = [items[i], items[parent]]
      i = parent
    }
  }
  pop() {
    const items = this.items
    const top = items[0]
    const last = items.pop()!
    if (items.length) {
      items[0] = last
      for (let i = 0; ; ) {
        let child = 2 * i + 1
        if (child >= items.length) break
        if (child + 1 < items.length && items[child + 1][0] < items[child][0]) child++
        if (items[child][0] >= items[i][0]) break
        ;[items[child], items[i]] = [items[i], items[child]]
        i = child
      }
    }
    return top
  }
}

export function toPath(points: Point[]) {
  const towards = (a: Point, b: Point, r: number) => {
    const long = Math.hypot(b.x - a.x, b.y - a.y) || 1
    return `${a.x + ((b.x - a.x) / long) * r} ${a.y + ((b.y - a.y) / long) * r}`
  }
  let d = `M${points[0].x} ${points[0].y}`
  for (let i = 1; i < points.length - 1; i++) {
    const [a, b, c] = [points[i - 1], points[i], points[i + 1]]
    const r = Math.min(8, Math.hypot(b.x - a.x, b.y - a.y) / 2, Math.hypot(c.x - b.x, c.y - b.y) / 2)
    d += `L${towards(b, a, r)}Q${b.x} ${b.y} ${towards(b, c, r)}`
  }
  const end = points[points.length - 1]
  return `${d}L${end.x} ${end.y}`
}
