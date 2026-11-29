import { useQuery } from '@tanstack/react-query'
import { FileArchive, LoaderCircle } from 'lucide-react'
import { useState } from 'react'

import { listSessionArtifacts, readArtifactText } from '../../api/client'

export function ArtifactPanel({ sessionId }: { sessionId: string }) {
  const [preview, setPreview] = useState('')
  const [selected, setSelected] = useState<string | null>(null)
  const query = useQuery({
    queryKey: ['session-artifacts', sessionId],
    queryFn: () => listSessionArtifacts(sessionId),
    refetchInterval: 4_000,
  })

  async function open(artifactId: string) {
    setSelected(artifactId)
    setPreview('')
    try {
      setPreview((await readArtifactText(sessionId, artifactId)).slice(0, 20_000))
    } catch {
      setPreview('证据读取失败。')
    }
  }

  return (
    <div className="mt-3">
      {query.isPending ? (
        <p className="inline-flex items-center gap-2 text-xs text-[#93a6af]">
          <LoaderCircle className="size-3.5 animate-spin" aria-hidden="true" />
          读取 Artifact
        </p>
      ) : null}
      {!query.isPending && query.data?.length === 0 ? (
        <p className="text-xs text-[#93a6af]">当前还没有 Artifact。</p>
      ) : null}
      <div className="space-y-1">
        {query.data?.map((artifact) => (
          <button
            key={artifact.artifact_id}
            type="button"
            className="flex w-full items-center justify-between border border-[#31414b]/65 bg-[#0c141a]/50 px-2.5 py-2 text-left text-[10px] text-[#aab7bf] hover:border-[#52a6a0]/50"
            onClick={() => void open(artifact.artifact_id)}
          >
            <span className="inline-flex items-center gap-1.5">
              <FileArchive className="size-3 text-[#80cbc5]" aria-hidden="true" />
              {artifact.kind}
            </span>
            <span className="font-mono text-[#93a6af]">{artifact.size_bytes} B</span>
          </button>
        ))}
      </div>
      {selected ? (
        <pre className="mt-2 max-h-48 overflow-auto border border-[#31414b]/65 bg-[#080d11] p-2.5 text-[10px] leading-5 text-[#aab7bf]">
          {preview || '正在读取…'}
        </pre>
      ) : null}
    </div>
  )
}
