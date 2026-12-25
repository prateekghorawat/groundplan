import { type FormEvent, useEffect, useState } from 'react'
import { type Health, api } from './api'
import { App } from './App'

export function Door() {
  const [health, setHealth] = useState<Health | null>(null)
  const [problem, setProblem] = useState('')
  const [busy, setBusy] = useState(false)
  const first = !!health && !health.accounts
  const look = () => api.health().then(setHealth, (e: Error) => setProblem(e.message))
  useEffect(() => void look(), [])

  async function enter(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const [name, password, again] = ['name', 'password', 'again'].map((field) => String(form.get(field)))
    if (first && password !== again) return setProblem('These two passwords are not the same.')
    setBusy(true)
    setProblem('')
    await (first ? api.firstAccount : api.signIn)(name, password).then(look, (e: Error) => setProblem(e.message))
    setBusy(false)
  }

  if (health?.person) return <App />
  return (
    <main className="door">
      <h1>Groundplan</h1>
      {first && (
        <p>
          {health.here
            ? 'Make your account. It stays on this computer.'
            : `Nobody has an account yet. On the computer that runs Groundplan, open http://127.0.0.1:${location.port} and make yours. Then load this page again.`}
        </p>
      )}
      {health && (health.accounts || health.here) && (
        <form onSubmit={enter}>
          <label>
            Name
            <input name="name" autoComplete="username" autoCapitalize="none" autoFocus required maxLength={60} />
          </label>
          <label>
            Password
            <input
              name="password"
              type="password"
              autoComplete={first ? 'new-password' : 'current-password'}
              required
              minLength={first ? 10 : undefined}
              maxLength={200}
              placeholder={first ? '10 characters or more' : undefined}
            />
          </label>
          {first && (
            <label>
              The same password again
              <input name="again" type="password" autoComplete="new-password" required maxLength={200} />
            </label>
          )}
          <button className="btn main" disabled={busy}>
            {busy ? 'One moment...' : first ? 'Make my account' : 'Sign in'}
          </button>
        </form>
      )}
      {problem && (
        <p className="problem" role="alert">
          {problem}
        </p>
      )}
    </main>
  )
}
