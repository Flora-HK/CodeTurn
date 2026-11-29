import type {
  ArtifactResponse,
  EventResponse,
  RunListResponse,
  RunResponse,
  RunStatus,
} from './types'

const API_PREFIX = '/api/v1'
const TOKEN_KEY = 'repairpilot.operator-token'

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

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  headers.set('Accept', 'application/json')
  for (const [name, value] of Object.entries(operatorHeaders())) {
    headers.set(name, value)
  }

  const response = await fetch(`${API_PREFIX}${path}`, {
    ...init,
    headers,
  })
  if (!response.ok) {
    let code = `HTTP_${response.status}`
    let message = response.statusText || 'Request failed'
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

export function listRuns(
  status: RunStatus | null,
  cursor: string | null,
  limit = 20,
): Promise<RunListResponse> {
  const params = new URLSearchParams({ limit: String(limit) })
  if (status) params.set('status', status)
  if (cursor) params.set('cursor', cursor)
  return request<RunListResponse>(`/agent/runs?${params.toString()}`)
}

export function getRun(runId: string): Promise<RunResponse> {
  return request<RunResponse>(`/agent/runs/${runId}`)
}

export function listRunEvents(runId: string, afterSequence = 0): Promise<EventResponse[]> {
  return request<EventResponse[]>(
    `/agent/runs/${runId}/events?after_sequence=${afterSequence}&limit=500`,
  )
}

export function listRunArtifacts(runId: string): Promise<ArtifactResponse[]> {
  return request<ArtifactResponse[]>(`/agent/runs/${runId}/artifacts`)
}

export async function fetchArtifactBlob(
  runId: string,
  artifactId: string,
): Promise<Blob> {
  const headers = new Headers(operatorHeaders())
  const response = await fetch(
    `${API_PREFIX}/agent/runs/${runId}/artifacts/${artifactId}`,
    { headers },
  )
  if (!response.ok) {
    throw new ApiError(response.status, `HTTP_${response.status}`, 'Artifact download failed')
  }
  return response.blob()
}
