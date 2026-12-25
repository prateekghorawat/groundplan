import type { Kind, Trust } from './api'

export const KINDS: Record<Kind, { name: string; icon: string }> = {
  person: { name: 'People', icon: 'M15.6 8a3.6 3.6 0 1 1-7.2 0 3.6 3.6 0 0 1 7.2 0M5 20c.6-4 3.4-6 7-6s6.4 2 7 6' },
  app: { name: 'Screens', icon: 'M3 5h18v13H3zM3 9h18M9 21h6' },
  service: { name: 'Code', icon: 'M8.5 7.5 4 12l4.5 4.5M15.5 7.5 20 12l-4.5 4.5' },
  ai: { name: 'AI models', icon: 'M8.2 7a2.2 2.2 0 1 1-4.4 0 2.2 2.2 0 0 1 4.4 0M20.2 7a2.2 2.2 0 1 1-4.4 0 2.2 2.2 0 0 1 4.4 0M14.2 17.5a2.2 2.2 0 1 1-4.4 0 2.2 2.2 0 0 1 4.4 0M8.2 7h7.6M7.2 9l3.7 6.5M16.8 9l-3.7 6.5' },
  data: { name: 'Stored data', icon: 'M19 6c0 1.5-3.1 2.7-7 2.7S5 7.5 5 6s3.1-2.7 7-2.7S19 4.5 19 6M5 6v12c0 1.5 3.1 2.7 7 2.7s7-1.2 7-2.7V6M5 12c0 1.5 3.1 2.7 7 2.7s7-1.2 7-2.7' },
  ext: { name: 'Outside systems', icon: 'M10 5H5v14h14v-5M13.5 4.5h6v6M19 5l-8 8' },
  guard: { name: 'Checks', icon: 'M12 3.5 5 6v5.5c0 4.5 3 7.5 7 9 4-1.5 7-4.5 7-9V6zM9 11.8l2.2 2.2 4-4.2' },
  quality: { name: 'Quality', icon: 'M4 4v16h16M8 16l3.5-5 3 2.5L20 7' },
}

export const TRUST: Record<Trust, string> = {
  outside: "You don't control it",
  other_company: 'Another company',
  ours: 'Yours',
}

export const KindIcon = ({ kind }: { kind: Kind }) => (
  <i className={`k-${kind}`}>
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d={KINDS[kind].icon} />
    </svg>
  </i>
)
