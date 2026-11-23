import { Lock, Play } from 'lucide-react'
import { Link, useNavigate } from 'react-router'
import { toast } from 'sonner'
import type { SeriesBible, SeriesDetail } from '../../api/client'
import { formatBRL } from '../../lib/utils'
import { useStartChapter } from '../../api/hooks'
import { StatusBadge } from '../../components/StatusBadge'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { Missing } from './BibleTabs'

const ART_PENDING = ['concept', 'script', 'art']

/**
 * Os capítulos da bíblia e o que já virou história. Só o próximo capítulo pode começar, e só depois
 * da arte do anterior aprovada (o visual dos personagens é herdado na aprovação). Dá para forçar.
 */
export function ChaptersTab({ series, bible }: { series: SeriesDetail; bible: SeriesBible }) {
  const navigate = useNavigate()
  const start = useStartChapter(series.short_id)
  const stories = new Map(series.chapters.filter((c) => c.story).map((c) => [c.number, c.story!]))
  const nextNumber = Math.max(0, ...series.locked_chapters) + 1
  const previous = stories.get(nextNumber - 1)
  const artPending = previous && previous.status !== 'done' && ART_PENDING.includes(previous.stage) ? previous : null

  async function begin(number: number, force = false) {
    const res = await start.mutateAsync({ number, force })
    toast.success(`Capítulo ${number} começou.`)
    if (res.short_id) navigate(`/historias/${res.short_id}`)
  }

  return (
    <div className="space-y-3">
      {!series.approved ? (
        <p className="text-sm text-zinc-600">Aprove a bíblia para começar os capítulos.</p>
      ) : artPending && nextNumber <= bible.chapters.length ? (
        <p className="text-sm text-amber-800">
          O capítulo {nextNumber} fica liberado depois que a arte do capítulo {nextNumber - 1} for aprovada: assim os personagens herdam o visual.
        </p>
      ) : null}
      {bible.chapters.map((c) => {
        const story = stories.get(c.number)
        const isNext = c.number === nextNumber
        return (
          <Card key={c.number} className="flex flex-wrap items-start gap-4 p-4">
            <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-zinc-100 text-sm font-semibold">{c.number}</span>
            <div className="min-w-0 flex-1 space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="font-medium">{c.title}</h3>
                {story ? <span className="inline-flex items-center gap-1 text-xs text-zinc-500"><Lock className="size-3" /> não muda mais na bíblia</span> : null}
              </div>
              <p className="text-sm text-zinc-700">{c.summary}</p>
              <p className="text-xs text-zinc-500"><b>Caso:</b> {c.episode_case || <Missing />}</p>
            </div>
            <div className="flex shrink-0 items-center gap-2">
              {story ? (
                <>
                  <StatusBadge status={story.status} reason={story.status_reason} />
                  <span className="text-xs text-zinc-500">{story.next_step}</span>
                  <Link className="text-sm text-indigo-700 hover:underline" to={`/historias/${story.short_id}`}>Abrir</Link>
                </>
              ) : isNext && series.approved && !artPending ? (
                <>
                  <CostHint estimate={series.cost_estimate} />
                  <Button size="sm" disabled={start.isPending} onClick={() => begin(c.number)}><Play /> Começar capítulo {c.number}</Button>
                </>
              ) : isNext && series.approved && artPending ? (
                <>
                  <CostHint estimate={series.cost_estimate} />
                  <Button size="sm" disabled title={`A arte do capítulo ${nextNumber - 1} ainda não foi aprovada`}><Play /> Começar capítulo {c.number}</Button>
                  <Button size="sm" variant="ghost" disabled={start.isPending} onClick={() => {
                    const ok = window.confirm(`A arte do capítulo ${nextNumber - 1} ainda não foi aprovada, então o visual dos personagens não será herdado neste capítulo. Começar mesmo assim?`)
                    if (ok) void begin(c.number, true)
                  }}>Começar mesmo assim</Button>
                </>
              ) : <span className="text-xs text-zinc-400">não iniciado</span>}
            </div>
          </Card>
        )
      })}
    </div>
  )
}

/** Previsão pela média dos capítulos prontos (o custo real, com refações), ao lado de Começar. */
function CostHint({ estimate }: { estimate: SeriesDetail['cost_estimate'] }) {
  if (estimate.per_chapter_brl === null) {
    return <span className="text-xs text-zinc-500" title="A previsão aparece quando houver um capítulo pronto">teto {formatBRL(estimate.budget_brl)}</span>
  }
  const range = estimate.based_on > 1 && estimate.low_brl !== null && estimate.high_brl !== null
    ? ` (de ${formatBRL(estimate.low_brl)} a ${formatBRL(estimate.high_brl)})` : ''
  return (
    <span className="text-xs text-zinc-600" title={`Média de ${estimate.based_on} capítulo(s) pronto(s)${range}. Teto por capítulo: ${formatBRL(estimate.budget_brl)}.`}>
      ~{formatBRL(estimate.per_chapter_brl)} previstos
    </span>
  )
}
