import { Check, Circle, Loader2, Pause, Pencil, Send, Sparkles, Wand2 } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { useNavigate, useParams } from 'react-router'
import { toast } from 'sonner'
import { EPISODE_MODES, type InterviewDetail } from '../api/client'
import { useEditSheet, useFinishInterview, useInterview, useInterviewStream, useReopenInterview } from '../api/hooks'
import { ErrorState, Loading, PageTitle } from '../components/States'
import { Badge } from '../components/ui/badge'
import { Button, LinkButton } from '../components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card'
import { Input, Select, Textarea } from '../components/ui/form'
import { cn, formatBRL } from '../lib/utils'

/** A conversa com o Estrategista (à esquerda) e a ficha que ela vai preenchendo (à direita). */
export function InterviewPage() {
  const { ref = '' } = useParams()
  const navigate = useNavigate()
  const { data, isLoading, error } = useInterview(ref)
  const [live, setLive] = useState('')     // a mensagem do Estrategista enquanto é escrita
  const turn = useInterviewStream(ref, setLive)
  const finish = useFinishInterview(ref)
  const reopen = useReopenInterview(ref)
  const [draft, setDraft] = useState('')
  const [sent, setSent] = useState<string | null>(null)
  const bottom = useRef<HTMLDivElement>(null)

  useEffect(() => {
    // sem retorno: no Chrome novo, scrollIntoView devolve uma Promise, e o React a trataria como limpeza
    void bottom.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [data?.transcript.length, sent, live])

  if (isLoading) return <Loading />
  if (error || !data) return <ErrorState error={error} />
  const open = data.status === 'open'
  const busy = turn.isPending || finish.isPending
  const filled = data.required.length - data.missing.length

  async function writeBible() {
    const res = await finish.mutateAsync()
    toast.success('Entrevista terminada. O Roteirista da Série está escrevendo a bíblia (cerca de 1 minuto).')
    navigate(`/series/${res.short_id}`)
  }

  async function say(input: { kind: 'message'; text: string } | { kind: 'decide' } | { kind: 'start' }) {
    setSent(input.kind === 'message' ? input.text : input.kind === 'decide' ? 'Decide você.' : null)
    setLive('')
    try {
      const res = await turn.mutateAsync(input)
      if (input.kind === 'message') setDraft('')
      if (res.ready) await writeBible()
    } finally {
      setSent(null)
      setLive('')
    }
  }

  function submit(e?: FormEvent) {
    e?.preventDefault()
    const text = draft.trim()
    if (text && !busy) void say({ kind: 'message', text })
  }

  function onKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      submit()
    }
  }

  function draftNow() {
    if (data!.missing.length) {
      const names = data!.missing.map((f) => data!.labels[f] ?? f).join(', ')
      const ok = window.confirm(`Ainda faltam ${data!.missing.length} itens obrigatórios (${names}). O Roteirista da Série decide o que faltar. Gerar a bíblia mesmo assim?`)
      if (!ok) return
    }
    void writeBible()
  }

  return (
    <>
      <PageTitle
        title="Entrevista"
        subtitle={data.idea}
        actions={
          <>
            <Badge tone={data.missing.length ? 'warning' : 'done'}>{filled} de {data.required.length} obrigatórios</Badge>
            <Badge>{formatBRL(data.cost_brl)}</Badge>
            {open ? null : <Badge tone="outline">terminada</Badge>}
          </>
        }
      />
      {!open ? (
        <Card className="mb-4 border-emerald-200 bg-emerald-50/50">
          <CardContent className="flex flex-wrap items-center gap-3 pt-4 text-sm">
            <p className="flex-1">Esta entrevista já virou {data.series_short_id ? 'uma série' : 'uma bíblia'}. Para mudar a ficha, reabra a conversa: ao terminar de novo, a bíblia atual vira a base de uma versão nova.</p>
            {data.series_short_id ? <LinkButton variant="outline" to={`/series/${data.series_short_id}`}>Abrir a série</LinkButton> : null}
            <Button disabled={reopen.isPending} onClick={async () => {
              await reopen.mutateAsync()
              toast.success('Entrevista reaberta. Diga o que quer mudar.')
            }}>Reabrir para mudar a ficha</Button>
          </CardContent>
        </Card>
      ) : null}
      <div className="grid gap-6 lg:grid-cols-[1fr_24rem]">
        <Card className="flex min-h-[32rem] flex-col">
          <div className="flex-1 space-y-4 overflow-y-auto p-4 lg:max-h-[calc(100vh-17rem)]">
            {data.transcript.length === 0 ? (
              <div className="rounded-lg border border-dashed border-zinc-300 p-6 text-center text-sm text-zinc-500">
                <p className="mb-3">O Estrategista ainda não respondeu.</p>
                <Button disabled={busy} onClick={() => say({ kind: 'start' })}>Começar a conversa</Button>
              </div>
            ) : null}
            {data.transcript.map((item, i) => (
              <Bubble key={i} role={item.role} text={item.text} />
            ))}
            {sent ? <Bubble role="user" text={sent} /> : null}
            {turn.isPending && live ? <Bubble role="agent" text={live} typing /> : null}
            {turn.isPending && !live ? (
              <div className="flex items-center gap-2 text-sm text-zinc-500"><Loader2 className="size-4 animate-spin" /> O Estrategista está pensando…</div>
            ) : null}
            {finish.isPending ? (
              <div className="flex items-center gap-2 text-sm text-zinc-500"><Loader2 className="size-4 animate-spin" /> Criando a série e pedindo a bíblia…</div>
            ) : null}
            {open && !busy && data.options.length ? (
              <div className="flex flex-wrap gap-2 pl-1">
                {data.options.map((option) => (
                  <button key={option} type="button" onClick={() => say({ kind: 'message', text: option })}
                    className="rounded-full border border-indigo-200 bg-white px-3 py-1 text-sm text-indigo-700 hover:bg-indigo-50">
                    {option}
                  </button>
                ))}
              </div>
            ) : null}
            <div ref={bottom} />
          </div>
          {open ? (
            <form onSubmit={submit} className="space-y-2 border-t border-zinc-200 p-3">
              <div className="flex gap-2">
                <Textarea value={draft} onChange={(e) => setDraft(e.target.value)} onKeyDown={onKey} disabled={busy}
                  className="min-h-12 flex-1 resize-none" rows={2} placeholder="Responda aqui (Enter envia, Shift+Enter quebra a linha)" />
                <Button type="submit" disabled={busy || !draft.trim()} className="self-end"><Send /> Enviar</Button>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Button size="sm" variant="ghost" disabled={busy || !data.transcript.length} onClick={() => say({ kind: 'decide' })}
                  title="O Estrategista escolhe a melhor opção para a pergunta atual e segue">
                  <Wand2 /> Decide você
                </Button>
                <Button size="sm" variant="outline" disabled={busy} onClick={draftNow}
                  title="Encerra agora; o que faltar, o Roteirista da Série decide">
                  <Sparkles /> Gerar a bíblia agora
                </Button>
                <Button size="sm" variant="ghost" className="ml-auto" disabled={busy} onClick={() => {
                  toast('Entrevista pausada. Ela fica no painel para continuar depois.')
                  navigate('/')
                }}>
                  <Pause /> Pausar
                </Button>
              </div>
            </form>
          ) : null}
        </Card>
        <SheetPanel interview={data} editable={open && !busy} />
      </div>
    </>
  )
}

function Bubble({ role, text, typing = false }: { role: 'agent' | 'user'; text: string; typing?: boolean }) {
  return (
    <div className={cn('flex', role === 'user' && 'justify-end')}>
      <div className={cn('max-w-[85%] whitespace-pre-wrap rounded-2xl px-4 py-2 text-sm',
        role === 'user' ? 'rounded-br-sm bg-indigo-600 text-white' : 'rounded-bl-sm bg-zinc-100 text-zinc-900')}>
        {text}
        {typing ? <span className="ml-0.5 inline-block h-4 w-1.5 translate-y-0.5 animate-pulse bg-zinc-400" aria-hidden /> : null}
      </div>
    </div>
  )
}

type SheetValue = string | number | null

/** A ficha: o que já foi decidido, o que falta e edição à mão de qualquer campo. */
function SheetPanel({ interview, editable }: { interview: InterviewDetail; editable: boolean }) {
  const sheet = interview.sheet as Record<string, SheetValue>
  const fields = Object.keys(interview.labels)
  return (
    <Card className="self-start">
      <CardHeader>
        <CardTitle>Ficha da história</CardTitle>
        <p className="text-xs text-zinc-500">Os campos marcados com * são obrigatórios. Clique no lápis para editar sem conversar.</p>
      </CardHeader>
      <CardContent className="divide-y divide-zinc-100">
        {fields.map((field) => (
          <SheetField key={field} interviewRef={interview.short_id} field={field} label={interview.labels[field]}
            value={sheet[field] ?? null} required={interview.required.includes(field)}
            missing={interview.missing.includes(field)} editable={editable} />
        ))}
      </CardContent>
    </Card>
  )
}

const KIND_LABEL: Record<string, string> = { avulsa: 'Avulsa (um vídeo)', serie: 'Série' }
const MODE_LABEL: Record<string, string> = EPISODE_MODES

function SheetField({ interviewRef, field, label, value, required, missing, editable }: {
  interviewRef: string; field: string; label: string; value: SheetValue; required: boolean; missing: boolean; editable: boolean
}) {
  const edit = useEditSheet(interviewRef)
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState('')
  const empty = value === null || value === ''
  const shown = field === 'kind' && value ? KIND_LABEL[String(value)]
    : field === 'episode_mode' && value ? MODE_LABEL[String(value)]
    : field === 'duration_s' && value ? `${value} s` : String(value ?? '')

  function startEditing() {
    setText(value === null ? '' : String(value))
    setEditing(true)
  }

  async function save(e: FormEvent) {
    e.preventDefault()
    const numeric = field === 'chapters' || field === 'duration_s'
    await edit.mutateAsync({ [field]: numeric ? (text ? Number(text) : null) : text })
    setEditing(false)
  }

  return (
    <div className="py-2">
      <div className="flex items-center gap-2 text-sm">
        {!empty ? <Check className="size-4 text-emerald-600" /> : missing ? <Circle className="size-4 text-amber-500" /> : <span className="w-4 text-center text-zinc-300">–</span>}
        <span className={cn('font-medium', missing && 'text-amber-800')}>{label}{required ? ' *' : ''}</span>
        {editable && !editing ? (
          <button type="button" onClick={startEditing} className="ml-auto rounded p-1 text-zinc-400 hover:bg-zinc-100 hover:text-zinc-700" aria-label={`Editar ${label}`}>
            <Pencil className="size-3.5" />
          </button>
        ) : null}
      </div>
      {editing ? (
        <form onSubmit={save} className="mt-2 space-y-2 pl-6">
          {field === 'kind' ? (
            <Select value={text} onChange={(e) => setText(e.target.value)}>
              <option value="">(ainda não decidido)</option>
              <option value="avulsa">Avulsa (um vídeo)</option>
              <option value="serie">Série</option>
            </Select>
          ) : field === 'episode_mode' ? (
            <Select value={text} onChange={(e) => setText(e.target.value)}>
              <option value="">(ainda não decidido)</option>
              {Object.entries(MODE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Select>
          ) : field === 'chapters' || field === 'duration_s' ? (
            <Input type="number" min={field === 'chapters' ? 1 : 10} max={field === 'chapters' ? 20 : 600} value={text} onChange={(e) => setText(e.target.value)} autoFocus />
          ) : (
            <Textarea value={text} onChange={(e) => setText(e.target.value)} autoFocus className="min-h-20" />
          )}
          <div className="flex gap-2">
            <Button size="sm" type="submit" disabled={edit.isPending}>Salvar</Button>
            <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>Cancelar</Button>
          </div>
        </form>
      ) : !empty ? (
        <p className="mt-1 whitespace-pre-wrap pl-6 text-sm text-zinc-600">{shown}</p>
      ) : (
        <p className="mt-1 pl-6 text-xs text-zinc-400">{missing ? 'falta decidir' : 'opcional'}</p>
      )}
    </div>
  )
}
