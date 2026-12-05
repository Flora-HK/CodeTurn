import type {
  ArtifactResponse,
  EventResponse,
  ObservabilityMetricsResponse,
  PickRepositoryResponse,
  SendMessageResponse,
  SessionDetailResponse,
  SessionMode,
  SessionResponse,
  StartSessionResponse,
  TraceResponse,
} from './types'

const API_PREFIX = '/api/v1'
const TOKEN_KEY = 'codeturn.operator-token'

export class ApiError extends Error {
  status: number
  code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

export function getOperatorToken(): string {
  return window.sessionStorage.getItem(TOKEN_KEY) ?? ''
}

export function setOperatorToken(token: string): void {
  const normalized = token.trim()
  if (normalized) {
    window.sessionStorage.setItem(TOKEN_KEY, normalized)
  } else {
    window.sessionStorage.removeItem(TOKEN_KEY)
  }
}

export function operatorHeaders(): HeadersInit {
  const token = getOperatorToken()
  return token ? { Authorization: `Bearer ${token}` } : {}
}

function idempotencyKey(): string {
  return crypto.randomUUID()
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  headers.set('Accept', 'application/json')
  if (init.body) headers.set('Content-Type', 'application/json')
  headers.set('Idempotency-Key', headers.get('Idempotency-Key') ?? idempotencyKey())
  for (const [name, value] of Object.entries(operatorHeaders())) {
    headers.set(name, value)
  }
  const response = await fetch(`${API_PREFIX}${path}`, { ...init, headers })
  if (!response.ok) {
    let code = `HTTP_${response.status}`
    let message = response.statusText || '请求失败'
    try {
      const body = (await response.json()) as {
        error?: { code?: string; message?: string }
      }
      code = body.error?.code ?? code
      message = body.error?.message ?? message
    } catch {
      // Keep the stable HTTP fallback when the server has no JSON envelope.
    }
    throw new ApiError(response.status, code, message)
  }
  return (await response.json()) as T
}

export function listSessions(): Promise<SessionResponse[]> {
  return request<SessionResponse[]>('/sessions')
}

export function getSession(sessionId: string): Promise<SessionDetailResponse> {
  return request<SessionDetailResponse>(`/sessions/${sessionId}`)
}

export function createSession(input: {
  mode: SessionMode
  title: string
  repository_path?: string
  base_commit?: string
  test_command?: string[]
  allowed_paths?: string[]
}): Promise<SessionResponse> {
  return request<SessionResponse>('/sessions', {
    method: 'POST',
    body: JSON.stringify(input),
  })
}

export function startSession(input: {
  title: string
  repository_path?: string
  test_command?: string[]
  initial_message: string
}): Promise<StartSessionResponse> {
  return request<StartSessionResponse>('/sessions/start', {
    method: 'POST',
    body: JSON.stringify(input),
  })
}

export function pickRepository(): Promise<PickRepositoryResponse> {
  return request<PickRepositoryResponse>('/workspaces/pick-repository', {
    method: 'POST',
  })
}

export function getObservabilityMetrics(): Promise<ObservabilityMetricsResponse> {
  return request<ObservabilityMetricsResponse>('/observability/metrics')
}

export function getTrace(traceId: string): Promise<TraceResponse> {
  return request<TraceResponse>(`/observability/traces/${traceId}`)
}

export function renameSession(
  sessionId: string,
  input: { title: string; expected_session_version: number },
): Promise<SessionResponse> {
  return request<SessionResponse>(`/sessions/${sessionId}`, {
    method: 'PATCH',
    body: JSON.stringify(input),
  })
}

export function sendSessionMessage(
  sessionId: string,
  input: { content: string; expected_session_version: number },
): Promise<SendMessageResponse> {
  return request<SendMessageResponse>(`/sessions/${sessionId}/messages`, {
    method: 'POST',
    body: JSON.stringify(input),
  })
}

export function decideSessionApproval(
  sessionId: string,
  approvalId: string,
  input: {
    decision: 'APPROVE' | 'DENY'
    expected_turn_version: number
    reason: string
  },
): Promise<{
  id: string
  status: string
}> {
  return request(`/sessions/${sessionId}/approvals/${approvalId}`, {
    method: 'POST',
    body: JSON.stringify(input),
  })
}

export function cancelSessionTurn(
  sessionId: string,
  turnId: string,
  input: { expected_turn_version: number; reason: string },
): Promise<{ id: string; status: string }> {
  return request(`/sessions/${sessionId}/turns/${turnId}/cancel`, {
    method: 'POST',
    body: JSON.stringify(input),
  })
}

export function listSessionEvents(
  sessionId: string,
  afterSequence = 0,
  limit = 500,
): Promise<EventResponse[]> {
  return request<EventResponse[]>(
    `/sessions/${sessionId}/events?after_sequence=${afterSequence}&limit=${limit}`,
  )
}

export function setSessionArchived(
  sessionId: string,
  archived: boolean,
  expectedSessionVersion: number,
): Promise<SessionResponse> {
  return request<SessionResponse>(
    `/sessions/${sessionId}/${archived ? 'archive' : 'unarchive'}`,
    {
      method: 'POST',
      body: JSON.stringify({ expected_session_version: expectedSessionVersion }),
    },
  )
}

export function listSessionArtifacts(
  sessionId: string,
): Promise<ArtifactResponse[]> {
  return request<ArtifactResponse[]>(`/sessions/${sessionId}/artifacts`)
}

export async function readArtifactText(
  sessionId: string,
  artifactId: string,
): Promise<string> {
  const headers = new Headers(operatorHeaders())
  const response = await fetch(
    `${API_PREFIX}/sessions/${sessionId}/artifacts/${artifactId}`,
    { headers },
  )
  if (!response.ok) {
    throw new ApiError(response.status, `HTTP_${response.status}`, '证据读取失败')
  }
  return response.text()
}
