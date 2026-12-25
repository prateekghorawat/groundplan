import type { Drawing, Point, Trust } from './api.ts'

export type Box = { x: number; y: number; w: number; h: number }
export type AreaBox = Box & { id: string; label: string; trust: Trust }
export type Layout = { boxes: Record<string, Box>; areas: AreaBox[]; width: number; height: number }

export const GRID = 10
const PAD = 20
const TITLE = 40
const GAP = 40
const COLUMN_GAP = 110
const COLUMNS = 4

const snap = (n: number) => Math.round(n / GRID) * GRID
const snapUp = (n: number) => Math.ceil(n / GRID) * GRID

export const overlaps = (a: Box, b: Box, room = 0) =>
  a.x < b.x + b.w + room && b.x < a.x + a.w + room && a.y < b.y + b.h + room && b.y < a.y + a.h + room

export const isFree = (box: Box, others: Box[]) =>
  box.x >= PAD * 2 && box.y >= PAD + TITLE && !others.some((other) => overlaps(box, other, PAD))

export function layout(drawing: Drawing, heights: Record<string, number>, width: number, lastMoved?: string): Layout {
  const boxes = inColumns(drawing, heights, width)
  if (Object.keys(drawing.positions).length) settle(drawing, boxes, lastMoved)

  const areas = drawing.areas
    .filter((area) => drawing.parts.some((part) => part.area === area.id))
    .map((area) => {
      const inside = drawing.parts.filter((part) => part.area === area.id).map((part) => boxes[part.id])
      const outside = drawing.parts.filter((part) => part.area !== area.id).map((part) => boxes[part.id])
      return { id: area.id, label: area.label, trust: area.trust, ...frame(inside, outside) }
    })
  const all = [...Object.values(boxes), ...areas]
  return {
    boxes,
    areas,
    width: Math.max(0, ...all.map((b) => b.x + b.w)) + PAD,
    height: Math.max(0, ...all.map((b) => b.y + b.h)) + PAD,
  }
}

function inColumns(drawing: Drawing, heights: Record<string, number>, width: number) {
  const boxes: Record<string, Box> = {}
  const columns = Array.from({ length: COLUMNS }, (_, column) =>
    drawing.areas
      .filter((area) => area.column === column)
      .map((area) => drawing.parts.filter((part) => part.area === area.id))
      .filter((parts) => parts.length),
  ).filter((areas) => areas.length)

  const bottoms = columns.map((areas, i) => {
    let y = PAD
    for (const parts of areas) {
      y += TITLE
      for (const part of parts) {
        const h = snapUp(heights[part.id])
        boxes[part.id] = { x: PAD * 2 + i * (width + PAD * 2 + COLUMN_GAP), y, w: width, h }
        y += h + GAP
      }
      y += GAP - PAD
    }
    return y - GAP
  })
  const tallest = Math.max(...bottoms)
  columns.forEach((areas, i) => {
    const down = Math.floor((tallest - bottoms[i]) / 2 / GRID) * GRID
    for (const part of areas.flat()) boxes[part.id].y += down
  })
  return boxes
}

function settle(drawing: Drawing, boxes: Record<string, Box>, lastMoved?: string) {
  const saved = drawing.positions
  const order = [
    ...drawing.parts.filter((p) => saved[p.id] && p.id !== lastMoved),
    ...drawing.parts.filter((p) => saved[p.id] && p.id === lastMoved),
    ...drawing.parts.filter((p) => !saved[p.id]),
  ]
  const done: { area: string; box: Box }[] = []
  for (const part of order) {
    const box = boxes[part.id]
    const lowest = done
      .filter((d) => d.area === part.area)
      .map((d) => d.box)
      .reduce<Box | null>((low, b) => (!low || b.y + b.h > low.y + low.h ? b : low), null)
    if (saved[part.id]) {
      box.x = Math.max(PAD * 2, snap(saved[part.id].x))
      box.y = Math.max(PAD + TITLE, snap(saved[part.id].y))
    } else if (lowest) {
      box.x = lowest.x
      box.y = lowest.y + lowest.h + GAP
      pushDown(box, lowest.y + lowest.h, done.map((d) => d.box))
    }
    Object.assign(box, nearestFree(box, done.map((d) => d.box)))
    done.push({ area: part.area, box })
  }
}

function pushDown(box: Box, from: number, others: Box[]) {
  const pushing = [box]
  for (const other of [...others].sort((a, b) => a.y - b.y)) {
    const sameColumn = pushing.some((p) => other.x < p.x + p.w + PAD && p.x < other.x + other.w + PAD)
    if (other.y >= from && sameColumn) pushing.push(other)
  }
  for (const other of pushing.slice(1)) other.y += box.h + GAP
}

function nearestFree(box: Box, others: Box[]): Point {
  if (isFree(box, others)) return box
  for (let r = GRID; r < 3000; r += GRID) {
    for (let k = 0; k <= r; k += GRID) {
      for (const [dx, dy] of [[k, r], [-k, r], [k, -r], [-k, -r], [r, k], [r, -k], [-r, k], [-r, -k]]) {
        const at = { x: box.x + dx, y: box.y + dy }
        if (isFree({ ...box, ...at }, others)) return at
      }
    }
  }
  return box
}

function frame(inside: Box[], outside: Box[]): Box {
  let around = inside
  for (;;) {
    const x = Math.min(...around.map((b) => b.x)) - PAD
    const y = Math.min(...around.map((b) => b.y)) - TITLE
    const box = {
      x,
      y,
      w: Math.max(...around.map((b) => b.x + b.w)) + PAD - x,
      h: Math.max(...around.map((b) => b.y + b.h)) + PAD - y,
    }
    if (around.length < 2 || !outside.some((b) => overlaps(b, box))) return box
    const middle = (key: 'x' | 'y') => around.map((b) => b[key]).sort((a, b) => a - b)[around.length >> 1]
    const [mx, my] = [middle('x'), middle('y')]
    const distance = (b: Box) => Math.abs(b.x - mx) + Math.abs(b.y - my)
    const farthest = around.reduce((far, b) => (distance(b) > distance(far) ? b : far))
    around = around.filter((b) => b !== farthest)
  }
}
