import { AlertTriangle, Plus } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router'
import type { Schemas } from '../api/client'
import { useClient, useClients, useSaveClient } from '../api/hooks'
import { Empty, ErrorState, Loading, PageTitle } from '../components/States'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card'
import { Field, Input, Textarea } from '../components/ui/form'
import { cn } from '../lib/utils'

type Profile = Schemas['ClientProfile']

const EMPTY: Profile = {
  name: '', description: '', audience: '', tone: '', values: [], never: [], call_to_action: '', visual_style: '', notes: '',
}

const LABEL: Record<string, string> = {
  name: 'Nome', description: 'O que é', audience: 'Público', tone: 'Tom de voz', values: 'Valores', never: 'O que nunca fazer',
  call_to_action: 'Chamada para ação', visual_style: 'Estilo visual', notes: 'Notas',
}

/** Perfis de cliente: o que todos os agentes leem sobre a marca (clients/<slug>.toml). */
export function ClientsPage() {
  const [params, setParams] = useSearchParams()
  const list = useClients()
  const creating = params.get('novo') === '1'
  const selected = creating ? null : params.get('c') ?? list.data?.[0]?.slug ?? null

  if (list.isLoading) return <Loading />
  if (list.error) return <ErrorState error={list.error} />

  return (
    <>
      <PageTitle title="Clientes" subtitle="O perfil de cada marca vai para as instruções de todos os agentes. Quanto mais concreto, melhores as histórias."
        actions={<Button onClick={() => setParams({ novo: '1' })}><Plus /> Novo cliente</Button>} />
      <div className="grid gap-6 lg:grid-cols-[16rem_1fr]">
        <Card className="self-start">
          <CardContent className="space-y-1 pt-4">
            {list.data?.length ? list.data.map((c) => (
              <button key={c.slug} type="button" onClick={() => setParams({ c: c.slug })}
                className={cn('flex w-full items-center justify-between gap-2 rounded-md px-3 py-2 text-left text-sm hover:bg-zinc-100',
                  selected === c.slug && 'bg-zinc-100 font-medium')}>
                <span className="truncate">{c.name}</span>
                {c.draft ? <Badge tone="warning">hipótese</Badge> : null}
              </button>
            )) : <p className="text-sm text-zinc-500">Nenhum perfil ainda.</p>}
          </CardContent>
        </Card>
        {creating ? <ClientForm key="novo" slug="" initial={EMPTY} create onSaved={(slug) => setParams({ c: slug })} />
          : selected ? <ExistingClient key={selected} slug={selected} />
          : <Empty>Crie o primeiro perfil com "Novo cliente".</Empty>}
      </div>
    </>
  )
}

function ExistingClient({ slug }: { slug: string }) {
  const { data, isLoading, error } = useClient(slug)
  if (isLoading) return <Loading />
  if (error || !data) return <ErrorState error={error} />
  return <ClientForm slug={slug} initial={data.profile} draftFields={data.draft_fields} stories={data.stories} />
}

function ClientForm({ slug: initialSlug, initial, create = false, draftFields = [], stories = 0, onSaved }: {
  slug: string; initial: Profile; create?: boolean; draftFields?: string[]; stories?: number; onSaved?: (slug: string) => void
}) {
  const save = useSaveClient()
  const [slug, setSlug] = useState(initialSlug)
  const [form, setForm] = useState<Profile>(initial)
  const set = <K extends keyof Profile>(key: K, value: Profile[K]) => setForm((f) => ({ ...f, [key]: value }))
  const lines = (value: string) => value.split('\n').map((v) => v.trim()).filter(Boolean)
  const changed = JSON.stringify(form) !== JSON.stringify(initial)

  async function submit(e: FormEvent) {
    e.preventDefault()
    const res = await save.mutateAsync({ slug, profile: form, create })
    onSaved?.(res.slug)
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      {draftFields.length ? (
        <div className="flex gap-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
          <AlertTriangle className="mt-0.5 size-4 shrink-0" />
          <p>Este perfil ainda é uma <b>hipótese</b>: {draftFields.map((f) => LABEL[f] ?? f).join(', ')} foi escrito sem informação real sobre a marca.
            Corrija e tire a palavra HIPÓTESE; os agentes usam exatamente o que está aqui.</p>
        </div>
      ) : null}
      <Card>
        <CardHeader>
          <CardTitle>{create ? 'Novo cliente' : form.name || slug}</CardTitle>
          {!create ? <p className="text-xs text-zinc-500">clients/{slug}.toml · {stories} história(s) · vale para os próximos passos dos agentes, inclusive de histórias em andamento</p> : null}
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-3 md:grid-cols-2">
            {create ? (
              <Field label="Identificador" hint="Nome do arquivo: letras minúsculas, números e hífens (ex.: minha-marca).">
                <Input required pattern="[a-z0-9][a-z0-9\-]{1,39}" value={slug} onChange={(e) => setSlug(e.target.value)} />
              </Field>
            ) : null}
            <Field label="Nome"><Input required value={form.name} onChange={(e) => set('name', e.target.value)} /></Field>
          </div>
          <Field label="O que é" hint="O produto ou serviço, em uma ou duas frases.">
            <Textarea required value={form.description} onChange={(e) => set('description', e.target.value)} className="min-h-16" />
          </Field>
          <div className="grid gap-3 md:grid-cols-2">
            <Field label="Público"><Textarea required value={form.audience} onChange={(e) => set('audience', e.target.value)} className="min-h-20" /></Field>
            <Field label="Tom de voz"><Textarea required value={form.tone} onChange={(e) => set('tone', e.target.value)} className="min-h-20" /></Field>
            <Field label="Valores" hint="Um por linha.">
              <Textarea value={form.values.join('\n')} onChange={(e) => set('values', lines(e.target.value))} className="min-h-20" />
            </Field>
            <Field label="O que nunca fazer" hint="Um por linha. Ex.: prometer nota garantida.">
              <Textarea value={form.never.join('\n')} onChange={(e) => set('never', lines(e.target.value))} className="min-h-20" />
            </Field>
            <Field label="Chamada para ação"><Input value={form.call_to_action} onChange={(e) => set('call_to_action', e.target.value)} /></Field>
            <Field label="Estilo visual" hint="Cores, traço, referências.">
              <Input value={form.visual_style} onChange={(e) => set('visual_style', e.target.value)} />
            </Field>
          </div>
          <Field label="Notas"><Textarea value={form.notes} onChange={(e) => set('notes', e.target.value)} className="min-h-16" /></Field>
          <div className="flex justify-end gap-2">
            {!create ? <Button variant="outline" disabled={!changed || save.isPending} onClick={() => setForm(initial)}>Desfazer</Button> : null}
            <Button type="submit" disabled={save.isPending || (!create && !changed)}>{save.isPending ? 'Salvando…' : create ? 'Criar cliente' : 'Salvar'}</Button>
          </div>
        </CardContent>
      </Card>
    </form>
  )
}
