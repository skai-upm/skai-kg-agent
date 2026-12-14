import { act, render } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'
import type { User } from '../api'
import { AppRoutes } from '../App'
import { AuthProvider } from '../auth'
import { setEventSourceFactory, type RunEvent } from '../sse'

export type Call = { method: string; path: string; body: unknown }
type Reply = { status?: number; body?: unknown }
type Route = Reply | ((call: Call) => Reply)

/** Stub fetch with "METHOD /path" routes (the query string is ignored unless the key includes it). */
export function mockApi(routes: Record<string, Route>) {
  const calls: Call[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string, init: RequestInit = {}) => {
      const method = (init.method ?? 'GET').toUpperCase()
      const body = init.body ? JSON.parse(String(init.body)) : undefined
      const call = { method, path: input, body }
      calls.push(call)
      const route = routes[`${method} ${input}`] ?? routes[`${method} ${input.split('?')[0]}`]
      if (!route) return new Response(JSON.stringify({ detail: { code: 'not_found', message: 'not mocked' } }), { status: 404 })
      const reply = typeof route === 'function' ? route(call) : route
      const status = reply.status ?? 200
      return new Response(status === 204 ? null : JSON.stringify(reply.body ?? {}), {
        status,
        headers: { 'Content-Type': 'application/json' },
      })
    }),
  )
  return calls
}

export const err = (status: number, code: string, message: string, extra: Record<string, unknown> = {}): Reply => ({
  status,
  body: { detail: { code, message, ...extra } },
})

export function makeUser(over: Partial<User> = {}): User {
  return {
    id: 'u1',
    email: 'ana@example.org',
    display_name: 'Ana',
    role: 'user',
    is_active: true,
    must_change_password: false,
    created_at: '2026-12-01T09:00:00Z',
    last_login_at: null,
    ...over,
  }
}

export const me = (u: User | null) =>
  u ? { body: { user: u, csrf_token: 'csrf-1' } } : err(401, 'not_authenticated', 'Please sign in.')

export function renderApp(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>,
  )
}

/** A fake EventSource: tests push recorded run events into it. */
export class FakeEventSource {
  static instances: FakeEventSource[] = []
  url: string
  closed = false
  onerror: ((e: Event) => void) | null = null
  private listeners: Record<string, ((e: MessageEvent) => void)[]> = {}

  constructor(url: string) {
    this.url = url
    FakeEventSource.instances.push(this)
  }

  addEventListener(type: string, fn: (e: MessageEvent) => void) {
    ;(this.listeners[type] ??= []).push(fn)
  }

  close() {
    this.closed = true
  }

  emit(ev: Partial<RunEvent> & { type: RunEvent['type'] }, seq = 0) {
    act(() => {
      for (const fn of this.listeners[ev.type] ?? []) fn(new MessageEvent(ev.type, { data: JSON.stringify({ seq, ...ev }) }))
    })
  }

  replay(events: (Partial<RunEvent> & { type: RunEvent['type'] })[]) {
    events.forEach((e, i) => this.emit(e, i + 1))
  }
}

export function installFakeEventSource() {
  FakeEventSource.instances = []
  setEventSourceFactory((url) => new FakeEventSource(url))
  return () => FakeEventSource.instances[FakeEventSource.instances.length - 1]
}
