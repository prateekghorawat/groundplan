import {
  type Node,
  type NodeProps,
  ReactFlow,
  ReactFlowProvider,
  ViewportPortal,
  useNodesState,
  useReactFlow,
} from '@xyflow/react'
import { type KeyboardEvent, type ReactNode, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { Drawing, Part, Point, View } from './api'
import { KindIcon } from './kinds'
import { GRID, type Layout, isFree, layout } from './layout'
import { LINE, placeLabels, type Route, route, toPath } from './route'

export type Lit = { parts: string[]; arrow: (source: string, target: string) => boolean; dim: boolean }
type Props = {
  drawing: Drawing
  view: View
  lit: Lit
  borders: boolean
  selected: string | null
  onSelect: (id: string | null) => void
  onMove: (id: string, positions: Record<string, Point>, area?: string) => void
  legend?: ReactNode
  whole?: boolean
}
type PartNode = Node<{ part: Part; lit: boolean; onKey: (event: KeyboardEvent, id: string) => void }, 'part'>

export const STACKED = matchMedia('(max-width: 900px)')
const READABLE = 0.85
const WIDTH: Record<View, number> = { engineer: 200, customer: 230 }

const PartBody = ({ part }: { part: Part }) => (
  <>
    <KindIcon kind={part.kind} />
    <b>{part.label}</b>
    <small>{part.tech}</small>
    {part.where && <em>{part.where}</em>}
    {part.mine && <u title="Set by you" />}
  </>
)

const PartBlock = ({ data, selected }: NodeProps<PartNode>) => (
  <button
    className={`part ${data.lit ? 'lit' : ''} ${selected ? 'picked' : ''}`}
    data-part={data.part.id}
    aria-label={`${data.part.label}, ${data.part.tech}${data.part.mine ? ', set by you' : ''}`}
    onKeyDown={(event) => data.onKey(event, data.part.id)}
  >
    <PartBody part={data.part} />
  </button>
)
const nodeTypes = { part: PartBlock }

function useHeights(parts: Part[], width: number) {
  const [heights, setHeights] = useState<Record<string, number>>({})
  const ref = useRef<HTMLDivElement>(null)
  const [fonts, setFonts] = useState(false)
  useEffect(() => {
    const mono = document.fonts.load("14px 'Atkinson Hyperlegible Mono'")
    Promise.all([document.fonts.ready, mono]).then(() => setFonts(true))
  }, [])
  useLayoutEffect(() => {
    const measured = [...ref.current!.children].map((e, i) => [parts[i].id, (e as HTMLElement).offsetHeight])
    setHeights(Object.fromEntries(measured))
  }, [parts, width, fonts])
  const ruler = (
    <div className="ruler" ref={ref} aria-hidden="true" style={{ width }}>
      {parts.map((part) => (
        <div className="part" key={part.id}>
          <PartBody part={part} />
        </div>
      ))}
    </div>
  )
  return { ruler, heights: parts.every((p) => heights[p.id]) ? heights : null }
}

function Wires({ layout, routes, lit }: { layout: Layout; routes: Route[]; lit: Lit }) {
  const isLit = (r: Route) => lit.arrow(r.source, r.target)
  const labels = useMemo(() => {
    const on = routes.filter((r) => lit.arrow(r.source, r.target)).map((r) => ({ ...r }))
    if (on.length) placeLabels(layout, on)
    return (on.length ? on : routes).filter((r) => r.roomy)
  }, [layout, routes, lit])
  return (
    <svg className={`wires ${lit.dim ? 'dim' : ''}`} aria-hidden="true">
      {routes.map((r) => {
        const [before, end] = r.points.slice(-2)
        const angle = (Math.atan2(end.y - before.y, end.x - before.x) * 180) / Math.PI
        return (
          <g key={`${r.source}>${r.target}`} className={isLit(r) ? 'lit' : ''} data-arrow={`${r.source}>${r.target}`}>
            <path className="line" d={toPath(r.points)} />
            <path className="tip" d="M0 0L-11 5.5V-5.5Z" transform={`translate(${end.x} ${end.y}) rotate(${angle})`} />
          </g>
        )
      })}
      {labels.map((r) => (
            <text key={`${r.source}>${r.target}`} className={isLit(r) ? 'lit' : ''} y={r.labelAt.y}>
              {r.lines.map((line, i) => (
                <tspan key={i} x={r.labelAt.x} y={r.labelAt.y + 5 + (i - (r.lines.length - 1) / 2) * LINE}>
                  {line}
                </tspan>
              ))}
            </text>
      ))}
    </svg>
  )
}

function Board({ drawing, view, lit, borders, selected, onSelect, onMove, legend, whole }: Props) {
  const width = WIDTH[view]
  const flow = useReactFlow()
  const frame = useRef<HTMLDivElement>(null)
  const { ruler, heights } = useHeights(drawing.parts, width)
  const placed = useMemo(() => (heights ? layout(drawing, heights, width) : null), [drawing, heights, width])
  const settled = useMemo(() => (placed ? route(placed, drawing.arrows) : []), [placed, drawing.arrows])
  const [drag, setDrag] = useState<{ id: string; at: Point } | null>(null)
  const [nodes, setNodes, onNodesChange] = useNodesState<PartNode>([])

  const areaAt = useCallback(
    (l: Layout, id: string, at: Point) => {
      const box = l.boxes[id]
      if (!box) return
      const [x, y] = [at.x + box.w / 2, at.y + box.h / 2]
      const inside = l.areas.filter((a) => x > a.x && x < a.x + a.w && y > a.y && y < a.y + a.h).map((a) => a.id)
      const now = drawing.parts.find((p) => p.id === id)!.area
      return inside.includes(now) ? undefined : inside[0]
    },
    [drawing.parts],
  )

  const drop = useCallback(
    (id: string, at: Point) => {
      if (!placed?.boxes[id] || !heights) return
      const area = areaAt(placed, id, at)
      const positions: Record<string, Point> = Object.fromEntries(
        Object.entries(placed.boxes).map(([i, b]) => [i, { x: b.x, y: b.y }]),
      )
      positions[id] = at
      const parts = drawing.parts.map((p) => (p.id === id && area ? { ...p, area } : p))
      const next = layout({ ...drawing, parts, positions }, heights, width, id)
      onMove(id, Object.fromEntries(Object.entries(next.boxes).map(([i, b]) => [i, { x: b.x, y: b.y }])), area)
    },
    [areaAt, drawing, heights, onMove, placed, width],
  )

  const onKey = useCallback(
    (event: KeyboardEvent, id: string) => {
      const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key]
      if (!step || !placed) return
      event.preventDefault()
      if (event.repeat) return
      const { [id]: box, ...others } = placed.boxes
      for (let n = 2; n < 160; n++) {
        const at = { x: box.x + step[0] * n * GRID, y: box.y + step[1] * n * GRID }
        if (isFree({ ...box, ...at }, Object.values(others))) return drop(id, at)
      }
    },
    [drop, placed],
  )

  useEffect(() => {
    if (!placed) return
    setNodes((old) => {
      const held = old.find((node) => node.dragging)
      return drawing.parts.map((part) => ({
        id: part.id,
        type: 'part',
        position: held?.id === part.id ? held.position : { x: placed.boxes[part.id].x, y: placed.boxes[part.id].y },
        dragging: held?.id === part.id,
        width,
        height: placed.boxes[part.id].h,
        selected: part.id === selected,
        className: `${lit.dim && !lit.parts.includes(part.id) ? 'faded' : ''}`,
        data: { part, lit: lit.parts.includes(part.id), onKey },
      }))
    })
  }, [drawing.parts, lit, onKey, placed, selected, setNodes, width])

  const fit = useCallback(
    (smallest: number) => {
      const box = frame.current?.getBoundingClientRect()
      if (!placed || !box?.width) return
      const all = Math.min((box.width - 16) / placed.width, (box.height - 16) / placed.height)
      const zoom = Math.max(smallest, Math.min(1.15, all))
      const [first] = Object.values(placed.boxes).sort((a, b) => a.x - b.x || a.y - b.y)
      flow.setViewport({
        zoom,
        x: Math.max(8, (box.width - placed.width * zoom) / 2),
        y: Math.min(
          Math.max(8, (box.height - placed.height * zoom) / 2),
          box.height - 16 - (first ? first.y + first.h : 0) * zoom,
        ),
      })
    },
    [flow, placed],
  )
  const opening = whole ? 0.4 : READABLE
  const fitted = useRef(false)
  useEffect(() => {
    if (!placed || fitted.current) return
    fitted.current = true
    fit(opening)
  }, [fit, opening, placed])
  useEffect(() => {
    let last = frame.current!.clientWidth
    const watch = new ResizeObserver(([entry]) => {
      if (Math.abs(entry.contentRect.width - last) > 40) {
        last = entry.contentRect.width
        fit(opening)
      }
    })
    watch.observe(frame.current!)
    return () => watch.disconnect()
  }, [fit, opening])

  const now = useRef(placed)
  now.current = placed
  useEffect(() => {
    const boxes = lit.parts.flatMap((id) => now.current?.boxes[id] ?? [])
    const view = frame.current!.getBoundingClientRect()
    if (!boxes.length || !view.width) return
    const old = flow.getViewport()
    const x0 = Math.min(...boxes.map((b) => b.x)) - 20
    const y0 = Math.min(...boxes.map((b) => b.y)) - 20
    const x1 = Math.max(...boxes.map((b) => b.x + b.w)) + 20
    const y1 = Math.max(...boxes.map((b) => b.y + b.h)) + 20
    const zoom = Math.min(old.zoom, Math.max(0.5, Math.min(view.width / (x1 - x0), view.height / (y1 - y0))))
    const shift = (from: number, size: number, a: number, b: number) => {
      const at = size / 2 - ((size / 2 - from) / old.zoom) * zoom
      return Math.max(-a * zoom, Math.min(at, size - b * zoom))
    }
    const next = { x: shift(old.x, view.width, x0, x1), y: shift(old.y, view.height, y0, y1), zoom }
    if (next.x !== old.x || next.y !== old.y) flow.setViewport(next, { duration: 250 })
  }, [flow, lit.parts])

  const routes = useMemo(() => {
    if (!drag || !placed?.boxes[drag.id]) return settled
    const touches = (r: { source: string; target: string }) => r.source === drag.id || r.target === drag.id
    const box = { ...placed.boxes[drag.id], ...drag.at }
    const moved = {
      ...placed,
      boxes: { ...placed.boxes, [drag.id]: box },
      width: Math.max(placed.width, box.x + box.w + 20),
      height: Math.max(placed.height, box.y + box.h + 20),
    }
    return [...settled.filter((r) => !touches(r)), ...route(moved, drawing.arrows.filter(touches))]
  }, [drag, drawing.arrows, placed, settled])
  const over = drag && placed ? areaAt(placed, drag.id, drag.at) : undefined
  const onGrid = (p: Point) => ({
    x: Math.max(40, Math.round(p.x / GRID) * GRID),
    y: Math.max(60, Math.round(p.y / GRID) * GRID),
  })

  return (
    <>
    <div className={`canvas ${view} ${borders ? 'borders' : ''}`} ref={frame} data-testid="canvas">
      {ruler}
      <ReactFlow
        nodes={nodes}
        edges={[]}
        nodeTypes={nodeTypes}
        onNodesChange={onNodesChange}
        onNodeClick={(_, node) => onSelect(node.id)}
        onPaneClick={() => onSelect(null)}
        onNodeDrag={(_, node) => {
          const at = onGrid(node.position)
          setDrag((old) => (old?.id === node.id && old.at.x === at.x && old.at.y === at.y ? old : { id: node.id, at }))
        }}
        onNodeDragStop={(_, node) => {
          setDrag(null)
          drop(node.id, onGrid(node.position))
        }}
        nodeDragThreshold={4}
        zoomOnScroll={!STACKED.matches}
        preventScrolling={!STACKED.matches}
        snapToGrid
        snapGrid={[GRID, GRID]}
        minZoom={0.25}
        maxZoom={1.8}
        nodesConnectable={false}
        deleteKeyCode={null}
        selectionKeyCode={null}
        multiSelectionKeyCode={null}
        disableKeyboardA11y
        nodesFocusable={false}
        proOptions={{ hideAttribution: true }}
      >
        <ViewportPortal>
          {placed && (
            <div className="under-blocks">
              {placed.areas.map((area) => (
                <div
                  key={area.id}
                  className={`area t-${area.trust} ${over === area.id ? 'over' : ''}`}
                  style={{ transform: `translate(${area.x}px, ${area.y}px)`, width: area.w, height: area.h }}
                >
                  <span>{area.label}</span>
                </div>
              ))}
              <Wires layout={placed} routes={routes} lit={lit} />
            </div>
          )}
        </ViewportPortal>
      </ReactFlow>
    </div>
      <div className="key">
        {legend}
        <a href="https://reactflow.dev" target="_blank" rel="noreferrer">
          React Flow
        </a>
        <span className="zoom">
          <button onClick={() => flow.zoomOut()} aria-label="Zoom out">
            −
          </button>
          <button onClick={() => flow.zoomIn()} aria-label="Zoom in">
            +
          </button>
          <button onClick={() => fit(0.25)}>Fit</button>
        </span>
      </div>
    </>
  )
}

export const Canvas = (props: Props) => (
  <ReactFlowProvider>
    <Board {...props} />
  </ReactFlowProvider>
)
