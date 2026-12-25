export type View = 'engineer' | 'customer'
export type Kind = 'person' | 'app' | 'service' | 'ai' | 'data' | 'ext' | 'guard' | 'quality'
export type Trust = 'outside' | 'other_company' | 'ours'
export type Point = { x: number; y: number }

export type Area = { id: string; label: string; column: number; trust: Trust }
export type Part = {
  id: string
  label: string
  tech: string
  kind: Kind
  area: string
  why: string
  where: string
  options: string[]
  fill: string
  mine: boolean
  added: boolean
  built_from?: string[]
}
export type Arrow = { source: string; target: string; label: string }
export type Drawing = { areas: Area[]; parts: Part[]; arrows: Arrow[]; positions: Record<string, Point> }

export type Fact = { text: string; quote: string }
export type Note = { title: string; text: string }
export type Row = Note & { parts: string[] }
export type Attack = { attack: string; how: string; stop: string; test: string; parts: string[] }
export type Design = Drawing & {
  facts: Fact[]
  flow: { parts: string[]; text: string }[]
  memory: Row[]
  evals: Row[]
  tracing: Row[]
  breaks: Row[]
  security: Attack[]
  left_out: Note[]
  questions: { ask: string; why: string }[]
  changed: string
}
export type Customer = Drawing & {
  promise: string
  screen: {
    device: 'phone' | 'screen'
    title: string
    blocks: { kind: 'me' | 'it' | 'info' | 'picture' | 'buttons'; text: string }[]
  }
  features: (Note & { first_version: boolean })[]
  result: { what: string; today: string; goal: string }[]
  plan: { when: string; what: string; see: string }[]
  money: Note[]
  safe: Note[]
  need: Note[]
}
export type Change = {
  title: string
  why: string
  remove: string[]
  parts: Part[]
  unlink: { source: string; target: string }[]
  arrows: Arrow[]
}
export type Ask = {
  id: string
  question: string
  serious: number[]
  checked: boolean
  answer: { answer: string; clash: { quote: string; text: string }[]; changes: Change[] }
}
export type Meeting = {
  id: string
  title: string
  version: number
  earlier: Fact[]
  turns: { who: 'customer' | 'engineer'; text: string }[]
  drawn_turns: number
  heard: Fact[]
  heard_turns: number
  due: boolean
  log: { changed: string; since: number; until: number }[]
  design: Design | null
  customer: Customer | null
  customer_old: boolean
  research: (Row & { url: string })[] | null
  asks: Ask[]
  accepted: string[]
  risks: string[]
  check: string | null
  check_old: boolean
  open_holes: number[]
  todo: Note[]
  warnings: string[]
  can_undo: View[]
  changed: View[]
  touched: string[]
  running: Job[]
  spent_usd: number
}
export type Job = 'design' | 'research' | 'customer' | 'ask' | 'heard' | 'review'
export type Health = {
  person: string | null
  accounts: boolean
  here: boolean
  key: boolean
  langfuse: boolean
  model: string
  spent_today_usd: number
  daily_limit_usd: number
}
export type Listed = { id: string; title: string; created_at: string }
export type Call = {
  at: string
  job: string
  model: string
  input_tokens: number
  cached_tokens: number
  output_tokens: number
  searches: number
  usd: number
  ms: number
  error: string | null
}

export type Edit =
  | { op: 'set_part'; view: View; id: string; label?: string; tech?: string; where?: string; why?: string; kind?: Kind; area?: string }
  | { op: 'add_part' | 'tidy'; view: View }
  | { op: 'remove_part'; view: View; id: string }
  | { op: 'add_arrow'; view: View; source: string; target: string; label: string }
  | { op: 'remove_arrow'; view: View; source: string; target: string }
  | { op: 'move'; view: View; id: string; positions: Record<string, Point>; area?: string }
  | { op: 'accept'; ask: string; changes: number[] }
  | { op: 'accept_risk'; ask: string; change: number }
  | { op: 'forget'; quote: string }
  | { op: 'undo' | 'reset'; view: View }

async function send<T>(method: string, path: string, body?: unknown): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api/${path}`, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new Error('Could not reach the Groundplan server. Check that it is running.')
  }
  if (response.status === 204) return undefined as T
  const data = await response.json().catch(() => null)
  if (response.ok && data) return data
  throw new Error(data?.detail ?? `The Groundplan server answered with error ${response.status}. Its window shows why.`)
}

export const api = {
  health: () => send<Health>('GET', 'health'),
  signIn: (name: string, password: string) => send<void>('POST', 'sign-in', { name, password }),
  firstAccount: (name: string, password: string) => send<void>('POST', 'first-account', { name, password }),
  signOut: () => send<void>('POST', 'sign-out'),
  list: () => send<Listed[]>('GET', 'meetings'),
  create: () => send<Meeting>('POST', 'meetings'),
  next: (id: string) => send<Meeting>('POST', `meetings/${id}/next`),
  get: (id: string) => send<Meeting>('GET', `meetings/${id}`),
  remove: (id: string) => send<void>('DELETE', `meetings/${id}`),
  say: (id: string, who: string, text: string) => send<Meeting>('POST', `meetings/${id}/turns`, { who, text }),
  heard: (id: string) => send<Meeting>('POST', `meetings/${id}/heard`),
  draw: (id: string) => send<Meeting>('POST', `meetings/${id}/draw`),
  research: (id: string) => send<Meeting>('POST', `meetings/${id}/research`),
  customer: (id: string) => send<Meeting>('POST', `meetings/${id}/customer`),
  ask: (id: string, question: string) => send<Meeting>('POST', `meetings/${id}/asks`, { question }),
  review: (id: string) => send<Meeting>('POST', `meetings/${id}/review`),
  edit: (id: string, edit: Edit) => send<Meeting>('POST', `meetings/${id}/edits`, edit),
  calls: (id: string) => send<Call[]>('GET', `meetings/${id}/calls`),
}
