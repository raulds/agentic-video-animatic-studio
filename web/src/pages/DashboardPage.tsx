import { Archive, ArrowRight, RotateCcw } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link, useLocation } from 'react-router'
import type { Schemas } from '../api/client'
import { useArchiveStory, useDashboard, useRetry } from '../api/hooks'
import { Empty, ErrorState, Loading, PageTitle, Section } from '../components/States'
import { StatusBadge } from '../components/StatusBadge'
import { Badge } from '../components/ui/badge'
import { Button, LinkButton } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { Input, Select } from '../components/ui/form'
import { formatBRL, timeAgo } from '../lib/utils'

function storyLabel(story: Schemas['StorySummary']) {
  return story.series ? `${story.series.title} · cap. ${story.series.chapter}/${story.series.chapters}` : 'História avulsa'
}

export function DashboardPage() {
  const { data, isLoading, error } = useDashboard()
  const location = useLocation()
  const [q, setQ] = useState('')
  const [client, setClient] = useState('')

  useEffect(() => {
    if (location.hash && data) document.getElementById(location.hash.slice(1))?.scrollIntoView()
  }, [location.hash, data])

  const match = useMemo(() => (story?: Schemas['StorySummary'] | null, title = '') => {
    const text = `${title} ${story?.title ?? ''} ${story?.series?.title ?? ''}`.toLowerCase()
    return (!q || text.includes(q.toLowerCase())) && (!client || !story || story.client === client)
  }, [q, client])

  if (isLoading) return <Loading />
  if (error || !data) return <ErrorState error={error} />

  const clients = [...new Set([...data.running, ...data.problems].map((i) => i.story.client)
    .concat(data.waiting.flatMap((w) => (w.story ? [w.story.client] : []))))]
  const waiting = data.waiting.filter((w) => match(w.story, w.title))
  const problems = data.problems.filter((p) => match(p.story))
  const running = data.running.filter((r) => match(r.story))
  const series = data.series.filter((s) => !q || s.title.toLowerCase().includes(q.toLowerCase()))

  return (
    <>
      <PageTitle
        title="Painel"
        subtitle={`Gasto total: ${formatBRL(data.total_cost_brl)}`}
        actions={
          <>
            <Input placeholder="Buscar por título" value={q} onChange={(e) => setQ(e.target.value)} className="w-56" />
            {clients.length > 1 ? (
              <Select value={client} onChange={(e) => setClient(e.target.value)} className="w-40">
                <option value="">Todos os clientes</option>
                {clients.map((c) => <option key={c} value={c}>{c}</option>)}
              </Select>
            ) : null}
          </>
        }
      />

      <Section id="esperando" title="Esperando você" count={waiting.length}>
        {waiting.length ? (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {waiting.map((w) => <WaitingCard key={w.story?.id ?? w.series_id} item={w} />)}
          </div>
        ) : <Empty>Nada esperando você agora.</Empty>}
      </Section>

      {problems.length ? (
        <Section title="Com problema" count={problems.length}>
          <div className="grid gap-3 lg:grid-cols-2">
            {problems.map((p) => <ProblemCard key={`${p.kind}-${p.story.id}`} item={p} />)}
          </div>
        </Section>
      ) : null}

      <Section title="Em produção" count={running.length}>
        {running.length ? (
          <Card className="divide-y divide-zinc-100">
            {running.map((r) => (
              <Link key={r.story.id} to={`/historias/${r.story.short_id}`} className="flex flex-wrap items-center gap-3 p-3 hover:bg-zinc-50">
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium">{r.story.title}</p>
                  <p className="text-xs text-zinc-500">{storyLabel(r.story)}</p>
                </div>
                <p className="text-sm text-zinc-700">{r.story.next_step}</p>
                <Badge tone="running">
                  {r.active_jobs} rodando · {r.remaining} na fila da etapa
                </Badge>
                {r.last_event ? <span className="hidden text-xs text-zinc-400 md:inline">{r.last_event}</span> : null}
                <ArrowRight className="size-4 text-zinc-400" />
              </Link>
            ))}
          </Card>
        ) : <Empty>Nenhuma história em produção.</Empty>}
      </Section>

      {data.interviews.length ? (
        <Section title="Entrevistas pausadas" count={data.interviews.length}>
          <Card className="divide-y divide-zinc-100">
            {data.interviews.map((iv) => (
              <div key={iv.id} className="flex flex-wrap items-center gap-3 p-3 text-sm">
                <p className="min-w-0 flex-1 truncate">{iv.idea || '(sem ideia)'}</p>
                <span className="text-zinc-500">
                  {iv.missing ? `faltam ${iv.missing} itens` : 'ficha completa'} · {timeAgo(iv.updated_at)}
                </span>
                <LinkButton size="sm" variant="outline" to={`/entrevistas/${iv.short_id}`}>Continuar</LinkButton>
              </div>
            ))}
          </Card>
        </Section>
      ) : null}

      <Section title="Séries" count={series.length}>
        {series.length ? <SeriesTable series={series} /> : <Empty>Nenhuma série ainda.</Empty>}
      </Section>
      <p className="text-xs text-zinc-500">
        O que foi arquivado não aparece aqui: veja em <Link className="text-indigo-700 hover:underline" to="/historias?arquivadas=1">Histórias</Link> e
        {' '}<Link className="text-indigo-700 hover:underline" to="/series">Séries</Link> ("Mostrar arquivadas").
      </p>
    </>
  )
}

function WaitingCard({ item }: { item: Schemas['WaitingItem'] }) {
  const to = item.story ? `/historias/${item.story.short_id}` : `/series/${item.series_short_id}`
  return (
    <Card className="flex flex-col gap-3 border-indigo-200 p-4">
      <div className="flex items-center justify-between gap-2">
        <Badge tone="waiting">{item.label}</Badge>
        <span className="text-xs text-zinc-500">{timeAgo(item.since)}</span>
      </div>
      <div className="min-w-0">
        <p className="truncate font-medium">{item.title}</p>
        <p className="text-xs text-zinc-500">
          {item.story ? `${storyLabel(item.story)} · ${formatBRL(item.story.cost_brl)}` : 'Bíblia da série'}
        </p>
      </div>
      <LinkButton to={to} className="self-start">Revisar</LinkButton>
    </Card>
  )
}

function ProblemCard({ item }: { item: Schemas['ProblemItem'] }) {
  const retry = useRetry(item.story.short_id)
  const archive = useArchiveStory(item.story.short_id)
  const [budget, setBudget] = useState(Math.ceil(item.budget_brl + 4))
  return (
    <Card className="flex flex-col gap-3 border-amber-200 p-4">
      <div className="flex items-center justify-between gap-2">
        {item.kind === 'reviewer' ? <Badge tone="warning">Revisor desistiu</Badge> : <StatusBadge status="failed" reason={item.reason} />}
        <span className="text-xs text-zinc-500">{storyLabel(item.story)}</span>
      </div>
      <p className="font-medium">{item.story.title}</p>
      <p className="line-clamp-3 text-sm text-zinc-600">{item.reason}</p>
      <div className="flex flex-wrap items-center gap-2">
        {item.kind === 'failed' ? (
          <Button size="sm" onClick={() => retry.mutate(undefined)} disabled={retry.isPending}><RotateCcw /> Tentar de novo</Button>
        ) : null}
        {item.kind === 'budget' ? (
          <>
            <Input type="number" min={1} value={budget} onChange={(e) => setBudget(Number(e.target.value))} className="h-8 w-24" />
            <Button size="sm" onClick={() => retry.mutate(budget)} disabled={retry.isPending}>Aumentar orçamento</Button>
          </>
        ) : null}
        <LinkButton size="sm" variant="outline" to={`/historias/${item.story.short_id}`}>Abrir</LinkButton>
        {item.kind !== 'reviewer' ? (
          <Button size="sm" variant="ghost" className="ml-auto" title="Some do Painel (nada é apagado)" disabled={archive.isPending}
            onClick={() => archive.mutate(true)}><Archive /> Arquivar</Button>
        ) : null}
      </div>
    </Card>
  )
}

export function SeriesTable({ series }: { series: Schemas['SeriesSummary'][] }) {
  return (
    <Card className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="border-b border-zinc-200 text-left text-xs uppercase text-zinc-500">
          <tr>
            <th className="p-3">Série</th><th className="p-3">Capítulos</th><th className="p-3">Bíblia</th>
            <th className="p-3">Custo</th><th className="p-3">Próximo passo</th><th className="p-3" />
          </tr>
        </thead>
        <tbody className="divide-y divide-zinc-100">
          {series.map((s) => (
            <tr key={s.id} className="hover:bg-zinc-50">
              <td className="p-3 font-medium">{s.title}</td>
              <td className="p-3">{s.chapters_done}/{s.chapters_total}</td>
              <td className="p-3">
                {s.bible_status === 'writing' ? <Badge tone="running">escrevendo…</Badge>
                  : s.bible_status === 'failed' ? <Badge tone="failed">falhou</Badge>
                  : s.bible_version ? (
                  <Badge tone={s.approved ? 'done' : 'waiting'}>v{s.bible_version} · {s.approved ? 'aprovada' : 'esperando'}</Badge>
                ) : <Badge>sem bíblia</Badge>}
              </td>
              <td className="p-3">{formatBRL(s.cost_brl)}</td>
              <td className="p-3 text-zinc-600">{s.next_step}</td>
              <td className="p-3 text-right"><Link className="text-indigo-700 hover:underline" to={`/series/${s.short_id}`}>Abrir</Link></td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  )
}
