import * as Dialog from '@radix-ui/react-dialog'
import { Download, Eye, FileCode2, GitCompareArrows, ScrollText, X } from 'lucide-react'
import { useState } from 'react'

import { fetchArtifactBlob } from '../../api/client'
import type { ArtifactResponse } from '../../api/types'
import { shortId } from '../../lib/format'

export function RunEvidence({
  runId,
  artifacts,
}: {
  runId: string
  artifacts: ArtifactResponse[]
}) {
  const [selected, setSelected] = useState<ArtifactResponse | null>(null)

  return (
    <section className="console-panel overflow-hidden">
      <div className="border-b border-slate-800 px-4 py-3">
        <h2 className="text-sm font-semibold text-slate-200">Evidence</h2>
        <p className="mt-0.5 font-mono text-[10px] uppercase tracking-[0.12em] text-slate-500">
          Patch, test logs and trace artifacts
        </p>
      </div>
      {artifacts.length === 0 ? (
        <p className="p-5 text-sm text-slate-500">No artifacts have been recorded yet.</p>
      ) : (
        <ul className="divide-y divide-slate-800">
          {artifacts.map((artifact) => {
            const Icon = artifactIcon(artifact.kind)
            return (
              <li key={artifact.artifact_id} className="px-4 py-3">
                <div className="flex items-start gap-3">
                  <Icon className="mt-0.5 size-4 shrink-0 text-slate-500" aria-hidden="true" />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-3">
                      <span className="font-mono text-[11px] font-medium text-slate-300">{artifact.kind}</span>
                      <span className="font-mono text-[10px] text-slate-600">{shortId(artifact.artifact_id)}</span>
                    </div>
                    <p className="mt-1 font-mono text-[10px] text-slate-500">
                      {formatBytes(artifact.size_bytes)} · {artifact.media_type}
                    </p>
                  </div>
                </div>
                <div className="mt-3 flex gap-2">
                  {artifact.media_type.startsWith('text/') || artifact.kind === 'PATCH' ? (
                    <button type="button" className="console-button console-button-small" onClick={() => setSelected(artifact)}>
                      <Eye className="size-3.5" aria-hidden="true" />
                      Preview
                    </button>
                  ) : null}
                  <button
                    type="button"
                    className="console-button console-button-small console-button-quiet"
                    onClick={() => void downloadArtifact(runId, artifact)}
                  >
                    <Download className="size-3.5" aria-hidden="true" />
                    Download
                  </button>
                </div>
              </li>
            )
          })}
        </ul>
      )}
      <ArtifactPreview runId={runId} artifact={selected} onClose={() => setSelected(null)} />
    </section>
  )
}

function ArtifactPreview({
  runId,
  artifact,
  onClose,
}: {
  runId: string
  artifact: ArtifactResponse | null
  onClose: () => void
}) {
  const [content, setContent] = useState('')
  const [loading, setLoading] = useState(false)

  return (
    <Dialog.Root
      open={artifact !== null}
      onOpenChange={(open) => {
        if (!open) onClose()
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-slate-950/80 backdrop-blur-sm" />
        <Dialog.Content
          className="fixed inset-x-4 top-[8vh] z-50 mx-auto flex max-h-[84vh] max-w-5xl flex-col border border-slate-700 bg-slate-900 shadow-2xl"
          onOpenAutoFocus={() => {
            if (!artifact || loading) return
            setLoading(true)
            void fetchArtifactBlob(runId, artifact.artifact_id)
              .then((blob) => blob.text())
              .then((text) => setContent(text.slice(0, 240_000)))
              .finally(() => setLoading(false))
          }}
        >
          <div className="flex items-center justify-between gap-4 border-b border-slate-800 px-5 py-4">
            <div>
              <Dialog.Title className="text-sm font-semibold text-slate-100">
                {artifact?.kind ?? 'Artifact'} preview
              </Dialog.Title>
              <Dialog.Description className="mt-1 font-mono text-[10px] text-slate-500">
                {artifact?.artifact_id}
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <button type="button" className="icon-button" aria-label="Close artifact preview">
                <X className="size-4" aria-hidden="true" />
              </button>
            </Dialog.Close>
          </div>
          <div className="min-h-48 flex-1 overflow-auto bg-[#070d19] p-5">
            {loading ? (
              <p className="text-sm text-slate-500">Loading artifact preview…</p>
            ) : (
              <pre className="whitespace-pre-wrap break-words font-mono text-[11px] leading-5 text-slate-300">
                {content}
              </pre>
            )}
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

async function downloadArtifact(runId: string, artifact: ArtifactResponse) {
  const blob = await fetchArtifactBlob(runId, artifact.artifact_id)
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${artifact.kind.toLowerCase()}-${shortId(artifact.artifact_id)}.bin`
  anchor.click()
  URL.revokeObjectURL(url)
}

function artifactIcon(kind: string) {
  if (kind === 'PATCH') return GitCompareArrows
  if (kind === 'TEST_LOG') return ScrollText
  return FileCode2
}

function formatBytes(bytes: number): string {
  if (bytes < 1_024) return `${bytes} B`
  if (bytes < 1_048_576) return `${(bytes / 1_024).toFixed(1)} KiB`
  return `${(bytes / 1_048_576).toFixed(1)} MiB`
}
