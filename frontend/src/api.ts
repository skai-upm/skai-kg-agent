// Same-origin JSON API client. The session is an HttpOnly cookie; state-changing requests echo the
// readable kgp_csrf cookie in X-CSRF-Token (double submit).

export class ApiError extends Error {
  status: number
  code: string
  detail: Record<string, unknown>

  constructor(status: number, code: string, message: string, detail: Record<string, unknown> = {}) {
    super(message)
    this.status = status
    this.code = code
    this.detail = detail
  }
}

let unauthorizedHandler: (() => void) | null = null

/** Called on any 401 (session expired or revoked); the auth context redirects to sign-in. */
export function onUnauthorized(handler: (() => void) | null) {
  unauthorizedHandler = handler
}

export function csrfToken(): string {
  const m = document.cookie.match(/(?:^|;\s*)kgp_csrf=([^;]+)/)
  return m ? decodeURIComponent(m[1]) : ''
}

type Options = { method?: string; body?: unknown; signal?: AbortSignal }

export async function api<T = unknown>(path: string, opts: Options = {}): Promise<T> {
  const method = opts.method ?? (opts.body === undefined ? 'GET' : 'POST')
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (opts.body !== undefined) headers['Content-Type'] = 'application/json'
  if (method !== 'GET') headers['X-CSRF-Token'] = csrfToken()
  let res: Response
  try {
    res = await fetch(path, {
      method,
      headers,
      credentials: 'same-origin',
      body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
      signal: opts.signal,
    })
  } catch {
    throw new ApiError(0, 'network_error', 'The server could not be reached. Check your connection.')
  }
  if (res.status === 204) return undefined as T
  const data = await res.json().catch(() => null)
  if (!res.ok) {
    const detail = (data && typeof data === 'object' && 'detail' in data ? data.detail : null) as
      | Record<string, unknown>
      | unknown[]
      | string
      | null
    let code = `http_${res.status}`
    let message = 'Something went wrong. Please try again.'
    let extra: Record<string, unknown> = {}
    if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
      code = String(detail.code ?? code)
      message = String(detail.message ?? message)
      extra = detail
    } else if (Array.isArray(detail)) {
      code = 'invalid'
      message = 'Some fields are invalid.'
    }
    if (res.status === 401 && path !== '/api/auth/login' && unauthorizedHandler) unauthorizedHandler()
    throw new ApiError(res.status, code, message, extra)
  }
  return data as T
}

// ---- shared types ----

export type User = {
  id: string
  email: string
  display_name: string
  role: 'user' | 'admin'
  is_active: boolean
  must_change_password: boolean
  created_at: string
  last_login_at: string | null
}

export type Session = { user: User; csrf_token: string }

export type Status = {
  can_chat: boolean
  code: string | null
  message: string | null
  repositories_available: number
  admin?: {
    license_status: 'not_connected' | 'connected' | 'needs_attention'
    license_reason: string | null
    kg_status: string
    kg_reason: string | null
    kg_write_accepted?: boolean
    kg_writable_repositories?: string[]
  }
}

export type Repo = { id: string; display_name: string; description: string }

export type ToolCall = {
  id: string
  tool: string
  repository: string | null
  input: Record<string, unknown>
  status: 'running' | 'done' | 'failed'
  is_error: boolean
  result_preview: unknown
}

export type ChatMessage = {
  id: string
  role: 'user' | 'assistant'
  content: string
  status: 'complete' | 'running' | 'stopped' | 'failed'
  error_code: string | null
  error_message: string | null
  run_id: string | null
  created_at: string | null
  tool_calls: ToolCall[]
}

export type Conversation = {
  id: string
  title: string
  created_at: string
  updated_at: string
  active_run_id: string | null
}

export type ConversationDetail = Conversation & { messages: ChatMessage[] }
