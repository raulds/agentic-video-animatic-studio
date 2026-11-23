import { MessagesSquare, Rocket, Zap } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import type { Schemas } from '../api/client'
import { useClients, useCreateInterview, useCreateSeries, useCreateStory } from '../api/hooks'
import { PageTitle } from '../components/States'
import { Button } from '../components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card'
import { Field, Input, Select, Textarea } from '../components/ui/form'

type Kind = 'ask' | 'avulsa' | 'serie'
type DurationChoice = 'ask' | '30' | '45' | '60' | 'other'

/**
 * Começo de toda história. O caminho normal é a entrevista (o Entrevistador pergunta o que falta e
 * a conversa vira a bíblia). Os dois modos rápidos pulam a entrevista.
 */
export function NewStoryPage() {
  const navigate = useNavigate()
  const clients = useClients()
  const interview = useCreateInterview()
  const quickStory = useCreateStory()
  const quickSeries = useCreateSeries()
  const [idea, setIdea] = useState('')
  const [kind, setKind] = useState<Kind>('ask')
  const [chapters, setChapters] = useState(5)
  const [durationChoice, setDurationChoice] = useState<DurationChoice>('ask')
  const [otherDuration, setOtherDuration] = useState(40)
  const [opts, setOpts] = useState({
    format: '9:16' as '9:16' | '16:9', platform: 'instagram' as 'instagram' | 'youtube_shorts' | 'youtube',
    images: 'gemini' as 'gemini' | 'placeholder', review: true, budget_brl: 8, notes: '', client: 'revisio',
  })
  const set = <K extends keyof typeof opts>(key: K, value: (typeof opts)[K]) => setOpts((o) => ({ ...o, [key]: value }))

  const duration = durationChoice === 'ask' ? null : durationChoice === 'other' ? otherDuration : Number(durationChoice)
  const busy = interview.isPending || quickStory.isPending || quickSeries.isPending
  const ideaOk = idea.trim().length >= 3

  async function startInterview(e: FormEvent) {
    e.preventDefault()
    const body: Schemas['CreateInterview'] = {
      ...opts, idea: idea.trim(), kind: kind === 'ask' ? null : kind,
      chapters: kind === 'serie' ? chapters : null, duration,
    }
    const detail = await interview.mutateAsync(body)
    if (!detail.transcript.length) toast.warning('O Entrevistador não respondeu. Tente começar a conversa de novo.')
    navigate(`/entrevistas/${detail.short_id}`)
  }

  async function startQuickStory() {
    const story = await quickStory.mutateAsync({ ...opts, idea: idea.trim(), duration: duration ?? 45 })
    toast.success('História criada. O conceito já está sendo escrito.')
    navigate(`/historias/${story.short_id}`)
  }

  async function startQuickSeries() {
    const res = await quickSeries.mutateAsync({ ...opts, idea: idea.trim(), chapters, duration: duration ?? 45 })
    toast.success('Série criada. O Roteirista da Série está escrevendo a bíblia.')
    navigate(`/series/${res.short_id}`)
  }

  return (
    <>
      <PageTitle title="Nova história" subtitle="Toda história começa com uma conversa: o Entrevistador pergunta o que falta e a conversa vira a bíblia que você aprova." />
      <form onSubmit={startInterview} className="grid gap-6 lg:grid-cols-[1fr_20rem]">
        <Card>
          <CardContent className="space-y-5 pt-4">
            <Field label="Ideia" hint="Uma frase basta. O resto, a entrevista pergunta.">
              <Textarea required minLength={3} value={idea} onChange={(e) => setIdea(e.target.value)} autoFocus
                placeholder="Ex.: um residente que vive no plantão exatamente a doença que estudou na véspera" />
            </Field>

            <fieldset>
              <legend className="mb-2 text-sm font-medium text-zinc-700">Formato</legend>
              <div className="flex flex-wrap items-center gap-4 text-sm">
                {([['ask', 'Deixar a entrevista perguntar'], ['avulsa', 'Avulsa (um vídeo)'], ['serie', 'Série com']] as const).map(([value, label]) => (
                  <label key={value} className="flex items-center gap-2">
                    <input type="radio" name="kind" checked={kind === value} onChange={() => setKind(value)} /> {label}
                  </label>
                ))}
                <Input type="number" min={1} max={20} value={chapters} disabled={kind !== 'serie'} aria-label="Capítulos"
                  onChange={(e) => setChapters(Number(e.target.value))} className="w-20" />
                <span className="text-zinc-500">capítulos</span>
              </div>
            </fieldset>

            <fieldset>
              <legend className="mb-2 text-sm font-medium text-zinc-700">Duração de cada vídeo</legend>
              <div className="flex flex-wrap items-center gap-4 text-sm">
                {([['ask', 'Perguntar'], ['30', '30 s'], ['45', '45 s'], ['60', '60 s'], ['other', 'Outra:']] as const).map(([value, label]) => (
                  <label key={value} className="flex items-center gap-2">
                    <input type="radio" name="duration" checked={durationChoice === value} onChange={() => setDurationChoice(value)} /> {label}
                  </label>
                ))}
                <Input type="number" min={10} max={600} value={otherDuration} disabled={durationChoice !== 'other'} aria-label="Segundos"
                  onChange={(e) => setOtherDuration(Number(e.target.value))} className="w-20" />
                <span className="text-zinc-500">s</span>
              </div>
            </fieldset>

            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Vídeo">
                <Select value={opts.format} onChange={(e) => set('format', e.target.value as typeof opts.format)}>
                  <option value="9:16">9:16 (Reels, Shorts)</option>
                  <option value="16:9">16:9 (YouTube)</option>
                </Select>
              </Field>
              <Field label="Plataforma">
                <Select value={opts.platform} onChange={(e) => set('platform', e.target.value as typeof opts.platform)}>
                  <option value="instagram">Instagram</option>
                  <option value="youtube_shorts">YouTube Shorts</option>
                  <option value="youtube">YouTube</option>
                </Select>
              </Field>
              <Field label="Cliente">
                <Select value={opts.client} onChange={(e) => set('client', e.target.value)}>
                  {(clients.data ?? [{ slug: 'revisio', name: 'Revisio' }]).map((c) => (
                    <option key={c.slug} value={c.slug}>{c.name}</option>
                  ))}
                </Select>
              </Field>
              <Field label="Imagens">
                <Select value={opts.images} onChange={(e) => set('images', e.target.value as typeof opts.images)}>
                  <option value="gemini">Gemini (pago)</option>
                  <option value="placeholder">Placeholder (sem custo)</option>
                </Select>
              </Field>
              <Field label="Orçamento por capítulo (R$)">
                <Input type="number" min={1} step={0.5} value={opts.budget_brl} onChange={(e) => set('budget_brl', Number(e.target.value))} />
              </Field>
              <label className="flex items-center gap-2 self-end pb-2 text-sm">
                <input type="checkbox" checked={opts.review} onChange={(e) => set('review', e.target.checked)} /> Revisor ligado
              </label>
            </div>
            <Field label="Observações (opcional)" hint="Vale para todos os capítulos. Ex.: sem palavrões; a marca só no final.">
              <Input value={opts.notes} onChange={(e) => set('notes', e.target.value)} />
            </Field>
          </CardContent>
        </Card>

        <div className="space-y-3">
          <Card className="border-indigo-200">
            <CardHeader><CardTitle className="flex items-center gap-2"><MessagesSquare className="size-4" /> Entrevista (recomendado)</CardTitle></CardHeader>
            <CardContent className="space-y-3 text-sm text-zinc-600">
              <p>O Entrevistador pergunta, com opções para clicar, o que ainda não foi decidido: público, protagonistas, arco longo, arco curto, plantações e tropos. Leva de 5 a 10 respostas.</p>
              <Button type="submit" className="w-full" disabled={busy || !ideaOk}>
                {interview.isPending ? 'O Entrevistador está lendo a ideia…' : 'Começar entrevista'}
              </Button>
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle className="flex items-center gap-2"><Zap className="size-4" /> Modos rápidos (sem entrevista)</CardTitle></CardHeader>
            <CardContent className="space-y-3 text-sm text-zinc-600">
              <p><b>Avulsa rápida:</b> um vídeo direto da ideia, sem bíblia. O conceito começa na hora.</p>
              <Button variant="outline" className="w-full" disabled={busy || !ideaOk} onClick={startQuickStory}>
                <Rocket /> Avulsa rápida ({duration ?? 45} s)
              </Button>
              <p><b>Série rápida:</b> a bíblia sai direto da ideia (o agente decide o que a entrevista perguntaria). Você aprova antes do capítulo 1.</p>
              <Button variant="outline" className="w-full" disabled={busy || !ideaOk} onClick={startQuickSeries}>
                <Rocket /> Série rápida ({chapters} capítulos)
              </Button>
            </CardContent>
          </Card>
        </div>
      </form>
    </>
  )
}
