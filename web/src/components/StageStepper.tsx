import { Check, Pause, TriangleAlert } from 'lucide-react'
import type { Schemas } from '../api/client'
import { cn } from '../lib/utils'

/** Conceito → Roteiro → Arte → … → Pronto, com o estado de cada etapa. ⏸ marca as aprovações. */
export function StageStepper({ stages }: { stages: Schemas['StageInfo'][] }) {
  return (
    <ol className="flex flex-wrap items-center gap-1 text-xs">
      {stages.map((st, i) => (
        <li key={st.key} className="flex items-center gap-1">
          {i > 0 ? <span className="text-zinc-300">→</span> : null}
          <span
            className={cn('inline-flex items-center gap-1 rounded-full px-2 py-1', {
              'bg-emerald-50 text-emerald-700': st.state === 'done',
              'bg-sky-100 text-sky-800 animate-pulse': st.state === 'current',
              'bg-indigo-600 text-white font-semibold': st.state === 'waiting',
              'bg-red-100 text-red-700 font-semibold': st.state === 'failed',
              'text-zinc-400': st.state === 'todo',
            })}
            title={st.checkpoint ? 'Etapa com aprovação' : undefined}
          >
            {st.state === 'done' ? <Check className="size-3" /> : null}
            {st.state === 'failed' ? <TriangleAlert className="size-3" /> : null}
            {st.name}
            {st.checkpoint && st.state !== 'done' ? <Pause className="size-3" /> : null}
          </span>
        </li>
      ))}
    </ol>
  )
}
