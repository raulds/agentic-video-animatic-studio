import { Check, Download, FilePen, Loader2, MessageSquare, RotateCcw } from 'lucide-react'
import { useState } from 'react'
import { useApprove, useRetry, useRevise } from '../../api/hooks'
import { ReopenDialog } from '../../components/DurationDialogs'
import { FeedbackDialog } from '../../components/FeedbackDialog'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { Input } from '../../components/ui/form'
import { canReopen, type Detail } from './common'

const APPROVE_LABEL: Record<string, string> = { script: 'Aprovar roteiro', art: 'Aprovar arte', rendering: 'Aprovar vídeo' }
const WHERE: Record<string, string> = {
  script: 'Leia e ouça na aba Roteiro.',
  art: 'Veja o estilo e as fichas na aba Arte.',
  rendering: 'Assista na aba Vídeo. Para trocar um shot, uma fala ou o som, use os botões Refazer de lá.',
}

/** Os botões da etapa atual: aprovar, pedir ajuste, tentar de novo ou subir o orçamento. */
export function ActionPanel({ story }: { story: Detail }) {
  const ref = story.short_id
  const approve = useApprove(ref)
  const revise = useRevise(ref)
  const retry = useRetry(ref)
  const [feedback, setFeedback] = useState(false)
  const [reopening, setReopening] = useState(false)
  const reopen = canReopen(story) ? (
    <>
      <Button variant="outline" onClick={() => setReopening(true)}><FilePen /> Reabrir roteiro</Button>
      <ReopenDialog story={story} open={reopening} onOpenChange={setReopening} />
    </>
  ) : null
  const [budget, setBudget] = useState(Math.ceil(story.cost.budget_brl + 4))
  const budgetHit = story.status === 'failed' && story.status_reason.startsWith('Orçamento atingido')

  if (story.status === 'awaiting_approval') {
    const revisable = story.stage === 'script' || story.stage === 'art'
    return (
      <Card className="flex flex-wrap items-center gap-3 border-indigo-300 bg-indigo-50/60 p-4">
        <div className="min-w-0 flex-1">
          <p className="font-medium">{story.next_step}</p>
          <p className="text-sm text-zinc-600">{WHERE[story.stage]}</p>
        </div>
        {revisable ? (
          <Button variant="outline" onClick={() => setFeedback(true)}><MessageSquare /> Pedir ajuste</Button>
        ) : null}
        {story.stage !== 'script' ? reopen : null}
        <Button onClick={() => approve.mutate()} disabled={approve.isPending}>
          {approve.isPending ? <Loader2 className="animate-spin" /> : <Check />} {APPROVE_LABEL[story.stage] ?? 'Aprovar'}
        </Button>
        <FeedbackDialog open={feedback} onOpenChange={setFeedback} pending={revise.isPending}
          title={story.stage === 'script' ? 'Pedir ajuste no roteiro' : 'Pedir ajuste na arte'}
          onSubmit={(text) => revise.mutateAsync(text)} />
      </Card>
    )
  }
  if (budgetHit) {
    return (
      <Card className="flex flex-wrap items-center gap-3 border-amber-300 bg-amber-50 p-4">
        <div className="min-w-0 flex-1">
          <p className="font-medium">Orçamento atingido</p>
          <p className="text-sm text-zinc-700">{story.status_reason.split('. Para continuar')[0]}.</p>
        </div>
        <span className="text-sm">Novo teto</span>
        <Input type="number" min={1} value={budget} onChange={(e) => setBudget(Number(e.target.value))} className="w-24" />
        <Button onClick={() => retry.mutate(budget)} disabled={retry.isPending}>Continuar com R$ {budget}</Button>
      </Card>
    )
  }
  if (story.status === 'failed') {
    return (
      <Card className="flex flex-wrap items-center gap-3 border-red-300 bg-red-50 p-4">
        <div className="min-w-0 flex-1">
          <p className="font-medium text-red-800">A produção parou por um erro</p>
          <p className="break-words font-mono text-xs text-red-700">{story.status_reason}</p>
        </div>
        <Button onClick={() => retry.mutate(undefined)} disabled={retry.isPending}><RotateCcw /> Tentar de novo</Button>
      </Card>
    )
  }
  if (story.status === 'done') {
    return (
      <Card className="flex flex-wrap items-center gap-3 border-emerald-200 bg-emerald-50 p-4">
        <p className="flex-1 font-medium text-emerald-800">Vídeo aprovado</p>
        {reopen}
        {story.video ? (
          <a className="inline-flex items-center gap-2 text-sm font-medium text-emerald-800 hover:underline" href={story.video.url} download>
            <Download className="size-4" /> Baixar MP4
          </a>
        ) : null}
      </Card>
    )
  }
  return (
    <Card className="flex items-center gap-3 p-4">
      <Loader2 className="size-4 animate-spin text-sky-600" />
      <p className="flex-1 text-sm">{story.next_step}…</p>
      <span className="text-xs text-zinc-500">{story.jobs.running} rodando · {story.jobs.queued} na fila</span>
    </Card>
  )
}
