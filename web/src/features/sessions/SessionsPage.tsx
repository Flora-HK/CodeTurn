import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from '@tanstack/react-router'
import {
  ArrowUpRight,
  FolderGit2,
  MessageSquarePlus,
  ShieldCheck,
  Workflow,
} from 'lucide-react'
import { type FormEvent, useState } from 'react'

import { createSession } from '../../api/client'
import type { SessionMode } from '../../api/types'
import { SessionIndex } from './SessionIndex'

export function SessionsPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [title, setTitle] = useState('')
  const [mode, setMode] = useState<SessionMode>('CHAT')
  const [repositoryPath, setRepositoryPath] = useState('')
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
            test_command: ['python', '-m', 'pytest', '-q'],
          }
        : {}),
    })
  }

  return (
    <div className="grid min-h-[calc(100vh-6.5rem)] gap-4 lg:grid-cols-[19rem_minmax(0,1fr)]">
      <SessionIndex />
      <section className="relative overflow-hidden border border-[#31414b]/80 bg-[#111920]/90">
        <div className="absolute inset-0 opacity-25 [background-image:linear-gradient(rgba(112,129,140,0.11)_1px,transparent_1px),linear-gradient(90deg,rgba(112,129,140,0.11)_1px,transparent_1px)] [background-size:42px_42px]" />
        <div className="relative flex min-h-full flex-col justify-between p-6 sm:p-10 lg:p-12">
          <div className="max-w-3xl">
            <p className="text-sm font-medium text-[#80cbc5]">从一段意图开始</p>
            <h1 className="mt-4 text-[clamp(2.3rem,6vw,5.4rem)] font-semibold leading-[0.94] tracking-[-0.055em] text-[#ece7db]">
              让每一轮执行
              <br />
              都有迹可循。
            </h1>
            <p className="mt-6 max-w-[48rem] text-base leading-7 text-[#9aa8b0]">
              CodeTurn 把对话、模型决策、工具调用和测试证据放在同一条 Session
              时间线上。Project Session 会复用隔离 Workspace，普通会话不创建仓库副本。
            </p>
          </div>

          <div className="mt-12 grid gap-4 xl:grid-cols-[minmax(0,1fr)_20rem]">
            <form onSubmit={submit} className="border border-[#3b4c57] bg-[#0c141a]/90 p-5 sm:p-6">
              <div className="flex items-center justify-between gap-4">
                <label
                  htmlFor="new-session-title"
                  className="text-sm font-medium text-[#dce3e5]"
                >
                  新建会话
                </label>
                <div className="flex border border-[#40515c] p-0.5" aria-label="会话类型">
                  <ModeButton
                    active={mode === 'CHAT'}
                    onClick={() => setMode('CHAT')}
                    icon={MessageSquarePlus}
                    label="普通"
                  />
                  <ModeButton
                    active={mode === 'PROJECT'}
                    onClick={() => setMode('PROJECT')}
                    icon={FolderGit2}
                    label="仓库"
                  />
                </div>
              </div>
              <p className="mt-1 text-xs leading-5 text-[#788892]">
                {mode === 'CHAT'
                  ? '用于技术问答、方案讨论和文档草拟，不创建仓库副本。'
                  : '绑定允许根目录内的 Git 仓库，创建持久隔离 Workspace。'}
              </p>
              <div className="mt-5 space-y-3">
                {mode === 'PROJECT' ? (
                  <label className="block text-xs text-[#aab7bf]">
                    仓库相对路径
                    <input
                      className="console-input mt-1.5"
                      value={repositoryPath}
                      onChange={(event) => setRepositoryPath(event.target.value)}
                      placeholder="例如：company/service"
                    />
                  </label>
                ) : null}
                <input
                  id="new-session-title"
                  className="console-input flex-1"
                  value={title}
                  maxLength={200}
                  onChange={(event) => setTitle(event.target.value)}
                  placeholder="例如：梳理 FastAPI 服务边界"
                  autoFocus
                />
                <button
                  type="submit"
                  className="console-button"
                  disabled={
                    mutation.isPending ||
                    !title.trim() ||
                    (mode === 'PROJECT' && !repositoryPath.trim())
                  }
                >
                  <MessageSquarePlus className="size-4" aria-hidden="true" />
                  {mutation.isPending ? '正在创建' : '创建会话'}
                </button>
              </div>
              {mutation.isError ? (
                <p className="mt-3 text-sm text-[#f09a89]" role="alert">
                  {mutation.error.message}
                </p>
              ) : null}
            </form>

            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-1">
              <Feature
                icon={Workflow}
                title="Turn 是执行单位"
                detail="排队、运行、审批和终态都可恢复。"
              />
              <Feature
                icon={ShieldCheck}
                title="写操作需确认"
                detail="Capability 和 Policy 决定工具是否可执行。"
              />
            </div>
          </div>
        </div>
      </section>
    </div>
  )
}

function Feature({
  icon: Icon,
  title,
  detail,
}: {
  icon: typeof ArrowUpRight
  title: string
  detail: string
}) {
  return (
    <div className="border border-[#31414b]/70 bg-[#0c141a]/70 p-4">
      <Icon className="size-5 text-[#80cbc5]" aria-hidden="true" />
      <h2 className="mt-3 text-sm font-medium text-[#dce3e5]">{title}</h2>
      <p className="mt-1 text-xs leading-5 text-[#788892]">{detail}</p>
    </div>
  )
}

function ModeButton({
  active,
  onClick,
  icon: Icon,
  label,
}: {
  active: boolean
  onClick: () => void
  icon: typeof MessageSquarePlus
  label: string
}) {
  return (
    <button
      type="button"
      className={`inline-flex min-h-8 items-center gap-1.5 px-2.5 text-xs ${
        active ? 'bg-[#52a6a0]/16 text-[#a6e2de]' : 'text-[#788892] hover:text-[#c4ced3]'
      }`}
      aria-pressed={active}
      onClick={onClick}
    >
      <Icon className="size-3.5" aria-hidden="true" />
      {label}
    </button>
  )
}
