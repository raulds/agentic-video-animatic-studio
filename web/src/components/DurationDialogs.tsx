import { useState, type FormEvent } from 'react'
import { toast } from 'sonner'
import { EPISODE_MODES, type EpisodeMode, type Schemas } from '../api/client'
import { useReopen, useSeriesDuration } from '../api/hooks'
import { Button } from './ui/button'
import { Dialog, DialogContent } from './ui/dialog'
import { Field, Input, Textarea } from './ui/form'
import { clock } from '../lib/utils'

const INSTAGRAM_MAX = 179 // 2:59: o limite dos Reels é 3:00

function DurationFields({ seconds, setSeconds, exact, setExact }: {
  seconds: number; setSeconds: (v: number) => void; exact: boolean; setExact: (v: boolean) => void
}) {
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-2">
        <Field label="Duração (segundos)">
          <Input type="number" min={10} max={600} required value={seconds} className="w-28"
            onChange={(e) => setSeconds(Number(e.target.value))} />
        </Field>
        <span className="pb-2 text-sm text-zinc-500">= {clock(seconds || 0)}</span>
        <Button type="button" size="sm" variant="outline" className="mb-0.5" onClick={() => setSeconds(INSTAGRAM_MAX)}>
          2:59 (máximo do Reels)
        </Button>
      </div>
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-1" checked={exact} onChange={(e) => setExact(e.target.checked)} />
        <span><b>Duração exata.</b> O roteiro mira o alvo e a edição fecha o vídeo no segundo certo, só com pausas
          (as vozes não são aceleradas nem cortadas).</span>
      </label>
    </div>
  )
}

const REOPEN_TEXT = 'Desenvolva o capítulo para a duração nova: aprofunde o caso com mais cenas e falas, ' +
  'mantendo o que já está no roteiro e o que a bíblia pede.'

/** Reabre o roteiro de uma história depois de aprovado (até com o vídeo pronto). */
export function ReopenDialog({ story, open, onOpenChange }: {
  story: Schemas['StoryDetail']; open: boolean; onOpenChange: (v: boolean) => void
}) {
  const reopen = useReopen(story.short_id)
  const [seconds, setSeconds] = useState(story.duration.target_s)
  const [exact, setExact] = useState(story.duration.exact)
  const [feedback, setFeedback] = useState(REOPEN_TEXT)
  const changed = seconds !== story.duration.target_s || exact !== story.duration.exact

  async function submit(e: FormEvent) {
    e.preventDefault()
    await reopen.mutateAsync({ feedback, duration_s: seconds, exact })
    onOpenChange(false)
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="Reabrir o roteiro"
        description="O Roteirista faz uma versão nova a partir da atual. Ficam o conceito, a arte e as fichas dos personagens; vozes, storyboard, imagens, som e vídeo são refeitos. O gasto anterior continua contando no orçamento.">
        <form onSubmit={submit} className="space-y-4">
          <DurationFields seconds={seconds} setSeconds={setSeconds} exact={exact} setExact={setExact} />
          <Field label="O que mudar no roteiro">
            <Textarea required minLength={3} value={feedback} onChange={(e) => setFeedback(e.target.value)} />
          </Field>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>Cancelar</Button>
            <Button type="submit" disabled={reopen.isPending}>
              {reopen.isPending ? 'Reabrindo…' : changed ? `Reabrir com ${clock(seconds)}` : 'Reabrir o roteiro'}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}

const MODE_HINT: Record<EpisodeMode, string> = {
  caso: 'Cada capítulo abre e fecha o próprio caso, com um gancho para o próximo.',
  pergunta: 'O capítulo termina na decisão em aberto: o Narrador dá 3 opções (A, B ou C) e o público comenta. ' +
    'O próximo abre com a resposta. Ela erra cerca de 1 em cada 3.',
}

/** Duração e formato dos capítulos da série: valem para os próximos (a duração, se pedir, também para os já criados). */
export function SeriesDurationDialog({ series, open, onOpenChange }: {
  series: Schemas['SeriesDetail']; open: boolean; onOpenChange: (v: boolean) => void
}) {
  const b = series.briefing as { duration?: number; exact_duration?: boolean }
  const save = useSeriesDuration(series.short_id)
  const [seconds, setSeconds] = useState(b.duration ?? 45)
  const [exact, setExact] = useState(b.exact_duration ?? true)
  const [apply, setApply] = useState(true)
  const [mode, setMode] = useState<EpisodeMode>(series.episode_mode)
  const modeChanged = mode !== series.episode_mode
  const rewrites = modeChanged && !!series.bible

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (rewrites && series.bible_status === 'writing') {
      toast.error('O Roteirista da Série está trabalhando nesta série; espere terminar para mudar o formato.')
      return
    }
    const out = await save.mutateAsync({ duration_s: seconds, exact, apply_to_chapters: apply, episode_mode: modeChanged ? mode : null })
    const reopen = out.reopen_chapters
    toast.success(`Capítulos com ${clock(seconds)}${exact ? ' (exata)' : ''}${modeChanged ? ` · ${EPISODE_MODES[mode]}` : ''}.`, {
      description: [
        rewrites ? 'O Roteirista da Série está adaptando a bíblia ao formato novo. Ela volta para você aprovar.' : '',
        reopen.length ? `Já têm roteiro: ${reopen.map((n) => `cap. ${n}`).join(', ')}. Para mudar o tamanho deles, abra o capítulo e use Reabrir roteiro.` : '',
      ].filter(Boolean).join(' ') || undefined,
      duration: reopen.length || rewrites ? 12000 : undefined,
    })
    onOpenChange(false)
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="Duração e formato dos capítulos"
        description="Vale para os capítulos que ainda vão começar. Mudar só a duração não mexe na bíblia: cada capítulo desenvolve o próprio caso no tempo novo.">
        <form onSubmit={submit} className="space-y-4">
          <DurationFields seconds={seconds} setSeconds={setSeconds} exact={exact} setExact={setExact} />
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" className="mt-1" checked={apply} onChange={(e) => setApply(e.target.checked)} />
            <span>Mudar também a duração dos capítulos já criados. Os que já têm roteiro só mudam de tamanho reabrindo o roteiro.</span>
          </label>
          <fieldset className="space-y-2">
            <legend className="mb-1 text-sm font-medium text-zinc-700">Como cada capítulo termina</legend>
            {(Object.keys(EPISODE_MODES) as EpisodeMode[]).map((m) => (
              <label key={m} className="flex items-start gap-2 text-sm">
                <input type="radio" name="episode_mode" className="mt-1" checked={mode === m} onChange={() => setMode(m)} />
                <span><b>{EPISODE_MODES[m]}.</b> {MODE_HINT[m]}</span>
              </label>
            ))}
            {rewrites ? (
              <p className="rounded-md bg-amber-50 p-2 text-xs text-amber-900">
                Ao salvar, o Roteirista da Série escreve uma versão nova da bíblia nesse formato (os capítulos já produzidos não mudam) e ela volta para você aprovar antes do próximo capítulo.
              </p>
            ) : null}
          </fieldset>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>Cancelar</Button>
            <Button type="submit" disabled={save.isPending}>{save.isPending ? 'Salvando…' : 'Salvar'}</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}
