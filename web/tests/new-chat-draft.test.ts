import { beforeEach, describe, expect, it } from 'vitest'

import {
  clearNewChatDraft,
  NEW_CHAT_DRAFT_KEY,
  readNewChatDraft,
  writeNewChatDraft,
} from '../src/features/sessions/new-chat-draft'

describe('new chat draft', () => {
  beforeEach(() => localStorage.clear())

  it('restores prompt and repository from the single draft', () => {
    writeNewChatDraft({
      prompt: '修复登录',
      repositoryPath: 'company/app',
    })

    expect(readNewChatDraft()).toEqual({
      prompt: '修复登录',
      repositoryPath: 'company/app',
    })

    clearNewChatDraft()
    expect(readNewChatDraft()).toEqual({
      prompt: '',
      repositoryPath: null,
    })
  })

  it('falls back to an empty draft when stored JSON is invalid', () => {
    localStorage.setItem(NEW_CHAT_DRAFT_KEY, '{invalid')

    expect(readNewChatDraft()).toEqual({
      prompt: '',
      repositoryPath: null,
    })
  })
})
