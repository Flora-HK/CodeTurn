import { useQuery } from '@tanstack/react-query'
import { FileDiff, LoaderCircle } from 'lucide-react'
import { useState } from 'react'

import {
  listSessionArtifacts,
  readArtifactText,
} from '../../api/client'

export function SessionChanges({ sessionId }: { sessionId: string }) {
  const [selected, setSelected] = useState<string | null>(null)
  const [preview, setPreview] = useState('')
  const query = useQuery({
    queryKey: ['session-artifacts', sessionId],
    queryFn: () => listSessionArtifacts(sessionId),
    refetchInterval: 4_000,
  })
  const diffs = query.data?.filter((artifact) => artifact.kind === 'DIFF') ?? []

  async function openArtifact(artifactId: string) {
    setSelected(artifactId)
    setPreview('')
    try {
      setPreview(await readArtifactText(sessionId, artifactId))
    } catch {
      setPreview('证据读取失败。刷新后可重试。')
    }
  }

  return (
    <div className="mt-3">
      {query.isPending ? (
        <p className="flex items-center gap-2 text-xs text-[#788892]">
          <LoaderCircle className="size-3.5 animate-spin" aria-hidden="true" />
          读取变更证据
        </p>
      ) : null}
      {!query.isPending && diffs.length === 0 ? (
        <p className="border border-dashed border-[#31414b] px-3 py-4 text-xs leading-5 text-[#788892]">
          当前没有 Diff。只读分析不会修改隔离仓库。
        </p>
      ) : null}
      {diffs.slice(-4).map((artifact) => (
        <button
          key={artifact.artifact_id}
          type="button"
          className="mt-2 flex w-full items-center justify-between border border-[#31414b]/70 bg-[#0c141a]/55 px-3 py-2 text-left text-[11px] text-[#aab7bf] hover:border-[#52a6a0]/55"
          onClick={() => void openArtifact(artifact.artifact_id)}
        >
          <span className="inline-flex items-center gap-2">
            <FileDiff className="size-3.5 text-[#80cbc5]" aria-hidden="true" />
            Diff · {artifact.size_bytes} bytes
          </span>
          <span className="text-[#63747f]">{artifact.artifact_id.slice(0, 8)}</span>
        </button>
      ))}
      {selected ? (
        <pre className="mt-2 max-h-48 overflow-auto border border-[#31414b]/70 bg-[#080d11] p-3 text-[10px] leading-5 text-[#aab7bf]">
          {preview || '正在读取证据…'}
        </pre>
      ) : null}
    </div>
  )
}
