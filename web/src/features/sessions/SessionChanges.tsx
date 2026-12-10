import { useQuery } from '@tanstack/react-query'
import { FileDiff, LoaderCircle } from 'lucide-react'
import { useState } from 'react'

import {
  listSessionArtifacts,
  readArtifactText,
} from '../../api/client'
import { parseDiffPaths } from './session-evidence'

export function SessionChanges({ sessionId }: { sessionId: string }) {
  const [selected, setSelected] = useState<string | null>(null)
  const [preview, setPreview] = useState('')
  const [previewError, setPreviewError] = useState('')
  const query = useQuery({
    queryKey: ['session-artifacts', sessionId],
    queryFn: () => listSessionArtifacts(sessionId),
    refetchInterval: 4_000,
  })
  const changes =
    query.data?.filter(
      (artifact) => artifact.kind === 'PATCH' || artifact.kind === 'DIFF',
    ) ?? []
  const affectedPaths = selected ? parseDiffPaths(preview) : []

  async function openArtifact(artifactId: string) {
    setSelected(artifactId)
    setPreview('')
    setPreviewError('')
    try {
      setPreview(await readArtifactText(sessionId, artifactId))
    } catch {
      setPreviewError('变更证据读取失败，请稍后重试。')
    }
  }

  return (
    <div className="mt-3">
      {query.isPending ? (
        <p className="flex items-center gap-2 text-xs text-ink-muted">
          <LoaderCircle className="size-3.5 animate-spin" aria-hidden="true" />
          正在读取变更证据
        </p>
      ) : null}

      {query.isError ? (
        <div className="rounded-lg bg-panel-muted p-3" role="alert">
          <p className="text-xs text-danger-ui">{query.error.message}</p>
          <button
            type="button"
            className="ui-button-secondary ui-button-small mt-2 w-full"
            onClick={() => void query.refetch()}
          >
            重新加载变更
          </button>
        </div>
      ) : null}

      {!query.isPending && !query.isError && changes.length === 0 ? (
        <p className="rounded-lg bg-panel-muted p-3 text-xs leading-5 text-ink-muted">
          当前没有 Patch 或 Diff。只读分析不会修改隔离仓库。
        </p>
      ) : null}

      {changes.slice(-4).map((artifact) => (
        <button
          key={artifact.artifact_id}
          type="button"
          className="mt-2 flex min-h-ctl w-full items-center justify-between gap-3 rounded-lg bg-panel-muted px-3 py-2 text-left text-xs text-ink transition-colors hover:bg-accent-ui-soft"
          onClick={() => void openArtifact(artifact.artifact_id)}
          aria-pressed={selected === artifact.artifact_id}
        >
          <span className="inline-flex min-w-0 items-center gap-2">
            <FileDiff className="size-4 shrink-0 text-accent-ui" aria-hidden="true" />
            <span className="truncate">
              {artifact.kind === 'PATCH' ? '补丁' : '差异'} ·{' '}
              {artifact.size_bytes} 字节
            </span>
          </span>
          <span className="shrink-0 font-mono text-[11px] text-ink-muted">
            {artifact.artifact_id.slice(0, 8)}
          </span>
        </button>
      ))}

      {selected ? (
        <div className="mt-3">
          {affectedPaths.length > 0 ? (
            <div className="mb-2">
              <p className="text-xs font-medium text-ink">受影响文件</p>
              <ul className="mt-1 space-y-1">
                {affectedPaths.map((path) => (
                  <li
                    key={path}
                    className="break-all font-mono text-[11px] text-ink-muted"
                  >
                    {path}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {previewError ? (
            <p className="text-xs text-danger-ui" role="alert">
              {previewError}
            </p>
          ) : (
            <pre className="max-h-72 overflow-auto rounded-lg bg-panel-muted p-3 text-[11px] leading-5 text-ink">
              {preview || '正在读取变更证据'}
            </pre>
          )}
        </div>
      ) : null}
    </div>
  )
}
