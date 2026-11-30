export type SessionMode = 'CHAT' | 'PROJECT'
export type SessionStatus = 'ACTIVE' | 'ARCHIVED'
export type TurnStatus =
  | 'QUEUED'
  | 'RUNNING'
  | 'WAITING_APPROVAL'
  | 'COMPLETED'
  | 'FAILED'
  | 'CANCELLED'

export type Budget = {
  max_steps: number
  max_tool_calls: number
  max_input_tokens: number
  max_output_tokens: number
  max_cost_usd: string
  max_wall_time_seconds: number
  no_progress_limit: number
}

export type BudgetUsage = {
  steps_completed: number
  tool_calls_completed: number
  input_tokens: number
  output_tokens: number
  cost_usd: string
  elapsed_seconds: number
}

export type SessionResponse = {
  id: string
  mode: SessionMode
  title: string
  repository_ref: string | null
  base_commit: string | null
  workspace_state: string | null
  status: SessionStatus
  active_turn_id: string | null
  session_context_artifact_id: string | null
  last_event_sequence: number
  version: number
  created_at: string
  updated_at: string
}

export type TurnResponse = {
  id: string
  session_id: string
  user_message_id: string
  status: TurnStatus
  base_commit: string | null
  result_commit: string | null
  current_step: number
  tool_call_count: number
  last_event_sequence: number
  budget: Budget
  budget_usage: BudgetUsage
  pending_approval: {
    approval_id: string
    tool_call_id: string
    tool_name: string
    arguments_digest: string
    arguments_preview: Record<string, unknown>
    reason: string
    requested_at: string
  } | null
  outcome: Record<string, unknown> | null
  failure_code: string | null
  version: number
  created_at: string
  updated_at: string
  completed_at: string | null
}

export type MessageResponse = {
  message_id: string
  session_id: string
  turn_id: string
  role: 'USER' | 'ASSISTANT'
  content: string
  event_sequence: number
  created_at: string
}

export type SessionDetailResponse = SessionResponse & {
  latest_turn: TurnResponse | null
  messages: MessageResponse[]
}

export type SendMessageResponse = {
  session: SessionResponse
  turn: TurnResponse
}

export type StartSessionResponse = SendMessageResponse

export type PickRepositoryResponse = {
  repository_path: string | null
  cancelled: boolean
}

export type EventResponse = {
  event_id: string
  session_id: string
  turn_id: string | null
  step_id: string | null
  sequence: number
  type: string
  schema_version: string
  created_at: string
  payload: Record<string, unknown>
  causation_id: string | null
  correlation_id: string | null
}

export type ArtifactResponse = {
  artifact_id: string
  session_id: string
  turn_id: string | null
  kind: 'TOOL_OUTPUT' | 'TEST_LOG' | 'PATCH' | 'DIFF' | 'SUMMARY' | 'MODEL_OUTPUT'
  media_type: string
  size_bytes: number
  sha256: string
  created_at: string
}

export const ACTIVE_TURN_STATUSES: ReadonlySet<TurnStatus> = new Set([
  'QUEUED',
  'RUNNING',
  'WAITING_APPROVAL',
])
