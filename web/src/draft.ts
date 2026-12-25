import { useState } from 'react'

const drafts = new Map<string, unknown>()

export function moveDraft(from: string, to: string) {
  if (drafts.has(from)) drafts.set(to, drafts.get(from))
  drafts.delete(from)
}

export function useDraft<T>(key: string, empty: T) {
  const [value, setValue] = useState((drafts.get(key) as T) ?? empty)
  const set = (next: T) => {
    if (next === empty) drafts.delete(key)
    else drafts.set(key, next)
    setValue(next)
  }
  return [value, set] as const
}
