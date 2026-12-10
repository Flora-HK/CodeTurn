import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from '@tanstack/react-router'
import {
  ArrowUp,
  ArrowUpRight,
  FolderGit2,
  LoaderCircle,
  X,
} from 'lucide-react'
import { type FormEvent, useEffect, useState } from 'react'

import {
  listSessions,
  pickRepository,
  startSession,
} from '../../api/client'
import { formatDateTime, formatRelativeTime } from '../../lib/format'
import {
  clearNewChatDraft,
  readNewChatDraft,
  writeNewChatDraft,
} from './new-chat-draft'
import { fallbackSessionTitle } from './session-title'

const TEST_COMMAND = ['python', '-m', 'pytest', '-q']

const EXAMPLE_PROMPTS = [
  '检查仓库结构，并告诉我有哪些模块',
  '找出失败测试的原因，并给出修复方案',
  '审查最近的变更，列出风险点',
]

export function SessionsPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const initialDraft = readNewChatDraft()
  const [prompt, setPrompt] = useState(initialDraft.prompt)
  const [repositoryPath, setRepositoryPath] = useState<string | null>(
    initialDraft.repositoryPath,
  )
  const recentQuery = useQuery({
    queryKey: ['sessions'],
    queryFn: listSessions,
  })
  const pickerMutation = useMutation({
    mutationFn: pickRepository,
    onSuccess: (result) => {
      if (!result.cancelled) {
        setRepositoryPath(result.repository_path)
      }
    },
  })
  const startMutation = useMutation({
    mutationFn: startSession,
    onSuccess: async (result) => {
      clearNewChatDraft()
      await queryClient.invalidateQueries({ queryKey: ['sessions'] })
      await navigate({
        to: '/sessions/$sessionId',
        params: { sessionId: result.session.id },
        replace: true,
      })
    },
  })

  useEffect(() => {
    writeNewChatDraft({ prompt, repositoryPath })
  }, [prompt, repositoryPath])

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const content = prompt.trim()
    if (!content || startMutation.isPending) return
    startMutation.mutate({
      title: fallbackSessionTitle(content),
      ...(repositoryPath ? { repository_path: repositoryPath } : {}),
      test_command: TEST_COMMAND,
      initial_message: content,
    })
  }

  const recentSessions =
    recentQuery.data
      ?.filter((session) => session.status === 'ACTIVE')
      .sort((left, right) => right.updated_at.localeCompare(left.updated_at))
      .slice(0, 4) ?? []

  return (
    <div className="surface-glow h-full overflow-y-auto">
      <div className="mx-auto flex min-h-full w-full max-w-4xl flex-col px-4 py-6 sm:px-6">
        <header className="text-center">
          <p className="text-xs font-medium tracking-[0.08em] text-ink-muted">
            CodeTurn 工作区
          </p>
          <h1 className="mt-2 text-2xl font-semibold tracking-[-0.02em]">
            新聊天
          </h1>
        </header>

        <div className="flex flex-1 items-center justify-center py-8">
          <div className="w-full max-w-3xl">
            <form onSubmit={submit}>
              <label htmlFor="new-chat-prompt" className="sr-only">
                首条消息
              </label>
              <div className="composer-box rounded-2xl border border-line bg-panel p-3">
                <textarea
                  id="new-chat-prompt"
                  value={prompt}
                  onChange={(event) => setPrompt(event.target.value)}
                  onKeyDown={(event) => {
                    if (
                      event.key === 'Enter' &&
                      !event.shiftKey &&
                      !event.nativeEvent.isComposing
                    ) {
                      event.preventDefault()
                      event.currentTarget.form?.requestSubmit()
                    }
                  }}
                  className="min-h-28 w-full resize-none bg-transparent px-2 py-2 text-sm leading-6 text-ink outline-none placeholder:text-ink-muted sm:min-h-32"
                  placeholder="描述你想完成的工作…"
                  maxLength={200_000}
                  autoFocus
                />

                <div className="flex flex-wrap items-center gap-2 border-t border-line pt-3">
                  {repositoryPath ? (
                    <div className="flex min-h-ctl min-w-0 flex-1 items-center gap-2 rounded-lg bg-panel-muted px-3 text-xs">
                      <FolderGit2
                        className="size-4 shrink-0 text-accent-ui"
                        aria-hidden="true"
                      />
                      <span className="min-w-0 flex-1 truncate font-mono text-ink">
                        {repositoryPath}
                      </span>
                      <button
                        type="button"
                        className="icon-button -mr-2"
                        aria-label="清除仓库选择"
                        onClick={() => setRepositoryPath(null)}
                      >
                        <X className="size-4" aria-hidden="true" />
                      </button>
                    </div>
                  ) : (
                    <span className="inline-flex min-h-ctl flex-1 items-center text-xs text-ink-muted">
                      默认工作区
                    </span>
                  )}

                  <button
                    type="button"
                    className="ui-button-secondary ui-button-small"
                    onClick={() => pickerMutation.mutate()}
                    disabled={pickerMutation.isPending}
                  >
                    {pickerMutation.isPending ? (
                      <LoaderCircle
                        className="size-4 animate-spin"
                        aria-hidden="true"
                      />
                    ) : (
                      <FolderGit2 className="size-4" aria-hidden="true" />
                    )}
                    {pickerMutation.isPending
                      ? '正在选择'
                      : repositoryPath
                        ? '更换仓库'
                        : '选择仓库'}
                  </button>

                  <button
                    type="submit"
                    className="ui-button ui-button-small ml-auto"
                    disabled={startMutation.isPending || !prompt.trim()}
                    aria-label="开始会话"
                  >
                    {startMutation.isPending ? (
                      <LoaderCircle
                        className="size-4 animate-spin"
                        aria-hidden="true"
                      />
                    ) : (
                      <ArrowUp className="size-4" aria-hidden="true" />
                    )}
                    {startMutation.isPending ? '正在创建' : '开始会话'}
                  </button>
                </div>
              </div>

              <p className="mt-2 px-1 text-xs text-ink-muted">
                Enter 发送，Shift + Enter 换行。未发送内容会保存在此浏览器。
              </p>

              <div className="mt-4 flex flex-wrap gap-2" aria-label="示例任务">
                {EXAMPLE_PROMPTS.map((example) => (
                  <button
                    key={example}
                    type="button"
                    className="min-h-ctl rounded-full border border-line bg-panel px-3 text-xs text-ink-muted transition-colors hover:border-accent-ui-line hover:text-ink"
                    onClick={() => setPrompt(example)}
                  >
                    {example}
                  </button>
                ))}
              </div>

              {pickerMutation.isError ? (
                <p className="mt-3 text-sm text-danger-ui" role="alert">
                  {pickerMutation.error.message}
                </p>
              ) : null}
              {startMutation.isError ? (
                <p className="mt-3 text-sm text-danger-ui" role="alert">
                  {startMutation.error.message}
                </p>
              ) : null}
            </form>
          </div>
        </div>

        {recentSessions.length > 0 ? (
          <section className="mx-auto w-full max-w-3xl" aria-labelledby="recent-title">
            <h2 id="recent-title" className="text-xs font-semibold text-ink-muted">
              最近会话
            </h2>
            <ul className="mt-2 grid gap-2 sm:grid-cols-2">
              {recentSessions.map((session) => (
                <li key={session.id}>
                  <Link
                    to="/sessions/$sessionId"
                    params={{ sessionId: session.id }}
                    className="flex min-h-14 items-center justify-between gap-3 rounded-lg bg-panel px-4 py-3 transition-colors hover:bg-panel-muted"
                  >
                    <span className="min-w-0">
                      <span className="block truncate text-sm font-medium">
                        {session.title}
                      </span>
                      <span className="mt-0.5 block truncate text-xs text-ink-muted">
                        {session.mode === 'CHAT'
                          ? '历史会话'
                          : session.repository_ref ?? '默认工作区'}{' '}
                        ·{' '}
                        <time
                          dateTime={session.updated_at}
                          title={formatDateTime(session.updated_at)}
                        >
                          {formatRelativeTime(session.updated_at)}
                        </time>
                      </span>
                    </span>
                    <ArrowUpRight
                      className="size-4 shrink-0 text-ink-muted"
                      aria-hidden="true"
                    />
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        ) : null}
      </div>
    </div>
  )
}
