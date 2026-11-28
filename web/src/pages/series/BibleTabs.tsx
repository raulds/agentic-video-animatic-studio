import { Check, Timer } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { EPISODE_MODES, type Schemas, type SeriesBible, type SeriesDetail } from '../../api/client'
import { SeriesDurationDialog } from '../../components/DurationDialogs'
import { Badge } from '../../components/ui/badge'
import { Button } from '../../components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../../components/ui/card'
import { clock, cn } from '../../lib/utils'

/** Texto que bíblias antigas (antes da entrevista) não têm. */
export function Missing({ children = 'não definido nesta versão' }: { children?: ReactNode }) {
  return <span className="text-sm italic text-zinc-400">{children}</span>
}

function Block({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div>
      <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-zinc-500">{title}</h3>
      <div className="whitespace-pre-wrap text-sm text-zinc-800">{children}</div>
    </div>
  )
}

const text = (value?: string | null) => (value?.trim() ? value : <Missing />)

// ------------------------------------------------------------------ visão geral

export function OverviewTab({ series, bible }: { series: SeriesDetail; bible: SeriesBible }) {
  const b = series.briefing as { duration?: number; exact_duration?: boolean; format?: string; platform?: string; chapters?: number }
  const [editDuration, setEditDuration] = useState(false)
  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_18rem]">
      <div className="space-y-6">
        <Card>
          <CardContent className="space-y-4 pt-4">
            <Block title="Logline">{text(bible.logline)}</Block>
            <Block title="Premissa">{text(bible.premise)}</Block>
            <div className="grid gap-4 md:grid-cols-2">
              <Block title="Tom">{text(bible.tone)}</Block>
              <Block title="Mundo">{text(bible.world)}</Block>
            </div>
          </CardContent>
        </Card>
        <div>
          <h2 className="mb-3 text-sm font-semibold">Personagens</h2>
          <div className="grid gap-3 md:grid-cols-2">
            {bible.characters.map((c) => (
              <Card key={c.name}>
                <CardHeader>
                  <CardTitle>{c.name}</CardTitle>
                  <p className="text-xs text-zinc-500">{c.role}</p>
                </CardHeader>
                <CardContent className="space-y-2 text-sm">
                  <p>{c.personality}</p>
                  <p><b>Quer:</b> {c.want}</p>
                  <p><b>Obstáculo:</b> {c.obstacle || <Missing />}</p>
                  <p><b>Arco:</b> {c.arc}</p>
                </CardContent>
              </Card>
            ))}
          </div>
        </div>
      </div>
      <div className="space-y-3">
        <Card>
          <CardHeader><CardTitle>Formato</CardTitle></CardHeader>
          <CardContent className="space-y-1 text-sm text-zinc-700">
            <p>{bible.chapters.length} capítulo(s) de {b.exact_duration ? '' : '~'}{b.duration ? clock(b.duration) : '?'}{b.exact_duration ? ' (exata)' : ''}</p>
            <p>{b.format} · {b.platform}</p>
            <p>Final: {EPISODE_MODES[series.episode_mode]}</p>
            {bible.episode_mode !== series.episode_mode ? (
              <p className="text-xs text-amber-800">Esta versão da bíblia ainda está no formato antigo ({EPISODE_MODES[bible.episode_mode].toLowerCase()}).</p>
            ) : null}
            <Button size="sm" variant="outline" className="mt-2" onClick={() => setEditDuration(true)}><Timer /> Mudar duração e formato</Button>
            <SeriesDurationDialog series={series} open={editDuration} onOpenChange={setEditDuration} />
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Elementos recorrentes</CardTitle></CardHeader>
          <CardContent>
            {bible.recurring_elements.length ? (
              <ul className="ml-4 list-disc space-y-1 text-sm">{bible.recurring_elements.map((e) => <li key={e}>{e}</li>)}</ul>
            ) : <Missing />}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ arco longo

export function LongArcTab({ series, bible }: { series: SeriesDetail; bible: SeriesBible }) {
  const produced = new Map(series.chapters.filter((c) => c.story).map((c) => [c.number, c.story!]))
  return (
    <div className="space-y-6">
      <Card>
        <CardHeader><CardTitle>Esquema do arco longo</CardTitle></CardHeader>
        <CardContent className="whitespace-pre-wrap text-sm">{text(bible.season_arc)}</CardContent>
      </Card>
      <ol className="relative ml-4 border-l-2 border-zinc-200">
        {bible.chapters.map((c) => (
          <li key={c.number} className="mb-6 ml-6">
            <span className={cn('absolute -left-[0.95rem] flex size-7 items-center justify-center rounded-full text-xs font-semibold ring-4 ring-zinc-50',
              produced.has(c.number) ? 'bg-indigo-600 text-white' : 'bg-white text-zinc-600 ring-zinc-50 border border-zinc-300')}>
              {c.number}
            </span>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="font-medium">{c.title}</h3>
              {produced.has(c.number) ? <Badge tone="outline">em produção ou pronto</Badge> : null}
            </div>
            <p className="mt-1 text-sm text-zinc-800"><b>Na história maior:</b> {c.season_progress || <Missing />}</p>
            <p className="mt-1 text-sm text-zinc-500"><b>Termina com:</b> {c.cliffhanger}</p>
          </li>
        ))}
      </ol>
    </div>
  )
}

// ------------------------------------------------------------------ arco curto

export function ShortArcTab({ bible }: { bible: SeriesBible }) {
  const question = bible.episode_mode === 'pergunta'
  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Molde do arco curto</CardTitle>
          <p className="text-xs text-zinc-500">As batidas que todo capítulo segue, em ordem.</p>
        </CardHeader>
        <CardContent>
          {bible.episode_structure.length ? (
            <ol className="flex flex-wrap gap-2">
              {bible.episode_structure.map((beat, i) => (
                <li key={i} className="flex items-center gap-2 rounded-md border border-zinc-200 bg-zinc-50 px-3 py-2 text-sm">
                  <span className="flex size-5 items-center justify-center rounded-full bg-indigo-600 text-xs text-white">{i + 1}</span> {beat}
                </li>
              ))}
            </ol>
          ) : <Missing />}
        </CardContent>
      </Card>
      <Card className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-zinc-200 text-xs uppercase text-zinc-500">
            <tr>
              <th className="p-3">Cap.</th>
              <th className="p-3">{question ? 'O caso do capítulo (termina na decisão)' : 'O caso do capítulo (abre e fecha nele)'}</th>
              {question ? <th className="p-3">Tema da questão</th> : null}
              {question ? <th className="p-3">Na resposta, ela…</th> : null}
              <th className="p-3">Gancho dos 3 primeiros segundos</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-100">
            {bible.chapters.map((c) => (
              <tr key={c.number} className="align-top">
                <td className="p-3 font-medium">{c.number}. {c.title}</td>
                <td className="p-3">{c.episode_case || <Missing />}</td>
                {question ? <td className="p-3">{c.topic || <Missing />}</td> : null}
                {question ? <td className="p-3"><Verdict right={c.protagonist_right} /></td> : null}
                <td className="p-3 text-zinc-600">{c.hook}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  )
}

/** Modo pergunta: se a protagonista acerta a decisão do final (revelado no capítulo seguinte). */
export function Verdict({ right }: { right?: boolean | null }) {
  if (right === true) return <Badge tone="done">acerta</Badge>
  if (right === false) return <Badge tone="warning">erra</Badge>
  return <span className="text-xs text-zinc-400">sem pergunta</span>
}

// ------------------------------------------------------------------ plantações

const ACTION_LETTER = { planta: 'P', reforça: 'R', colhe: 'C' } as const
type Action = keyof typeof ACTION_LETTER

function setupActions(setup: Schemas['Setup'], chapter: number): Action[] {
  return [
    setup.plant_chapter === chapter ? 'planta' : null,
    setup.reinforce_chapters.includes(chapter) ? 'reforça' : null,
    setup.payoff_chapter === chapter ? 'colhe' : null,
  ].filter(Boolean) as Action[]
}

export function SetupsTab({ series, bible }: { series: SeriesDetail; bible: SeriesBible }) {
  const [selected, setSelected] = useState<string | null>(bible.setups[0]?.id ?? null)
  if (!bible.setups.length) return <Missing>Esta versão da bíblia não tem plantações.</Missing>
  const done = (id: string, action: Action, chapter: number) =>
    series.setup_uses.find((u) => u.setup_id === id && u.action === action && u.chapter === chapter)
  const current = bible.setups.find((s) => s.id === selected)
  const uses = series.setup_uses.filter((u) => u.setup_id === selected)

  return (
    <div className="space-y-4">
      <p className="text-xs text-zinc-500"><b>P</b> planta · <b>R</b> reforça · <b>C</b> colhe · <Check className="inline size-3 text-emerald-600" /> o roteiro aprovado fez. Clique numa linha para ver os detalhes.</p>
      <Card className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="border-b border-zinc-200 text-xs text-zinc-500">
            <tr>
              <th className="p-3 text-left">Plantação</th>
              {bible.chapters.map((c) => <th key={c.number} className="w-12 p-3 text-center" title={c.title}>{c.number}</th>)}
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-100">
            {bible.setups.map((s) => (
              <tr key={s.id} onClick={() => setSelected(s.id)}
                className={cn('cursor-pointer hover:bg-zinc-50', selected === s.id && 'bg-indigo-50/60')}>
                <td className="p-3">
                  <p className="font-medium">{s.what}</p>
                  <p className="text-xs text-zinc-500">{s.id} · {s.how === 'visual' ? 'visual' : 'fala'}</p>
                </td>
                {bible.chapters.map((c) => (
                  <td key={c.number} className="p-1 text-center">
                    <div className="flex justify-center gap-0.5">
                      {setupActions(s, c.number).map((a) => (
                        <span key={a} className={cn('inline-flex h-6 min-w-6 items-center justify-center gap-0.5 rounded px-1 text-xs font-semibold',
                          a === 'colhe' ? 'bg-emerald-100 text-emerald-800' : a === 'planta' ? 'bg-indigo-100 text-indigo-800' : 'bg-zinc-100 text-zinc-700')}>
                          {ACTION_LETTER[a]}{done(s.id, a, c.number) ? <Check className="size-3" /> : null}
                        </span>
                      ))}
                    </div>
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
      {current ? (
        <Card>
          <CardHeader><CardTitle>{current.what}</CardTitle></CardHeader>
          <CardContent className="grid gap-4 md:grid-cols-2">
            <Block title={`Plantação · capítulo ${current.plant_chapter}`}>{current.plant}</Block>
            <Block title={`Colheita · capítulo ${current.payoff_chapter}`}>{current.payoff}</Block>
            {current.reinforce_chapters.length ? (
              <Block title="Reforços">capítulos {current.reinforce_chapters.join(', ')}</Block>
            ) : null}
            <Block title="Nos roteiros aprovados">
              {uses.length ? (
                <ul className="space-y-1">
                  {uses.map((u, i) => (
                    <li key={i}><Badge tone="done">{u.action}</Badge> cap. {u.chapter}, cena {u.scene}: {u.how}</li>
                  ))}
                </ul>
              ) : <Missing>nenhum roteiro aprovado usou ainda</Missing>}
            </Block>
          </CardContent>
        </Card>
      ) : null}
    </div>
  )
}

// ------------------------------------------------------------------ tropos

export function TropesTab({ bible }: { bible: SeriesBible }) {
  if (!bible.tropes.length) return <Missing>Esta versão da bíblia não tem tropos.</Missing>
  return (
    <div className="grid gap-3 md:grid-cols-2">
      {bible.tropes.map((t) => (
        <Card key={t.name}>
          <CardHeader>
            <div className="flex items-center gap-2">
              <CardTitle>{t.name}</CardTitle>
              <Badge tone={t.treatment === 'subvertido' ? 'warning' : 'outline'}>{t.treatment}</Badge>
            </div>
          </CardHeader>
          <CardContent className="text-sm">{t.how}</CardContent>
        </Card>
      ))}
    </div>
  )
}
