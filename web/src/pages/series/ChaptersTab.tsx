import { Lock, Play } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { toast } from 'sonner'
import type { Schemas, SeriesBible, SeriesDetail } from '../../api/client'
import { formatBRL } from '../../lib/utils'
import { useStartChapter } from '../../api/hooks'
import { StatusBadge } from '../../components/StatusBadge'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { Dialog, DialogContent } from '../../components/ui/dialog'
import { Field, Input, Textarea } from '../../components/ui/form'
import { Missing, Verdict } from './BibleTabs'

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

  const [asking, setAsking] = useState<{ number: number; force: boolean } | null>(null)
  const question = bible.episode_mode === 'pergunta'

  async function begin(number: number, force: boolean, target: Schemas['TargetQuestion'] | null) {
    const res = await start.mutateAsync({ number, force, question: target })
    toast.success(`Capítulo ${number} começou.`)
    setAsking(null)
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
              {question && c.number < bible.chapters.length ? (
                <p className="flex flex-wrap items-center gap-1 text-xs text-zinc-500">
                  <b>Questão:</b> {c.topic || <Missing />} · na resposta, ela <Verdict right={c.protagonist_right} />
                </p>
              ) : null}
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
                  <Button size="sm" disabled={start.isPending} onClick={() => setAsking({ number: c.number, force: false })}><Play /> Começar capítulo {c.number}</Button>
                </>
              ) : isNext && series.approved && artPending ? (
                <>
                  <CostHint estimate={series.cost_estimate} />
                  <Button size="sm" disabled title={`A arte do capítulo ${nextNumber - 1} ainda não foi aprovada`}><Play /> Começar capítulo {c.number}</Button>
                  <Button size="sm" variant="ghost" disabled={start.isPending} onClick={() => {
                    const ok = window.confirm(`A arte do capítulo ${nextNumber - 1} ainda não foi aprovada, então o visual dos personagens não será herdado neste capítulo. Começar mesmo assim?`)
                    if (ok) setAsking({ number: c.number, force: true })
                  }}>Começar mesmo assim</Button>
                </>
              ) : <span className="text-xs text-zinc-400">não iniciado</span>}
            </div>
          </Card>
        )
      })}
      {asking ? (
        <StartChapterDialog chapter={bible.chapters.find((c) => c.number === asking.number)!} question={question}
          last={asking.number === bible.chapters.length} pending={start.isPending}
          onCancel={() => setAsking(null)} onStart={(target) => begin(asking.number, asking.force, target)} />
      ) : null}
    </div>
  )
}

/**
 * Antes de começar: a questão-alvo do capítulo (opcional). Vira o caso do capítulo e, no modo pergunta,
 * as 3 opções do final (o gabarito e os 2 distratores mais tentadores).
 */
function StartChapterDialog({ chapter, question, last, pending, onCancel, onStart }: {
  chapter: SeriesBible['chapters'][number]; question: boolean; last: boolean; pending: boolean
  onCancel: () => void; onStart: (target: Schemas['TargetQuestion'] | null) => void
}) {
  const [text, setText] = useState('')
  const [answer, setAnswer] = useState('')
  const [explanation, setExplanation] = useState('')
  const filled = text.trim() !== '' || answer.trim() !== ''

  function submit(e: FormEvent) {
    e.preventDefault()
    onStart(filled ? { text: text.trim(), answer: answer.trim(), explanation: explanation.trim() } : null)
  }
  return (
    <Dialog open onOpenChange={(v) => { if (!v) onCancel() }}>
      <DialogContent title={`Começar o capítulo ${chapter.number}: ${chapter.title}`}
        description="Cole a questão de prova que o capítulo vai encenar. O caso usa os dados clínicos dela e a conduta segue o gabarito. Sem questão, o Roteirista monta o caso pelo tema da bíblia.">
        <form onSubmit={submit} className="space-y-4">
          {question ? (
            <p className="rounded-md bg-indigo-50 p-2 text-xs text-indigo-900">
              {last
                ? 'Último capítulo: abre com a resposta do anterior e fecha a temporada, sem pergunta nova.'
                : <>Tema na bíblia: <b>{chapter.topic || 'livre'}</b>. O capítulo termina com o Narrador perguntando A, B ou C; na abertura do próximo ela {chapter.protagonist_right === false ? <b>erra</b> : <b>acerta</b>}.</>}
            </p>
          ) : null}
          <Field label="Questão-alvo: enunciado e alternativas" hint="Opcional. Cole como está na prova.">
            <Textarea value={text} onChange={(e) => setText(e.target.value)} minLength={filled ? 10 : undefined}
              required={answer.trim() !== ''} className="min-h-32" />
          </Field>
          <Field label="Gabarito">
            <Input value={answer} onChange={(e) => setAnswer(e.target.value)} required={text.trim() !== ''} placeholder="ex.: C" className="w-40" />
          </Field>
          <Field label="Comentário da questão" hint="Opcional: por que é essa e por que não as outras. Ajuda a escolher os distratores.">
            <Textarea value={explanation} onChange={(e) => setExplanation(e.target.value)} className="min-h-20" />
          </Field>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" onClick={onCancel}>Cancelar</Button>
            <Button type="submit" disabled={pending}><Play /> {filled ? 'Começar com a questão' : 'Começar sem questão'}</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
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
