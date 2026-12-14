// SSE client for /api/runs/{id}/events. EventSource reconnects by itself and sends Last-Event-ID,
// which the backend uses to resume the run's buffered event stream.

export type RunEvent =
  | { type: 'run_started'; seq: number; run_id: string; message_id: string }
  | { type: 'text_delta'; seq: number; text: string }
  | {
      type: 'tool_call_started'
      seq: number
      id: string
      tool: string
      repository: string | null
      input: Record<string, unknown>
    }
  | { type: 'tool_call_finished'; seq: number; id: string; status: 'done' | 'failed'; is_error: boolean; preview: unknown }
  | { type: 'run_completed'; seq: number }
  | { type: 'run_failed'; seq: number; code: string; message: string }
  | { type: 'run_stopped'; seq: number; reason: string; message: string }

export const EVENT_TYPES = [
  'run_started',
  'text_delta',
  'tool_call_started',
  'tool_call_finished',
  'run_completed',
  'run_failed',
  'run_stopped',
] as const

const TERMINAL = new Set(['run_completed', 'run_failed', 'run_stopped'])

type EventSourceLike = {
  addEventListener: (type: string, fn: (e: MessageEvent) => void) => void
  close: () => void
  onerror: ((e: Event) => void) | null
}

export type EventSourceFactory = (url: string) => EventSourceLike

let factory: EventSourceFactory = (url) => new EventSource(url, { withCredentials: true })

/** Tests replace the transport with a fake that replays recorded events. */
export function setEventSourceFactory(f: EventSourceFactory) {
  factory = f
}

export function streamRun(runId: string, onEvent: (e: RunEvent) => void): () => void {
  const es = factory(`/api/runs/${encodeURIComponent(runId)}/events`)
  let closed = false
  const close = () => {
    if (!closed) {
      closed = true
      es.close()
    }
  }
  for (const type of EVENT_TYPES) {
    es.addEventListener(type, (e: MessageEvent) => {
      if (closed) return
      let ev: RunEvent
      try {
        ev = JSON.parse(e.data)
      } catch {
        return
      }
      onEvent(ev)
      if (TERMINAL.has(ev.type)) close()
    })
  }
  return close
}
