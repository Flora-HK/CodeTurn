import { useQuery } from '@tanstack/react-query'
import { FileArchive, LoaderCircle } from 'lucide-react'
import { useState } from 'react'

import { listSessionArtifacts, readArtifactText } from '../../api/client'

export function ArtifactPanel({ sessionId }: { sessionId: string }) {
  const [preview, setPreview] = useState('')
  const [selected, setSelected] = useState<string | null>(null)
  const [previewError, setPreviewError] = useState('')
  const query = useQuery({
    queryKey: ['session-artifacts', sessionId],
    queryFn: () => listSessionArtifacts(sessionId),
    refetchInterval: 4_000,
  })

  async function open(artifactId: string) {
    setSelected(artifactId)
    setPreview('')
    setPreviewError('')
    try {
      setPreview((await readArtifactText(sessionId, artifactId)).slice(0, 20_000))
    } catch {
      setPreviewError('产物读取失败，请稍后重试。')
    }
  }

  return (
    <div className="mt-3">
      {query.isPending ? (
        <p className="inline-flex items-center gap-2 text-xs text-ink-muted">
          <LoaderCircle className="size-3.5 animate-spin" aria-hidden="true" />
          正在读取产物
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
            重新加载产物
          </button>
        </div>
      ) : null}

      {!query.isPending && !query.isError && query.data?.length === 0 ? (
        <p className="text-xs text-ink-muted">当前还没有产物。</p>
      ) : null}

      <div className="space-y-1">
        {query.data?.map((artifact) => (
          <button
            key={artifact.artifact_id}
            type="button"
            className="flex min-h-ctl w-full items-center justify-between gap-3 rounded-lg bg-panel-muted px-3 py-2 text-left text-xs text-ink transition-colors hover:bg-accent-ui-soft"
            onClick={() => void open(artifact.artifact_id)}
            aria-pressed={selected === artifact.artifact_id}
          >
            <span className="inline-flex min-w-0 items-center gap-2">
              <FileArchive
                className="size-3.5 shrink-0 text-accent-ui"
                aria-hidden="true"
              />
              <span className="truncate">{artifact.kind}</span>
            </span>
            <span className="shrink-0 font-mono text-[11px] text-ink-muted">
              {artifact.size_bytes} B
            </span>
          </button>
        ))}
      </div>

      {selected ? (
        previewError ? (
          <p className="mt-2 text-xs text-danger-ui" role="alert">
            {previewError}
          </p>
        ) : (
          <pre className="mt-2 max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-panel-muted p-3 text-[11px] leading-5 text-ink">
            {preview || '正在读取产物'}
          </pre>
        )
      ) : null}
    </div>
  )
}
