import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from '@tanstack/react-router'
import {
  ArrowUpRight,
  FolderGit2,
  MessageSquarePlus,
  Terminal,
} from 'lucide-react'
import { type FormEvent, useState } from 'react'

import { createSession, listSessions } from '../../api/client'
import type { SessionMode } from '../../api/types'
import { formatDateTime } from '../../lib/format'

const TEST_COMMAND = ['python', '-m', 'pytest', '-q']

export function SessionsPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [title, setTitle] = useState('')
  const [mode, setMode] = useState<SessionMode>('CHAT')
  const [repositoryPath, setRepositoryPath] = useState('')
  const recentQuery = useQuery({
    queryKey: ['sessions'],
    queryFn: listSessions,
  })
  const mutation = useMutation({
    mutationFn: createSession,
    onSuccess: async (session) => {
      await queryClient.invalidateQueries({ queryKey: ['sessions'] })
      await navigate({
        to: '/sessions/$sessionId',
        params: { sessionId: session.id },
      })
    },
  })

  const formDisabled =
    mutation.isPending ||
    !title.trim() ||
    (mode === 'PROJECT' && !repositoryPath.trim())

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const normalized = title.trim()
    if (!normalized) return
    mutation.mutate({
      mode,
      title: normalized,
      ...(mode === 'PROJECT'
        ? {
            repository_path: repositoryPath.trim(),
            test_command: TEST_COMMAND,
          }
        : {}),
    })
  }

  const recentSessions =
    recentQuery.data
      ?.filter((session) => session.status === 'ACTIVE')
      .sort((left, right) => right.updated_at.localeCompare(left.updated_at))
      .slice(0, 3) ?? []

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto w-full max-w-3xl px-4 py-8 sm:px-6 sm:py-12">
        <header className="mb-8">
          <p className="text-sm text-ink-muted">CodeTurn 会话工作台</p>
          <h1 className="mt-2 text-2xl font-semibold tracking-[-0.02em]">
            新建任务
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-ink-muted">
            描述要完成的工作，或绑定仓库后在隔离工作区内持续执行。
          </p>
        </header>

        <form
          onSubmit={submit}
          className="rounded-xl border border-line bg-panel p-5 sm:p-6"
        >
          <fieldset>
            <legend className="text-sm font-medium">会话类型</legend>
            <div className="mt-2 inline-grid grid-cols-2 rounded-lg bg-panel-muted p-1">
              <button
                type="button"
                className="segmented-button"
                aria-pressed={mode === 'CHAT'}
                onClick={() => setMode('CHAT')}
              >
                <MessageSquarePlus className="size-4" aria-hidden="true" />
                普通
              </button>
              <button
                type="button"
                className="segmented-button"
                aria-pressed={mode === 'PROJECT'}
                onClick={() => setMode('PROJECT')}
              >
                <FolderGit2 className="size-4" aria-hidden="true" />
                仓库
              </button>
            </div>
          </fieldset>

          <div className="mt-6 space-y-5">
            <label className="block text-sm font-medium">
              任务标题
              <input
                className="ui-input mt-2"
                value={title}
                maxLength={200}
                onChange={(event) => setTitle(event.target.value)}
                placeholder="例如：梳理当前仓库的登录流程"
                autoFocus
              />
            </label>

            {mode === 'PROJECT' ? (
              <div className="space-y-3 rounded-lg bg-panel-muted p-4">
                <label className="block text-sm font-medium">
                  仓库相对路径
                  <input
                    className="ui-input mt-2"
                    value={repositoryPath}
                    onChange={(event) => setRepositoryPath(event.target.value)}
                    placeholder="例如：projects/repairpilot"
                  />
                </label>
                <p className="flex items-start gap-2 text-xs leading-5 text-ink-muted">
                  <Terminal
                    className="mt-0.5 size-3.5 shrink-0"
                    aria-hidden="true"
                  />
                  测试命令：<span className="font-mono">python -m pytest -q</span>
                </p>
              </div>
            ) : null}

            <button
              type="submit"
              className="ui-button w-full sm:w-auto"
              disabled={formDisabled}
            >
              <MessageSquarePlus className="size-4" aria-hidden="true" />
              {mutation.isPending ? '正在创建任务' : '创建会话'}
            </button>

            {mutation.isError ? (
              <p className="text-sm text-danger-ui" role="alert">
                {mutation.error.message}
              </p>
            ) : null}
          </div>
        </form>

        {recentSessions.length > 0 ? (
          <section className="mt-8" aria-labelledby="recent-sessions-title">
            <h2 id="recent-sessions-title" className="text-sm font-semibold">
              最近会话
            </h2>
            <ul className="mt-3 space-y-2">
              {recentSessions.map((session) => (
                <li key={session.id}>
                  <Link
                    to="/sessions/$sessionId"
                    params={{ sessionId: session.id }}
                    className="flex min-h-14 items-center justify-between gap-4 rounded-lg bg-panel px-4 py-3 transition-colors hover:bg-panel-muted"
                  >
                    <span className="min-w-0">
                      <span className="block truncate text-sm font-medium">
                        {session.title}
                      </span>
                      <span className="mt-0.5 block text-xs text-ink-muted">
                        {session.mode === 'CHAT'
                          ? '普通会话'
                          : session.repository_ref}{' '}
                        · {formatDateTime(session.updated_at)}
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
