import { FlaskConical } from 'lucide-react'

import type { EventResponse } from '../../api/types'

export function TestsPanel({ events }: { events: EventResponse[] }) {
  const latest = [...events]
    .reverse()
    .find(
      (event) =>
        event.type === 'TOOL_FINISHED' && event.payload.tool_name === 'run_tests',
    )
  const observation =
    latest && typeof latest.payload.observation === 'object'
      ? (latest.payload.observation as Record<string, unknown>)
      : null
  const data =
    observation && typeof observation.structured_data === 'object'
      ? (observation.structured_data as Record<string, unknown>)
      : null

  return (
    <div className="mt-3 border border-[#31414b]/70 bg-[#0c141a]/55 p-3">
      <div className="flex items-center gap-2 text-xs text-[#aab7bf]">
        <FlaskConical className="size-3.5 text-[#80cbc5]" aria-hidden="true" />
        {latest ? '最近一次测试' : '尚无测试证据'}
      </div>
      {latest && data ? (
        <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1 text-[11px]">
          <Fact label="退出码" value={String(data.exit_code ?? '—')} />
          <Fact label="通过" value={String(data.tests_passed ?? '—')} />
          <Fact label="失败" value={String(data.tests_failed ?? '—')} />
          <Fact label="超时" value={data.timed_out ? '是' : '否'} />
        </dl>
      ) : (
        <p className="mt-2 text-[11px] leading-5 text-[#788892]">
          测试通过审批并执行后，退出码和断言统计会显示在这里。
        </p>
      )}
    </div>
  )
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between gap-2">
      <dt className="text-[#788892]">{label}</dt>
      <dd className="font-mono text-[#c4ced3]">{value}</dd>
    </div>
  )
}
