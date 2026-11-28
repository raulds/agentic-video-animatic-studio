import { RotateCcw } from 'lucide-react'
import { useRetry, useRuns, useStoryEvents } from '../../api/hooks'
import { Loading } from '../../components/States'
import { Button } from '../../components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../../components/ui/card'
import { formatBRL, formatDateTime, formatUSD } from '../../lib/utils'
import type { Detail } from './common'

const EVENT_TEXT: Record<string, string> = {
  'story.created': 'História criada', 'story.stage.changed': 'Mudou de etapa', 'story.awaiting_approval': 'Esperando aprovação',
  'story.approved': 'Aprovado', 'story.revision.requested': 'Ajuste pedido', 'story.redo.requested': 'Refazer pedido',
  'story.retry.requested': 'Tentar de novo', 'story.failed': 'Falhou', 'story.budget.exceeded': 'Orçamento atingido',
  'script.duration.exceeded': 'Roteiro passou da duração', 'script.duration.short': 'Roteiro curto para a duração exata',
  'story.script.reopened': 'Roteiro reaberto',
}

function describe(type: string) {
  if (EVENT_TEXT[type]) return EVENT_TEXT[type]
  const [what, , phase] = type.split('.')
  const done = { started: 'começou', completed: 'terminou', failed: 'falhou' }[phase ?? ''] ?? phase
  return `${what} ${done ?? ''}`
}

export function ActivityTab({ story }: { story: Detail }) {
  const ref = story.short_id
  const events = useStoryEvents(ref)
  const runs = useRuns(ref)
  const retry = useRetry(ref)
  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_24rem]">
      <Card>
        <CardHeader><CardTitle>Eventos</CardTitle></CardHeader>
        <CardContent className="max-h-[32rem] space-y-1 overflow-y-auto text-sm">
          {events.isLoading ? <Loading /> : events.data?.map((e) => (
            <div key={e.id} className="flex gap-3 border-b border-zinc-100 py-1">
              <span className="w-36 shrink-0 text-xs text-zinc-500">{formatDateTime(e.ts)}</span>
              <span className="flex-1">{describe(e.type)} <span className="text-xs text-zinc-500">{e.entity_id}</span></span>
              {e.payload.error ? <span className="max-w-xs truncate text-xs text-red-700" title={String(e.payload.error)}>{String(e.payload.error)}</span> : null}
            </div>
          ))}
          {!events.isLoading && !events.data?.length ? <p className="text-zinc-500">Sem eventos registrados (o orquestrador grava o histórico).</p> : null}
        </CardContent>
      </Card>
      <div className="space-y-4">
        <Card>
          <CardHeader><CardTitle>Custo</CardTitle></CardHeader>
          <CardContent className="space-y-1 text-sm">
            {Object.entries(story.cost.by_category_usd).map(([k, v]) => <p key={k} className="flex justify-between"><span>{k}</span><span>{formatUSD(v)}</span></p>)}
            <p className="flex justify-between border-t border-zinc-100 pt-1 font-medium"><span>Total</span><span>{formatBRL(story.cost.total_brl)} de {formatBRL(story.cost.budget_brl)}</span></p>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Jobs</CardTitle></CardHeader>
          <CardContent className="space-y-2 text-sm">
            <p>{story.jobs.running} rodando · {story.jobs.queued} na fila · {story.jobs.done} feitos · {story.jobs.failed} com falha</p>
            {story.failed_jobs.map((j) => (
              <div key={j.key} className="rounded-md bg-red-50 p-2 text-xs">
                <p className="font-medium text-red-800">{j.key} ({j.attempts} tentativas)</p>
                <p className="break-words font-mono text-red-700">{j.error}</p>
              </div>
            ))}
            {story.failed_jobs.length ? (
              <Button size="sm" onClick={() => retry.mutate(undefined)} disabled={retry.isPending}><RotateCcw /> Tentar de novo</Button>
            ) : null}
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Execuções dos agentes</CardTitle></CardHeader>
          <CardContent className="max-h-80 space-y-1 overflow-y-auto text-xs">
            {runs.data?.map((r, i) => (
              <div key={i} className="flex justify-between gap-2 border-b border-zinc-100 py-1">
                <span><b>{r.agent}</b> {r.model}</span>
                <span className="text-zinc-500">{r.input_tokens + r.output_tokens} tokens · {formatUSD(r.cost_usd)} · {(r.duration_ms / 1000).toFixed(1)} s</span>
                {r.error ? <span className="text-red-700" title={r.error}>erro</span> : null}
              </div>
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
