import type { ChatMessage } from '../api'
import type { RunEvent } from '../sse'

/** Apply one SSE run event to the assistant message it belongs to. */
export function applyRunEvent(msg: ChatMessage, ev: RunEvent): ChatMessage {
  switch (ev.type) {
    case 'text_delta':
      return { ...msg, content: msg.content + ev.text }
    case 'tool_call_started':
      if (msg.tool_calls.some((t) => t.id === ev.id)) return msg
      return {
        ...msg,
        tool_calls: [
          ...msg.tool_calls,
          { id: ev.id, tool: ev.tool, repository: ev.repository, input: ev.input, status: 'running', is_error: false, result_preview: null },
        ],
      }
    case 'tool_call_finished':
      return {
        ...msg,
        tool_calls: msg.tool_calls.map((t) =>
          t.id === ev.id ? { ...t, status: ev.status, is_error: ev.is_error, result_preview: ev.preview } : t,
        ),
      }
    case 'run_completed':
      return { ...msg, status: 'complete', ...finishTools(msg, false) }
    case 'run_failed':
      return { ...msg, status: 'failed', error_code: ev.code, error_message: ev.message, ...finishTools(msg, true) }
    case 'run_stopped':
      return { ...msg, status: 'stopped', error_code: ev.reason, error_message: ev.message, ...finishTools(msg, true) }
    default:
      return msg
  }
}

function finishTools(msg: ChatMessage, failed: boolean): Pick<ChatMessage, 'tool_calls'> {
  return {
    tool_calls: msg.tool_calls.map((t) =>
      t.status === 'running'
        ? { ...t, status: failed ? 'failed' : 'done', is_error: failed, result_preview: t.result_preview ?? (failed ? 'The answer ended before this call returned.' : null) }
        : t,
    ),
  }
}
