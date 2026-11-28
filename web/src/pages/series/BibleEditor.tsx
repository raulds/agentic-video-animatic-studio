import { AlertTriangle, CheckCircle2, Loader2, Lock, Plus, Trash2 } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ApiError, type Schemas, type SeriesBible, type SeriesDetail } from '../../api/client'
import { useSaveBible, validateBible } from '../../api/hooks'
import { Button } from '../../components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../../components/ui/card'
import { Field, Input, Select, Textarea } from '../../components/ui/form'

type Chapter = Schemas['ChapterOutline']

const EMPTY = {
  character: { name: '', role: '', personality: '', want: '', obstacle: '', arc: '' } as Schemas['SeriesCharacter'],
  setup: { id: '', what: '', how: 'visual', plant_chapter: 1, plant: '', reinforce_chapters: [], payoff_chapter: 1, payoff: '' } as Schemas['Setup'],
  trope: { name: '', treatment: 'seguido', how: '' } as Schemas['Trope'],
  chapter: (number: number): Chapter => ({ number, title: '', summary: '', episode_case: '', topic: '', protagonist_right: null, season_progress: '', hook: '', cliffhanger: '', brand_moment: '' }),
}

/**
 * Edição manual da bíblia. Capítulos já produzidos ficam travados. Cada mudança é conferida pelas
 * mesmas regras do Roteirista da Série; salvar cria uma versão nova (autor: você) que espera aprovação.
 */
export function BibleEditor({ series, onDone }: { series: SeriesDetail; onDone: () => void }) {
  const [bible, setBible] = useState<SeriesBible>(() => structuredClone(series.bible!))
  const [note, setNote] = useState('')
  const [problems, setProblems] = useState<string[]>([])
  const [checking, setChecking] = useState(false)
  const save = useSaveBible(series.short_id)
  const locked = new Set(series.locked_chapters)
  const first = useRef(true)

  useEffect(() => {
    if (first.current) {
      first.current = false
      return
    }
    setChecking(true)
    const timer = window.setTimeout(async () => {
      try {
        setProblems((await validateBible(series.short_id, bible)).problems)
      } catch (e) {
        setProblems([(e as Error).message])
      } finally {
        setChecking(false)
      }
    }, 700)
    return () => window.clearTimeout(timer)
  }, [bible, series.short_id])

  const patch = (change: (draft: SeriesBible) => void) =>
    setBible((current) => {
      const draft = structuredClone(current)
      change(draft)
      return draft
    })

  async function submit() {
    try {
      await save.mutateAsync({ bible, note })
      onDone()
    } catch (e) {
      if (e instanceof ApiError && e.problems.length) setProblems(e.problems)
    }
  }

  const textField = (label: string, key: 'title' | 'logline' | 'premise' | 'tone' | 'world' | 'season_arc', long = true) => (
    <Field label={label}>
      {long ? <Textarea value={bible[key]} onChange={(e) => patch((d) => { d[key] = e.target.value })} className="min-h-20" />
        : <Input value={bible[key]} onChange={(e) => patch((d) => { d[key] = e.target.value })} />}
    </Field>
  )

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
      <div className="space-y-6">
        <Section title="Pontos principais">
          {textField('Título', 'title', false)}
          {textField('Logline', 'logline')}
          {textField('Premissa', 'premise')}
          <div className="grid gap-3 md:grid-cols-2">{textField('Tom', 'tone')}{textField('Mundo', 'world')}</div>
        </Section>

        <Section title="Personagens" onAdd={() => patch((d) => { d.characters.push({ ...EMPTY.character }) })} addLabel="Personagem">
          {bible.characters.map((c, i) => (
            <Item key={i} onRemove={bible.characters.length > 1 ? () => patch((d) => { d.characters.splice(i, 1) }) : undefined}>
              <div className="grid gap-3 md:grid-cols-2">
                <Field label="Nome"><Input value={c.name} onChange={(e) => patch((d) => { d.characters[i].name = e.target.value })} /></Field>
                <Field label="Papel"><Input value={c.role} onChange={(e) => patch((d) => { d.characters[i].role = e.target.value })} /></Field>
                <Field label="Personalidade"><Textarea value={c.personality} className="min-h-16" onChange={(e) => patch((d) => { d.characters[i].personality = e.target.value })} /></Field>
                <Field label="O que quer"><Textarea value={c.want} className="min-h-16" onChange={(e) => patch((d) => { d.characters[i].want = e.target.value })} /></Field>
                <Field label="Obstáculo"><Textarea value={c.obstacle} className="min-h-16" onChange={(e) => patch((d) => { d.characters[i].obstacle = e.target.value })} /></Field>
                <Field label="Arco (como muda)"><Textarea value={c.arc} className="min-h-16" onChange={(e) => patch((d) => { d.characters[i].arc = e.target.value })} /></Field>
              </div>
            </Item>
          ))}
        </Section>

        <Section title="Arco longo">{textField('Esquema do arco longo (começo, virada do meio, crise, desfecho)', 'season_arc')}</Section>

        <Section title="Arco curto: o molde de todo capítulo" onAdd={() => patch((d) => { d.episode_structure.push('') })} addLabel="Batida">
          {bible.episode_structure.map((beat, i) => (
            <div key={i} className="flex items-center gap-2">
              <span className="w-6 text-sm text-zinc-500">{i + 1}.</span>
              <Input value={beat} onChange={(e) => patch((d) => { d.episode_structure[i] = e.target.value })} />
              <Remove onClick={() => patch((d) => { d.episode_structure.splice(i, 1) })} />
            </div>
          ))}
        </Section>

        <Section title="Plantações e colheitas" onAdd={() => patch((d) => { d.setups.push({ ...EMPTY.setup, plant_chapter: Math.max(1, ...series.locked_chapters) + (series.locked_chapters.length ? 1 : 0), payoff_chapter: d.chapters.length }) })} addLabel="Plantação">
          {bible.setups.map((s, i) => (
            <Item key={i} onRemove={() => patch((d) => { d.setups.splice(i, 1) })}>
              <div className="grid gap-3 md:grid-cols-4">
                <Field label="Id"><Input value={s.id} onChange={(e) => patch((d) => { d.setups[i].id = e.target.value })} placeholder="caneta-da-sorte" /></Field>
                <div className="md:col-span-2"><Field label="O detalhe"><Input value={s.what} onChange={(e) => patch((d) => { d.setups[i].what = e.target.value })} /></Field></div>
                <Field label="Como aparece">
                  <Select value={s.how} onChange={(e) => patch((d) => { d.setups[i].how = e.target.value as 'visual' | 'fala' })}>
                    <option value="visual">visual</option><option value="fala">fala</option>
                  </Select>
                </Field>
                <Field label="Planta no cap."><Input type="number" min={1} value={s.plant_chapter} onChange={(e) => patch((d) => { d.setups[i].plant_chapter = Number(e.target.value) })} /></Field>
                <Field label="Reforça nos caps." hint="ex.: 2, 3"><Input value={s.reinforce_chapters.join(', ')}
                  onChange={(e) => patch((d) => { d.setups[i].reinforce_chapters = e.target.value.split(/[,\s]+/).filter(Boolean).map(Number).filter((n) => !Number.isNaN(n)) })} /></Field>
                <Field label="Colhe no cap."><Input type="number" min={1} value={s.payoff_chapter} onChange={(e) => patch((d) => { d.setups[i].payoff_chapter = Number(e.target.value) })} /></Field>
                <div />
                <div className="md:col-span-2"><Field label="A plantação"><Textarea value={s.plant} className="min-h-16" onChange={(e) => patch((d) => { d.setups[i].plant = e.target.value })} /></Field></div>
                <div className="md:col-span-2"><Field label="A colheita"><Textarea value={s.payoff} className="min-h-16" onChange={(e) => patch((d) => { d.setups[i].payoff = e.target.value })} /></Field></div>
              </div>
            </Item>
          ))}
        </Section>

        <Section title="Tropos" onAdd={() => patch((d) => { d.tropes.push({ ...EMPTY.trope }) })} addLabel="Tropo">
          {bible.tropes.map((t, i) => (
            <Item key={i} onRemove={() => patch((d) => { d.tropes.splice(i, 1) })}>
              <div className="grid gap-3 md:grid-cols-[1fr_10rem]">
                <Field label="Tropo"><Input value={t.name} onChange={(e) => patch((d) => { d.tropes[i].name = e.target.value })} /></Field>
                <Field label="Tratamento">
                  <Select value={t.treatment} onChange={(e) => patch((d) => { d.tropes[i].treatment = e.target.value as 'seguido' | 'subvertido' })}>
                    <option value="seguido">seguido</option><option value="subvertido">subvertido</option>
                  </Select>
                </Field>
              </div>
              <Field label="Como aparece (e, se subvertido, a virada)"><Textarea value={t.how} className="min-h-16" onChange={(e) => patch((d) => { d.tropes[i].how = e.target.value })} /></Field>
            </Item>
          ))}
        </Section>

        <Section title="Elementos recorrentes" onAdd={() => patch((d) => { d.recurring_elements.push('') })} addLabel="Elemento">
          {bible.recurring_elements.map((el, i) => (
            <div key={i} className="flex items-center gap-2">
              <Input value={el} onChange={(e) => patch((d) => { d.recurring_elements[i] = e.target.value })} />
              <Remove onClick={() => patch((d) => { d.recurring_elements.splice(i, 1) })} />
            </div>
          ))}
        </Section>

        <Section title="Capítulos" onAdd={() => patch((d) => { d.chapters.push(EMPTY.chapter(d.chapters.length + 1)) })} addLabel="Capítulo">
          {bible.chapters.map((c, i) => {
            const isLocked = locked.has(c.number)
            const last = i === bible.chapters.length - 1
            const set = (key: Exclude<keyof Chapter, 'number' | 'protagonist_right'>) => (value: string) => patch((d) => { d.chapters[i][key] = value })
            const asks = bible.episode_mode === 'pergunta' && !last
            return (
              <Item key={c.number} onRemove={last && !isLocked && bible.chapters.length > 1 ? () => patch((d) => { d.chapters.pop() }) : undefined}>
                <div className="flex items-center gap-2 text-sm font-medium">
                  Capítulo {c.number}
                  {isLocked ? <span className="inline-flex items-center gap-1 text-xs font-normal text-zinc-500"><Lock className="size-3" /> já produzido: não muda</span> : null}
                </div>
                <fieldset disabled={isLocked} className="grid gap-3 disabled:opacity-60 md:grid-cols-2">
                  <Field label="Título"><Input value={c.title} onChange={(e) => set('title')(e.target.value)} /></Field>
                  <Field label="Gancho (3 primeiros segundos)"><Input value={c.hook} onChange={(e) => set('hook')(e.target.value)} /></Field>
                  <div className="md:col-span-2"><Field label="Resumo"><Textarea value={c.summary} className="min-h-16" onChange={(e) => set('summary')(e.target.value)} /></Field></div>
                  <Field label="Arco curto: o caso do capítulo"><Textarea value={c.episode_case} className="min-h-16" onChange={(e) => set('episode_case')(e.target.value)} /></Field>
                  <Field label="Arco longo: o que avança"><Textarea value={c.season_progress} className="min-h-16" onChange={(e) => set('season_progress')(e.target.value)} /></Field>
                  <Field label="Como termina"><Textarea value={c.cliffhanger} className="min-h-16" onChange={(e) => set('cliffhanger')(e.target.value)} /></Field>
                  <Field label="Momento da marca (opcional)"><Textarea value={c.brand_moment} className="min-h-16" onChange={(e) => set('brand_moment')(e.target.value)} /></Field>
                  {asks ? (
                    <>
                      <Field label="Tema da questão (modo pergunta)"><Input value={c.topic} onChange={(e) => set('topic')(e.target.value)} /></Field>
                      <Field label="Na resposta do próximo capítulo, ela…">
                        <Select value={c.protagonist_right === true ? 'acerta' : c.protagonist_right === false ? 'erra' : ''}
                          onChange={(e) => patch((d) => { d.chapters[i].protagonist_right = e.target.value === '' ? null : e.target.value === 'acerta' })}>
                          <option value="">(não definido)</option>
                          <option value="acerta">acerta</option>
                          <option value="erra">erra</option>
                        </Select>
                      </Field>
                    </>
                  ) : null}
                </fieldset>
              </Item>
            )
          })}
        </Section>
      </div>

      <div className="lg:sticky lg:top-20 lg:self-start">
        <Card>
          <CardHeader><CardTitle>Salvar como nova versão</CardTitle></CardHeader>
          <CardContent className="space-y-3">
            {checking ? (
              <p className="flex items-center gap-2 text-sm text-zinc-500"><Loader2 className="size-4 animate-spin" /> Conferindo…</p>
            ) : problems.length ? (
              <div className="space-y-1 rounded-md border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
                <p className="flex items-center gap-2 font-medium"><AlertTriangle className="size-4" /> {problems.length} problema(s)</p>
                <ul className="ml-5 list-disc space-y-1">{problems.map((p) => <li key={p}>{p}</li>)}</ul>
              </div>
            ) : (
              <p className="flex items-center gap-2 text-sm text-emerald-700"><CheckCircle2 className="size-4" /> Segue as regras da bíblia</p>
            )}
            <Field label="Nota (opcional)" hint="Aparece no histórico de versões.">
              <Input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Ex.: troquei o tom e o título" />
            </Field>
            <Button className="w-full" disabled={save.isPending || checking || problems.length > 0} onClick={submit}>
              {save.isPending ? 'Salvando…' : 'Salvar como nova versão'}
            </Button>
            <Button variant="outline" className="w-full" onClick={onDone}>Cancelar</Button>
            <p className="text-xs text-zinc-500">A versão nova espera a sua aprovação; a atual fica no histórico.</p>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

function Section({ title, children, onAdd, addLabel }: { title: string; children: ReactNode; onAdd?: () => void; addLabel?: string }) {
  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between">
        <CardTitle>{title}</CardTitle>
        {onAdd ? <Button size="sm" variant="ghost" onClick={onAdd}><Plus /> {addLabel}</Button> : null}
      </CardHeader>
      <CardContent className="space-y-3">{children}</CardContent>
    </Card>
  )
}

function Item({ children, onRemove }: { children: ReactNode; onRemove?: () => void }) {
  return (
    <div className="relative space-y-3 rounded-md border border-zinc-200 p-3">
      {onRemove ? <div className="absolute right-2 top-2"><Remove onClick={onRemove} /></div> : null}
      {children}
    </div>
  )
}

function Remove({ onClick }: { onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} className="rounded p-1 text-zinc-400 hover:bg-red-50 hover:text-red-600" aria-label="Remover">
      <Trash2 className="size-4" />
    </button>
  )
}
