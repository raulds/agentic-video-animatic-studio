import { MessagesSquare, Rocket, Zap } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { EPISODE_MODES, type EpisodeMode, type Schemas } from '../api/client'
import { useClients, useCreateInterview, useCreateSeries, useCreateStory } from '../api/hooks'
import { PageTitle } from '../components/States'
import { Button } from '../components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card'
import { Field, Input, Select, Textarea } from '../components/ui/form'

type Kind = 'ask' | 'avulsa' | 'serie'
type DurationChoice = 'ask' | '30' | '45' | '60' | '90' | '179' | 'other'

/**
 * Começo de toda história. O caminho normal é a entrevista (o Estrategista pergunta o que falta e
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
  const [mode, setMode] = useState<EpisodeMode | 'ask'>('ask')
  const episodeMode = kind === 'avulsa' || mode === 'ask' ? null : mode
  const [opts, setOpts] = useState({
    format: '9:16' as '9:16' | '16:9', platform: 'instagram' as 'instagram' | 'youtube_shorts' | 'youtube',
    images: 'gemini' as 'gemini' | 'placeholder', review: true, budget_brl: 8, notes: '', client: '',
    exact_duration: true,
  })
  // Vazio = o primeiro da lista, que é o cliente padrão do estúdio (DEFAULT_CLIENT).
  const client = opts.client || clients.data?.[0]?.slug || undefined
  const set = <K extends keyof typeof opts>(key: K, value: (typeof opts)[K]) => setOpts((o) => ({ ...o, [key]: value }))

  const duration = durationChoice === 'ask' ? null : durationChoice === 'other' ? otherDuration : Number(durationChoice)
  const busy = interview.isPending || quickStory.isPending || quickSeries.isPending
  const ideaOk = idea.trim().length >= 3

  async function startInterview(e: FormEvent) {
    e.preventDefault()
    const body: Schemas['CreateInterview'] = {
      ...opts, client, idea: idea.trim(), kind: kind === 'ask' ? null : kind,
      chapters: kind === 'serie' ? chapters : null, duration, episode_mode: episodeMode,
    }
    const detail = await interview.mutateAsync(body)
    if (!detail.transcript.length) toast.warning('O Estrategista não respondeu. Tente começar a conversa de novo.')
    navigate(`/entrevistas/${detail.short_id}`)
  }

  async function startQuickStory() {
    const story = await quickStory.mutateAsync({ ...opts, client, idea: idea.trim(), duration: duration ?? 45 })
    toast.success('História criada. O conceito já está sendo escrito.')
    navigate(`/historias/${story.short_id}`)
  }

  async function startQuickSeries() {
    const res = await quickSeries.mutateAsync({ ...opts, client, idea: idea.trim(), chapters, duration: duration ?? 45, episode_mode: episodeMode })
    toast.success('Série criada. O Roteirista da Série está escrevendo a bíblia.')
    navigate(`/series/${res.short_id}`)
  }

  return (
    <>
      <PageTitle title="Nova história" subtitle="Toda história começa com uma conversa: o Estrategista pergunta o que falta e a conversa vira a bíblia que você aprova." />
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

            <fieldset disabled={kind === 'avulsa'} className="disabled:opacity-50">
              <legend className="mb-2 text-sm font-medium text-zinc-700">Como cada capítulo termina</legend>
              <div className="flex flex-wrap items-center gap-4 text-sm">
                {([['ask', 'Deixar o Estrategista perguntar'], ...Object.entries(EPISODE_MODES)] as [EpisodeMode | 'ask', string][]).map(([value, label]) => (
                  <label key={value} className="flex items-center gap-2">
                    <input type="radio" name="episode_mode" checked={mode === value} onChange={() => setMode(value)} /> {label}
                  </label>
                ))}
              </div>
              <p className="mt-1 text-xs text-zinc-500">Pergunta no final: o capítulo para na decisão, o Narrador dá as opções A, B e C para o público comentar, e o próximo abre com a resposta.</p>
            </fieldset>

            <fieldset>
              <legend className="mb-2 text-sm font-medium text-zinc-700">Duração de cada vídeo</legend>
              <div className="flex flex-wrap items-center gap-4 text-sm">
                {([['ask', 'Perguntar'], ['30', '30 s'], ['45', '45 s'], ['60', '60 s'], ['90', '90 s'], ['179', '2:59 (máx. do Reels)'], ['other', 'Outra:']] as const).map(([value, label]) => (
                  <label key={value} className="flex items-center gap-2">
                    <input type="radio" name="duration" checked={durationChoice === value} onChange={() => setDurationChoice(value)} /> {label}
                  </label>
                ))}
                <Input type="number" min={10} max={600} value={otherDuration} disabled={durationChoice !== 'other'} aria-label="Segundos"
                  onChange={(e) => setOtherDuration(Number(e.target.value))} className="w-20" />
                <span className="text-zinc-500">s</span>
              </div>
              <label className="mt-2 flex items-start gap-2 text-sm">
                <input type="checkbox" className="mt-1" checked={opts.exact_duration} onChange={(e) => set('exact_duration', e.target.checked)} />
                <span><b>Duração exata:</b> o vídeo fecha no segundo certo (a edição completa com pausas; as vozes não são aceleradas).</span>
              </label>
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
                <Select value={client ?? ''} onChange={(e) => set('client', e.target.value)}>
                  {(clients.data ?? []).map((c) => (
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
              <p>O Estrategista (retenção e crescimento no Reels) pergunta, com opções para clicar, o que ainda não foi decidido: público, gancho, protagonistas, arcos, como cada capítulo termina e o que faz o público comentar, enviar e salvar. Leva de 6 a 12 respostas.</p>
              <Button type="submit" className="w-full" disabled={busy || !ideaOk}>
                {interview.isPending ? 'O Estrategista está lendo a ideia…' : 'Começar entrevista'}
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
