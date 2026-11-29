import { Gauge } from 'lucide-react'

import type { TurnResponse } from '../../api/types'

export function BudgetPanel({ turn }: { turn: TurnResponse | null }) {
  if (!turn) {
    return <p className="text-xs text-[#93a6af]">当前没有 Turn 预算。</p>
  }
  const usage = turn.budget_usage
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-[11px]">
      <Fact label="步骤" value={`${usage.steps_completed}/${turn.budget.max_steps}`} />
      <Fact
        label="工具"
        value={`${usage.tool_calls_completed}/${turn.budget.max_tool_calls}`}
      />
      <Fact
        label="Token"
        value={`${usage.input_tokens + usage.output_tokens}/${turn.budget.max_input_tokens + turn.budget.max_output_tokens}`}
      />
      <Fact label="成本" value={`$${usage.cost_usd}`} />
      <Fact label="墙钟" value={`${usage.elapsed_seconds}s`} />
      <Fact label="停止阈值" value={String(turn.budget.no_progress_limit)} />
    </dl>
  )
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between gap-2">
      <dt className="inline-flex items-center gap-1 text-[#93a6af]">
        <Gauge className="size-3 text-[#70818c]" aria-hidden="true" />
        {label}
      </dt>
      <dd className="font-mono text-[#c4ced3]">{value}</dd>
    </div>
  )
}
