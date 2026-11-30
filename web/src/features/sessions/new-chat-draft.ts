export const NEW_CHAT_DRAFT_KEY = 'codeturn.new-chat-draft.v1'

export type NewChatDraft = {
  prompt: string
  repositoryPath: string | null
}

const EMPTY_DRAFT: NewChatDraft = {
  prompt: '',
  repositoryPath: null,
}

export function readNewChatDraft(): NewChatDraft {
  const stored = window.localStorage.getItem(NEW_CHAT_DRAFT_KEY)
  if (!stored) return EMPTY_DRAFT
  try {
    const value = JSON.parse(stored) as {
      prompt?: unknown
      repositoryPath?: unknown
    }
    return {
      prompt: typeof value.prompt === 'string' ? value.prompt.slice(0, 200_000) : '',
      repositoryPath:
        typeof value.repositoryPath === 'string' && value.repositoryPath.trim()
          ? value.repositoryPath.slice(0, 1024)
          : null,
    }
  } catch {
    return EMPTY_DRAFT
  }
}

export function writeNewChatDraft(draft: NewChatDraft): void {
  window.localStorage.setItem(
    NEW_CHAT_DRAFT_KEY,
    JSON.stringify({
      prompt: draft.prompt.slice(0, 200_000),
      repositoryPath: draft.repositoryPath?.slice(0, 1024) ?? null,
    }),
  )
}

export function clearNewChatDraft(): void {
  window.localStorage.removeItem(NEW_CHAT_DRAFT_KEY)
}
